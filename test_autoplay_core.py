"""Offline coverage for chart readers, public commands and keyboard-only navigation."""

import contextlib
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import autoplay_menu as menu
import trombone_autoplay as helper


class AutoplayCoreTests(unittest.TestCase):
    def test_normalize_notes_keeps_overlapping_long_notes(self) -> None:
        notes = [
            helper.Note(2.0, 1.0, 20.0, 20.0),
            helper.Note(1.0, 2.0, 10.0, 10.0),
        ]

        normalized = helper.normalize_notes(notes)

        self.assertEqual([note.start for note in normalized], [1.0, 2.0])
        self.assertEqual([note.duration for note in normalized], [2.0, 1.0])

    def test_example_tmb_loads(self) -> None:
        notes = helper.load_chart(Path("examples") / "simple_scale.tmb")

        self.assertEqual(len(notes), 9)
        self.assertAlmostEqual(notes[0].start, 0.0)
        self.assertGreater(notes[-1].pitch_end, notes[0].pitch_start)

    def test_tmb_beat_to_seconds_and_slide_delta(self):
        notes = helper.notes_from_tmb({"tempo": 90, "notes": [[3, 1.5, 55, 110, 0]]})
        self.assertEqual(notes, [helper.Note(2, 1, 55, 165, "tmb:0")])

    def test_csv_header_and_midi_pitch(self):
        with tempfile.TemporaryDirectory() as tmp:
            chart = Path(tmp) / "scale.csv"
            chart.write_text("start_s,duration_s,midi\n0.2,0.3,60\n0.8,0.2,72\n")
            a, b = helper.load_chart(chart)
            self.assertAlmostEqual(a.end, .5)
            self.assertEqual(a.pitch_start, 0)
            self.assertEqual(b.pitch_end, 165)

    def test_single_csv_note_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            chart = Path(tmp) / "scale.csv"
            for header in ("", "start_s,duration_s,midi\n"):
                chart.write_text("\n" + header + "0,0.5,60\n\n")
                note, = helper.load_chart(chart)
                self.assertEqual((note.start, note.duration, note.pitch_start), (0, .5, 0))

    def test_even_median_averages_the_middle_pair(self):
        notes = [helper.Note(0, .1, 0, 0), helper.Note(1, .3, 0, 0)]
        self.assertAlmostEqual(helper.chart_density_stats(notes)["median_duration_ms"], 200)

    def test_invalid_numbers_do_not_silently_drop_or_rewrite_notes(self):
        for broken in ([1, float("nan"), 0, 0, 0], [1, 1, 0, 0, float("inf")],
                       [0, 1, 1e307, -1e307, 0], [2e12, 1, 0, 0, 0]):
            with self.subTest(broken=broken), self.assertRaises(helper.AutoplayError):
                helper.notes_from_tmb([[0, 1, 0, 0, 0], broken])

    def test_ignore_incomplete_or_invalid_install_folder(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(helper, "steam_libraries", return_value=[Path(tmp)]):
            apps = Path(tmp) / "steamapps"
            valid = apps / "common" / "游戏"
            valid.mkdir(parents=True)
            manifest = apps / f"appmanifest_{helper.TROMBONE_CHAMP_APP_ID}.acf"
            for directory in ("..", "../common", str(valid), " "):
                manifest.write_text('"AppState" { "installdir" "' + directory + '" }', encoding="utf-8")
                self.assertIsNone(helper.find_trombone_install())
            settings = '"AppState" { "installdir" "游戏"'
            manifest.write_text(settings, encoding="utf-8")
            self.assertIsNone(helper.find_trombone_install())
            manifest.write_text(settings + " }", encoding="utf-8")
            self.assertEqual(helper.find_trombone_install(), valid.resolve())

    def test_index_and_preview_agree_for_list_tmb_and_zero_length_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.tmb"
            path.write_text("[[0,0,0,0,0],[1,2,0,0,0]]")
            entry = helper.read_chart_entry(path, "manual")
            self.assertTrue(entry.supported)
            self.assertEqual(entry.notes, len(helper.load_chart(path)))

    def test_tempo_changes_cross_tracks_and_share_boundaries(self):
        notes = [helper.MidiNote(100, 250, 70, 0), helper.MidiNote(0, 200, 60, 1)]
        events = [(0, 500000), (200, 250000), (100, 400000), (100, 1000000)]
        self.assertEqual(helper.midi_times(notes, events, 100), {0: 0, 100: .5, 200: 1.5, 250: 1.625})

    def test_midi_channel_and_tempo(self):
        with tempfile.TemporaryDirectory() as tmp:
            chart = Path(tmp) / "scale.mid"
            track = bytes.fromhex("00ff510307a120 00903c40 60803c00 00ff2f00")
            header = b"MThd" + struct.pack(">I3H", 6, 0, 1, 96)
            chart.write_bytes(header + b"MTrk" + struct.pack(">I", len(track)) + track)
            note, = helper.load_chart(chart, midi_channel=1)
            self.assertEqual(note.pitch_start, 0)
            self.assertAlmostEqual(note.duration, .5)
            with self.assertRaises(helper.AutoplayError):
                helper.load_chart(chart, midi_channel=2)

    def test_density_counts_without_modifying_chart(self):
        notes = [helper.Note(0, .08, 0, 0), helper.Note(.1, .12, 0, 0), helper.Note(.2, .25, 0, 0)]
        result = helper.chart_density_stats(notes)
        self.assertEqual((result["short_80"], result["short_120"]), (1, 2))
        self.assertEqual((result["overlaps"], result["tight_gaps"]), (1, 1))
        self.assertAlmostEqual(result["span_s"], .45)
        self.assertEqual([n.duration for n in notes], [.08, .12, .25])

    def test_index_analysis_orders_by_short_note_count_and_density(self):
        rows = [dict(short_120=n, density=d, tight_gaps=0) for n, d in ((1, 8), (4, 1), (4, 2))]
        self.assertEqual(helper.sort_analysis_rows(rows), rows[::-1])

    def test_removed_commands_and_options_fail_before_input(self):
        parser = helper.build_parser()
        for args in (["calibrate"], ["measure-delay"], ["measure-visual-delay"], ["set-timing"],
                     ["caltest"], ["timing"], ["play", "1"], ["play", "1", "--auto"],
                     ["play", "1", "--auto-sync", "--offset", "1"], ["follow", "--motion-only"],
                     ["follow", "--start-key", "f6"], ["follow", "--sync-probe"]):
            with self.subTest(command=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(args)

    def test_checked_play_only_uses_the_live_player(self):
        opts = ["play", "examples/simple_scale.tmb", "--auto-sync", "--input", "space", "--wait-for-game"]
        with (patch.object(helper, "WindowsInput") as adapter, patch.object(helper, "find_trombone_install"),
              patch("trombone_player.follow") as follow, patch("builtins.print")):
            self.assertEqual(helper.main(opts), 0)
            self.assertIs(follow.call_args.args[0], adapter.return_value)
            self.assertFalse(follow.call_args.kwargs["start"])
            self.assertEqual(len(follow.call_args.kwargs["expected"]), 9)
            adapter.return_value.release.assert_called_once()

    def test_only_blow_binding_is_used_from_old_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            self.assertEqual(helper.input_binding(config), "space")
            original = json.dumps({"input_mode": "mouse_left", "mouse_x": -1, "delay": "broken"}).encode()
            config.write_bytes(original)
            self.assertEqual(helper.input_binding(config), "mouse_left")
            self.assertEqual(helper.input_binding(config, "mouse_right"), "mouse_right")
            self.assertEqual(config.read_bytes(), original)
            for invalid in (b"[]", b"null", b"{}", b"{bad", b'{"input_mode":null}', b'{"input_mode":"alt"}'):
                config.write_bytes(invalid)
                if invalid == b"{}":
                    self.assertEqual(helper.input_binding(config), "space")
                else:
                    with self.assertRaises(helper.AutoplayError):
                        helper.input_binding(config)
                self.assertEqual(helper.input_binding(config, "space"), "space")

    def test_menu_preserves_title_and_returns_to_menu_on_invalid_input(self):
        title = '-a & Take 2!'
        with (patch.object(menu.os, "chdir"), patch.object(menu.cli, "main") as run,
              patch("builtins.input", side_effect=["bad", "6", title, "0"]), patch("builtins.print")):
            self.assertEqual(menu.main(), 0)
        run.assert_called_once_with(["search", "--", title])

    def test_press_and_release_are_idempotent(self):
        with patch.object(helper.ctypes, "windll") as api:
            for binding in ("space", "mouse_left", "mouse_right"):
                controls = helper.WindowsInput(binding)
                send = api.user32.keybd_event if binding == "space" else api.user32.mouse_event
                send.reset_mock()
                controls.release()
                controls.press()
                controls.press()
                controls.release()
                controls.release()
                self.assertEqual(send.call_count, 2)
                controls.release(force=True)
                self.assertEqual(send.call_count, 3)


if __name__ == "__main__":
    unittest.main()
