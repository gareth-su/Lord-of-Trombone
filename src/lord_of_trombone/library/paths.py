"""Local directory preferences and the desktop scanner's private path report."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

KEYS = ("steam", "game", "custom", "workshop")
ENV = "TROMBONE_PANEL_DIRECTORIES"
PREFIX = "@slidepilot/directories "
# The CLI still works without any desktop profile or Qt dependency.
CURRENT: ContextVar[dict[str, str] | None] = ContextVar("panel_locations", default=None)


def preferences(raw: str) -> dict[str, str]:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: value for key, value in data.items()
            if key in (*KEYS, "last_open") and valid_path(value)}


def valid_path(value) -> bool:
    if not isinstance(value, str) or not value or "\0" in value:
        return False
    try:
        value.encode("utf-8")
        return Path(value).is_absolute()
    except (ValueError, OSError):
        return False


def existing(key: str, raw: str | None) -> Path | None:
    """Only use installations with the expected files. Never treat a volume as a song folder."""
    if not valid_path(raw):
        return None
    try:
        path = Path(raw).resolve()
        if not path.is_dir():
            return None
        if key == "game":
            managed = path / "TromboneChamp_Data" / "Managed"
            if not ((path / "TromboneChamp.exe").is_file() and (managed / "Assembly-CSharp.dll").is_file()):
                return None
        if key == "steam" and not (path / "steamapps").is_dir():
            return None
        if key in ("custom", "workshop") and path == path.parent:
            return None
        return path
    except (OSError, ValueError, RuntimeError):
        return None


def read_worker():
    raw = os.environ.pop(ENV, None)
    return preferences(raw) if raw is not None else None


@contextmanager
def selected(overrides):
    token = CURRENT.set(overrides)
    try:
        yield
    finally:
        CURRENT.reset(token)


def chosen(key: str) -> Path | None:
    return existing(key, (CURRENT.get() or {}).get(key))


def report(steam: list[Path], game: Path | None, roots: list[tuple[Path, str]]) -> None:
    """Emit only to a desktop scan, before walking charts. Never sent to the visible log."""
    if CURRENT.get() is None:
        return
    result = {key: [] for key in KEYS}
    result["steam"] = [str(p) for p in steam if existing("steam", str(p))]
    if game and existing("game", str(game)):
        result["game"].append(str(game))
    for path, source in roots:
        kind = source.removeprefix("selected_")
        if kind in ("custom", "custom_collection", "workshop"):
            result["workshop" if kind == "workshop" else "custom"].append(str(path))
    for key in ("custom", "workshop"):
        preferred = chosen(key)
        if preferred:
            result[key].sort(key=lambda item: Path(item) != preferred)
    print(PREFIX + json.dumps(result, ensure_ascii=False), flush=True)


def parse_report(raw: str) -> dict[str, list[str]] | None:
    try:
        report = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(report, dict) or set(report) != set(KEYS):
        return None
    if any(not isinstance(paths, list) or not all(map(valid_path, paths)) for paths in report.values()):
        return None
    return report


def keep_cached(entry: dict) -> bool:
    """Retain unavailable extra drives, but forget entries after the user unlinks a folder."""
    source = entry.get("source", "")
    if not source.startswith("selected_"):
        return True
    key = source.removeprefix("selected_")
    selected = (CURRENT.get() or {}).get(key)
    return bool(selected and Path(entry["path"]).is_relative_to(selected))
