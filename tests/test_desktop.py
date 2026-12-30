"""Offline panel tests. Use Qt’s offscreen surface and isolated temporary data only."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from lord_of_trombone.core import cli as helper
from lord_of_trombone.core.session import EVENT_ENV, PREFIX, Progress, publish
from lord_of_trombone.library import paths as locations
from lord_of_trombone.library.timeline import Timeline, clock, pitch_name
from lord_of_trombone.platform.live import LiveError, Segment
from lord_of_trombone.resources import ROOT
from tests.test_live_player import frame, score

HAS_UI = importlib.util.find_spec("PySide6") is not None
if HAS_UI:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget

    from lord_of_trombone import app as desktop
    from lord_of_trombone.services.process import SCRIPT, Job
    from lord_of_trombone.ui.components.frame import resize_edges
    from lord_of_trombone.ui.pages.console import Phase
    from lord_of_trombone.ui.pages.guide import GUIDE, chapters
    from lord_of_trombone.ui.theme.art import sleeve
    from lord_of_trombone.ui.theme.widgets import apply_theme


SAMPLE = ROOT / "examples" / "simple_scale.tmb"
FINISHED = Progress(7, 120, 1.25, (7, 0, 0, 0, 0), 7, 123456, True)


class SessionTests(unittest.TestCase):
    def test_no_protocol_on_normal_console(self):
        music = score(Segment(1, 2, 0, 0))
        with patch.dict(os.environ, {EVENT_ENV: "0"}), contextlib.redirect_stdout(io.StringIO()) as log:
            publish(music, 1)
        self.assertEqual(log.getvalue(), "")

    def test_complete_requires_explicit_confirmation(self):
        music = score(Segment(1, 2, 0, 0))
        result = frame(3, ended=True, grades=(1, 0, 0, 0, 0), combo=1, score=100)
        with patch.dict(os.environ, {EVENT_ENV: "1"}), contextlib.redirect_stdout(io.StringIO()) as log:
            publish(music, 1)
            publish(music, 1, result)
            publish(music, 1, result, complete=True)
        chart, partial, final = [Progress.decode(s) for s in log.getvalue().splitlines()]
        self.assertEqual(chart.first, 1)
        self.assertIsNone(chart.grades)
        self.assertFalse(partial.perfect)
        self.assertTrue(final.complete and final.perfect)
        self.assertEqual(final.score, 100)

    def test_partial_malformed_or_inconsistent_records_are_not_scores(self):
        for progress in (replace(FINISHED, total=8), replace(FINISHED, total=6),
                         replace(FINISHED, score=-1), replace(FINISHED, combo=True), replace(FINISHED, combo=8),
                         replace(FINISHED, grades=(7,)), replace(FINISHED, grades=None),
                         replace(FINISHED, grades=(8, -1, 0, 0, 0)), replace(FINISHED, bpm=0)):
            self.assertIsNone(Progress.decode(progress.encode()))
        for line in ("全曲完美 · 完美 7/7", PREFIX + "{", PREFIX + "null", PREFIX + "x" * 10000,
                     PREFIX + '{"total":7,"bpm":NaN,"first":0}'):
            self.assertIsNone(Progress.decode(line))

    def test_optional_clock_accepts_older_records_and_rejects_bad_values(self):
        for bad in (dict(position=True), dict(position=-7), dict(last=0), dict(last="3")):
            self.assertIsNone(Progress.decode(replace(FINISHED, **bad).encode()))
        self.assertIsNone(Progress.decode(PREFIX + '{"total":7,"bpm":120,"first":0}').position)
        snapshot = replace(FINISHED, position=.8, last=4)
        self.assertEqual(Progress.decode(snapshot.encode()), snapshot)

    def test_impossible_counts_do_not_overflow_the_result_panel(self):
        for update in ({"total": 100000, "complete": False}, {"score": 2**31}, {"bpm": 5000}, {"first": -4000}):
            self.assertIsNone(Progress.decode(replace(FINISHED, **update).encode()))

    def test_less_than_perfect_can_be_a_complete_run(self):
        item = replace(FINISHED, grades=(6, 1, 0, 0, 0))
        self.assertEqual(Progress.decode(item.encode()), item)
        self.assertFalse(item.perfect)



class TimelineTests(unittest.TestCase):
    def test_short_example_stays_in_bounds_and_has_a_slide(self):
        t = Timeline(helper.load_chart(SAMPLE))
        self.assertEqual(len(list(t.visible())), 9)
        self.assertEqual(sum(t.overview(100)), 9)
        self.assertNotEqual(t.notes[-1].pitch_start, t.notes[-1].pitch_end)
        for position in (-1000, 1000):
            t.move(position)
            self.assertEqual(t.start, 0)
            self.assertEqual(t.end, t.right)

    def test_seek_zoom_and_long_note_crossing_viewport(self):
        t = Timeline([helper.Note(2, 17, 0, 0), helper.Note(22, 1, 0, 0), helper.Note(65, .1, 0, 0)])
        self.assertAlmostEqual(t.start, 1.25)
        t.move(17.5)
        self.assertEqual([n.start for n in t.visible()], [2, 22])
        mid = (t.start + t.end) / 2
        t.zoom(32)
        self.assertAlmostEqual(mid, (t.start + t.end) / 2)
        t.move(500)
        self.assertAlmostEqual(t.right, t.end)
        t.first()
        self.assertAlmostEqual(t.start, 1.25)

    def test_first_jumps_to_the_playable_start_and_preserves_discarded_editor_rows(self):
        t = Timeline([helper.Note(-800, 1, 0, 0), helper.Note(12, 1, 0, 0)])
        self.assertEqual(t.first_index, 1)
        self.assertEqual(t.left, -800)
        self.assertAlmostEqual(t.start, t.right - t.span)
        self.assertEqual([note.start for note in t.visible()], [12])
        self.assertEqual(sum(t.overview(200)), 2)
        t.move(t.left)
        self.assertEqual([note.start for note in t.visible()], [-800])

    def test_negative_start_not_silently_normalized(self):
        t = Timeline([helper.Note(-2, 1, 1, 1), helper.Note(2, 1, 1, 1)])
        self.assertEqual(t.left, -2)
        self.assertEqual(clock(-2), "-0:02.0")
        self.assertEqual(clock(61.25), "1:01.2")
        self.assertEqual([pitch_name(n) for n in (-12, 0, 12)], ["C3", "C4", "C5"])


class LocalFilesTests(unittest.TestCase):
    def test_refresh_finds_steam_changes_and_skips_unchanged_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            home = Path(tmp)
            index = home / "index.json"
            steam = home / "steamapps"
            steam.mkdir()
            library = home / "游戏 库"
            (steam / "libraryfolders.vdf").write_text(
                '"libraryfolders" { "1" { "path" "' + str(library).replace("\\", "\\\\") + '" } }',
                encoding="utf-8")
            apps = library / "steamapps"
            custom = apps / "common" / "TromboneChamp" / "CustomSongs"
            workshop = apps / "workshop" / "content" / helper.TROMBONE_CHAMP_APP_ID
            custom.mkdir(parents=True)
            workshop.mkdir(parents=True)
            (apps / f"appmanifest_{helper.TROMBONE_CHAMP_APP_ID}.acf").write_text(
                '"AppState" { "installdir" "TromboneChamp" }', encoding="utf-8")
            first = custom / "1.tmb"
            second = workshop / "2.tmb"
            first.write_bytes(SAMPLE.read_bytes())
            args = ["list", "--summary-only", "--index", str(index), "--refresh"]
            with (patch.object(helper, "find_steam_roots", return_value=[home]),
                  patch.object(helper, "read_chart_entry", wraps=helper.read_chart_entry) as parse):
                self.assertEqual(helper.main(args), 0)
                self.assertEqual(parse.call_count, 1)
                with patch.object(helper, "write_json") as write:
                    self.assertEqual(helper.main(args), 0)
                    self.assertEqual(parse.call_count, 1)
                    write.assert_not_called()
                second.write_bytes(SAMPLE.read_bytes())
                self.assertEqual(helper.main(args), 0)
                self.assertEqual(parse.call_count, 2)
                self.assertEqual({r["source"] for r in helper.read_chart_index(index)}, {"custom", "workshop"})
                second.write_bytes(SAMPLE.read_bytes().replace(b"Lord of Trombone Scale", b"Changed title"))
                first.unlink()
                self.assertEqual(helper.main(args), 0)
                self.assertEqual(parse.call_count, 3)
                item, = helper.read_chart_index(index)
                self.assertEqual(item["title"], "Changed title")
                self.assertEqual(helper.main(args[:-1]), 0)
                self.assertEqual(parse.call_count, 4)
                second.unlink()
                self.assertEqual(helper.main(args), 0)
                self.assertEqual(helper.read_chart_index(index), [])

    def test_refresh_recovers_old_index_and_preserves_cache_on_unavailable_library(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            folder = Path(tmp)
            index = folder / "index.json"
            chart = folder / "scale.tmb"
            chart.write_bytes(SAMPLE.read_bytes())
            args = ["list", "--index", str(index), "--summary-only", "--refresh"]
            with patch.object(helper, "candidate_chart_roots", return_value=[(folder, "custom")]):
                for original in (b"[", b'[{"id":1,"path":"old.tmb","source":"custom"}]'):
                    index.write_bytes(original)
                    self.assertEqual(helper.main(args), 0)
                    record, = helper.read_chart_index(index)
                    self.assertEqual(record["notes"], 9)
                    self.assertTrue(record["fingerprint"])
            saved = index.read_bytes()
            with (patch.object(helper, "candidate_chart_roots", return_value=[]),
                  contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(helper.main(args), 1)
                self.assertEqual(index.read_bytes(), saved)
            with patch.object(helper, "candidate_chart_roots", side_effect=PermissionError):
                self.assertEqual(helper.main(args), 1)
                self.assertEqual(index.read_bytes(), saved)

    def test_panel_directories_follow_steam_libraries_and_game_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Windows can give TEMP an 8.3 alias. Match the scanner's canonical roots.
            base = Path(tmp).resolve()
            steam = base / "Steam"
            games = base / "游戏库"
            (steam / "steamapps").mkdir(parents=True)
            manifest = steam / "steamapps/libraryfolders.vdf"
            manifest.write_text('"libraryfolders" { "2" { "path" "' + games.as_posix() + '" } }', encoding="utf-8")
            apps = games / "steamapps"
            game = apps / "common/长号"
            override = base / "手动指定的游戏"
            for install in (game, override):
                managed = install / "TromboneChamp_Data/Managed"
                managed.mkdir(parents=True)
                (managed / "Assembly-CSharp.dll").touch()
                (install / "TromboneChamp.exe").touch()
                (install / "CustomSongs").mkdir()
            workshop = apps / "workshop/content" / helper.TROMBONE_CHAMP_APP_ID
            workshop.mkdir(parents=True)
            (apps / f"appmanifest_{helper.TROMBONE_CHAMP_APP_ID}.acf").write_text(
                '"AppState" { "installdir" "长号" }', encoding="utf-8")
            extra = base / "额外谱面"
            extra.mkdir()
            index = base / "index.json"
            with patch.object(helper, "find_steam_roots", return_value=[steam]):
                def scan(prefs):
                    with (patch.dict(os.environ, {locations.ENV: json.dumps(prefs)}),
                          contextlib.redirect_stdout(io.StringIO()) as output):
                        result = helper.main(["list", "--summary-only", "--panel-status", "--index", str(index)])
                    self.assertEqual(result, 0)
                    self.assertIsNone(locations.CURRENT.get())
                    report, = [line for line in output.getvalue().splitlines() if line.startswith(locations.PREFIX)]
                    return locations.parse_report(report.removeprefix(locations.PREFIX))

                data = scan({})
                self.assertEqual(data["steam"], [str(steam)])
                self.assertEqual(data["game"], [str(game)])
                self.assertEqual(data["workshop"], [str(workshop)])
                self.assertEqual(data["custom"], [str(game / "CustomSongs")])
                manual = {"game": str(override), "custom": str(extra), "workshop": str(workshop)}
                data = scan(manual)
                self.assertEqual(data["game"], [str(override)])
                self.assertEqual(data["custom"], [str(extra), str(override / "CustomSongs")])
                self.assertEqual(data["workshop"], [str(workshop)])
                override.rename(base / "已断开")
                self.assertEqual(scan(manual)["game"], [str(game)])
                self.assertIsNone(locations.existing("custom", str(base.anchor)))
                self.assertEqual(locations.preferences('{"steam":null,"game":"relative","last_open":1}'), {})
                self.assertIsNone(locations.parse_report("{}"))

    def test_extra_folder_offline_is_reversible_but_unlink_removes_index_rows(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(helper, "find_steam_roots", return_value=[]),
              patch("builtins.print")):
            base = Path(tmp).resolve()
            music = base / "songs"
            music.mkdir()
            song = music / "scale.tmb"
            song.write_bytes(SAMPLE.read_bytes())
            index = base / "index.json"
            args = ["list", "--summary-only", "--panel-status", "--index", str(index)]
            with patch.dict(os.environ, {locations.ENV: json.dumps({"custom": str(music)})}):
                self.assertEqual(helper.main(args), 0)
            saved = index.read_bytes()
            music.rename(base / "unplugged")
            with patch.dict(os.environ, {locations.ENV: json.dumps({"custom": str(music)})}):
                self.assertNotEqual(helper.main(args), 0)
            self.assertEqual(index.read_bytes(), saved)
            with patch.dict(os.environ, {locations.ENV: "{}"}):
                self.assertEqual(helper.main(args), 0)
            self.assertEqual(helper.read_chart_index(index), [])
            self.assertTrue((base / "unplugged" / song.name).is_file())

    def test_panel_scan_reports_missing_empty_and_partial_without_paths(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(helper, "candidate_chart_roots") as roots,
              patch.object(helper, "find_trombone_install", return_value=None)):
            base = Path(tmp).resolve()
            index = base / "index.json"
            args = ["list", "--index", str(index), "--summary-only", "--panel-status"]
            roots.return_value = []

            def check(status):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(helper.main(args), 0)
                self.assertIn("@slidepilot/library " + status, out.getvalue())
                self.assertNotIn(tmp, out.getvalue())
                self.assertNotIn(str(base), out.getvalue())

            check("missing")
            for name in ["custom", "workshop"]:
                folder = base / name
                folder.mkdir()
                roots.return_value.append((folder, name))
            check("empty")
            for folder, _ in roots.return_value:
                (folder / "sample.tmb").write_bytes(SAMPLE.read_bytes())
            check("ok")
            roots.return_value.pop()
            check("offline")
            self.assertEqual(len(helper.read_chart_index(index)), 2)

    def test_unusual_rows_cannot_break_the_whole_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            index = folder / "index.json"
            chart = folder / "song.tmb"
            for title, start in (("bad", 2e12), ("bad" + chr(0xD800), 0)):
                chart.write_text(json.dumps({"name": title, "tempo": 60, "notes": [[start, 1, 0, 0, 0]]}))
                entries = [helper.read_chart_entry(p, "custom") for p in (chart, SAMPLE)]
                helper.write_chart_index(index, entries)
                _, good = helper.read_chart_index(index)
                self.assertTrue(good["supported"])

    def test_refresh_distinguishes_offline_roots_from_deleted_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            home = Path(tmp).resolve()
            roots = [(home / key, key) for key in ("workshop", "custom", "manual")]
            for folder, _ in roots:
                folder.mkdir()
                (folder / "song.tmb").write_bytes(SAMPLE.read_bytes())
            index = home / "cache.json"
            args = ["list", "--index", str(index), "--summary-only", "--refresh"]
            with patch.object(helper, "candidate_chart_roots", return_value=roots):
                self.assertEqual(helper.main(args), 0)
            (roots[2][0] / "song.tmb").unlink()
            with patch.object(helper, "candidate_chart_roots", return_value=roots[1:]):
                self.assertEqual(helper.main(args), 0)
            self.assertEqual({r["source"] for r in helper.read_chart_index(index)}, {"custom", "workshop"})
            (roots[0][0] / "song.tmb").unlink()
            with patch.object(helper, "candidate_chart_roots", return_value=roots):
                self.assertEqual(helper.main(args), 0)
            self.assertEqual([r["source"] for r in helper.read_chart_index(index)], ["custom"])

    def test_punctuation_in_chart_title_is_not_an_unknown_file_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = Path(tmp) / "charts.json"
            helper.write_json(index, [{"id": 3, "title": "D.C.4", "path": str(SAMPLE)}])
            self.assertEqual(helper.resolve_chart_argument("D.C.4", index), SAMPLE)

    def test_scan_does_not_read_duplicate_roots_twice_or_log_personal_paths(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as output:
            path = Path(tmp)
            index = path / "index.json"
            child = path / "individual test"
            child.mkdir()
            (child / "test.tmb").write_bytes(SAMPLE.read_bytes())
            roots = [(path, "workshop"), (child, "manual")]
            with (patch.object(helper, "candidate_chart_roots", return_value=roots),
                  patch.object(helper, "notes_from_tmb", wraps=helper.notes_from_tmb) as parse):
                self.assertEqual(helper.main(["list", "--index", str(index), "--summary-only"]), 0)
            parse.assert_called_once()
            self.assertEqual(len(helper.read_chart_index(index)), 1)
            self.assertIn("可用 1 首", output.getvalue())
            self.assertNotIn(tmp, output.getvalue())
            self.assertNotIn("autoplay_scale", output.getvalue())

    def test_cancelled_and_unsuccessful_rescans_preserve_the_previous_index(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            folder = Path(tmp)
            index = folder / "index.json"
            index.write_bytes(b"previous")
            args = ["list", "--index", str(index), "--summary-only"]
            with patch.object(helper, "candidate_chart_roots", return_value=[(folder, "manual")]):
                self.assertEqual(helper.main(args), 1)
                chart = folder / "chart.tmb"
                chart.write_bytes(b"bad")
                self.assertEqual(helper.main(args), 1)
                chart.write_bytes(SAMPLE.read_bytes())
                cancelled = threading.Event()
                with patch.object(helper, "_panel_stopped", cancelled):
                    cancelled.set()
                    self.assertEqual(helper.main(args), 130)
                    with self.assertRaises(KeyboardInterrupt):
                        helper.write_json(index, {"new": True})
            self.assertEqual(index.read_bytes(), b"previous")
            self.assertEqual(set(folder.iterdir()), {chart, index})

    def test_failure_preserves_original_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("original", encoding="utf-8")
            with self.assertRaises(helper.AutoplayError):
                helper.write_json(path, {"offset": float("nan")})
            with patch.object(Path, "replace", side_effect=PermissionError):
                with self.assertRaises(helper.AutoplayError):
                    helper.write_json(path, {"offset": 1})
            self.assertEqual(path.read_text(), "original")
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_index_round_trip_and_duplicate_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "index.json"
            helper.write_chart_index(path, [helper.read_chart_entry(SAMPLE, "manual")])
            item, = helper.read_chart_index(path)
            self.assertEqual(item["notes"], 9)
            for data in ([item, item], [{"id": "x"}], [{}], [None], [{"id": 3, "path": ""}]):
                helper.write_json(path, data)
                with self.assertRaises(helper.AutoplayError):
                    helper.read_chart_index(path)

    def test_invalid_chart_or_config_gives_actionable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.tmb"
            for tempo in (0, -1, "nan", "invalid", None):
                helper.write_json(path, {"tempo": tempo, "notes": [[0, 1, 0, 0, 0]]})
                with self.assertRaises(helper.AutoplayError):
                    helper.load_chart(path)
            helper.write_json(path, {"input_mode": "?"})
            with self.assertRaises(helper.AutoplayError):
                helper.input_binding(path)
            with self.assertRaises(helper.AutoplayError):
                helper.normalize_notes([helper.Note(0, 1, float("inf"), 5)])

    def test_bad_metadata_cannot_reach_table_sort_or_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "index.json"
            for update in ({"notes": -1}, {"notes": "!"}, {"duration_s": "NaN"}, {"source": []},
                           {"supported": 2}, {"artist": {}}, {"id": "0"}):
                helper.write_json(path, [{"id": 5, "path": "a.tmb", **update}])
                with self.assertRaises(helper.AutoplayError):
                    helper.read_chart_index(path)


def offscreen_app():
    app = QApplication.instance() or QApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("Desktop tests require an offscreen Qt application")
    if not QFontDatabase.families() and os.name == "nt":
        # The Windows offscreen plugin has no system font discovery.
        for family in ("SegUIVar.ttf", "NotoSansSC-VF.ttf", "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "msyh.ttc",
                       "msyhbd.ttc", "malgun.ttf", "malgunbd.ttf", "consola.ttf", "consolab.ttf", "seguisym.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / family))
    apply_theme(app)
    return app


@unittest.skipUnless(HAS_UI, "the desktop requires requirements-ui.txt")
class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = offscreen_app()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.paths = []
        self.detect = self.enterContext(patch.object(desktop, "game_window", return_value=None))
        self.find = self.enterContext(patch.object(helper, "find_trombone_install", return_value=None))
        self.game = self.enterContext(patch.object(desktop, "Game"))
        self.controls = self.enterContext(patch.object(helper, "WindowsInput"))
        self.panel = desktop.AutoplayApp(self.path, auto_scan=False)
        self.addCleanup(self.dispose)
        self.panel.show()
        self.pump()

    def pump(self):
        for _ in range(3):
            self.app.processEvents()

    def until(self, predicate, seconds=8):
        deadline = time.monotonic() + seconds
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(predicate(), self.panel.tools.logs.toPlainText())
        self.pump()

    def dispose(self):
        if self.panel.guide:
            self.panel.guide.reject()
        self.panel.close()
        self.until(lambda: not self.panel.isVisible())
        self.panel.deleteLater()
        self.pump()

    def set_game(self, available=True):
        self.detect.return_value = 55 if available else None
        self.panel.detect()
        self.pump()

    def populate(self):
        self.panel.navigate(1)
        cat = self.panel.catalog
        for n in range(14):
            path = self.path / f"private chart {n}.tmb"
            path.write_bytes(SAMPLE.read_bytes())
            self.paths.append(path)
        entries = [replace(helper.read_chart_entry(p, "workshop" if i % 2 else "custom"),
                           title=f"Tune {i:02d}", artist="Band")
                   for i, p in enumerate(self.paths)]
        helper.write_chart_index(cat.index_path, entries)
        cat.reload()
        self.pump()
        return cat

    def test_profile_survives_moving_the_application(self):
        with (patch.object(sys, "frozen", True, create=True),
              patch.dict(os.environ, {"LOCALAPPDATA": str(self.path)})):
            self.assertEqual(desktop.data_folder(), self.path / "SlidePilot")
            self.assertFalse(desktop.data_folder().exists())
        if not getattr(sys, "frozen", False):
            self.assertEqual(desktop.data_folder(), desktop.BASE)

    def test_automatic_first_launch_and_cached_restart(self):
        self.dispose()
        folder = self.path / "测试 数据"
        original = desktop.Command.run

        def offline(command, job, args, **kwargs):
            if not getattr(sys, "frozen", False):
                script = ("import sys;sys.path.insert(0,'src');from lord_of_trombone.core import cli as h;from pathlib import Path;"
                          "h.candidate_chart_roots=lambda extra: [(Path('examples').resolve(),'custom')];"
                          "sys.exit(h.main(sys.argv[1:]))")
                args = ["-c", script, *args[1:]]
            return original(command, job, args, **kwargs)

        with patch.object(desktop.Command, "run", offline):
            self.panel = desktop.AutoplayApp(folder)
            self.panel.show()
            self.pump()
            self.assertFalse(self.panel.busy)
            self.assertTrue(self.panel.home.stage.primary.isEnabled())
            self.until(lambda: not self.panel.indexer.job)
            self.assertEqual(len(self.panel.catalog.model.entries), 1)
            old = self.panel.index.stat().st_mtime_ns
            self.dispose()
            self.panel = desktop.AutoplayApp(folder)
            self.assertEqual(len(self.panel.catalog.model.entries), 1)
            self.panel.show()
            self.panel.navigate(1)
            self.panel.catalog.search.setText("Scale")
            self.pump()
            self.until(lambda: not self.panel.indexer.job)
            self.assertEqual(self.panel.index.stat().st_mtime_ns, old)
            self.assertEqual(self.panel.catalog.search.text(), "Scale")
            self.assertEqual(len(self.panel.catalog.model.rows), 1)
            self.controls.assert_not_called()

    def test_close_during_startup_scan_does_not_restart_it(self):
        panel = self.panel
        if getattr(sys, "frozen", False):
            self.assertEqual(os.environ.get("SLIDEPILOT_OFFLINE_CHECK"), "1")
            panel.index_pending = True
            panel.check_library()
        else:
            panel.indexer.run(Job.SCAN, ["-c", "import os;os.read(0, 1)"])
        self.assertIsNotNone(panel.indexer.job)
        panel.close()
        self.until(lambda: not panel.isVisible())
        self.assertIsNone(panel.indexer.job)
        self.assertFalse(panel.index_pending)
        self.controls.assert_not_called()

    def test_running_background_check_yields_to_play_then_resumes(self):
        panel = self.panel
        self.set_game()
        with (patch.object(panel.indexer, "run") as scan, patch.object(panel.indexer, "stop") as stop,
              patch.object(panel.worker, "run") as run):
            panel.indexer.job = Job.SCAN
            try:
                panel.refresh()
                self.assertFalse(panel.busy)
                self.assertFalse(panel.catalog.scan.isEnabled())
                panel.begin(Job.SCAN)
                run.assert_not_called()
                panel.begin(Job.PLAY)
                run.assert_called_once()
                stop.assert_called_once()
                self.assertTrue(panel.index_pending)
                panel.worker.job = Job.PLAY
                panel.indexer.job = None
                panel.index_finished(Job.SCAN, 130, True)
                scan.assert_not_called()
            finally:
                panel.worker.job = panel.indexer.job = None
            panel.finished(Job.PLAY, 130, True)
            scan.assert_called_once()
            self.assertIn("--refresh", scan.call_args.args[1])
            self.assertFalse(panel.index_pending)

    def test_packaged_scan_uses_private_index(self):
        panel = self.panel
        panel.index = self.path / "本地 曲库" / helper.chart_index_path()
        panel.catalog.index_path = panel.index
        if getattr(sys, "frozen", False):
            self.assertEqual(os.environ.get("SLIDEPILOT_OFFLINE_CHECK"), "1")
            panel.begin(Job.SCAN)
            self.until(lambda: not panel.busy)
            self.assertEqual(len(panel.catalog.model.entries), 1, panel.tools.logs.toPlainText())
            self.assertEqual(helper.read_chart_index(panel.index)[0]["notes"], 9)
        else:
            with patch.object(panel.worker, "run") as run:
                panel.begin(Job.SCAN)
                self.assertEqual(run.call_args.args[1][-2:], ["--index", str(panel.index)])
                self.assertTrue(panel.index.parent.is_dir())
            with patch.object(Path, "mkdir", side_effect=PermissionError), patch.object(panel.worker, "run") as run:
                panel.begin(Job.SCAN)
                run.assert_not_called()

    def test_panel_self_check_runs_offline_in_a_child(self):
        panel = self.panel
        panel.navigate(2)
        panel.tools.tests.click()
        self.until(lambda: not panel.busy, seconds=30)
        report = panel.tools.logs.toPlainText()
        self.assertIn("离线自检通过", report)
        self.assertRegex(report, r"已检查 [1-9]\d+ 项")
        self.assertFalse(panel.index.exists())
        self.controls.assert_not_called()

    def test_picker_prioritizes_recent_custom_workshop_and_documents(self):
        p = self.panel
        custom, workshop, recent = (self.path / name for name in ("自定义", "工坊", "上次打开"))
        for folder in (custom, workshop, recent):
            folder.mkdir()
        chart = recent / "我的练习.tmb"
        chart.write_bytes(SAMPLE.read_bytes())
        p.locations.receive({"steam": [], "game": [], "custom": [str(custom)], "workshop": [str(workshop)]})
        with patch("lord_of_trombone.ui.pages.library.QFileDialog.getOpenFileName") as picker:
            picker.return_value = str(chart), ""
            p.open_file()
            self.assertEqual(Path(picker.call_args.args[2]), custom)
            self.assertTrue(p.catalog.in_preview)
            p.catalog.back()
            bad = custom / "invalid.tmb"
            bad.write_text("{}", encoding="utf-8")
            picker.return_value = str(bad), ""
            p.catalog.open.click()
            self.assertEqual(Path(picker.call_args.args[2]), recent)
            p.catalog.open_sample()
            p.catalog.back()
            picker.return_value = "", ""
            p.open_file()
            self.assertEqual(Path(picker.call_args.args[2]), recent)
        self.assertEqual(json.loads(p.locations.file.read_text(encoding="utf-8")), {"last_open": str(recent)})
        self.assertFalse(p.index.exists())
        self.assertFalse(p.config.exists())
        recent.rename(self.path / "已移动")
        self.assertEqual(Path(p.locations.chart_directory()), custom)
        custom.rename(self.path / "另一个目录")
        self.assertEqual(Path(p.locations.chart_directory()), workshop)
        workshop.rename(self.path / "离线")
        with patch("lord_of_trombone.ui.components.setup.documents", return_value="Documents"):
            self.assertEqual(p.locations.chart_directory(), "Documents")
        self.game.assert_not_called()

    def test_picker_before_scan_does_not_walk_charts(self):
        folder = self.path / "本地 曲目"
        folder.mkdir()
        with (patch.object(helper, "candidate_chart_roots", return_value=[(folder, "custom")]),
              patch.object(helper, "discover_charts") as walk):
            self.assertEqual(Path(self.panel.locations.chart_directory()), folder)
            walk.assert_not_called()

    def test_locations_dialog_checks_paths_and_restore_automatic(self):
        p = self.panel
        p.locations.receive({"steam": [], "game": [], "custom": [], "workshop": []})
        p.navigate(2)
        p.tools.locations.click()
        d = p.locations.dialog
        self.assertTrue(d.isVisible())
        game = self.path / "玩家的游戏"
        game.mkdir()
        with (patch("lord_of_trombone.ui.components.setup.QFileDialog.getExistingDirectory", return_value=str(game)),
              patch.object(p.worker, "run") as run):
            d.rows["game"].choose.click()
            self.assertTrue(p.locations.error)
            self.assertIn("TromboneChamp.exe", d.message.text())
            run.assert_not_called()
            self.assertFalse(p.locations.file.exists())
            managed = game / "TromboneChamp_Data" / "Managed"
            managed.mkdir(parents=True)
            (managed / "Assembly-CSharp.dll").touch()
            (game / "TromboneChamp.exe").touch()
            d.rows["game"].choose.click()
            self.assertEqual(run.call_args.args[0], Job.SCAN)
            self.assertEqual(p.worker.folders, {"game": str(game)})
            self.assertEqual(p.worker.folders, p.indexer.folders)
            p.locations.receive({"steam": [], "game": [str(game)], "custom": [], "workshop": []})
            p.finished(Job.SCAN, 0, False)
            self.assertIn("手动", d.rows["game"].status.text())
            d.rows["game"].details.click()
            self.assertIn(str(game), d.reader.toPlainText())
            d.back.click()
            with patch.object(helper, "write_json", side_effect=helper.AutoplayError("denied")):
                d.rows["game"].reset.click()
                self.assertTrue(p.locations.error)
                self.assertIn("game", p.worker.folders)
                run.assert_called_once()
            d.rows["game"].reset.click()
            self.assertEqual(run.call_count, 2)
            self.assertEqual(p.worker.folders, {})
            self.assertTrue(game.exists())
            d.rescan.click()
            self.assertEqual(run.call_count, 3)
        d.reject()
        self.game.assert_not_called()
        self.controls.assert_not_called()

    def test_path_report_in_child_is_private_and_extra_songs_can_be_unlinked(self):
        p = self.panel
        lines = []
        p.worker.line.connect(lines.append)
        p.worker.feed(b"@slidepilot/directories " + b"x" * 65536)
        p.worker.feed(b"private")
        p.worker.feed(b" directory\r\nready\n")
        self.assertEqual(lines, ["ready"])
        folder = self.path / "专用目录"
        folder.mkdir()
        song = folder / "练习曲.tmb"
        song.write_bytes(SAMPLE.read_bytes())
        original = desktop.Command.run

        def isolated(command, job, args, **kwargs):
            if not getattr(sys, "frozen", False):
                script = ("import sys;sys.path.insert(0,'src');from lord_of_trombone.core import cli as h;h.find_steam_roots=lambda: [];"
                          "sys.exit(h.main(sys.argv[1:]+['--root','examples']))")
                args = ["-c", script, *args[1:]]
            return original(command, job, args, **kwargs)

        with patch.object(desktop.Command, "run", isolated):
            p.locations.change("custom", str(folder))
            self.until(lambda: not p.busy)
            self.assertEqual(p.locations.detected["custom"], [str(folder)])
            self.assertEqual(len(p.catalog.model.entries), 2)
            self.assertNotIn(str(folder), p.tools.logs.toPlainText())
            self.assertNotIn("@slidepilot/directories", p.tools.logs.toPlainText())
            self.dispose()
            self.panel = p = desktop.AutoplayApp(self.path, auto_scan=False)
            p.show()
            self.pump()
            self.assertEqual(p.locations.overrides, {"custom": str(folder)})
            p.locations.change("custom", None)
            self.until(lambda: not p.busy)
            self.assertEqual(p.locations.detected["custom"], [])
            self.assertEqual(len(p.catalog.model.entries), 1)
            self.assertEqual(song.read_bytes(), SAMPLE.read_bytes())
        self.game.assert_not_called()
        self.controls.assert_not_called()

    def test_first_launch_offers_steam_and_no_system_or_private_files(self):
        self.assertTrue(self.panel.home.stage.caption.isHidden())
        self.assertFalse(self.panel.home.stage.caption.text())
        self.assertEqual(self.panel.home.stage.primary.text(), "启动游戏")
        self.assertTrue(self.panel.home.stage.auto.isChecked())
        self.assertIn(helper.APP_NAME, self.panel.windowTitle())
        self.panel.home.stage.wait.click()
        self.assertEqual(self.panel.home.stage.primary.text(), "启动游戏")
        self.assertFalse(self.panel.tools.clear.isEnabled())
        self.assertEqual(self.panel.mode, "space")
        self.assertEqual(list(self.path.iterdir()), [])
        self.find.assert_not_called()
        self.game.assert_not_called()
        self.controls.assert_not_called()

    def test_console_reclaims_shortcut_bar_and_tools_still_select_the_binding(self):
        panel = self.panel
        self.assertFalse(panel.footer.isVisible())
        self.assertEqual(panel.viewport.geometry().bottom(), panel.rect().bottom())
        panel.navigate(1)
        self.assertTrue(panel.footer.library_keys.isVisible())
        panel.catalog.open_sample()
        self.assertTrue(panel.footer.preview_keys.isVisible())
        self.assertFalse(panel.footer.library_keys.isVisible())
        panel.navigate(2)
        self.assertTrue(panel.tools.mode.isVisible())
        panel.tools.mode.setCurrentIndex(panel.tools.mode.findData("mouse_right"))
        self.set_game()
        panel.navigate(0)
        self.pump()
        self.assertFalse(panel.footer.isVisible())
        with patch.object(panel.worker, "run") as run:
            panel.home.stage.primary.click()
            self.assertEqual(run.call_args.args[1][-2:], ["--input", "mouse_right"])

    def test_stop_shortcut_and_off_page_cancel_survive_removing_the_hint(self):
        panel = self.panel
        self.set_game()
        panel.phase = Phase.WAITING
        panel.worker.job = Job.WAIT
        try:
            panel.refresh()
            self.pump()
            self.assertTrue(panel.home.stage.stop.isVisible())
            self.assertFalse(panel.footer.isVisible())
            with patch.object(panel.worker, "stop") as stop:
                QTest.keyClick(panel, Qt.Key.Key_Escape)
                stop.assert_called_once()
            panel.navigate(1)
            self.assertTrue(panel.footer.cancel.isVisible())
            self.assertNotIn("Esc", panel.footer.hint.text())
            with patch.object(panel.worker, "stop") as stop:
                panel.footer.cancel.click()
                stop.assert_called_once()
        finally:
            panel.worker.job = None
        panel.finished(Job.WAIT, 130, True)
        panel.navigate(0)
        self.assertFalse(panel.footer.isVisible())

    def test_read_only_launch_and_state_after_game_start(self):
        panel = self.panel
        with patch.object(panel.worker, "run") as run:
            panel.primary()
            self.assertEqual(run.call_args.args, (Job.LAUNCH, [str(SCRIPT), "launch"]))
            panel.finished(Job.LAUNCH, 0, False)
            self.assertTrue(panel.busy)
            self.assertFalse(panel.home.stage.primary.isEnabled())
            self.set_game()
            self.assertFalse(panel.busy)
            self.assertEqual(panel.home.stage.primary.text(), "开始")
            run.assert_called_once()
        self.game.assert_not_called()

    def test_starting_the_game_retains_mode_without_starting_a_round(self):
        p = self.panel
        stage = p.home.stage
        with patch.object(p.worker, "run") as run:
            stage.wait.click()
            self.assertEqual(stage.primary.text(), "启动游戏")
            stage.primary.click()
            p.finished(Job.LAUNCH, 0, False)
            self.set_game()
            run.assert_called_once_with(Job.LAUNCH, [str(SCRIPT), "launch"], binding=None)
            self.assertTrue(stage.wait.isChecked())
            self.assertEqual(stage.primary.text(), "开始等待")
        self.game.assert_not_called()

    def test_invalid_config_allows_temporary_choice_without_rewriting(self):
        self.panel.close()
        self.panel.deleteLater()
        cfg = self.path / "config.json"
        cfg.write_bytes(b"bad")
        self.panel = desktop.AutoplayApp(self.path, auto_scan=False)
        self.panel.show()
        self.set_game()
        self.panel.primary()
        self.assertEqual(self.panel.phase, Phase.ERROR)
        self.game.assert_not_called()
        self.panel.tools.mode.setCurrentIndex(2)
        self.assertEqual(self.panel.mode, "mouse_left")
        self.assertIn("鼠标左键", self.panel.tools.mode.currentText())
        self.assertIn("鼠标左键", self.panel.tools.status.text())
        self.assertEqual(cfg.read_bytes(), b"bad")

    def test_index_error_is_independent_of_follow(self):
        panel = self.panel
        panel.index.write_bytes(b"bad")
        panel.catalog.reload()
        self.assertTrue(panel.catalog.index_error)
        self.set_game()
        with patch.object(panel.worker, "run") as run:
            panel.home.stage.primary.click()
            self.assertEqual(run.call_args.args, (Job.PLAY, [str(SCRIPT), "follow", "--input", "space"]))
            self.game.return_value.__enter__.return_value.focus.assert_called_once()

    def test_checked_game_error_is_actionable_before_process_start(self):
        self.set_game()
        self.game.side_effect = LiveError("版本不匹配")
        panel = self.panel
        with patch.object(panel.worker, "run") as run:
            panel.home.stage.primary.click()
        run.assert_not_called()
        self.assertEqual(panel.phase, Phase.ERROR)
        self.assertIn("版本不匹配", panel.home.notice.reason.text())
        panel.home.notice.logs.click()
        self.assertTrue(panel.tools.isVisible())

    def test_wait_for_retry_never_requests_an_enter_key(self):
        self.set_game()
        panel = self.panel
        with patch.object(panel.worker, "run") as run:
            panel.home.stage.wait.click()
            run.assert_not_called()
            self.game.assert_not_called()
            panel.home.stage.primary.click()
            what, cmd = run.call_args.args
            self.assertEqual(what, Job.WAIT)
            self.assertEqual(cmd[-3:], ["--wait-for-game", "--timeout", "120"])

    def test_example_and_broken_file_never_arm_input_or_write_an_index(self):
        panel = self.panel
        panel.navigate(1)
        cat = panel.catalog
        cat.example.click()
        self.assertTrue(cat.in_preview)
        self.assertEqual(len(cat.preview.roll.timeline.notes), 9)
        self.assertTrue(cat.preview.check.isHidden())
        self.assertFalse(panel.index.exists())
        cat.open_path(self.path / "missing.tmb")
        self.assertFalse(cat.in_preview)
        self.assertIn("无法打开", cat.message.text())
        self.assertFalse(panel.busy)
        self.game.assert_not_called()
        self.controls.assert_not_called()

    def test_preview_stats_keep_counts_units_and_pre_roll_separate(self):
        panel = self.panel
        panel.navigate(1)
        panel.catalog.open_sample()
        view = panel.catalog.preview
        self.assertEqual(view.type_label.text(), "示例谱面")
        self.assertEqual(view.format_label.text(), "TMB")
        notes = [helper.Note(0, .12, 0, 5), helper.Note(.25, .1, 5, 5), helper.Note(.5, .5, 5, 0)]
        view.display("音阶与滑音", notes, "CSV")
        stats = view.stats
        self.assertEqual([f.text() for f in stats.values], ["3", "0:01.0", "2", "2", "3.00"])
        self.assertEqual(stats.unit.text(), "音/秒")
        self.assertEqual(view.type_label.text(), "只读预览")
        self.assertEqual(view.format_label.text(), "CSV")
        self.assertFalse(view.check.isVisible())
        view.display("旧谱", [helper.Note(-3, 1, 0, 0), *notes], "TMB", can_check=True)
        self.assertEqual([f.text() for f in stats.values], ["4", "0:01.0", "2", "2", "1"])
        self.assertEqual(stats.names[-1].text(), "起点前")
        self.assertEqual(stats.unit.text(), "个音符")
        self.assertTrue(view.check.isVisible())
        panel.catalog.open_sample()
        self.assertEqual(stats.names[-1].text(), "平均")
        self.assertEqual(stats.unit.text(), "音/秒")
        self.assertEqual(stats.values[0].text(), "9")
        self.assertIsNone(panel.expected_path)
        self.controls.assert_not_called()

    def test_mixed_title_and_zoom_controls_fit_when_switching_sizes_and_pages(self):
        panel = self.panel
        panel.navigate(1)
        panel.catalog.open_sample()
        v = panel.catalog.preview
        title = "曲名与作者 — Studio session 2026 " * 8
        notes = [helper.Note(i * .05, .04, 0, 10) for i in range(1600)]
        for width, height in ((1120, 732), (760, 480), (800, 540), (1120, 732)):
            panel.resize(width, height)
            for kind in ("TMB", "MIDI"):
                v.display(title, notes, kind, can_check=kind == "TMB")
                self.pump()
                self.assertIn("…", v.title.text())
                self.assertEqual(v.title.toolTip(), title)
                self.assertEqual(v.group.checkedId(), 3)
                self.assertEqual(v.group.checkedButton().text(), "16 秒")
                self.assertEqual(len([b for b in v.group.buttons() if b.isVisible()]), 6)
                for field in (v.title, *v.stats.values, *v.stats.names, v.stats.unit):
                    self.assertLessEqual(field.fontMetrics().horizontalAdvance(field.text()), field.width() + 1)
                for b in v.group.buttons():
                    self.assertLessEqual(b.content_width(), b.width())
                self.assertFalse(panel.viewport.horizontalScrollBar().isVisible())
                self.assertFalse(panel.viewport.verticalScrollBar().isVisible())
            panel.navigate(0)
            self.pump()
            self.assertFalse(panel.footer.isVisible())
            self.assertFalse(panel.viewport.verticalScrollBar().isVisible())
            panel.navigate(1)
            self.pump()
            self.assertEqual(panel.footer.isVisible(), height >= 540)
        self.assertEqual(v.stats.values[3].text(), "1,600")
        self.assertTrue(all(icon.isVisible() for icon in v.stats.icons))

    def test_filter_sort_return_and_exact_id_never_search_parent_folders(self):
        cat = self.populate()
        cat.search.setText("private")
        self.assertEqual(cat.model.rowCount(), 0)
        cat.empty_action.click()
        self.assertEqual(cat.model.rowCount(), 14)
        cat.search.setText("1")
        self.assertEqual([x["id"] for x in cat.model.rows], [1])
        cat.search.clear()
        cat.source.setCurrentIndex(cat.source.findData("workshop"))
        self.assertEqual(cat.model.rowCount(), 7)
        cat.table.selectRow(3)
        path = cat.selected()["path"]
        cat.table.horizontalHeader().setSortIndicator(1, Qt.SortOrder.DescendingOrder)
        self.assertEqual(cat.selected()["path"], path)
        QTest.keyClick(cat.table, Qt.Key.Key_Return)
        self.assertTrue(cat.in_preview)
        self.panel.escape()
        self.assertFalse(cat.in_preview)
        self.assertEqual(cat.selected()["path"], path)
        self.assertEqual(cat.model.rowCount(), 7)
        self.assertFalse(self.panel.busy)

    def test_optional_chart_check_is_explicit_one_shot_and_can_be_cleared(self):
        self.set_game()
        cat = self.populate()
        panel = self.panel
        cat.open_sample()
        self.assertFalse(cat.preview.check.isVisible())
        cat.back()
        cat.open_current()
        cat.preview.check.click()
        self.assertEqual(panel.expected_path, self.paths[0])
        self.assertTrue(panel.home.isVisible())
        self.assertFalse(panel.busy)
        self.game.assert_not_called()
        panel.home.stage.unpin.click()
        self.assertIsNone(panel.expected_path)
        panel.navigate(1)
        cat.preview.check.click()
        with patch.object(panel.worker, "run") as run:
            panel.home.stage.primary.click()
            self.assertEqual(run.call_args.args[1][1:4], ["play", str(self.paths[0]), "--auto-sync"])
        panel.finished(Job.PLAY, 130, True)
        self.assertIsNone(panel.expected_path)
        self.assertFalse(panel.home.stage.unpin.isVisible())

    def test_rescan_reassigning_ids_preserves_selected_path(self):
        cat = self.populate()
        cat.table.selectRow(2)
        chosen = cat.selected()["path"]
        new_items = [dict(item, id=i) for i, item in enumerate(reversed(cat.model.entries), 1)]
        helper.write_json(cat.index_path, new_items)
        cat.reload()
        self.assertEqual(cat.selected()["path"], chosen)
        self.assertNotEqual(cat.selected()["id"], 3)

    def test_zoom_and_pan_keyboard_and_click(self):
        cat = self.populate()
        cat.example.click()
        self.pump()
        roll = cat.preview.roll
        t = roll.timeline
        cat.preview.group.button(0).click()
        self.assertEqual(t.span, 2)
        QTest.keyClick(roll, Qt.Key.Key_End)
        self.assertAlmostEqual(t.right, t.end)
        cat.preview.jump()
        self.assertEqual(t.start, 0)
        QTest.mouseClick(roll, Qt.MouseButton.LeftButton, pos=roll.overview_rect().center().toPoint())
        self.assertGreater(t.start, 0)
        QTest.keyClick(roll, Qt.Key.Key_Minus)
        self.assertEqual(t.span, 4)
        self.assertEqual(cat.preview.group.checkedId(), 1)
        self.assertFalse(roll.grab().isNull())

    def test_about_menu_license_and_private_cache(self):
        panel = self.panel
        self.populate()
        original = panel.index.read_bytes()
        config = self.path / "config.json"
        config.write_bytes(b"original")
        panel.update_action.trigger()
        self.pump()
        about = panel.about
        self.assertTrue(about.isVisible())
        self.assertEqual(about.address.text(), "gareth-su/Lord-of-Trombone")
        self.assertTrue(about.action.isEnabled())
        self.assertTrue(all(btn.isEnabled() for btn in about.links))
        self.assertFalse(about.auto.isChecked())
        self.assertEqual(about.operation, "")
        self.assertIn(helper.APP_VERSION, about.windowTitle() + " ".join(
            item.text() for item in about.findChildren(QWidget) if item.inherits("QLabel")))
        about.legal.click()
        self.assertEqual(about.pages.currentIndex(), 3)
        self.assertIn("SlidePilot contributors", about.terms.toPlainText())
        if getattr(sys, "frozen", False):
            self.assertEqual(about.notices.count(), 8)
        for i in range(about.notices.count()):
            about.notices.setCurrentIndex(i)
            self.assertGreater(len(about.terms.toPlainText()), 500)
        about.select(2)
        about.clear.click()
        self.assertEqual(panel.index.read_bytes(), original)
        about.clear.click()
        self.assertFalse(panel.index.exists())
        self.assertEqual(config.read_bytes(), b"original")
        self.assertTrue(all(p.is_file() for p in self.paths))
        self.assertFalse(panel.catalog.model.entries)
        about.reject()

    def test_github_update_flow_is_opt_in_and_requires_restart_click(self):
        from lord_of_trombone.services import updates

        panel = self.panel
        info = updates.Release("team/project", "v99.0.0", "99.0.0", "<a href='file:///'>text</a>",
                               "Lord-of-Trombone-99.0.0-windows-x64.exe", 4, "f" * 64)
        with (patch.object(updates, "latest", return_value=info) as latest,
              patch.object(updates, "download", return_value=b"data") as download,
              patch.object(updates, "install", side_effect=updates.UpdateError("test failed")) as install):
            panel.show_about()
            about = panel.about
            self.pump()
            latest.assert_not_called()
            about.address.setText("http://github.com/team/project")
            about.action.click()
            latest.assert_not_called()
            self.assertIn("无效", about.headline.text())
            about.address.setText("https://github.com/team/project")
            about.action.click()
            self.until(lambda: not about.operation)
            self.assertEqual(updates.preferences(self.path), ("team/project", False))
            self.assertEqual(about.notes.toPlainText(), info.notes)
            self.assertIn(info.version, panel.update_action.text())
            download.assert_not_called()
            about.auto.click()
            self.assertEqual(updates.preferences(self.path), ("team/project", True))
            about.action.click()
            self.until(lambda: not about.operation)
            install.assert_not_called()
            self.assertEqual(about.action.text(), "重启并更新")
            panel.worker.job = Job.TEST
            try:
                about.action.click()
                install.assert_not_called()
            finally:
                panel.worker.job = None
            about.action.click()
            self.until(lambda: not about.operation)
            install.assert_called_once()
            self.assertTrue(panel.isVisible())
            about.address.setText("other/repository")
            self.assertIsNone(about.payload)
            self.assertIsNone(about.release)
            about.forget.click()
            self.assertEqual(updates.preferences(self.path), ("", False))
            self.assertFalse(about.auto.isChecked())
            self.assertFalse(about.action.isEnabled())
            self.assertEqual(about.save.text(), "恢复官方")
            about.save.click()
            self.assertEqual(updates.preferences(self.path), (updates.DEFAULT_REPO, False))
            self.assertEqual(about.address.text(), updates.DEFAULT_REPO)
            self.assertTrue(about.action.isEnabled())
            latest.assert_called_once()
            about.reject()

    def test_optional_startup_check_only_announces(self):
        from lord_of_trombone.services import updates

        panel = self.panel
        updates.save_preferences(self.path, "team/project", True)
        info = updates.Release("team/project", "v99.0.0", "99.0.0", "", "new.exe", 10, "f" * 64)
        with (patch.object(updates, "latest", return_value=info) as latest,
              patch.object(updates, "download") as download):
            panel.startup_update()
            self.until(lambda: not panel.about.operation)
            latest.assert_called_once()
            download.assert_not_called()
            self.assertFalse(panel.about.isVisible())
            self.assertIn(info.version, panel.update_action.text())
            self.assertFalse(panel.busy)

    def test_local_help_has_chapters_no_links_and_usable_fallback(self):
        self.assertGreaterEqual(len(chapters(GUIDE)), 3)
        self.assertIn("无法读取", chapters(self.path / "missing.md")[0][1])
        panel = self.panel
        QTest.keyClick(panel, Qt.Key.Key_F1)
        self.pump()
        self.assertTrue(panel.guide.isVisible())
        self.assertFalse(panel.guide.reader.openExternalLinks())
        self.assertFalse(panel.guide.reader.openLinks())
        for i, (_, text) in enumerate(panel.guide.sections):
            self.assertTrue(text)
            panel.guide.show_chapter(i)
            self.assertTrue(panel.guide.reader.toPlainText())
        panel.guide.reject()

    def test_tabs_share_header_geometry_even_during_a_task(self):
        p = self.panel
        widgets = (p.header, p.header.brand, *p.header.tabs.buttons(), p.header.help, p.caption_bar)

        def geometry():
            return [(w.mapTo(p, QPoint()), w.size()) for w in widgets]

        for size in ((1120, 766), (760, 480), (960, 650), (1200, 480), (760, 980)):
            p.resize(*size)
            self.pump()
            initial = geometry()
            for job in (None, Job.WAIT):
                p.worker.job = job
                try:
                    p.phase = Phase.IDLE if not job else Phase.WAITING
                    p.refresh()
                    for index in (1, 2, 0):
                        p.header.tabs.button(index).click()
                        self.pump()
                        self.assertEqual(geometry(), initial)
                        self.assertEqual(p.viewport.verticalScrollBar().maximum(), 0)
                        self.assertEqual(p.viewport.horizontalScrollBar().maximum(), 0)
                finally:
                    p.worker.job = None
        self.game.assert_not_called()

    def test_title_bar_resize_restore_and_close(self):
        p = self.panel
        bar = p.caption_bar
        self.assertTrue(p.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertEqual(resize_edges(QPoint(1, 8), p.size()), Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
        self.assertEqual(resize_edges(QPoint(p.width()-2, 60), p.size()), Qt.Edge.RightEdge)
        self.assertFalse(resize_edges(bar.rect().center(), p.size()))
        bar.maximize.click()
        self.pump()
        self.assertTrue(p.isMaximized())
        self.assertTrue(bar.rim.isHidden())
        self.assertEqual(bar.maximize.accessibleName(), "还原")
        QTest.mouseDClick(bar, Qt.MouseButton.LeftButton)
        self.pump()
        self.assertFalse(p.isMaximized())
        self.assertTrue(bar.rim.isVisible())
        bar.minimize.click()
        self.assertTrue(p.isMinimized())
        p.showNormal()
        bar.dismiss.click()
        self.assertTrue(p.closing)
        self.assertFalse(p.isVisible())

    def test_motion_stops_on_request_and_during_play(self):
        p = self.panel
        motion = p.motion
        motion.set_enabled(True)
        motion.finish_entrance()
        p.navigate(1)
        p.navigate(0)
        motion.set_enabled(False)
        self.assertFalse(motion.timer.isActive())
        self.assertFalse(motion.effects)
        self.assertIsNone(p.viewport.graphicsEffect())
        stage = p.home.stage
        stage.wait.click()
        self.assertEqual(stage.pointer, 1.)
        self.assertFalse(p.busy)
        motion.set_enabled(True)
        p.worker.job = Job.PLAY
        try:
            p.phase = Phase.PLAYING
            p.refresh()
            self.assertFalse(motion.timer.isActive())
            self.assertFalse(stage.motion_enabled)
            self.assertTrue(stage.stop.isVisible())
        finally:
            p.worker.job = None
        p.progress = FINISHED
        p.phase = Phase.DONE
        p.refresh()
        score = stage.results.values[0]
        self.assertEqual(score.text(), "123,456")
        if motion.running:
            motion.celebration.setCurrentTime(245)
            self.assertTrue(motion.fanfare.isVisible())
            self.assertLess(score.fraction, 1)
            self.assertEqual(score.text(), "123,456")
            self.assertFalse(p.grab().isNull())
        motion.set_enabled(False)
        self.assertFalse(motion.fanfare.isVisible())
        self.assertEqual(score.fraction, 1)
        self.assertEqual(p.progress, FINISHED)
        self.assertFalse(p.config.exists())
        self.game.assert_not_called()

    def test_no_clipping_at_compact_and_normal_size(self):
        self.set_game()
        panel = self.panel
        for width, height in ((800, 540), (1120, 732)):
            panel.resize(width, height)
            for i in (0, 1, 2):
                panel.navigate(i)
                self.pump()
                self.assertFalse(panel.viewport.horizontalScrollBar().isVisible())
                self.assertFalse(panel.viewport.verticalScrollBar().isVisible())
                self.assertFalse(panel.grab().isNull())
            panel.navigate(0)
            stage = panel.home.stage
            for w in (stage.heading, stage.primary, stage.wait, stage.caption):
                self.assertGreaterEqual(w.width(), max(w.fontMetrics().horizontalAdvance(v) for v in w.text().splitlines()))
                self.assertTrue(stage.rect().contains(w.geometry()))

    def test_checked_play_to_grades_and_miss_log_with_a_real_child(self):
        panel = self.panel
        args = ([str(SCRIPT), "--check-performance"] if getattr(sys, "frozen", False) else
                ["-c", "from tests.test_live_player import exercise_panel_player;exercise_panel_player()"])
        panel.worker.run(Job.PLAY, args)
        self.until(lambda: not panel.busy)
        self.assertEqual(panel.phase, Phase.DONE, panel.tools.logs.toPlainText())
        self.assertFalse(panel.progress.perfect)
        self.assertEqual(panel.progress.grades, (8, 1, 0, 0, 0))
        self.assertEqual(panel.home.results.values[0].text(), "9,800")
        panel.home.results.details.click()
        self.assertIn("优秀", panel.tools.logs.textCursor().selectedText())
        self.assertNotIn(PREFIX, panel.tools.logs.toPlainText())

    def test_real_dry_run_worker_finishes_without_input_or_configuration(self):
        panel = self.panel
        args = [str(SCRIPT), "follow", "--dry-run", "--config", str(panel.config)]
        self.assertTrue(panel.worker.run(Job.PLAY, args))
        self.assertFalse(panel.worker.run(Job.WAIT, args))
        self.until(lambda: not panel.busy)
        self.assertIn("仅预演", panel.tools.logs.toPlainText())
        self.assertNotIn(str(self.path), panel.tools.logs.toPlainText())
        self.assertEqual(panel.phase, Phase.ERROR)
        self.assertIn("完整判定", panel.home.notice.reason.text())
        self.assertFalse(panel.config.exists())

    def test_cancel_and_closing_send_eof_to_own_worker(self):
        panel = self.panel
        child = ([str(SCRIPT), "--check-pipe"] if getattr(sys, "frozen", False) else
                 ["-c", "import sys;print('waiting',flush=True);sys.stdin.buffer.read(1);print('pipe closed')"])
        panel.worker.run(Job.WAIT, child)
        self.until(lambda: "waiting" in panel.tools.logs.toPlainText())
        panel.stop()
        self.assertTrue(panel.worker.stopping)
        self.until(lambda: not panel.busy)
        self.assertIn("pipe closed", panel.tools.logs.toPlainText())
        self.assertEqual(panel.phase, Phase.CANCELLED)
        self.assertIsNone(panel.progress)
        panel.worker.run(Job.WAIT, child)
        panel.close()
        self.until(lambda: not panel.isVisible())
        self.assertFalse(panel.worker.job)
        self.controls.assert_not_called()

    def test_utf8_stream_boundaries_and_final_unterminated_line(self):
        worker = self.panel.worker
        data = ("测试行\r\n" + FINISHED.encode() + "\n末行").encode()
        progress = Mock()
        worker.progress.connect(progress)
        worker.job = Job.PLAY
        try:
            for byte in data:
                worker.feed(bytes([byte]))
            worker.feed(b"", final=True)
            progress.assert_called_once_with(FINISHED)
            text = self.panel.tools.logs.toPlainText()
            self.assertIn("测试行", text)
            self.assertIn("末行", text)
            self.assertNotIn(PREFIX, text)
        finally:
            worker.job = None

    def test_long_intro_shows_only_measured_position_and_no_grade_placeholders(self):
        self.set_game()
        panel = self.panel
        panel.worker.job = Job.WAIT
        panel.phase = Phase.WAITING
        try:
            panel.snapshot(Progress(300, 138, 29.6, position=6, last=240))
            self.assertEqual(panel.phase, Phase.STARTING)
            self.assertIn("23.6", panel.home.notice.title.text())
            self.assertFalse(panel.home.results.isVisible())
            panel.snapshot(Progress(300, 138, 29.6, (1, 0, 0, 0, 0), 1, 250, position=31, last=240))
            self.assertEqual(panel.phase, Phase.PLAYING)
            self.assertTrue(panel.home.results.isVisible())
            self.assertIn("0:31.0 / 4:00.0", panel.home.stage.caption.text())
        finally:
            panel.worker.job = None

    def test_result_requires_both_confirmed_snapshot_and_clean_exit(self):
        panel = self.panel
        self.set_game()
        for report, code, phase in ((FINISHED, 0, Phase.DONE), (replace(FINISHED, complete=False), 0, Phase.ERROR),
                                    (FINISHED, 1, Phase.ERROR), (FINISHED, 130, Phase.CANCELLED)):
            snippet = f"print({report.encode()!r});raise SystemExit({code})"
            panel.worker.run(Job.PLAY, ["-c", snippet])
            self.until(lambda: not panel.busy)
            self.assertEqual(panel.phase, phase)
            self.assertEqual(panel.home.stage.heading.text() == "全曲完美", phase == Phase.DONE)
            self.assertEqual(panel.home.results.isVisible(), phase == Phase.DONE)

    def test_log_shortcut_avoids_other_sessions_and_evicted_results(self):
        panel = self.panel
        panel.phase = Phase.DONE
        panel.progress = replace(FINISHED, grades=(6, 0, 0, 0, 1))
        panel.log("曲内 0:01.000，新增优秀 ×1")
        panel.tools.run_id += 1
        panel.log("曲内 0:14.012，新增差劲 ×1")
        panel.refresh()
        self.assertTrue(panel.home.results.details.isVisible())
        panel.home.results.details.click()
        self.assertIn("0:14.012", panel.tools.logs.textCursor().selectedText())
        self.assertNotIn("0:01.000", panel.tools.logs.textCursor().selectedText())
        panel.tools.logs.setMaximumBlockCount(4)
        for _ in range(12):
            panel.log("无关信息")
        panel.show_judgments()
        self.assertIn("没有保留", panel.tools.status.text())
        self.assertFalse(panel.tools.logs.textCursor().hasSelection())

    def test_delayed_child_exit_forces_only_the_bound_release(self):
        panel = self.panel
        cmd = ["-c", 'import time;print("blocked");time.sleep(10)']
        panel.worker.run(Job.WAIT, cmd, binding="mouse_right")
        self.until(lambda: "blocked" in panel.tools.logs.toPlainText())
        panel.stop()
        panel.worker.force_stop()
        self.until(lambda: not panel.busy)
        self.controls.assert_called_once_with("mouse_right")
        self.controls.return_value.release.assert_called_once_with(force=True)

    def test_keyboard_button_navigation_opens_read_only_example(self):
        panel = self.panel
        self.assertEqual(panel.pages.currentIndex(), 0)
        QTest.keyClick(panel.header.tabs.button(1), Qt.Key.Key_Return)
        self.assertTrue(panel.catalog.isVisible())
        QTest.keyClick(panel.catalog.example, Qt.Key.Key_Space)
        self.assertTrue(panel.catalog.in_preview)
        self.assertFalse(panel.busy)

    def test_compact_grade_values_and_long_labels_are_readable(self):
        panel = self.panel
        panel.phase = Phase.DONE
        panel.progress = Progress(19999, 140, .5, (19998, 0, 1, 0, 0), 19998, 1900000012, True)
        self.set_game()
        for width, height in ((760, 540), (880, 600), (1120, 732)):
            panel.resize(width, height)
            panel.refresh()
            self.pump()
            self.assertFalse(panel.viewport.horizontalScrollBar().isVisible())
            for field in panel.home.results.values:
                self.assertGreaterEqual(field.height() + 1, field.fontMetrics().height())
                self.assertGreaterEqual(field.width(), field.fontMetrics().horizontalAdvance(field.text()))
        cat = self.populate()
        name = "很长的标题" * 50
        cat.open_path(self.paths[0], name)
        self.pump()
        self.assertEqual(cat.preview.full_title, name)
        self.assertIn("…", cat.preview.title.text())
        self.assertTrue(cat.preview.check.isVisible())

    def test_sleeve_cache_tracks_size_and_dpi(self):
        cover = sleeve("scale", 32, 1.25)
        self.assertEqual(cover.width(), 40)
        self.assertEqual(cover.deviceIndependentSize().width(), 32)
        self.assertEqual(cover.cacheKey(), sleeve("scale", 32, 1.25).cacheKey())
        for other in (sleeve("other", 32, 1.25), sleeve("scale", 36, 1.25), sleeve("scale", 32, 2)):
            self.assertNotEqual(cover.cacheKey(), other.cacheKey())

    def test_setup_is_optional_and_remembers_only_dismissal(self):
        p = self.panel
        self.assertTrue(p.home.setup.isVisible())
        self.assertTrue(p.home.stage.primary.isEnabled())
        p.home.setup.skip.click()
        self.assertFalse(p.intro_file.exists())
        self.assertTrue(p.home.start.isVisible())
        self.dispose()
        self.panel = p = desktop.AutoplayApp(self.path, auto_scan=False)
        p.show()
        self.pump()
        self.assertTrue(p.home.setup.isVisible())
        p.home.setup.dismiss.click()
        self.assertEqual(json.loads(p.intro_file.read_text()), {"dismissed": True})
        self.dispose()
        self.panel = p = desktop.AutoplayApp(self.path, auto_scan=False)
        p.show()
        self.pump()
        self.assertTrue(p.home.start.isVisible())
        next(a for a in p.help_menu.actions() if a.text() == "游戏设置指引").trigger()
        self.assertTrue(p.guide.isVisible())
        self.assertIn("绝对位置", p.guide.reader.toPlainText())
        self.assertFalse(p.config.exists())

    def test_remedies_do_not_start_a_game_or_save_bindings(self):
        p = self.panel
        self.set_game()
        stage = p.home.stage
        with patch.object(p.worker, "run") as run:
            for reason, action in (("游戏已暂停", "wait"), ("游戏窗口不在前台", "wait"),
                                   ("无法只读连接游戏", "check"), ("所选谱面与本局不一致", "library"),
                                   ("未知错误", "help"), ("游戏已禁用鼠标吹奏", "space")):
                p.fail(reason)
                self.assertEqual(p.home.remedy.action, action)
                self.assertFalse(stage.primary.isVisible())
                self.assertTrue(stage.recover.isVisible())
                self.assertEqual(p.home.notice.reason.text(), reason)
            stage.recover.click()
            self.assertEqual(p.mode, "space")
            self.assertEqual(p.phase, Phase.IDLE)
            self.assertFalse(p.config.exists())
            p.fail("游戏版本与已验证的版本不符")
            with patch.object(p, "show_about") as about:
                stage.recover.click()
                about.assert_called_once_with(0)
            p.fail("请在游戏设置中关闭自动吹奏和反向吹奏。")
            stage.recover.click()
            self.assertIn("反向吹奏", p.guide.reader.toPlainText())
            p.guide.reject()
            stage.back.click()
            self.assertTrue(stage.primary.isVisible())
            run.assert_not_called()
        self.controls.assert_not_called()
        self.game.assert_not_called()

    def test_result_wait_is_explicit_and_countdown_ends_at_chart(self):
        self.set_game()
        p = self.panel
        p.progress = FINISHED
        p.finished(Job.PLAY, 0, False)
        stage = p.home.stage
        self.assertTrue(stage.wait.isChecked())
        self.assertEqual(stage.primary.text(), "等待重试")
        self.game.assert_not_called()
        with patch.object(p.worker, "run", side_effect=lambda *a, **kw: setattr(p.worker, "job", Job.WAIT)) as run:
            try:
                stage.primary.click()
                self.assertEqual(run.call_args.args[0], Job.WAIT)
                self.assertEqual(run.call_args.args[1][-3:], ["--wait-for-game", "--timeout", "120"])
                self.assertTrue(p.wait_timer.isActive())
                self.assertIn("约", p.home.notice.title.text())
                p.snapshot(Progress(7, 120, 1.25))
                self.assertFalse(p.wait_timer.isActive())
                self.assertNotIn("约", p.home.notice.title.text())
            finally:
                p.worker.job = None

    def test_scan_messages_persist_until_next_scan(self):
        p = self.panel
        cat = p.catalog
        p.navigate(1)
        for status, title in (("missing", "游戏安装"), ("empty", "自定义曲目"), ("offline", "目录不可用")):
            p.scan_line("@slidepilot/library " + status)
            p.index_finished(Job.SCAN, int(status == "offline"), False)
            p.refresh()
            self.assertIn(title, cat.empty_title.text())
        self.populate()
        p.scan_arguments()
        p.index_finished(Job.SCAN, 1, False)
        p.navigate(0)
        p.navigate(1)
        p.refresh()
        self.assertIn("已保留原曲库", cat.message.text())
        self.assertTrue(p.home.stage.primary.isEnabled())
        cat.search.setText("not found")
        self.assertIn("没有符合条件", cat.empty_title.text())
        cat.empty_action.click()
        self.assertEqual(len(cat.model.rows), 14)
        cat.finish_scan("offline", 0, False)
        self.assertIn("部分目录离线", cat.message.text())
        cat.finish_scan("ok", 0, False)
        self.assertNotIn("离线", cat.message.text())

    def test_compact_task_footer_keeps_actions_in_view(self):
        p = self.panel
        p.awaiting_launch = True
        p.phase = Phase.LAUNCHING
        p.refresh()
        try:
            for size in ((760, 480), (800, 510), (960, 540)):
                p.resize(*size)
                for page in (0, 1, 2):
                    p.navigate(page)
                    self.pump()
                    self.assertTrue(p.footer.cancel.isVisible())
                    self.assertEqual(p.viewport.verticalScrollBar().maximum(), 0, (size, page))
        finally:
            p.awaiting_launch = False

    def test_cycle_blow_key_and_return_to_modes_after_result(self):
        self.set_game()
        p = self.panel
        s = p.home.stage
        with patch.object(p.worker, "run") as run:
            s.next.click()
            self.assertEqual(p.mode, "mouse_left")
            s.prev.click()
            self.assertEqual(p.mode, p.saved)
            s.prev.click()
            self.assertEqual(p.mode, "mouse_right")
            s.next.click()
            s.wait.click()
            self.assertEqual(s.primary.text(), "开始等待")
            s.auto.click()
            self.assertEqual(s.primary.text(), "开始")
            p.progress = FINISHED
            p.finished(Job.PLAY, 0, False)
            self.assertTrue(s.reset.isVisible())
            s.reset.click()
            self.assertTrue(s.auto.isChecked())
            self.assertFalse(p.home.results.isVisible())
            self.assertEqual(p.phase, Phase.IDLE)
            run.assert_not_called()
        self.assertFalse(p.config.exists())
        self.game.assert_not_called()

    def test_switching_modes_after_cancel_and_checking_another_song(self):
        self.set_game()
        p = self.panel
        stage = p.home.stage
        p.finished(Job.PLAY, 130, True)
        stage.auto.click()
        stage.wait.click()
        self.assertIn("手动点击", stage.caption.text())
        self.assertNotIn("按回车", stage.caption.text())
        p.progress = FINISHED
        p.finished(Job.PLAY, 0, False)
        self.assertEqual(p.phase, Phase.DONE)
        cat = self.populate()
        cat.open_current()
        cat.preview.check.click()
        self.assertEqual(p.phase, Phase.IDLE)
        self.assertTrue(stage.auto.isChecked())
        self.assertTrue(stage.pinned.isVisible())
        self.assertFalse(p.home.results.isVisible())
        stage.wait.click()
        self.assertEqual(stage.primary.text(), "开始等待")
        self.assertIn("核对谱面", stage.caption.text())
        self.assertFalse(p.busy)
        self.game.assert_not_called()

    def test_binding_menu_tracks_tool_selection_without_starting(self):
        p = self.panel
        stage = p.home.stage
        self.set_game()
        actions = p.binding_menu.actions()
        modes = p.tools.mode
        mouse = modes.findData("mouse_right")
        self.assertGreater(mouse, 0)
        with patch.object(p.worker, "run") as run:
            actions[mouse].trigger()
            actions[mouse].trigger()
            self.assertEqual(p.mode, "mouse_right")
            self.assertTrue(actions[mouse].isChecked())
            self.assertIn("鼠标右键", stage.binding.text())
            modes.setCurrentIndex(0)
            self.assertEqual(p.mode, p.saved)
            self.assertTrue(actions[0].isChecked())
            self.assertFalse(actions[mouse].isChecked())
            self.assertFalse(p.config.exists())
            run.assert_not_called()
        self.game.assert_not_called()

    def test_console_shortcuts_and_library_keyboard_route(self):
        p = self.panel
        p.home.setup.skip.click()
        p.home.start.sample.click()
        cat = p.catalog
        self.assertTrue(cat.in_preview)
        self.assertTrue(cat.preview.check.isHidden())
        p.navigate(0)
        QTest.keyClick(p, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.pump()
        self.assertFalse(cat.in_preview)
        self.populate()
        cat.search.setFocus()
        cat.search.setText("Tune 07")
        QTest.keyClick(cat.search, Qt.Key.Key_Down)
        self.pump()
        self.assertTrue(cat.table.hasFocus())
        QTest.keyClick(cat.table, Qt.Key.Key_Return)
        self.pump()
        self.assertTrue(cat.in_preview)
        self.assertEqual(cat.preview_path, self.paths[7].resolve())
        self.assertFalse(p.expected_path)
        self.assertFalse(p.busy)
        p.navigate(0)
        with patch.object(cat, "choose") as choose:
            p.home.start.local.click()
            choose.assert_called_once()
        p.navigate(0)
        with patch.object(p.worker, "run") as run:
            p.home.start.doctor.click()
            self.assertEqual(run.call_args.args[0], Job.CHECK)
        self.game.assert_not_called()

    def test_label_uses_measured_time_or_completed_grades(self):
        stage = self.panel.home.stage
        self.assertFalse(self.panel.paper.isNull())
        self.assertIsNone(stage.dial)
        report = replace(FINISHED, position=31, last=85, complete=False)
        stage.set_transport(Phase.PLAYING, report)
        self.assertEqual(stage.dial, ("0:31.0", "曲内时间", 31 / 85, False))
        stage.set_transport(Phase.PLAYING, replace(report, last=None))
        self.assertIsNone(stage.dial)
        stage.set_transport(Phase.DONE, FINISHED)
        self.assertEqual(stage.dial, ("100%", "完美率", None, True))
        stage.set_transport(Phase.DONE, replace(FINISHED, grades=(6, 0, 1, 0, 0)))
        self.assertEqual(stage.dial[0], "85.71%")
        stage.set_transport(Phase.CANCELLED, None)
        self.assertIsNone(stage.dial)

    def test_large_clocks_fit_even_after_shrinking_an_open_session(self):
        p = self.panel
        p.phase = Phase.PLAYING
        p.progress = Progress(20000, 2999.99, 3.25, position=79999.95, last=86400)
        p.refresh()
        for width in (1440, 967, 760):
            p.resize(width, 662)
            self.pump()
            caption = p.home.stage.caption
            self.assertGreaterEqual(caption.width(), max(caption.fontMetrics().horizontalAdvance(v)
                                                         for v in caption.text().splitlines()))
            self.assertEqual(p.viewport.horizontalScrollBar().maximum(), 0)

    def test_loaded_library_with_task_bar_does_not_scroll_outer_window(self):
        p = self.panel
        cat = self.populate()
        p.resize(760, 480)
        cat.open_sample()
        p.worker.job = Job.WAIT
        try:
            p.phase = Phase.WAITING
            p.refresh()
            for page in (cat.preview, cat.table, p.tools):
                if page is cat.table:
                    cat.back()
                elif page is p.tools:
                    p.navigate(2)
                self.pump()
                self.assertTrue(page.isVisible())
                self.assertTrue(p.footer.cancel.isVisible())
                self.assertEqual(p.viewport.verticalScrollBar().maximum(), 0)
                self.assertEqual(p.viewport.horizontalScrollBar().maximum(), 0)
        finally:
            p.worker.job = None

    def test_stage_only_displays_measured_time(self):
        stage = self.panel.home.stage
        progress = replace(FINISHED, position=4, last=16, complete=False)
        stage.set_transport(Phase.PLAYING, progress)
        stage.grab()
        self.assertEqual(stage.position, .25)
        key = self.panel.paper.cacheKey()
        stage.set_transport(Phase.PLAYING, replace(progress, position=20))
        stage.grab()
        self.assertEqual(stage.position, 1)
        self.assertEqual(self.panel.paper.cacheKey(), key)
        for phase, report in ((Phase.PLAYING, replace(progress, last=None)), (Phase.DONE, FINISHED),
                              (Phase.PLAYING, None), (Phase.IDLE, None)):
            stage.set_transport(phase, report)
            self.assertIsNone(stage.position)

    def test_inspect_preview_note_without_repainting_layer(self):
        self.panel.navigate(1)
        self.panel.catalog.open_sample()
        self.pump()
        roll = self.panel.catalog.preview.roll
        roll.grab()
        note, _, left, right = roll.note_boxes[1]
        key = roll.layer.cacheKey()
        QTest.mouseMove(roll, QPoint(round((left + right) / 2), round(roll.y(note.pitch_start))))
        self.pump()
        self.assertIsNotNone(roll.hover_note)
        self.assertEqual(roll.hover_note[2], note)
        roll.grab()
        self.assertEqual(roll.layer.cacheKey(), key)
        roll.zoom(0)
        self.assertIsNone(roll.hover_note)

    def test_reuse_preview_only_until_the_view_changes(self):
        cat = self.populate()
        cat.example.click()
        self.pump()
        roll = cat.preview.roll
        roll.grab()
        cache = roll.layer.cacheKey()
        roll.cursor_at = 151
        roll.grab()
        self.assertEqual(roll.layer.cacheKey(), cache)
        roll.zoom(0)
        roll.grab()
        self.assertNotEqual(roll.layer.cacheKey(), cache)
        self.assertLess(len(roll.note_boxes), 9)

    def test_only_offline_tools_in_self_check_and_compatibility_check(self):
        panel = self.panel
        panel.navigate(2)
        with patch.object(panel.worker, "run") as run:
            panel.tools.doctor.click()
            self.assertEqual(run.call_args.args[0], Job.CHECK)
            self.assertIn("doctor", run.call_args.args[1])
            panel.tools.tests.click()
            self.assertEqual(run.call_args.args[0], Job.TEST)
            self.assertIn("tests.test_live_player", run.call_args.args[1])
            self.assertNotIn("tests.test_desktop", run.call_args.args[1])
        self.game.assert_not_called()

    def test_stopping_other_tasks_does_not_clear_last_completed_score(self):
        panel = self.panel
        panel.progress = FINISHED
        panel.phase = Phase.DONE
        panel.refresh()
        panel.worker.run(Job.TEST, ["-c", "import time;time.sleep(10)"])
        self.until(lambda: panel.worker.process.state().name == "Running")
        panel.stop()
        self.until(lambda: not panel.busy)
        self.assertEqual(panel.progress, FINISHED)
        self.assertEqual(panel.phase, Phase.DONE)
        self.controls.assert_not_called()


if __name__ == "__main__":
    unittest.main()
