"""Project assets live at the checkout root or the PyInstaller extraction root."""

import sys
from pathlib import Path

ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
