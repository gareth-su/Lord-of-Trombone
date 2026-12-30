"""Render only the empty console and bundled scale. No screenshots of the desktop or local data."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def render(folder: Path) -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_SCALE_FACTOR"] = "1"
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "src"))
    from lord_of_trombone import app as desktop
    from tests.test_desktop import offscreen_app

    app = offscreen_app()
    folder.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp, patch.object(desktop, "game_window", return_value=None):
        panel = desktop.AutoplayApp(Path(tmp), auto_scan=False)
        panel.motion.set_enabled(False)
        panel.resize(1120, 766)
        panel.show()
        try:
            for name in ("console", "preview"):
                if name == "preview":
                    panel.navigate(1)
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
