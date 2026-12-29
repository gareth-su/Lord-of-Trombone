"""Exercise an extracted source archive, never the operator's local configuration."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from release import NAME, build

SUITE = """
import sys
import unittest
suite = unittest.defaultTestLoader.discover('.', 'test_*.py')
result = unittest.TextTestRunner().run(suite)
if not result.testsRun or not result.wasSuccessful():
    sys.exit(1)
if result.skipped and sys.argv[1] == 'full':
    print(result.skipped, file=sys.stderr)
    sys.exit('Full verification requires all tests to run.')
"""


def check(full=False):
    env = {key: value for key, value in os.environ.items()
           if key not in ("TROMBONE_PANEL_CONTROL", "SLIDEPILOT_EVENTS", "PYTHONPATH", "PYTHONHOME")}
    env.update(QT_QPA_PLATFORM="offscreen", SLIDEPILOT_NO_PAUSE="1", SLIDEPILOT_PYTHON=sys.executable,
               PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    with tempfile.TemporaryDirectory(prefix="Lord of Trombone ") as tmp:
        folder = Path(tmp) / "干净 副本"
        archive = build(folder)
        with ZipFile(archive) as package:
            package.extractall(folder)
        root = folder / NAME

        def run(*args: str):
            subprocess.run(args, cwd=root, env=env, check=True, timeout=120)

        run(sys.executable, "-c", SUITE, "full" if full else "core")
        run(sys.executable, "trombone_autoplay.py", "preview", "examples/simple_scale.tmb", "--limit", "1")
        run(sys.executable, "trombone_chart_pipeline.py", "generate", "--help")
        if os.name == "nt":
            run(sys.executable, "trombone_autoplay.py", "follow", "--dry-run")
            run(sys.executable, "trombone_autoplay.py", "play", "examples/simple_scale.tmb", "--auto-sync", "--dry-run")
            run("cmd.exe", "/d", "/c", "preview_example.bat")
            if full:
                run("cmd.exe", "/d", "/c", "launch_app.bat", "--check")
        for file in ("config.json", "charts_index.json", "排查报告.txt"):
            if (root / file).exists():
                raise RuntimeError(f"A read-only test wrote {file}")
        print("Clean source checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Fail on skipped optional tests")
    check(parser.parse_args().full)
