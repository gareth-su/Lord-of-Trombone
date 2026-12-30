"""Windowed Windows entry point. Dispatch the bundled worker before importing Qt."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def run_tests(names) -> int:
    import unittest

    tests = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TextTestRunner(verbosity=0).run(tests)
    return int(not result.wasSuccessful() or not result.testsRun or bool(result.skipped))


def worker(args: list[str]) -> int:
    if os.environ.pop("SLIDEPILOT_WORKER", None) != "1" or not args:
        return 2
    if args == ["--self-test"]:
        from lord_of_trombone.app import TESTS

        return run_tests(TESTS)
    if args[0] == "list" and os.environ.get("SLIDEPILOT_OFFLINE_CHECK") == "1":
        from unittest.mock import patch

        from lord_of_trombone.core import cli as helper

        # Exercise the real directory resolver against the isolated fixture and
        # explicitly chosen test directories, never the operator's Steam library.
        with patch.object(helper, "find_steam_roots", return_value=[]):
            return helper.main([*args, "--root", str(Path("examples").resolve())])
    if args == ["--check-performance"]:
        from tests.test_live_player import exercise_panel_player

        exercise_panel_player()
        return 0
    if args == ["--check-pipe"]:
        print("waiting", flush=True)
        if os.read(0, 1):
            return 1
        print("pipe closed")
        return 0
    if args[0] not in ("launch", "list", "doctor", "follow", "play"):
        return 2
    if args[0] == "launch":
        # The game must not inherit the frozen interpreter's DLL search path.
        import ctypes

        from lord_of_trombone.resources import ROOT

        if not ctypes.windll.kernel32.SetDllDirectoryW(None):
            raise OSError("Unable to restore Windows DLL search path")
        os.environ["PATH"] = os.pathsep.join(
            p for p in os.get_exec_path() if not Path(p).is_relative_to(ROOT)
        )
        for key in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
            os.environ.pop(key, None)

    from lord_of_trombone.core import cli as helper

    return helper.main(args)


def main() -> int:
    args = sys.argv[1:]
    if not args or not getattr(sys, "frozen", False):
        try:
            from lord_of_trombone.app import main as gui
        except ImportError as exc:
            if getattr(sys, "frozen", False) or not (exc.name or "").startswith(("PySide6", "shiboken6")):
                raise
            print("无法加载桌面组件。请先运行 scripts/setup_app.bat，命令行仍可独立使用。", file=sys.stderr)
            return 1
        return gui()
    # Windowed processes have streams only when started with redirected pipes.
    if sys.stdout is None or sys.stderr is None:
        return 2
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    try:
        if args[0] == "--worker":
            if sys.stdin is None:
                return 2
            return worker(args[1:])
        if args == ["--check-package"]:
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            os.environ["SLIDEPILOT_OFFLINE_CHECK"] = "1"
            checks = (
                "profile_survives_moving_the_application",
                "picker_prioritizes_recent_custom_workshop_and_documents",
                "locations_dialog_checks_paths_and_restore_automatic",
                "path_report_in_child_is_private_and_extra_songs_can_be_unlinked",
                "tabs_share_header_geometry_even_during_a_task",
                "title_bar_resize_restore_and_close",
                "motion_stops_on_request_and_during_play",
                "first_launch_offers_steam_and_no_system_or_private_files",
                "local_help_has_chapters_no_links_and_usable_fallback",
                "about_menu_license_and_private_cache",
                "github_update_flow_is_opt_in_and_requires_restart_click",
                "optional_startup_check_only_announces",
                "example_and_broken_file_never_arm_input_or_write_an_index",
                "zoom_and_pan_keyboard_and_click",
                "sleeve_cache_tracks_size_and_dpi",
                "setup_is_optional_and_remembers_only_dismissal",
                "remedies_do_not_start_a_game_or_save_bindings",
                "result_wait_is_explicit_and_countdown_ends_at_chart",
                "scan_messages_persist_until_next_scan",
                "compact_task_footer_keeps_actions_in_view",
                "binding_menu_tracks_tool_selection_without_starting",
                "cycle_blow_key_and_return_to_modes_after_result",
                "switching_modes_after_cancel_and_checking_another_song",
                "starting_the_game_retains_mode_without_starting_a_round",
                "console_shortcuts_and_library_keyboard_route",
                "label_uses_measured_time_or_completed_grades",
                "loaded_library_with_task_bar_does_not_scroll_outer_window",
                "stage_only_displays_measured_time",
                "inspect_preview_note_without_repainting_layer",
                "panel_self_check_runs_offline_in_a_child",
                "packaged_scan_uses_private_index",
                "automatic_first_launch_and_cached_restart",
                "close_during_startup_scan_does_not_restart_it",
                "running_background_check_yields_to_play_then_resumes",
                "real_dry_run_worker_finishes_without_input_or_configuration",
                "checked_play_to_grades_and_miss_log_with_a_real_child",
                "cancel_and_closing_send_eof_to_own_worker",
            )
            return run_tests(["tests.test_desktop.DesktopTests.test_" + name for name in checks])
        return 2
    except Exception:
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
