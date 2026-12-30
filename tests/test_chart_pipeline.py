import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import chart_drafts as pipeline


class ChartPipelineTests(unittest.TestCase):
    def test_batch_never_reimports_its_outputs_or_overwrites_another_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "drafts"
            for audio in ("a/cover.wav", "b/cover.mp3", "drafts/previous/song.ogg"):
                path = root / audio
                path.parent.mkdir(parents=True)
                path.touch()
            args = pipeline.build_parser().parse_args(
                ["batch", "--input-dir", tmp, "--out-root", str(out), "--recursive"])
            with patch.object(pipeline, "generate", return_value={}) as generate:
                pipeline.batch(args)
            jobs = [call.args[0] for call in generate.call_args_list]
            self.assertEqual(len(jobs), 2)
            self.assertEqual(len({j.out_dir for j in jobs}), 2)
            self.assertEqual(len({j.track_ref for j in jobs}), 2)

    def test_generate_refuses_invalid_range_and_output_collision_before_processing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "song.ogg"
            audio.write_bytes(b"original")
            for options in (["--bpm", "nan"], ["--duration", "-2"], ["--clip-start", "2"],
                            ["--out-dir", tmp, "--force"]):
                args = pipeline.build_parser().parse_args(["generate", "--audio", str(audio), *options])
                with (patch.object(pipeline, "audio_duration_seconds", return_value=2),
                      patch.object(pipeline, "separate_vocals_demucs") as separate,
                      self.assertRaises(pipeline.ChartPipelineError)):
                    pipeline.generate(args)
                separate.assert_not_called()
            self.assertEqual(audio.read_bytes(), b"original")

    def test_empty_alignment_does_not_replace_a_previous_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "voice.wav"
            source.touch()
            draft = folder / "song.tmb"
            draft.write_bytes(b"previous")
            args = pipeline.build_parser().parse_args(["generate", "--audio", str(source), "--vocal-stem",
                                                       str(source), "--out-dir", tmp, "--bpm", "120",
                                                       "--transcriber", "none"])
            with (patch.object(pipeline, "audio_duration_seconds", return_value=2),
                  patch.object(pipeline, "load_pitch_track") as pitch,
                  self.assertRaisesRegex(pipeline.ChartPipelineError, "No aligned tokens")):
                pipeline.generate(args)
            pitch.assert_not_called()
            self.assertEqual(draft.read_bytes(), b"previous")

    def test_split_text_units_keeps_chinese_chars_and_latin_chunks(self) -> None:
        self.assertEqual(pipeline.split_text_units("我是K，hello"), ["我", "是", "K", "hel", "lo"])

    def test_split_timed_token_distributes_chinese_word(self) -> None:
        token = pipeline.TokenTiming("我是K", 10.0, 11.5, 0.8, "test")

        pieces = pipeline.split_timed_token(token)

        self.assertEqual([piece.text for piece in pieces], ["我", "是", "K"])
        self.assertAlmostEqual(pieces[0].start, 10.0)
        self.assertAlmostEqual(pieces[-1].end, 11.5)
        self.assertTrue(all("proportional_split" in piece.flags for piece in pieces))

    def test_parse_textgrid_tokens(self) -> None:
        textgrid = """
        intervals [1]:
            xmin = 1.0
            xmax = 1.3
            text = "我"
        intervals [2]:
            xmin = 1.3
            xmax = 1.8
            text = "是"
        intervals [3]:
            xmin = 1.8
            xmax = 2.0
            text = ""
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "track.TextGrid"
            path.write_text(textgrid, encoding="utf-8")

            tokens = pipeline.parse_textgrid_tokens(path)

        self.assertEqual([token.text for token in tokens], ["我", "是"])
        self.assertEqual([token.source for token in tokens], ["mfa_textgrid", "mfa_textgrid"])

    def test_read_alignment_csv_accepts_exported_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "align.csv"
            path.write_text(
                "text,original_start_s,original_end_s,align_confidence,source\n"
                "我是,3.0,4.0,0.7,test_csv\n",
                encoding="utf-8",
            )

            tokens = pipeline.read_alignment_csv(path)

        self.assertEqual([token.text for token in tokens], ["我", "是"])
        self.assertAlmostEqual(tokens[0].start, 3.0)
        self.assertAlmostEqual(tokens[-1].end, 4.0)

    def test_whisperx_chinese_char_alignment_uses_char_times(self) -> None:
        aligned = {
            "segments": [
                {
                    "chars": [
                        {"char": "我", "start": 1.0, "end": 1.2, "score": 0.9},
                        {"char": "是", "start": 1.22, "end": 1.4, "score": 0.8},
                    ]
                }
            ],
            "word_segments": [],
        }

        tokens = pipeline.tokens_from_whisperx_alignment(aligned, "zh")

        self.assertEqual([token.text for token in tokens], ["我", "是"])
        self.assertEqual([token.source for token in tokens], ["whisperx_char_align", "whisperx_char_align"])
        self.assertNotIn("proportional_split", tokens[0].flags)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "pitch analysis needs NumPy")
    def test_build_notes_uses_token_timing_and_pitch_track(self) -> None:
        import numpy as np

        tokens = [
            pipeline.TokenTiming("我", 3.0, 3.4, 0.9, "test"),
            pipeline.TokenTiming("是", 3.5, 3.9, 0.9, "test"),
        ]
        times = np.arange(0.0, 5.0, 0.05)
        midi = np.full_like(times, np.nan)
        confidence = np.zeros_like(times)
        midi[(times >= 3.0) & (times <= 3.4)] = 60.0
        confidence[(times >= 3.0) & (times <= 3.4)] = 0.8
        midi[(times >= 3.5) & (times <= 3.9)] = 62.0
        confidence[(times >= 3.5) & (times <= 3.9)] = 0.8
        track = pipeline.PitchTrack(times, midi, confidence, "test")

        notes = pipeline.build_notes(tokens, track, bpm=120.0, clip_start=2.0, clip_duration=5.0, prep_seconds=2.0)

        self.assertEqual(len(notes), 2)
        self.assertAlmostEqual(notes[0].beat, 6.0)
        self.assertAlmostEqual(notes[1].beat, 7.0)
        self.assertEqual(notes[0].midi_start, 60)
        self.assertEqual(notes[1].midi_start, 62)
        self.assertEqual(notes[1].pitch_start, 27.5)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "pitch analysis needs NumPy")
    def test_build_notes_trims_long_alignment_to_pitch_activity(self) -> None:
        import numpy as np

        tokens = [pipeline.TokenTiming("a", 1.0, 5.0, 0.9, "test")]
        times = np.arange(0.0, 8.0, 0.05)
        midi = np.full_like(times, np.nan)
        confidence = np.zeros_like(times)
        voiced = (times >= 1.0) & (times <= 1.5)
        midi[voiced] = 60.0
        confidence[voiced] = 0.8
        track = pipeline.PitchTrack(times, midi, confidence, "test")

        notes = pipeline.build_notes(tokens, track, bpm=120.0, clip_start=0.0, clip_duration=8.0, prep_seconds=0.0)

        self.assertEqual(len(notes), 1)
        self.assertLess(notes[0].duration_beats, 2.0)
        self.assertIn("trimmed_to_pitch_activity", notes[0].flags)

    def test_quality_report_marks_low_confidence_as_review(self) -> None:
        token = pipeline.TokenTiming("我", 0.0, 0.5, 0.2, "test")
        note = pipeline.ChartNote(token, 4.0, 0.5, 0.0, 0.0, 60, 60, 0.1, ["low_pitch_confidence"])

        report = pipeline.quality_report(
            [note],
            [token],
            bpm=120.0,
            endpoint=10.0,
            audio_beats=12.0,
            tool_statuses=[pipeline.ToolStatus("demucs", True), pipeline.ToolStatus("faster-whisper", True)],
        )

        self.assertEqual(report["verdict"], "needs_review")
        self.assertGreater(report["low_pitch_confidence_notes"], 0)
        self.assertGreater(report["low_alignment_confidence_notes"], 0)
        self.assertEqual(report["proportional_split_notes"], 0)

    def test_quality_report_marks_proportional_splits_as_review(self) -> None:
        token = pipeline.TokenTiming("我", 0.0, 0.5, 0.8, "test", ["proportional_split"])
        note = pipeline.ChartNote(token, 4.0, 0.5, 0.0, 0.0, 60, 60, 0.8, ["proportional_split"])

        report = pipeline.quality_report(
            [note],
            [token],
            bpm=120.0,
            endpoint=10.0,
            audio_beats=12.0,
            tool_statuses=[pipeline.ToolStatus("demucs", True), pipeline.ToolStatus("faster-whisper", True)],
        )

        self.assertEqual(report["verdict"], "needs_review")
        self.assertEqual(report["proportional_split_notes"], 1)
        self.assertIn("proportional text splits", report["reasons"][0])

    def test_quality_report_marks_many_trimmed_notes_as_review(self) -> None:
        token = pipeline.TokenTiming("a", 0.0, 0.5, 0.8, "test")
        note = pipeline.ChartNote(token, 4.0, 0.5, 0.0, 0.0, 60, 60, 0.8, ["trimmed_to_pitch_activity"])

        report = pipeline.quality_report(
            [note],
            [token],
            bpm=120.0,
            endpoint=10.0,
            audio_beats=12.0,
            tool_statuses=[pipeline.ToolStatus("whisperx", True)],
        )

        self.assertEqual(report["verdict"], "needs_review")
        self.assertEqual(report["trimmed_to_pitch_activity_notes"], 1)
        self.assertIn("overlong alignment spans", report["reasons"][0])

    def test_validate_notes_detects_overlap_and_endpoint(self) -> None:
        token = pipeline.TokenTiming("a", 0.0, 0.5, 1.0, "test")
        notes = [
            pipeline.ChartNote(token, 1.0, 1.0, 0.0, 0.0, 60, 60, 0.9),
            pipeline.ChartNote(token, 1.5, 0.5, 27.5, 27.5, 62, 62, 0.9),
        ]

        checks = pipeline.validate_notes(notes, endpoint=20.0, audio_beats=10.0)

        self.assertEqual(checks["overlap_count"], 1)
        self.assertTrue(checks["endpoint_exceeds_audio"])


if __name__ == "__main__":
    unittest.main()
