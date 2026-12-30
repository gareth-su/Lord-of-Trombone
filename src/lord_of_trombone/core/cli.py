#!/usr/bin/env python3
"""External autoplay helper for Trombone Champ.

The live player follows a local custom chart using the game's read-only clock.
It sends normal Windows input without modifying the game.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Sequence

from lord_of_trombone.library import paths as locations

if os.name == "nt":
    import ctypes
else:
    ctypes = None


APP_NAME = "Lord of Trombone"
APP_SLUG = APP_NAME.replace(" ", "-")
APP_VERSION = "0.11.1"
PITCH_UNITS_PER_SEMITONE = 13.75
TROMBONE_CHAMP_APP_ID = "1059990"
DEFAULT_CONFIG = "config.json"
DEFAULT_INPUT_MODE = "space"
VK_ESCAPE = 0x1B
_panel_stopped = threading.Event()
VK_SPACE = 0x20
MAX_CHART_SECONDS = 1e12


class AutoplayError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChartEntry:
    path: Path
    title: str
    artist: str = ""
    source: str = ""
    track_ref: str = ""
    notes: int = 0
    duration_s: float = 0.0
    supported: bool = True
    error: str = ""
    fingerprint: str = ""


@dataclass(frozen=True)
class Note:
    start: float
    duration: float
    pitch_start: float
    pitch_end: float
    source: str = ""

    @property
    def end(self) -> float:
        return self.start + self.duration


class WindowsInput:
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010
    KEYEVENTF_KEYUP = 0x0002

    def __init__(self, input_mode: str = DEFAULT_INPUT_MODE) -> None:
        require_windows()
        self.user32 = ctypes.windll.user32  # type: ignore[union-attr]
        self.input_mode = input_mode
        self._pressed = False

    def set_cursor_pos(self, x: int, y: int) -> None:
        if not self.user32.SetCursorPos(int(x), int(y)):
            raise AutoplayError("无法移动鼠标，演奏已停止。")

    def is_key_down(self, vk: int) -> bool:
        if vk == VK_ESCAPE and _panel_stopped.is_set():
            return True
        return bool(self.user32.GetAsyncKeyState(int(vk)) & 0x8000)

    def tap_key(self, vk: int, hold_seconds: float = 0.04) -> float:
        pressed_at = time.perf_counter()
        self.user32.keybd_event(int(vk), 0, 0, 0)
        try:
            time.sleep(max(0.0, hold_seconds))
        finally:
            self.user32.keybd_event(int(vk), 0, self.KEYEVENTF_KEYUP, 0)
        return pressed_at

    def press(self) -> None:
        if self._pressed:
            return
        if self.input_mode == "mouse_left":
            self.user32.mouse_event(self.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        elif self.input_mode == "mouse_right":
            self.user32.mouse_event(self.MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
        elif self.input_mode == "space":
            self.user32.keybd_event(VK_SPACE, 0, 0, 0)
        else:
            raise AutoplayError(f"Unsupported input mode: {self.input_mode}")
        self._pressed = True

    def release(self, *, force: bool = False) -> None:
        if not (self._pressed or force):
            return
        if self.input_mode == "mouse_left":
            self.user32.mouse_event(self.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif self.input_mode == "mouse_right":
            self.user32.mouse_event(self.MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        elif self.input_mode == "space":
            self.user32.keybd_event(VK_SPACE, 0, self.KEYEVENTF_KEYUP, 0)
        self._pressed = False


def require_windows() -> None:
    if os.name != "nt" or ctypes is None:
        raise AutoplayError("This script sends Windows input and must run on Windows.")


def write_json(path: Path, data: Any) -> None:
    """Never truncate a working profile or index on a failed update."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            tmp = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        if _panel_stopped.is_set():
            raise KeyboardInterrupt
        tmp.replace(path)
    except (OSError, ValueError, TypeError) as exc:
        raise AutoplayError(f"无法保存 {path.name}，请检查参数、文件权限与可用空间。") from exc
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def parse_vdf(text: str) -> dict[str, Any]:
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[{}]', text)
    index = 0

    def parse_object(depth=0) -> dict[str, Any]:
        nonlocal index
        if depth > 64:
            raise AutoplayError("Invalid VDF: too many nested objects.")
        result: dict[str, Any] = {}
        while index < len(tokens):
            token = tokens[index]
            index += 1
            if token == "}":
                if not depth:
                    raise AutoplayError("Invalid VDF: unexpected object end.")
                return result
            if token == "{":
                raise AutoplayError("Invalid VDF: unexpected object start.")
            key = decode_vdf_string(token)
            if index >= len(tokens):
                raise AutoplayError("Invalid VDF: key without value.")
            value_token = tokens[index]
            index += 1
            if value_token == "{":
                result[key] = parse_object(depth + 1)
            elif value_token == "}":
                raise AutoplayError("Invalid VDF: unexpected object end.")
            else:
                result[key] = decode_vdf_string(value_token)
        if depth:
            raise AutoplayError("Invalid VDF: incomplete object.")
        return result

    parsed = parse_object()
    if index != len(tokens):
        raise AutoplayError("Invalid VDF: trailing tokens.")
    return parsed


def decode_vdf_string(token: str) -> str:
    if not (token.startswith('"') and token.endswith('"')):
        return token
    # Steam writes UTF-8 names with escaped Windows separators.
    return re.sub(r'\\(["\\])', r'\1', token[1:-1])


def find_steam_roots() -> list[Path]:
    candidates: list[Path] = []
    if preferred := locations.chosen("steam"):
        candidates.append(preferred)
    env_path = os.environ.get("STEAM_DIR")
    if env_path:
        candidates.append(Path(env_path))

    if os.name == "nt":
        try:
            import winreg

            registry_locations = [
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            ]
            for hive, subkey, value_name in registry_locations:
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        value, _ = winreg.QueryValueEx(key, value_name)
                        candidates.append(Path(str(value)))
                except OSError:
                    pass
        except ImportError:
            pass

    candidates.extend(
        [
            Path(r"C:\Program Files (x86)\Steam"),
            Path(r"C:\Program Files\Steam"),
            Path.home() / "Steam",
        ]
    )
    return unique_existing_paths(candidates)


def unique_existing_paths(paths: Iterable[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key in seen or not resolved.exists():
            continue
        seen.add(key)
        result.append(resolved)
    return result


def steam_libraries() -> list[Path]:
    roots = find_steam_roots()
    libraries: list[Path] = list(roots)
    for root in roots:
        library_file = root / "steamapps" / "libraryfolders.vdf"
        if not library_file.exists():
            continue
        try:
            data = parse_vdf(library_file.read_text(encoding="utf-8", errors="replace"))
        except (AutoplayError, OSError):
            continue
        folders = data.get("libraryfolders", {})
        if not isinstance(folders, dict):
            continue
        for value in folders.values():
            if isinstance(value, dict) and value.get("path"):
                libraries.append(Path(str(value["path"])))
    return unique_existing_paths(libraries)


def find_trombone_install() -> Path | None:
    if preferred := locations.chosen("game"):
        return preferred
    for library in steam_libraries():
        manifest = library / "steamapps" / f"appmanifest_{TROMBONE_CHAMP_APP_ID}.acf"
        if not manifest.exists():
            continue
        try:
            data = parse_vdf(manifest.read_text(encoding="utf-8", errors="replace"))
        except (AutoplayError, OSError):
            continue
        app_state = data.get("AppState", {})
        if not isinstance(app_state, dict):
            continue
        install_dir = app_state.get("installdir", "TromboneChamp")
        if (not isinstance(install_dir, str) or not install_dir.strip(" .")
                or re.search(r'[\\/:\x00-\x1f]', install_dir)):
            continue
        candidate = library / "steamapps" / "common" / install_dir
        if candidate.is_dir():
            if locations.CURRENT.get() is not None and not locations.existing("game", str(candidate)):
                continue
            return candidate.resolve()
    return None


def candidate_chart_roots(extra_roots: Sequence[str] | None = None, *,
                          notify_panel: bool = True) -> list[tuple[Path, str]]:
    roots: list[tuple[Path, str]] = []
    install = find_trombone_install()
    if install:
        roots.extend(
            [
                (
                    install
                    / "TromboneChamp_Data"
                    / "StreamingAssets"
                    / "custom_track_collections",
                    "custom_collection",
                ),
                (install / "CustomSongs", "custom"),
                (install / "BepInEx" / "plugins" / "TrombLoader" / "CustomSongs", "custom"),
                (install / "BepInEx" / "plugins" / "CustomSongs", "custom"),
            ]
        )

    for library in steam_libraries():
        workshop = library / "steamapps" / "workshop" / "content" / TROMBONE_CHAMP_APP_ID
        if workshop.exists():
            roots.append((workshop, "workshop"))

    for key in ("custom", "workshop"):
        if path := locations.chosen(key):
            roots.append((path, "selected_" + key))

    for raw in extra_roots or []:
        roots.append((Path(raw), "manual"))

    seen: set[str] = set()
    result: list[tuple[Path, str]] = []
    for path, source in roots:
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key in seen or not resolved.is_dir():
            continue
        seen.add(key)
        result.append((resolved, source))
    if notify_panel and locations.CURRENT.get() is not None:
        locations.report(find_steam_roots(), install, result)
    return result


def source_priority(source: str) -> int:
    source = source.removeprefix("selected_")
    return {
        "custom_collection": 0,
        "custom": 1,
        "manual": 2,
        "workshop": 3,
    }.get(source, 9)


def cached_chart(item: dict[str, Any]) -> ChartEntry:
    return ChartEntry(
        path=Path(item["path"]), title=item.get("title", ""), artist=item.get("artist", ""),
        source=item.get("source", ""), track_ref=item.get("track_ref", ""), notes=item.get("notes", 0),
        duration_s=item.get("duration_s", 0), supported=item.get("supported", True),
        error=item.get("error", ""), fingerprint=item.get("fingerprint", ""),
    )


def discover_charts(roots: Sequence[tuple[Path, str]], previous: Sequence[dict[str, Any]]) -> list[ChartEntry]:
    cache = {Path(item["path"]): item for item in previous}
    entries: list[ChartEntry] = []
    seen: set[Path] = set()

    def failed(error):
        raise error

    for root, source in roots:
        for folder, _, files in os.walk(root, onerror=failed):
            if _panel_stopped.is_set():
                raise KeyboardInterrupt
            for name in files:
                if not name.lower().endswith(".tmb"):
                    continue
                if _panel_stopped.is_set():
                    raise KeyboardInterrupt
                path = Path(folder) / name
                if path in seen:
                    continue
                seen.add(path)
                info = path.stat()
                fingerprint = f"{info.st_size}:{info.st_mtime_ns}"
                old = cache.get(path)
                if (old and old.get("source") == source and old.get("fingerprint") == fingerprint
                        and old.get("supported") and old.get("path") == str(path)):
                    entries.append(cached_chart(old))
                else:
                    entries.append(replace(read_chart_entry(path, source), fingerprint=fingerprint))

    # A missing root is not proof that its files were deleted. Only discard
    # missing files under roots actually walked during this refresh.
    if roots:
        entries.extend(cached_chart(item) for path, item in cache.items()
                       if path.is_absolute() and path not in seen
                       and not any(path.is_relative_to(root) for root, _ in roots))
    entries.sort(
        key=lambda item: (
            source_priority(item.source),
            item.title.lower(),
            item.artist.lower(),
            str(item.path).lower(),
        )
    )
    return entries


def read_chart_entry(path: Path, source: str) -> ChartEntry:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        meta = data if isinstance(data, dict) else {}
        title = str(meta.get("name") or meta.get("shortName") or path.parent.name)
        artist = str(meta.get("author") or meta.get("artist") or meta.get("charter") or "")
        track_ref = str(meta.get("trackRef") or path.parent.name)
        # JSON escapes can introduce unpaired surrogates that cannot be saved as UTF-8.
        for field in (title, artist, track_ref):
            field.encode("utf-8")
        notes = notes_from_tmb(data)
        duration = max(note.end for note in notes)
        return ChartEntry(
            path=path.resolve(),
            title=title,
            artist=artist,
            source=source,
            track_ref=track_ref,
            notes=len(notes),
            duration_s=duration,
        )
    except OSError:
        # A transient I/O error must not turn a good cached row into an invalid chart.
        raise
    except Exception as exc:
        return ChartEntry(
            path=path.resolve(),
            title=path.parent.name,
            source=source,
            supported=False,
            error=str(exc).encode("utf-8", "replace").decode("utf-8"),
        )


def chart_index_path() -> Path:
    return Path("charts_index.json")


def write_chart_index(path: Path, charts: Sequence[ChartEntry], *, previous=None) -> None:
    data = [{"id": index, **asdict(chart), "path": str(chart.path)}
            for index, chart in enumerate(charts, start=1)]
    if data != previous:
        write_json(path, data)


def read_chart_index(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise AutoplayError("Chart index not found. Run the list command first.") from exc
    except (OSError, ValueError, RecursionError) as exc:
        raise AutoplayError(f"无法读取曲库，请检查文件权限或重新扫描：{path}") from exc
    if not isinstance(data, list):
        raise AutoplayError("Chart index must be a list.")
    seen = set()
    for item in data:
        if not isinstance(item, dict):
            raise AutoplayError("曲库格式异常，请重新扫描。")
        key = str(item.get("id", ""))
        if (not re.fullmatch("[1-9][0-9]{0,9}", key) or key in seen
                or not isinstance(item.get("path"), str) or not item["path"].strip()
                or "\0" in item["path"]):
            raise AutoplayError("曲库编号或路径无效，请重新扫描。")
        if any(not isinstance(item.get(k, ""), str) for k in ("title", "artist", "source", "track_ref", "error", "fingerprint")):
            raise AutoplayError("曲目信息无效，请重新扫描。")
        if any(re.search(r"[\ud800-\udfff]", value) for value in item.values() if isinstance(value, str)):
            raise AutoplayError("曲目信息编码无效，请重新扫描。")
        count = item.get("notes", 0)
        duration = item.get("duration_s", 0)
        if (type(count) is not int or not 0 <= count <= 2**31 - 1
                or type(duration) not in (int, float) or not -MAX_CHART_SECONDS <= duration <= MAX_CHART_SECONDS
                or type(item.get("supported", True)) is not bool):
            raise AutoplayError("曲库音符数、时长或状态无效，请重新扫描。")
        seen.add(key)
    return data


def normalize_search_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold()).strip()


def chart_entry_label(item: dict[str, Any]) -> str:
    chart_id = item.get("id", "?")
    title = item.get("title", "")
    artist = item.get("artist", "")
    source = item.get("source", "")
    notes = item.get("notes", "?")
    duration = format_seconds(float(item.get("duration_s") or 0.0))
    suffix = "" if bool(item.get("supported", True)) else " [unsupported]"
    artist_text = f" - {artist}" if artist else ""
    return f"{chart_id}. {title}{artist_text} ({source}, {notes} notes, {duration}){suffix}"


def chart_search_blob(item: dict[str, Any], *, include_path: bool = True) -> str:
    parts = [
        item.get("title", ""),
        item.get("artist", ""),
        item.get("track_ref", ""),
        item.get("source", ""),
        item.get("path", "") if include_path else "",
    ]
    return normalize_search_text(" ".join(str(part) for part in parts))


def find_chart_matches(query: str, entries: Sequence[dict[str, Any]], *,
                       include_path: bool = True) -> list[dict[str, Any]]:
    needle = normalize_search_text(query)
    if not needle:
        return []
    tokens = needle.split()
    exact: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []
    for item in entries:
        title = normalize_search_text(item.get("title", ""))
        track_ref = normalize_search_text(item.get("track_ref", ""))
        if needle in {title, track_ref}:
            exact.append(item)
        else:
            blob = chart_search_blob(item, include_path=include_path)
            if all(token in blob for token in tokens):
                partial.append(item)
    return exact or partial


def print_index_entries(
    entries: Sequence[dict[str, Any]], limit: int, paths: bool = False
) -> None:
    shown = entries if limit == 0 else entries[:limit]
    for item in shown:
        print(f"  {chart_entry_label(item)}")
        if paths:
            print(f"     {item.get('path', '')}")
        if item.get("error") and paths:
            print(f"     错误: {item.get('error')}")
    if limit and len(entries) > limit:
        print(f"... 还有 {len(entries) - limit} 首未显示。使用 --limit 0 可显示全部。")


def resolve_chart_argument(chart: str, index_file: Path | None = None) -> Path:
    raw_path = Path(chart)
    if raw_path.exists():
        return raw_path
    entries: list[dict[str, Any]] | None = None
    if chart.isdecimal() and len(chart) <= 10:
        entries = read_chart_index(index_file or chart_index_path())
        chart_id = int(chart)
        for item in entries:
            if int(item.get("id", -1)) == chart_id:
                if not bool(item.get("supported", True)):
                    raise AutoplayError(f"Chart #{chart_id} is unsupported: {item.get('error', '')}")
                path = Path(str(item.get("path", "")))
                if path.exists():
                    return path
                raise AutoplayError(f"Chart path no longer exists: {path}")
        raise AutoplayError(f"Chart id not found in index: {chart_id}")
    if raw_path.suffix.lower() in {".tmb", ".json", ".mid", ".midi", ".csv"} or raw_path.parent != Path("."):
        return raw_path

    entries = entries or read_chart_index(index_file or chart_index_path())
    matches = find_chart_matches(chart, entries)
    supported_matches = [item for item in matches if bool(item.get("supported", True))]
    if len(supported_matches) == 1:
        path = Path(str(supported_matches[0].get("path", "")))
        if path.exists():
            return path
        raise AutoplayError(f"Chart path no longer exists: {path}")
    if len(supported_matches) > 1:
        print("匹配到多个曲目：")
        print_index_entries(supported_matches, limit=10)
        raise AutoplayError(f"曲目搜索不唯一：{chart!r}。请使用上面列出的编号。")
    raise AutoplayError(f"没有匹配到曲目：{chart!r}。请先运行扫描，或直接使用文件路径。")


def format_seconds(seconds: float) -> str:
    total = int(round(seconds))
    return f"{total // 60}:{total % 60:02d}"


def midi_note_to_pitch(note: float) -> float:
    return (note - 60.0) * PITCH_UNITS_PER_SEMITONE


def load_chart(path: Path, midi_channel: int | None = None) -> list[Note]:
    suffix = path.suffix.lower()
    try:
        if suffix in {".tmb", ".json"}:
            return load_tmb(path)
        if suffix in {".mid", ".midi"}:
            return load_midi(path, midi_channel=midi_channel)
        if suffix == ".csv":
            return load_csv_chart(path)
    except (OSError, ValueError, TypeError, IndexError, OverflowError, RecursionError, struct.error, csv.Error,
            ZeroDivisionError) as exc:
        raise AutoplayError(f"无法读取谱面 {path.name}，请确认文件存在且格式正确。") from exc
    raise AutoplayError(
        f"Unsupported chart type: {suffix}. Use .tmb/.json, .mid/.midi, or .csv."
    )


def load_tmb(path: Path) -> list[Note]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise AutoplayError(
            "This .tmb does not look like JSON. Base-game binary chart files are "
            "not supported by this external script yet."
        ) from exc
    except json.JSONDecodeError as exc:
        raise AutoplayError("无法解析谱面，请检查 JSON 格式。") from exc
    return notes_from_tmb(data)


def notes_from_tmb(data: Any) -> list[Note]:
    """Decode an already parsed chart so indexing only reads each file once."""
    tempo = 120.0
    raw_notes: Any
    if isinstance(data, dict):
        tempo = float(data.get("tempo", data.get("bpm", tempo)))
        raw_notes = data.get("notes")
    elif isinstance(data, list):
        raw_notes = data
    else:
        raise AutoplayError("TMB JSON must be an object or a list of notes.")

    if raw_notes is None:
        raise AutoplayError("TMB JSON does not contain a 'notes' array.")
    if not isinstance(raw_notes, list):
        raise AutoplayError("TMB 'notes' must be a list.")

    if not math.isfinite(tempo) or tempo <= 0:
        raise AutoplayError("谱面速度必须是大于零的有限数。")
    seconds_per_beat = 60.0 / tempo
    notes: list[Note] = []
    for index, raw in enumerate(raw_notes):
        parsed = parse_tmb_note(raw, seconds_per_beat, index)
        notes.append(parsed)
    return normalize_notes(notes)


def parse_tmb_note(raw: Any, seconds_per_beat: float, index: int) -> Note:
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray, dict)):
        if len(raw) < 5:
            raise AutoplayError(f"TMB note #{index} has fewer than 5 values.")
        beat = float(raw[0])
        length = float(raw[1])
        start_pitch = float(raw[2])
        delta = float(raw[3])
        end_pitch = float(raw[4])
        if not all(math.isfinite(v) for v in (start_pitch, delta, end_pitch)):
            raise AutoplayError(f"TMB note #{index} has an invalid pitch.")
        if not math.isclose(start_pitch + delta, end_pitch, abs_tol=0.05):
            end_pitch = start_pitch + delta
        return Note(
            start=beat * seconds_per_beat,
            duration=length * seconds_per_beat,
            pitch_start=start_pitch,
            pitch_end=end_pitch,
            source=f"tmb:{index}",
        )

    if isinstance(raw, dict):
        beat = first_number(raw, ["beat", "position", "pos", "start", "time"])
        length = first_number(raw, ["length", "duration", "dur"])
        if beat is None or length is None:
            raise AutoplayError(f"TMB note #{index} is missing position/length.")
        start_pitch = first_number(raw, ["startPitch", "pitchStart", "pitch", "y"])
        end_pitch = first_number(raw, ["endPitch", "pitchEnd"])
        pitch_delta = first_number(raw, ["pitchDelta", "delta"])
        midi = first_number(raw, ["midi", "midiNote", "note"])
        if start_pitch is None and midi is not None:
            start_pitch = midi_note_to_pitch(midi)
        if start_pitch is None:
            raise AutoplayError(f"TMB note #{index} is missing pitch.")
        if end_pitch is None:
            end_pitch = start_pitch + (pitch_delta or 0.0)
        return Note(
            start=beat * seconds_per_beat,
            duration=length * seconds_per_beat,
            pitch_start=start_pitch,
            pitch_end=end_pitch,
            source=f"tmb:{index}",
        )

    raise AutoplayError(f"Unsupported TMB note format at index {index}.")


def first_number(data: dict[str, Any], keys: Iterable[str]) -> float | None:
    for key in keys:
        if key in data and data[key] is not None:
            return float(data[key])
    return None


def load_csv_chart(path: Path) -> list[Note]:
    text = path.read_text(encoding="utf-8-sig")
    rows = [(number, row) for number, row in enumerate(csv.reader(text.splitlines()), 1)
            if any(cell.strip() for cell in row)]
    if not rows:
        raise AutoplayError("CSV chart is empty.")

    notes: list[Note] = []
    header = [name.strip().lower() for name in rows[0][1]]
    if set(header).intersection(("start", "start_s", "time", "time_s")):
        if len(rows) == 1:
            raise AutoplayError("CSV chart has a header but no notes.")
        for row_index, row in rows[1:]:
            item = {header[i]: row[i] for i in range(min(len(header), len(row)))}
            start = csv_number(item, ["start", "start_s", "time", "time_s"])
            duration = csv_number(item, ["duration", "duration_s", "length", "length_s"])
            pitch = csv_number(item, ["pitch", "pitch_start", "start_pitch"])
            end_pitch = csv_number(item, ["pitch_end", "end_pitch"])
            midi = csv_number(item, ["midi", "midi_note", "note"])
            if start is None or duration is None:
                raise AutoplayError(f"CSV row {row_index} is missing start/duration.")
            if pitch is None and midi is not None:
                pitch = midi_note_to_pitch(midi)
            if pitch is None:
                raise AutoplayError(f"CSV row {row_index} is missing pitch or note.")
            notes.append(
                Note(
                    start=start,
                    duration=duration,
                    pitch_start=pitch,
                    pitch_end=end_pitch if end_pitch is not None else pitch,
                    source=f"csv:{row_index}",
                )
            )
    else:
        for row_index, row in rows:
            if len(row) < 3:
                raise AutoplayError(
                    "CSV without a header must use: start_seconds,duration_seconds,midi_note"
                )
            start = float(row[0])
            duration = float(row[1])
            pitch = midi_note_to_pitch(float(row[2]))
            notes.append(
                Note(
                    start=start,
                    duration=duration,
                    pitch_start=pitch,
                    pitch_end=pitch,
                    source=f"csv:{row_index}",
                )
            )
    return normalize_notes(notes)


def csv_number(data: dict[str, str], keys: Iterable[str]) -> float | None:
    for key in keys:
        if key in data and data[key].strip():
            return float(data[key])
    return None


class MidiReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def read(self, size: int) -> bytes:
        if self.pos + size > len(self.data):
            raise AutoplayError("Unexpected end of MIDI file.")
        chunk = self.data[self.pos : self.pos + size]
        self.pos += size
        return chunk

    def read_u16(self) -> int:
        return struct.unpack(">H", self.read(2))[0]

    def read_u32(self) -> int:
        return struct.unpack(">I", self.read(4))[0]

    def read_varlen(self) -> int:
        value = 0
        for _ in range(4):
            byte = self.read(1)[0]
            value = (value << 7) | (byte & 0x7F)
            if not byte & 0x80:
                return value
        raise AutoplayError("Invalid MIDI variable-length value.")


@dataclass(frozen=True)
class MidiNote:
    start_tick: int
    end_tick: int
    note: int
    channel: int


def load_midi(path: Path, midi_channel: int | None = None) -> list[Note]:
    reader = MidiReader(path.read_bytes())
    if reader.read(4) != b"MThd":
        raise AutoplayError("Not a standard MIDI file.")
    header_len = reader.read_u32()
    header = MidiReader(reader.read(header_len))
    fmt = header.read_u16()
    track_count = header.read_u16()
    division = header.read_u16()
    if fmt not in {0, 1}:
        raise AutoplayError(f"Unsupported MIDI format {fmt}. Use format 0 or 1.")
    if division & 0x8000:
        raise AutoplayError("SMPTE-time MIDI files are not supported.")

    if not division:
        raise AutoplayError("MIDI ticks per beat must be positive.")
    ticks_per_beat = division
    tempo_events: list[tuple[int, int]] = [(0, 500000)]
    midi_notes: list[MidiNote] = []

    for _ in range(track_count):
        if reader.read(4) != b"MTrk":
            raise AutoplayError("Invalid MIDI track header.")
        track_len = reader.read_u32()
        parse_midi_track(
            reader.read(track_len),
            midi_notes,
            tempo_events,
            midi_channel=midi_channel,
        )

    times = midi_times(midi_notes, tempo_events, ticks_per_beat)
    notes: list[Note] = []
    for item in midi_notes:
        start = times[item.start_tick]
        end = times[item.end_tick]
        if end <= start:
            continue
        pitch = midi_note_to_pitch(item.note)
        notes.append(
            Note(
                start=start,
                duration=end - start,
                pitch_start=pitch,
                pitch_end=pitch,
                source=f"midi:ch{item.channel + 1}:{item.note}",
            )
        )

    return normalize_notes(notes)


def parse_midi_track(
    data: bytes,
    out_notes: list[MidiNote],
    tempo_events: list[tuple[int, int]],
    midi_channel: int | None,
) -> None:
    reader = MidiReader(data)
    absolute_tick = 0
    running_status: int | None = None
    open_notes: dict[tuple[int, int], list[int]] = {}

    while reader.pos < len(reader.data):
        absolute_tick += reader.read_varlen()
        status_or_data = reader.read(1)[0]
        if status_or_data & 0x80:
            status = status_or_data
        else:
            if running_status is None:
                raise AutoplayError("MIDI running status appeared before a status byte.")
            status = running_status
            reader.pos -= 1

        if status == 0xFF:
            meta_type = reader.read(1)[0]
            length = reader.read_varlen()
            payload = reader.read(length)
            running_status = None
            if meta_type == 0x2F:
                break
            if meta_type == 0x51:
                if length != 3 or not any(payload):
                    raise AutoplayError("Invalid MIDI tempo.")
                tempo_events.append((absolute_tick, int.from_bytes(payload, "big")))
            continue

        if status in {0xF0, 0xF7}:
            length = reader.read_varlen()
            reader.read(length)
            running_status = None
            continue

        if status >= 0xF0:
            raise AutoplayError("Unsupported MIDI status.")
        running_status = status
        event_type = status & 0xF0
        channel = status & 0x0F
        data_len = 1 if event_type in {0xC0, 0xD0} else 2
        payload = reader.read(data_len)
        if any(byte >= 0x80 for byte in payload):
            raise AutoplayError("Invalid MIDI channel data.")

        if midi_channel is not None and channel != midi_channel - 1:
            continue
        if channel == 9 and midi_channel is None:
            continue

        if event_type == 0x90:
            note = payload[0]
            velocity = payload[1]
            key = (channel, note)
            if velocity > 0:
                open_notes.setdefault(key, []).append(absolute_tick)
            else:
                close_midi_note(open_notes, out_notes, key, absolute_tick)
        elif event_type == 0x80:
            note = payload[0]
            key = (channel, note)
            close_midi_note(open_notes, out_notes, key, absolute_tick)


def midi_times(notes: Sequence[MidiNote], events: Sequence[tuple[int, int]], division: int) -> dict[int, float]:
    """Integrate each tempo interval once. Last tempo at a shared tick wins."""
    tempos = dict(events)
    ticks = {tick for n in notes for tick in (n.start_tick, n.end_tick)}
    result = {}
    previous = elapsed = 0
    tempo = 500000
    for tick in sorted(ticks.union(tempos)):
        elapsed += (tick - previous) * tempo
        result[tick] = elapsed / (division * 1_000_000)
        previous = tick
        tempo = tempos.get(tick, tempo)
    return result


def close_midi_note(
    open_notes: dict[tuple[int, int], list[int]],
    out_notes: list[MidiNote],
    key: tuple[int, int],
    end_tick: int,
) -> None:
    starts = open_notes.get(key)
    if not starts:
        return
    start_tick = starts.pop()
    channel, note = key
    if end_tick > start_tick:
        out_notes.append(MidiNote(start_tick, end_tick, note, channel))


def normalize_notes(notes: Sequence[Note]) -> list[Note]:
    for note in notes:
        if (not all(abs(v) <= MAX_CHART_SECONDS for v in (note.start, note.end))
                or not all(abs(v) <= 1e6 for v in (note.pitch_start, note.pitch_end))
                or (note.duration > 0 and note.end <= note.start)):
            raise AutoplayError("谱面中包含无效的时间或音高。")
    cleaned = [note for note in notes if note.duration > 0]
    cleaned.sort(key=lambda note: (note.start, note.end))
    if not cleaned:
        raise AutoplayError("No playable notes found.")
    return cleaned


def chart_summary(notes: Sequence[Note]) -> dict[str, float | int]:
    pitches = [value for note in notes for value in (note.pitch_start, note.pitch_end)]
    return {
        "notes": len(notes),
        "start_s": round(notes[0].start, 3),
        "end_s": round(max(note.end for note in notes), 3),
        "pitch_min": round(min(pitches), 3),
        "pitch_max": round(max(pitches), 3),
    }


def chart_density_stats(notes: Sequence[Note]) -> dict[str, float | int]:
    durations = [note.duration for note in notes]
    gaps = [current.start - previous.end for previous, current in zip(notes, notes[1:])]
    positive_gaps = [gap for gap in gaps if gap >= 0]
    chart_span = max(0.001, max(note.end for note in notes) - notes[0].start)
    short_80 = sum(1 for duration in durations if duration <= 0.08)
    short_120 = sum(1 for duration in durations if duration <= 0.12)
    short_160 = sum(1 for duration in durations if duration <= 0.16)
    tight_gaps = sum(1 for gap in positive_gaps if gap <= 0.08)
    overlap_count = sum(1 for gap in gaps if gap < 0)
    notes_per_second = len(notes) / chart_span
    shortest_duration = min(durations)
    median_duration = median(durations)
    shortest_gap = min(positive_gaps) if positive_gaps else 0.0

    return {
        "notes": len(notes),
        "span_s": chart_span,
        "notes_per_second": notes_per_second,
        "shortest_duration_ms": shortest_duration * 1000.0,
        "median_duration_ms": median_duration * 1000.0,
        "shortest_gap_ms": shortest_gap * 1000.0,
        "short_80": short_80,
        "short_120": short_120,
        "short_160": short_160,
        "tight_gaps": tight_gaps,
        "overlaps": overlap_count,
    }


def print_chart_analysis(notes: Sequence[Note]) -> None:
    stats = chart_density_stats(notes)
    print("谱面短音/高BPM分析")
    print("=================")
    print(f"音符数：{stats['notes']}")
    print(f"平均密度：{stats['notes_per_second']:.2f} 个音/秒")
    print(f"最短音：{stats['shortest_duration_ms']:.0f} 毫秒")
    print(f"中位音长：{stats['median_duration_ms']:.0f} 毫秒")
    print(f"最短非重叠间隔：{stats['shortest_gap_ms']:.0f} 毫秒")
    print(f"80毫秒以内短音：{stats['short_80']}")
    print(f"120毫秒以内短音：{stats['short_120']}")
    print(f"160毫秒以内短音：{stats['short_160']}")
    print(f"80毫秒以内小断缝：{stats['tight_gaps']}")
    print(f"重叠音符：{stats['overlaps']}")


def sort_analysis_rows(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        rows,
        key=lambda row: (
            row["short_120"],
            row["density"],
            row["tight_gaps"],
        ),
        reverse=True,
    )


def command_launch(args: argparse.Namespace) -> int:
    install = find_trombone_install()
    exe = install / "TromboneChamp.exe" if install else None
    if exe and exe.is_file():
        subprocess.Popen([str(exe)], cwd=str(install))
        print("已请求启动 Trombone Champ。")
        return 0
    if os.name == "nt":
        os.startfile(f"steam://rungameid/{TROMBONE_CHAMP_APP_ID}")  # type: ignore[attr-defined]
        print(f"已请求 Steam 启动游戏，app id: {TROMBONE_CHAMP_APP_ID}。")
        return 0
    raise AutoplayError("Unable to launch Trombone Champ on this platform.")


def command_preview(args: argparse.Namespace) -> int:
    chart_path = resolve_chart_argument(args.chart, index_file=Path(args.index))
    notes = load_chart(chart_path, midi_channel=args.midi_channel)
    summary = chart_summary(notes)
    print(json.dumps(summary, indent=2))
    print()
    print("前几个音符：")
    for note in notes[: args.limit]:
        print(
            f"{note.start:8.3f}s  {note.duration:7.3f}s  "
            f"pitch {note.pitch_start:8.2f} -> {note.pitch_end:8.2f}  {note.source}"
        )
    return 0


def command_analyze(args: argparse.Namespace) -> int:
    chart_path = resolve_chart_argument(args.chart, index_file=Path(args.index))
    notes = load_chart(chart_path, midi_channel=args.midi_channel)
    print(f"曲目文件：{chart_path}")
    print_chart_analysis(notes)
    return 0


def command_analyze_index(args: argparse.Namespace) -> int:
    entries = read_chart_index(Path(args.index))
    rows: list[dict[str, Any]] = []
    failed = 0
    for item in entries:
        if not bool(item.get("supported", True)):
            continue
        path = Path(str(item.get("path", "")))
        if not path.exists():
            failed += 1
            continue
        try:
            notes = load_chart(path, midi_channel=args.midi_channel)
            stats = chart_density_stats(notes)
        except AutoplayError:
            failed += 1
            continue
        rows.append(
            {
                "id": int(item.get("id", 0) or 0),
                "title": str(item.get("title", "")),
                "source": str(item.get("source", "")),
                "notes": int(stats["notes"]),
                "density": float(stats["notes_per_second"]),
                "short_120": int(stats["short_120"]),
                "tight_gaps": int(stats["tight_gaps"]),
            }
        )

    rows = sort_analysis_rows(rows)
    limit = len(rows) if args.limit == 0 else min(len(rows), max(1, int(args.limit)))
    print("曲库短音/高BPM风险排行")
    print("=================")
    print(f"已分析：{len(rows)} 首；失败/缺失：{failed} 首")
    print("格式：编号 | 120ms内短音 | 密度 | 小断缝 | 曲名")
    for row in rows[:limit]:
        print(
            f"{row['id']:>3} | "
            f"{row['short_120']:>5} | {row['density']:>5.2f} | "
            f"{row['tight_gaps']:>5} | {row['title']} ({row['source']})"
        )
    return 0


def live_input(args: argparse.Namespace) -> str:
    """Read only the blow binding, even in a configuration from an older release."""
    return input_binding(Path(args.config), args.input)


def input_binding(path: Path, mode: str | None = None) -> str:
    if mode is None:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("Expected an object")
            mode = data.get("input_mode", DEFAULT_INPUT_MODE)
        except FileNotFoundError:
            mode = DEFAULT_INPUT_MODE
        except (OSError, ValueError, RecursionError) as exc:
            raise AutoplayError("无法读取吹奏键配置，请修复配置或指定 --input space。") from exc
    if mode not in ("space", "mouse_left", "mouse_right"):
        raise AutoplayError("未知吹奏键，请指定 --input space、mouse_left 或 mouse_right。")
    return mode


def command_doctor(args: argparse.Namespace) -> int:
    """Check access and the installed build without focus, input or scene reads."""
    from lord_of_trombone.platform.live import BUILD_NAME, Game, LiveError

    require_windows()
    print(f"{APP_NAME} {APP_VERSION}  ·  Windows {sys.getwindowsversion().build}  ·  "
          f"Python {sys.version.split()[0]} ({struct.calcsize('P') * 8} 位)")
    print(f"逐帧吹奏键 {live_input(args)}。仅核验窗口、版本与读取权限，不发送按键。")
    try:
        with Game(find_trombone_install()):
            print(f"检查通过。已确认 {BUILD_NAME}，游戏窗口和只读权限可用。")
    except LiveError as exc:
        raise AutoplayError(str(exc)) from exc
    except OSError as exc:
        raise AutoplayError("未能核对游戏安装。请确认 Steam 路径与运行权限。") from exc
    print("谱面、游戏内控制方式和首音会在实际开局后确认。")
    return 0


def command_follow(args: argparse.Namespace, *, expected: Sequence[Note] | None = None) -> int:
    """Follow a live session, optionally checking the loaded chart before playing."""
    from lord_of_trombone.core.player import follow
    from lord_of_trombone.platform.live import LiveError

    require_windows()
    mode = live_input(args)
    if not 1 <= args.timeout <= 600:
        raise AutoplayError("等待开局的时间应在 1 到 600 秒之间。")
    print(f"逐帧跟随游戏，吹奏键 {mode}。")
    if args.dry_run:
        if expected:
            print(json.dumps(chart_summary(expected), indent=2))
        print("仅预演，没有连接游戏或发送输入。")
        return 0
    controls = WindowsInput(mode)
    try:
        follow(controls, find_trombone_install(), expected=expected, start=not args.wait_for_game,
               timeout=args.timeout, trace_path=args.trace)
    except (LiveError, OSError) as exc:
        raise AutoplayError(str(exc)) from exc
    finally:
        controls.release()
    return 0


def command_play(args: argparse.Namespace) -> int:
    path = resolve_chart_argument(args.chart, index_file=Path(args.index))
    return command_follow(args, expected=load_chart(path, midi_channel=args.midi_channel))


def command_list(args: argparse.Namespace) -> int:
    index = Path(args.index)
    previous = None
    panel_status = getattr(args, "panel_status", False)
    if (args.refresh or panel_status) and index.exists():
        try:
            previous = read_chart_index(index)
        except AutoplayError:
            pass  # Rebuild a malformed or old index from the detected folders.
    try:
        roots = candidate_chart_roots(args.root)
        # A manual panel rescan reparses reachable files, retaining offline entries.
        retained = previous or []
        if panel_status:
            retained = [item for item in retained if locations.keep_cached(item)]
        cache = retained
        if not args.refresh:
            cache = [dict(item, fingerprint="") for item in cache]
        charts = discover_charts(roots, cache)
    except OSError as exc:
        raise AutoplayError("无法读取曲库目录，未更新索引。请检查磁盘连接与权限。") from exc
    if _panel_stopped.is_set():
        raise KeyboardInterrupt
    count = sum(chart.supported for chart in charts)
    if panel_status:
        offline = any(
            item.get("source", "").removeprefix("selected_") in ("custom", "custom_collection", "workshop")
            and not any(Path(item["path"]).is_relative_to(root) for root, _ in roots)
            for item in retained
        )
        if offline:
            status = "offline"
        elif not charts:
            status = "empty" if roots or find_trombone_install() else "missing"
        else:
            status = "ok" if count else "unsupported"
        print("@slidepilot/library " + status, flush=True)
    # A confirmed deletion in a reachable folder is different from an offline library.
    empty = not charts and previous and all(
        any(Path(item["path"]).is_relative_to(root) for root, _ in roots) for item in retained
    )
    if not count and index.exists() and not empty and previous != []:
        raise AutoplayError("未找到可用谱面，已保留原曲库索引。请检查游戏安装路径和曲目目录。")
    write_chart_index(index, charts, previous=previous)
    if args.summary_only:
        print(f"扫描结束，可用 {count} 首，不支持 {len(charts) - count} 首。")
        return 0
    if not charts:
        print("没有找到 .tmb 曲目。")
        print("已检查：")
        for root, source in candidate_chart_roots(args.root):
            print(f"  {source}: {root}")
        return 0

    limit = min(len(charts), args.limit) if args.limit else len(charts)
    print(f"找到 {len(charts)} 首曲目。索引已保存到 {args.index}")
    entries = read_chart_index(Path(args.index))
    print_index_entries(entries, limit=limit, paths=bool(args.paths))
    return 0


def command_search(args: argparse.Namespace) -> int:
    entries = read_chart_index(Path(args.index))
    matches = find_chart_matches(args.query, entries)
    if not matches:
        print(f"没有匹配到曲目：{args.query!r}")
        return 1
    print(f"找到 {len(matches)} 个匹配曲目。")
    print_index_entries(matches, limit=args.limit, paths=bool(args.paths))
    return 0


def command_steam(args: argparse.Namespace) -> int:
    del args
    roots = find_steam_roots()
    libraries = steam_libraries()
    install = find_trombone_install()
    print("Steam 根目录：")
    for root in roots:
        print(f"  {root}")
    print("Steam 库：")
    for library in libraries:
        print(f"  {library}")
    print(f"长号冠军安装目录：{install if install else '未找到'}")
    print("曲库目录：")
    for root, source in candidate_chart_roots():
        print(f"  {source}: {root}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="External Trombone Champ autoplay helper for Windows."
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="只读检查游戏版本与权限，不切换窗口或发送输入。")
    doctor.add_argument("--config", default=DEFAULT_CONFIG)
    doctor.add_argument("--input", choices=["mouse_left", "mouse_right", "space"])
    doctor.set_defaults(func=command_doctor)

    live_options = argparse.ArgumentParser(add_help=False)
    live_options.add_argument("--wait-for-game", action="store_true", help="Wait for a new game without sending Enter.")
    live_options.add_argument("--timeout", type=float, default=30, help="Seconds to wait for a new session.")
    live_options.add_argument("--trace", type=Path, help="Write a new CSV file of frame timing and inputs.")
    live_options.add_argument("--config", default=DEFAULT_CONFIG)
    live_options.add_argument("--input", choices=["mouse_left", "mouse_right", "space"])
    live_options.add_argument("--dry-run", action="store_true", help="只检查参数，不连接游戏或发送输入。")
    follow = subparsers.add_parser("follow", allow_abbrev=False, parents=[live_options], help="自动跟随游戏中选好的自定义曲。")
    follow.set_defaults(func=command_follow)

    play = subparsers.add_parser("play", allow_abbrev=False, parents=[live_options], help="跟随游戏，并核对指定谱面。")
    play.add_argument("chart")
    # Never reinterpret a retired file-only playback command as permission to press Enter.
    play.add_argument("--auto-sync", action="store_true", required=True, help="确认使用游戏逐帧跟随。")
    play.add_argument("--index", default=str(chart_index_path()))
    play.add_argument("--midi-channel", type=int, choices=range(1, 17), metavar="1-16")
    play.set_defaults(func=command_play)

    preview = subparsers.add_parser("preview", help="Inspect parsed chart notes.")
    preview.add_argument("chart")
    preview.add_argument("--index", default=str(chart_index_path()))
    preview.add_argument("--midi-channel", type=int, choices=range(1, 17), metavar="1-16")
    preview.add_argument("--limit", type=int, default=12)
    preview.set_defaults(func=command_preview)

    analyze = subparsers.add_parser("analyze", help="Analyze short notes and dense charts.")
    analyze.add_argument("chart")
    analyze.add_argument("--index", default=str(chart_index_path()))
    analyze.add_argument("--midi-channel", type=int, choices=range(1, 17), metavar="1-16")
    analyze.set_defaults(func=command_analyze)

    analyze_index = subparsers.add_parser(
        "analyze-index", help="Rank indexed charts by short-note/dense-chart risk."
    )
    analyze_index.add_argument("--index", default=str(chart_index_path()))
    analyze_index.add_argument("--midi-channel", type=int, choices=range(1, 17), metavar="1-16")
    analyze_index.add_argument("--limit", type=int, default=20)
    analyze_index.set_defaults(func=command_analyze_index)

    launch = subparsers.add_parser("launch", help="Launch Trombone Champ from Steam install.")
    launch.set_defaults(func=command_launch)

    list_cmd = subparsers.add_parser("list", help="Find Steam Workshop/custom .tmb charts.")
    list_cmd.add_argument("--index", default=str(chart_index_path()))
    list_cmd.add_argument("--root", action="append", default=[], help="Additional folder to scan.")
    list_cmd.add_argument("--limit", type=int, default=50, help="0 shows all charts.")
    list_cmd.add_argument("--paths", action="store_true", help="Show chart file paths.")
    list_cmd.add_argument("--panel-status", action="store_true", help=argparse.SUPPRESS)
    list_cmd.add_argument("--summary-only", action="store_true", help="Report counts without titles or paths.")
    list_cmd.add_argument("--refresh", action="store_true", help="Reuse metadata for unchanged local charts.")
    list_cmd.set_defaults(func=command_list)

    search = subparsers.add_parser("search", help="Search the saved chart index.")
    search.add_argument("query")
    search.add_argument("--index", default=str(chart_index_path()))
    search.add_argument("--limit", type=int, default=20, help="0 shows all matches.")
    search.add_argument("--paths", action="store_true", help="Show chart file paths.")
    search.set_defaults(func=command_search)

    steam = subparsers.add_parser("steam", help="Show detected Steam and chart folders.")
    steam.set_defaults(func=command_steam)

    return parser


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def _watch_panel() -> None:
    """A closed pipe also cancels input if the launcher exits unexpectedly."""
    try:
        os.read(0, 1)
    except OSError:
        pass
    finally:
        _panel_stopped.set()


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if os.environ.pop("TROMBONE_PANEL_CONTROL", None) == "1":
        threading.Thread(target=_watch_panel, daemon=True).start()
    try:
        for key, value in vars(args).items():
            if isinstance(value, float) and not math.isfinite(value):
                raise AutoplayError(f"--{key.replace('_', '-')} 需要有限数值。")
        with locations.selected(locations.read_worker()):
            return int(args.func(args))
    except KeyboardInterrupt:
        print("已取消。")
        return 130
    except AutoplayError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except OSError:
        print("错误：文件或程序无法访问，请检查安装目录、磁盘和权限。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
