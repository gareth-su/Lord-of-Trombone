"""Offline tests. Never open a real process, send input or write game data."""

import contextlib
import csv
import io
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from lord_of_trombone.core import cli as cli
from lord_of_trombone.core import player as player
from lord_of_trombone.platform import live as live
from lord_of_trombone.platform.live import Frame, LiveError, Performance, Segment


def score(*notes, smoothing=40, direction=1):
    return Performance(tuple(notes), 120.0, 4.90265, smoothing, direction, 1, False)


def frame(at, **changes):
    base = Frame(at, max(0.0, at + 0.05), 0, False, 0, 0, False, False, 0.0, False,
                 0, 0, (0, 0, 0, 0, 0), True, False, False)
    return replace(base, **changes)


def exercise_panel_player():
    """Subprocess fixture for the real CLI, conductor, stop pipe and panel messages."""
    example = Path("examples/simple_scale.tmb")
    notes = cli.load_chart(example)
    music = score(*(Segment(n.start, n.end, n.pitch_start, n.pitch_end - n.pitch_start) for n in notes))
    frames = []
    for tick in range(-3, 480):
        at = tick / 100
        i = sum(n.end <= at for n in notes)
        if i == len(notes):
            # A deliberate non-perfect grade verifies the whole reporting path.
            frames.append(frame(at, index=i, grades=(8, 1, 0, 0, 0), combo=8, score=9800))
            break
        picture = frame(at, index=i, active=notes[i].start <= at, grades=(i, 0, 0, 0, 0), combo=i)
        frames.extend((picture, picture))
    controls = Mock(input_mode="space")
    controls.is_key_down.return_value = False
    session = Mock()
    session.load.return_value = music
    session.frame.side_effect = [frame(-.04), *frames]
    with (patch.object(cli, "WindowsInput", return_value=controls),
          patch.object(cli, "find_trombone_install", return_value=None),
          patch.object(player, "Game") as opening, patch.object(player.time, "sleep")):
        game = opening.return_value.__enter__.return_value
        game.candidates.return_value = [session]
        game.rectangle.return_value = (0, 0, 1920, 1080)
        status = cli.main(["play", str(example), "--auto-sync", "--input", "space"])
        if status or not controls.press.called:
            raise RuntimeError("Offline transport fixture did not play the scale")
        controls.tap_key.assert_called_once_with(0x0D)
        controls.release.assert_called()


class ChartTests(unittest.TestCase):
    def test_ease_in_and_out(self):
        note = Segment(2.0, 3.0, -20.0, 80.0)
        self.assertEqual([note.target(t) for t in (0, 2.25, 2.5, 2.75, 5)], [-20, -10, 20, 50, 60])

    def test_note_spacing_and_bpm_are_independent(self):
        for spacing in (170, 200, 245):
            notes = live._segments([(8.0, 0.0625, 0.0, -55.0)], spacing, spacing * 4)
            self.assertEqual(notes, (Segment(2, 2.015625, 0, -55),))

    def test_gap_is_in_beats_and_pitch_does_not_split_a_slide(self):
        rows = [(8, 0.5, 10, 10), (8.5, 0.5, 20, -5), (9.02, 0.5, 10, 5), (9.55, 0.5, 10, 0)]
        for bpm in (60, 240):
            notes = live._segments(rows, 200, 200 * bpm / 60)
            self.assertEqual([n.joined for n in notes], [False, True, True, False])
            self.assertEqual(score(*notes).groups, 2)

    def test_gap_threshold_uses_single_precision_beat_position(self):
        rows = [(0, 1, 0, 0), (live._single(1.025), 1, 0, 0), (live._single(2.05), 1, 0, 0)]
        self.assertTrue(live._segments(rows, 245, 300)[1].joined)
        rows[1] = (live._single(1.02501), 1, 0, 0)
        self.assertFalse(live._segments(rows, 245, 300)[1].joined)

    def test_intermediate_rounding_does_not_erase_a_real_rest(self):
        rows = [(256.0, live._single(0.225), 0, 0), (256.25, 0.5, 0, 0)]
        self.assertFalse(live._segments(rows, 175, 350)[1].joined)
        rows[0] = (256.0, live._single(0.225001), 0, 0)
        self.assertTrue(live._segments(rows, 175, 350)[1].joined)

    def test_refuse_invalid_notes(self):
        for row in ((1, 0, 1, 2), (1, 1, 300, 0), (1, 1, 0, float("nan")), (float("inf"), 1, 2, 3)):
            with self.assertRaises(LiveError):
                live._segments([row], 200, 400)

    def test_pre_roll_can_only_skip_wholly_negative_leading_rows(self):
        leading, normal = (-9000, 0.015, 0, 0), (1, 0.5, 10, 0)
        notes, first = live._playable_segments([leading, leading, normal], 200, 400)
        self.assertEqual(first, 2)
        self.assertEqual(notes, (Segment(0.5, 0.75, 10, 0),))
        for invalid in ([leading], [normal, leading], [(0, -1, 10, 0), normal]):
            with self.assertRaises(LiveError):
                live._playable_segments(invalid, 200, 400)

    def test_checked_chart_matches_only_discarded_intro_rows(self):
        music = replace(score(Segment(1, 2, 20, 0)), first_index=1)
        note = cli.Note(1, 1, 20, 20)
        intro = cli.Note(-2, 1, 0, 0)
        music.check_chart([intro, note])
        for mismatch in ([intro, replace(note, pitch_start=0)], [intro, intro, note],
                         [replace(intro, duration=2.5), note]):
            with self.assertRaises(LiveError):
                music.check_chart(mismatch)

    def test_wrong_song_with_same_number_of_notes(self):
        music = score(Segment(0, 1, 20, 0))
        music.check_chart([cli.Note(0, 1, 20, 20)])
        for wrong in ([], [cli.Note(0, 1, 10, 10)], [cli.Note(0.2, 1, 20, 20)]):
            with self.assertRaisesRegex(LiveError, "不一致"):
                music.check_chart(wrong)

    def test_check_chart_accepts_reordered_simultaneous_notes_and_preserves_order(self):
        music = score(Segment(1, 1.5, 55, 0), Segment(1, 1.25, 55, 0, True))
        expected = [cli.Note(1, 0.25, 55, 55), cli.Note(1, 0.5, 55, 55)]
        music.check_chart(expected)
        self.assertEqual(music.notes[0].end, 1.5)
        with self.assertRaises(LiveError):
            music.check_chart([expected[1], expected[1]])

    def test_clock_uses_the_rendered_position_not_the_audio(self):
        data = bytearray(496)
        data[292:308] = live._AXES
        struct.pack_into("<f", data, 164, 1.96875)
        struct.pack_into("<dd", data, 200, 400, 2.062)
        struct.pack_into("<dd", data, 424, 60 - 800, 60 - 804)
        data[8] = data[33] = 1
        self.assertEqual(live._decode_frame(data, 400).at, 2.0)
        self.assertEqual(live._decode_frame(data, 400).resync_timer, 1.96875)
        data[8] = 0
        self.assertEqual(live._decode_frame(data, 400).at, 2.01)
        self.assertEqual(live._decode_frame(data, 400).resync_timer, 0)
        data[293] ^= 1
        with self.assertRaises(LiveError):
            live._decode_frame(data, 400)

    def test_incompatible_build_stops_before_reading_a_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            managed = root / "TromboneChamp_Data" / "Managed"
            managed.mkdir(parents=True)
            (managed / "Assembly-CSharp.dll").write_bytes(b"other build")
            with self.assertRaisesRegex(LiveError, "版本"):
                live._supported(root / "TromboneChamp.exe", root)
            with self.assertRaisesRegex(LiveError, "不匹配"):
                live._supported(root / "other.exe", root)

    def test_signature_split_between_chunks_survives_and_candidates_are_validated(self):
        base = 0x10000
        block = bytearray((1 << 20) + 2048)
        pos = (1 << 20) - 4
        address = pos - live._AXES_OFFSET
        block[pos:pos+16] = live._AXES
        for offset in (16, 528, 688):
            struct.pack_into("<Q", block, address + offset, 0x10000)
        for offset, fmt, value in [(1284, "i", 200), (1320, "f", 120), (1360, "d", 400),
                                   (1444, "f", 1.3), (1604, "f", 0.025)]:
            struct.pack_into("<" + fmt, block, address + offset, value)
        game = Mock()
        game._regions.return_value = [(base, len(block))]
        game._read.side_effect = lambda at, count: bytes(block[at-base:at-base+count])
        matches = list(live.Game.candidates(game, lambda: None))
        self.assertEqual([m._address for m in matches], [address + base])
        with self.assertRaisesRegex(live.UnsupportedPlay, "自定义曲"):
            matches[0].load()
        block[address + 1161] = 1
        with self.assertRaisesRegex(LiveError, "模式已变更"):
            matches[0].frame()
        block[address + 1254] = 1
        self.assertEqual(list(live.Game.candidates(game, lambda: None)), [])


class SessionTests(unittest.TestCase):
    def setUp(self):
        # A self-contained binary fixture for the two game arrays. No
        # Windows handles are needed, including for malformed loads.
        self.data = bytearray(live._SIZE)
        self.data[1161] = 1
        struct.pack_into("<Q", self.data, 528, 0x10000)
        struct.pack_into("<Q", self.data, 688, 0x20000)
        struct.pack_into("<2f", self.data, 1172, 1.0, 1.0)
        struct.pack_into("<i", self.data, 1284, 200)
        struct.pack_into("<f", self.data, 1320, 120.0)
        struct.pack_into("<d", self.data, 1360, 400.0)
        struct.pack_into("<2i2f", self.data, 1632, 0, 1, 4.5, 40.0)
        self.reads = {
            (0x10010, 12): struct.pack("<Qi", 0x30000, 2),
            (0x20018, 4): struct.pack("<i", 2),
            (0x30018, 24): struct.pack("<3Q", 2, 0x40000, 0x50000),
            (0x40018, 24): struct.pack("<Q4f", 5, 1, 1, -55, 55),
            (0x50018, 24): struct.pack("<Q4f", 5, 2, 0.5, 0, 0),
        }
        game = Mock()
        game._read.side_effect = lambda addr, size: self.reads[addr, size]
        self.session = live.Session(game, 0x60000, self.data)

    def test_staged_read_loads_settings_and_joins_notes(self):
        actual = self.session.load()
        notes = (Segment(0.5, 1, -55, 55), Segment(1, 1.25, 0, 0, True))
        self.assertEqual(actual, Performance(notes, 120, 4.5, 40, 1, 1, False))
        self.assertEqual(actual.groups, 1)

    def test_incomplete_lists_and_invalid_row_length_rejected(self):
        for key, invalid in [
            ((0x20018, 4), struct.pack("<i", 1)),
            ((0x30018, 24), struct.pack("<3Q", 1, 0x40000, 0x50000)),
            ((0x50018, 24), struct.pack("<Q4f", 4, 2, 0.5, 0, 0)),
        ]:
            with patch.dict(self.reads, {key: invalid}), self.assertRaises(LiveError):
                self.session.load()

    def test_incompatible_input_settings_fail_before_reading_arrays(self):
        for offset in (1204, 1632, 1652, 1653):
            with self.subTest(offset=offset), self.assertRaises(live.UnsupportedPlay):
                self.data[offset] = 1
                self.session.load()
            self.data[offset] = 0
        self.session.game._read.assert_not_called()


class ControllerTests(unittest.TestCase):
    def test_dpi_mapping_and_four_directions(self):
        for d in range(4):
            music = score(direction=d)
            pos = player.mouse_point(music, (100, 50, 2560, 1600), 96.25)
            mid = player.mouse_point(music, (100, 50, 2560, 1600), 0)
            self.assertEqual(mid, (1380, 849) if d in (0, 1) else (1380, 850))
            axis = int(d < 2)
            self.assertEqual(pos[axis] > mid[axis], d in (0, 2))
            self.assertEqual(pos[1 - axis], mid[1 - axis])
            if d == 1:
                self.assertEqual(pos, (1380, 659))

    def test_short_note_prepares_in_advance_and_releases(self):
        c = player.Conductor(score(Segment(1, 1.015625, 0, 0), Segment(1.125, 1.2, 40, 0)))
        self.assertFalse(c.advance(frame(0.96)).blow)
        self.assertTrue(c.advance(frame(0.98)).blow)
        self.assertFalse(c.advance(frame(1.017, index=1, playing=True)).blow)
        self.assertTrue(c.advance(frame(1.11, index=1)).blow)

    def test_audio_resync_can_jump_across_the_attack_in_one_frame(self):
        music = score(Segment(14, 14.0625, -27.5, -27.5))
        # The last regular frame before the actual jump was 24 ms early.
        c = player.Conductor(music)
        self.assertFalse(c.advance(frame(13.95882)).blow)
        self.assertTrue(c.advance(frame(13.96715, resync_timer=1.984)).blow)
        self.assertTrue(c.advance(frame(13.97555, resync_timer=1.992)).blow)
        self.assertTrue(c.advance(frame(14.00866, button=True, active=True)).blow)
        self.assertLess(c.step, 0.009)

    def test_audio_resync_backward_preserves_short_tail_and_pitch(self):
        music = score(Segment(20, 20.015625, 110, 0), Segment(20.125, 20.141, 178.75, 0))
        c = player.Conductor(music)
        for at, timer in [(20.00589, 1.984), (20.01459, 1.993)]:
            a = c.advance(frame(at, resync_timer=timer, button=True, active=True))
            self.assertTrue(a.blow)
            self.assertEqual(a.pitch, 110)
        a = c.advance(frame(20.00331, button=True, active=True))
        self.assertEqual(a.pitch, 110)
        self.assertFalse(c.advance(frame(20.02039, index=1)).blow)

    def test_audio_resync_does_not_cancel_an_armed_attack_or_skip_short_rest(self):
        music = score(Segment(1, 1.2, 0, 0), Segment(1.22, 1.31, 0, 0))
        c = player.Conductor(music)
        self.assertTrue(c.advance(frame(0.96, resync_timer=1.995)).blow)
        self.assertTrue(c.advance(frame(0.951)).blow)
        self.assertFalse(c.advance(frame(1.192, resync_timer=1.994, button=True, active=True)).blow)

    def test_short_note_keeps_pitch_when_frame_arrives_just_before_its_end(self):
        c = player.Conductor(score(Segment(1, 1.015625, 82.5, 0), Segment(1.125, 1.22, 110, 41.25)))
        c.advance(frame(0.99867))
        first = c.advance(frame(1.00722, active=True, button=True))
        self.assertGreater(1.00722 + first.dt, 1.015625)
        self.assertEqual(first.pitch, 82.5)
        self.assertEqual(c.advance(frame(1.01555, active=True)).pitch, 82.5)
        self.assertGreater(c.advance(frame(1.02389, index=1)).pitch, 82.5)

    def test_articulated_and_joined_notes(self):
        for joined in (True, False):
            c = player.Conductor(score(Segment(0, 0.2, 0, 0), Segment(0.2 if joined else 0.22, 0.4, 0, 0, joined)))
            self.assertTrue(c.advance(frame(0.15, active=True)).blow)
            self.assertEqual(c.advance(frame(0.193, active=True)).blow, joined)
            self.assertTrue(c.advance(frame(0.21, index=1)).blow)

    def test_breath_safety(self):
        c = player.Conductor(score(Segment(0, 6, 0, 0)))
        self.assertFalse(c.advance(frame(4.2, active=True, breath=0.93)).blow)
        self.assertFalse(c.advance(frame(4.23, active=True, breath=0.73)).blow)
        self.assertTrue(c.advance(frame(4.28, active=True, breath=0.3)).blow)

    def test_breath_across_short_segments_and_real_rests(self):
        for joined in (True, False):
            c = player.Conductor(score(Segment(0, 4.25, 0, 0),
                                       Segment(4.25 if joined else 4.4, 6, 0, 0, joined)))
            self.assertEqual(c.advance(frame(4.2, active=True, breath=0.93)).blow, not joined)

    def test_reattack_waits_for_confirmed_key_up_even_on_identical_pitches(self):
        # Same 31.25 ms rest and one delayed key-up as in the Hype Boy trace.
        c = player.Conductor(score(Segment(0, 0.09375, 27.5, 0), Segment(0.125, 0.22, 27.5, 0)))
        self.assertFalse(c.advance(frame(0.089, active=True, button=True)).blow)
        self.assertFalse(c.advance(frame(0.098, index=1, button=True)).blow)
        self.assertTrue(c.advance(frame(0.106, index=1, button=False)).blow)
        self.assertTrue(c.advance(frame(0.115, index=1, button=True)).blow)

    def test_give_fast_repeated_notes_a_key_up_frame_without_anticipating_leaps(self):
        for next_pitch in (55, -55):
            c = player.Conductor(score(Segment(0, 0.2, 55, 0), Segment(0.214, 0.304, next_pitch, 0)))
            self.assertEqual(c.advance(frame(0.180, active=True, button=True)).blow, next_pitch == -55)
            self.assertFalse(c.advance(frame(0.188, active=True, button=True)).blow)
            self.assertEqual(c.advance(frame(0.196, active=True, button=False)).blow, next_pitch == 55)
            self.assertTrue(c.advance(frame(0.204, index=1, button=False)).blow)

    def test_nested_note_shares_a_grade_but_requires_another_attack(self):
        notes = live._segments([(0, 0.8, 165, 0), (0.2, 0.2, 165, 0), (0.85, 0.6, 55, 0)], 200, 400)
        music = score(*notes)
        self.assertEqual(music.groups, 2)
        self.assertFalse(notes[1].connected)
        c = player.Conductor(music)
        self.assertTrue(c.advance(frame(0.36, active=True, button=True)).blow)
        self.assertFalse(c.advance(frame(0.39, active=True, button=True)).blow)
        self.assertFalse(c.advance(frame(0.401, index=1, button=True)).blow)
        self.assertFalse(c.advance(frame(0.410, index=1, active=True, button=False)).blow)
        self.assertTrue(c.advance(frame(0.418, index=2, button=False)).blow)

    def test_pitch_jump_survives_one_skipped_mouse_sample_in_a_short_rest(self):
        music = score(Segment(0, 1, 178.75, 0), Segment(1.02332, 1.233, 55, 0))
        dt = 1 / 120
        c = player.Conductor(music)
        pointer = music.notes[0].pitch
        c.advance(frame(0.999 - dt, active=True))
        errors = []
        for i in range(29):
            t = 0.999 + dt * i
            if t >= music.notes[1].end:
                break
            if t >= music.notes[1].start:
                errors.append(abs(pointer - 55))
            action = c.advance(frame(t, index=int(t >= 1), active=t < 1 or t >= 1.02332))
            if i != 0:  # The first request at the end of the high note is lost.
                pointer += c.alpha(dt) * (action.pitch - pointer)
        self.assertGreater(len(errors), 20)
        self.assertLess(sum(errors) / len(errors), 3)

    def test_smoothing_follows_fast_slides_at_different_frame_rates(self):
        for fps in (60, 120, 165):
            for smooth in (0, 40):
                note = Segment(0.25, 0.375, 40, -80)
                c = player.Conductor(score(note, smoothing=smooth))
                pointer = note.pitch
                for i in range(int(fps * note.end)):
                    t = i / fps
                    action = c.advance(frame(t, active=t > note.start))
                    pointer += c.alpha(1 / fps) * (action.pitch - pointer)
                    self.assertAlmostEqual(pointer, note.target(t + 1 / fps), delta=0.05)

    def test_fast_slide_tolerates_alternating_one_and_two_frame_input_lag(self):
        dt = 1 / 120
        warmup = [Segment(i / 4, i / 4 + 13 * dt, 13.75, 0) for i in range(5)]
        slide = Segment(1.25, 1.34375, 13.75, -123.75)
        notes = warmup + [slide]
        c = player.Conductor(score(*notes))
        keys = [False, False]
        pitches = [13.75, 13.75]
        index, pointer = 0, 13.75
        errors = []
        for tick in range(-9, 162):
            t = (tick + 0.2) * dt
            if t > notes[index].end:
                index += 1
                if index == len(notes):
                    break
            lag = 1 + tick % 2
            pointer += c.alpha(dt) * (pitches[-lag] - pointer)
            active = t > notes[index].start
            if active and index == len(warmup):
                errors.append(abs(pointer - slide.target(t)))
            a = c.advance(frame(t, index=index, active=active, button=keys[-lag]))
            keys.append(a.blow)
            pitches.append(a.pitch)
        self.assertGreaterEqual(len(c.delayed_edges), 8)
        self.assertTrue(any(c.delayed_edges))
        self.assertGreater(len(errors), 9)
        self.assertLess(sum(errors) / len(errors), 5)

    def test_steep_glide_uses_two_frames_only_with_consistent_input_delay(self):
        note = Segment(1, 1.0819174, 96.25, -275)
        c = player.Conductor(score(note))
        self.assertGreater(c.dispatch_delay(), 0)
        c.delayed_edges.extend([True] * 11)
        self.assertNotEqual(c.advance(frame(1.01, active=True, button=True)).target,
                            note.target(1.01 + 2 / 120))
        c.delayed_edges.append(True)
        self.assertAlmostEqual(c.advance(frame(1.01 + 1 / 120, active=True, button=True)).target,
                               note.target(1.01 + 3 / 120))
        c.step = 1 / 60
        self.assertEqual(c.dispatch_delay(), 0)
        self.assertEqual(player.Conductor(score(Segment(0, 2, 0, 55))).dispatch_delay(), 0)

    def test_extreme_downward_glissando_with_two_frame_input(self):
        note = Segment(1, 1.0819174, 96.25, -275)
        for fps in (115, 120, 125):
            dt = 1 / fps
            for phase in range(12):
                with self.subTest(fps=fps, phase=phase):
                    c = player.Conductor(score(note))
                    c.delayed_edges.extend([True] * 40)
                    commands = [note.pitch, note.pitch]
                    pointer = note.pitch
                    errors = []
                    for tick in range(-10, 13):
                        t = note.start + (tick + phase / 12) * dt
                        if t >= note.end:
                            break
                        pointer += c.alpha(dt) * (commands[-2] - pointer)
                        if t >= note.start:
                            # This build scales error by 0.70 for large glides.
                            errors.append(0.70 * abs(pointer - note.target(t)))
                        action = c.advance(frame(t, active=t >= note.start, button=True))
                        commands.append(action.pitch)
                    self.assertGreater(len(errors), 8)
                    self.assertLess(sum(errors) / len(errors), 5)

    def test_tight_leap_avoids_polling_boundary_without_triggering_on_ordinary_rests(self):
        first = Segment(0.0, 0.05769, 41.25, 0)
        second = Segment(0.08654, 0.17308, -123.75, 0)
        c = player.Conductor(score(first, second))
        self.assertAlmostEqual(c.dispatch_delay(), 1 / 360)
        for other in (replace(second, start=0.15), replace(second, pitch=13.75),
                      replace(second, start=first.end, joined=True)):
            self.assertEqual(player.Conductor(score(first, other)).dispatch_delay(), 0)
        self.assertEqual(player.Conductor(score(first, second, smoothing=0)).dispatch_delay(), 0)

    def test_one_octave_leap_and_reattack_at_recorded_frame_times(self):
        # Relative milliseconds from the GWBG run around 1:36. The second
        # attack needs a real key-up during the 28.85 ms rest.
        times = [-51.60, -43.266, -34.933, -26.599, -17.269, -8.936, -0.382,
                 9.19, 17.523, 25.857, 34.723, 43.065, 51.398, 59.731,
                 68.065, 76.398, 85.142, 94.233, 102.567, 111.153, 119.561,
                 127.895, 136.228, 144.562, 152.895, 162.194, 170.525]
        notes = [Segment(0, 0.05769, 41.25, 0), Segment(0.08654, 0.17308, -123.75, 0)]
        c = player.Conductor(score(*notes))
        pointer = notes[0].pitch
        pitch = [pointer, pointer]
        keys = [False, False]
        last = times[0] / 1000 - 1 / 120
        errors = []
        released = False
        for ms in times:
            t = ms / 1000
            i = int(t > notes[0].end)
            active = t > notes[i].start
            pointer += c.alpha(t - last) * (pitch[-2] - pointer)
            if i and not active and not keys[-2]:
                released = True
            if active:
                self.assertTrue(keys[-3])  # Sound on the preceding frame.
                if i:
                    self.assertTrue(released)
                    errors.append(abs(pointer - notes[i].pitch))
            action = c.advance(frame(t, index=i, active=active, button=keys[-2],
                                     resync_timer=(1.842 + t) % 2))
            pitch.append(action.pitch)
            keys.append(action.blow)
            last = t
        self.assertEqual(len(errors), 10)
        self.assertLess(sum(errors) / len(errors), 2)


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.game = Mock()
        self.game.rectangle.return_value = (0, 0, 1920, 1080)
        self.controls = Mock(input_mode="space")
        self.controls.is_key_down.return_value = False
        self.music = score(Segment(0.0, 0.1, 10, 0))
        self.session = Mock()
        self.session.load.return_value = self.music
        self.game.candidates.return_value = [self.session]
        self.session.frame.return_value = frame(-0.02)
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(player.time, "sleep"))

    def run_frames(self, frames, **kwargs):
        # Return the same frame both before and after the Update settle wait.
        self.session.frame.side_effect = [value for value in frames for _ in range(2)]
        return player.perform(self.game, self.session, self.music, self.controls, self.game.check_window, **kwargs)

    def test_no_intro_and_no_mandatory_calibration(self):
        end = frame(0.11, index=1, grades=(1, 0, 0, 0, 0), score=1010)
        result = self.run_frames([frame(-0.05, ready=False), frame(-0.05), frame(-0.021),
                                  frame(0.012, active=True), end])
        self.assertEqual(result, end)
        self.controls.press.assert_called()
        self.assertEqual(self.controls.mock_calls[-1][0], "release")
        self.assertIn("完美 1", self.output.getvalue())
        self.assertIn("全曲完美 · 完美 1/1 · 1,010 分", self.output.getvalue())

    def test_negative_intro_rows_never_receive_input_or_hide_game_grades(self):
        self.music = replace(self.music, first_index=3)
        self.session.load.return_value = self.music
        self.session.frame.return_value = frame(-0.04, index=1, active=True)
        self.assertEqual(player.wait_for_session(self.game, self.game.check_window, 0.05)[1], self.music)
        end = frame(0.11, index=4, grades=(1, 0, 0, 0, 1), score=1010)
        result = self.run_frames([frame(-0.04, index=1, active=True),
                                  frame(-0.02, index=3, grades=(0, 0, 0, 0, 1)), end])
        self.assertEqual(result, end)
        self.controls.set_cursor_pos.assert_called_once()
        self.controls.press.assert_called_once()
        self.assertNotIn("全曲完美", self.output.getvalue())
        self.assertIn("有效首音前已有游戏判定", self.output.getvalue())
        self.assertIn("有效谱面完美 1/1，起点前另有 1 组判定", self.output.getvalue())
        self.assertIn("完美 1/2", self.output.getvalue())

    def test_log_and_trace_include_the_last_judgment_without_inventing_an_input(self):
        end = frame(0.11, index=1, grades=(0, 0, 1, 0, 0), score=720)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.csv"
            self.run_frames([frame(-0.02), end], trace_path=path)
            with path.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
        self.assertIn("曲内 0:00.110", self.output.getvalue())
        self.assertIn("不错 ×1", self.output.getvalue())
        self.assertEqual(rows[-1]["score"], "720")
        self.assertEqual(rows[-1]["grades"], str(end.grades))
        self.assertEqual(rows[-1]["blow"], "")
        self.assertEqual(rows[-1]["y"], "")

    def test_rate_limited_position_snapshots_do_not_send_input_during_intro(self):
        self.music = score(Segment(4, 5, 0, 0))
        end = frame(5.1, index=1, grades=(1, 0, 0, 0, 0))
        with (patch.dict(player.os.environ, {player.EVENT_ENV: "1"}),
              patch.object(player, "publish") as send,
              patch.object(player.time, "perf_counter", side_effect=[0, 0, .2, .6, 3.98, 5.1])):
            self.run_frames([frame(0), frame(.2), frame(.6), frame(3.98), end])
        times = [call.args[2].at for call in send.call_args_list if len(call.args) == 3]
        self.assertEqual(times, [0, .6, 3.98, 5.1, 5.1])
        self.assertEqual(send.call_args.kwargs["last"], 5)
        self.assertTrue(send.call_args.kwargs["complete"])
        self.controls.set_cursor_pos.assert_called_once()
        self.controls.press.assert_called_once()

    def test_curtains_do_not_trigger_stalled_clock_on_ready(self):
        with patch.object(player.time, "perf_counter", side_effect=[0, 0, 2.8, 2.81, 3.2]):
            self.run_frames([frame(-0.05, ready=False), frame(-0.05), frame(-0.02),
                             frame(0.12, index=1, grades=(1, 0, 0, 0, 0))])
        self.controls.press.assert_called()

    def test_stop_releases_on_pause_reset_lost_focus_incomplete_song_or_exit(self):
        for end in (frame(0, paused=True), frame(-1), frame(0.1, ended=True),
                    LiveError("失焦"), KeyboardInterrupt()):
            self.controls.reset_mock()
            with self.assertRaises((LiveError, KeyboardInterrupt)):
                self.run_frames([frame(-0.02), end])
            self.controls.press.assert_called()
            self.assertEqual(self.controls.mock_calls[-1][0], "release")

    def test_reset_or_pause_between_reads_releases_without_dispatch(self):
        for changed in (frame(-1), frame(-.01, paused=True)):
            self.controls.reset_mock()
            self.session.frame.side_effect = [frame(-.02), frame(-.02), frame(-.01), changed,
                                              frame(.11, index=1, grades=(1, 0, 0, 0, 0))]
            with self.assertRaises(LiveError):
                player.perform(self.game, self.session, self.music, self.controls, self.game.check_window)
            self.controls.set_cursor_pos.assert_called_once()
            self.assertEqual(self.controls.mock_calls[-1][0], "release")

    def test_terminal_frame_without_an_attack_cannot_report_a_run(self):
        with self.assertRaisesRegex(LiveError, "首音"):
            self.run_frames([frame(.11, index=1, grades=(1, 0, 0, 0, 0))])
        self.assertNotIn("全曲完美", self.output.getvalue())
        self.controls.press.assert_not_called()

    def test_impossible_results_are_not_a_completed_run(self):
        for changes in (dict(combo=2), dict(score=-1), dict(grades=(1, 1, -1, 0, 0))):
            final = replace(frame(.11, index=1, grades=(1, 0, 0, 0, 0)), **changes)
            with self.assertRaises(LiveError):
                self.run_frames([frame(-.02), final])
            self.assertNotIn("全曲完美", self.output.getvalue())

    def test_focus_loss_between_read_and_dispatch_sends_no_motion(self):
        self.game.check_window.side_effect = [None, LiveError("失焦")]
        with self.assertRaisesRegex(LiveError, "失焦"):
            self.run_frames([frame(-0.02)])
        self.controls.press.assert_not_called()
        self.controls.set_cursor_pos.assert_not_called()

    def test_window_change_and_stalled_audio_clock_release_held_input(self):
        for reason, now in [("尺寸或位置", 0.26), ("时钟未推进", 1.1)]:
            self.controls.reset_mock()
            size = (0, 0, 1920, 1080)
            self.game.rectangle.side_effect = [size, (0, 0, 1280, 720) if now < 1 else size]
            with patch.object(player.time, "perf_counter", side_effect=[0, 0.001, now]):
                with self.assertRaisesRegex(LiveError, reason):
                    self.run_frames([frame(-0.02), frame(-0.02)])
            self.controls.press.assert_called_once()
            self.assertEqual(self.controls.mock_calls[-1][0], "release")

    def test_partial_or_inconsistent_judgments_never_report_perfect(self):
        for end in [frame(0.11, index=1), frame(0.11, index=1, grades=(2, 0, 0, 0, 0))]:
            with self.assertRaisesRegex(LiveError, "实际判定"):
                self.run_frames([frame(-0.02), end])
            self.assertNotIn("全曲完美", self.output.getvalue())

    def test_missed_first_note_is_not_relabelled(self):
        with self.assertRaisesRegex(LiveError, "首音"):
            self.run_frames([frame(0.02, active=True)])
        self.controls.press.assert_not_called()
        self.controls.set_cursor_pos.assert_not_called()

    def test_unknown_input_and_trace_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing.csv"
            path.write_bytes(b"original")
            with self.assertRaisesRegex(LiveError, "未占用"):
                player.follow(self.controls, trace_path=path)
            self.assertEqual(path.read_bytes(), b"original")
        self.music = replace(self.music, mouse_disabled=True)
        self.controls.input_mode = "mouse_left"
        with self.assertRaisesRegex(LiveError, "禁用"):
            self.run_frames([frame(-0.02)])
        self.controls.press.assert_not_called()

    def test_no_input_when_task_already_claimed(self):
        with patch.object(player, "Game") as game:
            game.return_value.__enter__.return_value = self.game
            self.game.claim_player.side_effect = LiveError("已有另一个面板")
            with self.assertRaisesRegex(LiveError, "已有另一个面板"):
                player.follow(self.controls)
        self.game.focus.assert_not_called()
        self.controls.tap_key.assert_not_called()
        self.controls.press.assert_not_called()

    def test_manual_start_wait_does_not_send_enter_and_mismatch_does_not_blow(self):
        with patch.object(player, "Game") as game:
            game.return_value.__enter__.return_value = self.game
            with self.assertRaisesRegex(LiveError, "不一致"):
                player.follow(self.controls, start=False, expected=[cli.Note(0, 1, 0, 0)])
        self.controls.tap_key.assert_not_called()
        self.controls.press.assert_not_called()

    def test_escape_down_before_start_does_not_send_enter(self):
        with patch.object(player, "Game") as game:
            game.return_value.__enter__.return_value = self.game
            self.controls.is_key_down.return_value = True
            with self.assertRaises(KeyboardInterrupt):
                player.follow(self.controls)
        self.controls.tap_key.assert_not_called()
        self.controls.press.assert_not_called()

    def test_reject_unsupported_mode_without_rescanning_for_two_minutes(self):
        self.session.load.side_effect = live.UnsupportedPlay("绝对位置")
        with self.assertRaisesRegex(live.UnsupportedPlay, "绝对位置"):
            player.wait_for_session(self.game, self.game.check_window, 120)
        self.game.candidates.assert_called_once()


class InterfaceTests(unittest.TestCase):
    def test_dry_run_never_connects_to_process(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(player, "Game") as game, patch("builtins.print"):
            opts = ["--dry-run", "--config", str(Path(tmp) / "absent.json")]
            self.assertEqual(cli.main(["follow", *opts]), 0)
            self.assertEqual(cli.main(["play", "examples/simple_scale.tmb", "--auto-sync", *opts]), 0)
        game.assert_not_called()

    def test_compatibility_check_does_not_focus_read_a_scene_or_send_input(self):
        with (tempfile.TemporaryDirectory() as tmp, patch("builtins.print") as log,
              patch.object(cli, "find_trombone_install", return_value=None),
              patch.object(live, "Game") as game, patch.object(cli, "WindowsInput") as controls):
            args = ["doctor", "--config", str(Path(tmp) / "absent.json")]
            self.assertEqual(cli.main(args), 0)
            self.assertIn(live.BUILD_NAME, str(log.call_args_list))
            self.assertNotIn(tmp, str(log.call_args_list))
            game.return_value.__enter__.assert_called_once()
            game.return_value.__exit__.assert_called_once()
            self.assertFalse(game.return_value.__enter__.return_value.mock_calls)
            game.side_effect = live.LiveError("版本不匹配")
            self.assertEqual(cli.main(args), 1)
            self.assertIn("版本不匹配", str(log.call_args_list))
            controls.assert_not_called()

    def test_compatibility_check_does_not_print_private_paths_on_read_errors(self):
        with (patch.object(cli, "find_trombone_install", side_effect=OSError("private-folder")),
              patch("builtins.print") as log):
            self.assertEqual(cli.main(["doctor", "--input", "space"]), 1)
            self.assertNotIn("private-folder", str(log.call_args_list))

    def test_follow_ignores_legacy_chart_and_calibration_values(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"), patch.object(cli, "WindowsInput") as api:
            config = Path(tmp) / "old.json"
            config.write_text('{"input_mode":"space", "low_y":"?", "start_delay":999, "timing_offset":-12}',
                              encoding="utf-8")
            self.assertEqual(cli.main(["follow", "--config", str(config), "--dry-run"]), 0)
            for timeout in ("0", "nan", "601"):
                self.assertEqual(cli.main(["follow", "--timeout", timeout, "--config", str(config)]), 1)
            config.write_text('{"input_mode":"invalid"}', encoding="utf-8")
            self.assertEqual(cli.main(["follow", "--config", str(config)]), 1)
        api.assert_not_called()

if __name__ == "__main__":
    unittest.main()
