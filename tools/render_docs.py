"""Render the console, library and chart viewer offscreen with isolated practice charts."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def practice_library(folder: Path, index: Path) -> None:
    """Derive exercises from the bundled scale and let the real indexer measure them."""
    from lord_of_trombone.core import cli

    scale = json.loads((ROOT / "examples/simple_scale.tmb").read_text(encoding="utf-8"))
    notes = scale["notes"]
    exercises = (
        ("上行音阶与滑音", "glissando", notes, 120),
        ("八度跳进", "octaves", [notes[0], notes[7]] * 8, 96),
        ("分解和弦", "arpeggio", [notes[i] for i in (0, 2, 4, 7, 4, 2)] * 4, 108),
        ("下行音阶", "descending", notes[7::-1], 80),
        ("三度模进", "thirds", [notes[i + step] for i in range(6) for step in (0, 2)] * 2, 128),
    )
    entries = []
    for title, ref, phrase, tempo in exercises:
        chart = dict(scale, name=title, trackRef=ref, author="练习曲集", tempo=tempo, endpoint=len(phrase) + 2,
                     notes=[[beat, *note[1:]] for beat, note in enumerate(phrase)])
        path = folder / f"{ref}.tmb"
        path.write_text(json.dumps(chart, ensure_ascii=False), encoding="utf-8")
        entries.append(cli.read_chart_entry(path, "custom"))
    cli.write_chart_index(index, entries)


def render(folder: Path) -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_SCALE_FACTOR"] = "1"
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "src"))
    from lord_of_trombone import app as desktop
    from tests.test_desktop import offscreen_app

    app = offscreen_app()
    folder.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp, patch.object(desktop, "game_window", return_value=1):
        panel = desktop.AutoplayApp(Path(tmp), auto_scan=False)
        panel.motion.set_enabled(False)
        panel.resize(1120, 766)
        panel.show()
        try:
            panel.home.setup.skip.click()
            for name in ("console", "library", "preview"):
                if name == "library":
                    practice_library(Path(tmp), panel.index)
                    panel.catalog.reload()
                    panel.navigate(1)
                    if not panel.catalog.model.rows:
                        raise RuntimeError("Could not load the practice library")
                elif name == "preview":
                    panel.catalog.open_sample()
                    if not panel.catalog.in_preview:
                        raise RuntimeError("Could not load the bundled scale")
                for _ in range(3):
                    app.processEvents()
                path = folder / f"{name}.png"
                if not panel.grab().save(str(path)):
                    raise OSError(f"Failed to write {path}")
                print(path)
        finally:
            panel.close()


if __name__ == "__main__":
    render(Path(sys.argv[1]) if len(sys.argv) == 2 else ROOT / "docs" / "images")
