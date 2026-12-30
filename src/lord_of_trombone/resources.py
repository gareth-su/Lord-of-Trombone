"""Project assets live at the checkout root or the PyInstaller extraction root."""

import sys
from pathlib import Path


def resource_root() -> Path:
    # PyInstaller may pass a Windows 8.3 alias. Match resolved chart paths.
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parents[2]


ROOT = resource_root()
