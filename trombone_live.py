"""Read the local Trombone Champ 1.30C play clock. No game or save writes.

The Windows adapter is deliberately game- and build-specific. The rest of the
player works with typed snapshots, so it can also be tested offline.
"""

from __future__ import annotations

import ctypes
import hashlib
import math
import os
import struct
import time
from ctypes import wintypes as wt
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator


class LiveError(RuntimeError):
    """A safe stop, including incompatible game state or version."""


class UnsupportedPlay(LiveError):
    """A loaded song or input setting that waiting cannot fix."""


@dataclass(frozen=True, slots=True)
class Segment:
    start: float
    end: float
    pitch: float
    change: float
    joined: bool = False
    overlap: bool = False

    @property
    def connected(self) -> bool:
        # A large negative gap shares a grade, but it still needs a key-up.
        return self.joined and not self.overlap

    @property
    def final(self) -> float:
        return self.pitch + self.change

    def target(self, t: float) -> float:
        """The game's quadratic ease-in/ease-out, including constant notes."""
        if not self.change or t <= self.start:
            return self.pitch
        if t >= self.end:
            return self.final
        u = (t - self.start) / (self.end - self.start)
        return self.pitch + self.change * (2 * u * u if u < 0.5 else 1 - 2 * (1 - u) ** 2)


@dataclass(frozen=True, slots=True)
class Performance:
    notes: tuple[Segment, ...]
    bpm: float
    sensitivity: float
    smoothing: float
    direction: int
    scroll_rate: float
    mouse_disabled: bool
    first_index: int = 0

    @property
    def end_index(self) -> int:
        return self.first_index + len(self.notes)

    @property
    def groups(self) -> int:
        return sum(not n.joined for n in self.notes)

    def check_chart(self, expected) -> None:
        # The game sorts by onset. A file reader can tie-break simultaneous
        # notes differently. Compare their contents without changing play order.
        actual = sorted(self.notes, key=lambda r: (r.start, r.end, r.pitch, r.final))
        source = sorted(expected, key=lambda r: (r.start, r.end, r.pitch_start, r.pitch_end))
        # Mirror _playable_segments only when both sources contain the same
        # number of discarded leading editor rows. Never skip a playable note.
        if (self.first_index and len(source) == self.end_index
                and all(n.start < 0 and n.end <= 0 for n in source[:self.first_index])):
            source = source[self.first_index:]
        if len(self.notes) != len(source) or any(
            abs(row.start - note.start) > 0.002 or abs(row.end - note.end) > 0.002
            or abs(row.pitch - note.pitch_start) > 0.05 or abs(row.final - note.pitch_end) > 0.05
            for row, note in zip(actual, source)
        ):
            raise LiveError(
                f"所选谱面与本局不一致（面板 {len(expected)} 段，游戏 {len(self.notes)} 段）。"
                "未吹奏。请核对曲目，或使用「自动演奏」直接读取本局。"
            )


@dataclass(frozen=True, slots=True)
class Frame:
    at: float
    audio: float
    index: int
    active: bool
    average: float
    samples: float
    playing: bool
    button: bool
    breath: float
    released: bool
    combo: int
    score: int
    grades: tuple[int, int, int, int, int]
    ready: bool
    paused: bool
    ended: bool
    resync_timer: float = 0.0


# Object layout for the Mono x64 build shipped with the local Steam installation.
# We require the exact assembly before using offsets. Never guess on an update.
BUILD_NAME = "Steam v1.30C"
BUILD = "dec1becdc24944c75aa72abb097492366a218129260ab3599b410a67e02daeee"
_AXES = struct.pack("<4f", 165, 15, 60, -350)
_AXES_OFFSET = 1452
_STATE = 1160
_SIZE = 1656
MAX_NOTES = 20000
_PROCESS_QUERY_INFORMATION = 0x0400
_PROCESS_VM_READ = 0x0010
_MEM_COMMIT, _MEM_PRIVATE, _PAGE_READWRITE = 0x1000, 0x20000, 0x04


class _Region(ctypes.Structure):
    _fields_ = [
        ("base", ctypes.c_size_t), ("allocation", ctypes.c_size_t),
        ("allocation_protect", ctypes.c_uint32), ("partition", ctypes.c_uint32),
        ("size", ctypes.c_size_t), ("state", ctypes.c_uint32),
        ("protect", ctypes.c_uint32), ("kind", ctypes.c_uint32),
    ]


def _bind(lib, name, ret, *args):
    fn = getattr(lib, name)
    fn.restype = ret
    fn.argtypes = args
    return fn


def _supported(executable: Path, installation: Path | None) -> None:
    if (executable.name.lower() != "trombonechamp.exe"
            or (installation is not None and executable.parent.resolve() != installation.resolve())):
        raise LiveError("前台窗口与本机 Trombone Champ 安装目录不匹配。")
    assembly = executable.parent / "TromboneChamp_Data" / "Managed" / "Assembly-CSharp.dll"
    try:
        with assembly.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as exc:
        raise LiveError("无法核对游戏版本，未发送输入。") from exc
    if digest != BUILD:
        raise LiveError(f"游戏版本与已验证的 {BUILD_NAME} 不符，已停止。请检查支持的游戏版本。")


def game_window() -> int | None:
    """Check for the window only. Opening a handle requires an explicit action."""
    if os.name != "nt":
        return None
    user = ctypes.WinDLL("user32", use_last_error=True)
    find = _bind(user, "FindWindowW", ctypes.c_void_p, wt.LPCWSTR, wt.LPCWSTR)
    return find("UnityWndClass", "TromboneChamp")


class Game:
    """A read-only handle pinned to the game's Unity window and process."""

    def __init__(self, installation: Path | None = None) -> None:
        if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise LiveError("跟随游戏需要 64 位 Windows 和 64 位 Python。")
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        u = ctypes.WinDLL("user32", use_last_error=True)
        ptr, size, dword = ctypes.c_void_p, ctypes.c_size_t, wt.DWORD
        self._query = _bind(k, "VirtualQueryEx", size, ptr, ptr, ctypes.POINTER(_Region), size)
        self._copy = _bind(k, "ReadProcessMemory", wt.BOOL, ptr, ptr, ptr, size, ptr)
        self._close = _bind(k, "CloseHandle", wt.BOOL, ptr)
        self._create_mutex = _bind(k, "CreateMutexW", ptr, ptr, wt.BOOL, wt.LPCWSTR)
        self._player_mutex = None
        self._foreground = _bind(u, "GetForegroundWindow", ptr)
        self._pid_of = _bind(u, "GetWindowThreadProcessId", dword, ptr, ctypes.POINTER(dword))
        self._client = _bind(u, "GetClientRect", wt.BOOL, ptr, ctypes.POINTER(wt.RECT))
        self._origin = _bind(u, "ClientToScreen", wt.BOOL, ptr, ctypes.POINTER(wt.POINT))
        self._set_aware = _bind(u, "SetThreadDpiAwarenessContext", ptr, ptr)
        self._restore = _bind(u, "ShowWindow", wt.BOOL, ptr, ctypes.c_int)
        self._is_minimized = _bind(u, "IsIconic", wt.BOOL, ptr)
        self._focus = _bind(u, "SetForegroundWindow", wt.BOOL, ptr)
        self.window = game_window()
        pid = dword()
        if not self.window or not self._pid_of(self.window, ctypes.byref(pid)) or not pid.value:
            raise LiveError("请先打开 Trombone Champ，并在游戏里选择自定义曲。")
        self.pid = pid.value
        self._scan_number = 0
        open_game = _bind(k, "OpenProcess", ptr, dword, wt.BOOL, dword)
        self.handle = open_game(_PROCESS_QUERY_INFORMATION | _PROCESS_VM_READ, False, self.pid)
        if not self.handle:
            raise LiveError("无法只读连接游戏。请用相同权限运行面板和游戏。")
        try:
            path_of = _bind(k, "QueryFullProcessImageNameW", wt.BOOL, ptr, dword, wt.LPWSTR, ctypes.POINTER(dword))
            path = ctypes.create_unicode_buffer(4096)
            if not path_of(self.handle, 0, path, ctypes.byref(dword(len(path)))):
                raise LiveError("无法确认游戏进程路径。")
            _supported(Path(path.value), installation)
            self._dpi = self._set_aware(-4)  # PER_MONITOR_AWARE_V2 for this thread only.
            if not self._dpi:
                raise LiveError("无法启用物理像素坐标。")
        except BaseException:
            self._close(self.handle)
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self._player_mutex:
            self._close(self._player_mutex)
        self._set_aware(self._dpi)
        self._close(self.handle)

    def claim_player(self) -> None:
        """Only one panel or CLI may send notes to the same game at a time."""
        ctypes.set_last_error(0)
        handle = self._create_mutex(None, False, f"Local\\TromboneChamp.ExternalPlayer.{self.pid}")
        if not handle:
            raise LiveError("无法确认演奏任务是否独占，未发送输入。")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            self._close(handle)
            raise LiveError("已有另一个面板或命令行在演奏，请先停止原任务。")
        self._player_mutex = handle

    def focus(self) -> None:
        if self._is_minimized(self.window):
            self._restore(self.window, 9)
        if self._foreground() != self.window:
            self._focus(self.window)
        deadline = time.perf_counter() + 0.8
        while self._foreground() != self.window and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.check_window()

    def check_window(self) -> None:
        pid = wt.DWORD()
        if (self._foreground() != self.window or self._is_minimized(self.window)
                or not self._pid_of(self.window, ctypes.byref(pid)) or pid.value != self.pid):
            raise LiveError("游戏窗口不在前台，已停止。")

    def rectangle(self) -> tuple[int, int, int, int]:
        rect, pt = wt.RECT(), wt.POINT()
        if (not self._client(self.window, ctypes.byref(rect)) or not self._origin(self.window, ctypes.byref(pt))
                or rect.right < 320 or rect.bottom < 200):
            raise LiveError("无法确定游戏画面大小。")
        return pt.x, pt.y, rect.right, rect.bottom

    def _read(self, address: int, count: int) -> bytes:
        if not 65536 <= address < (1 << 47) or not 0 < count <= 2**20:
            raise LiveError("游戏场景已失效。")
        buf = ctypes.create_string_buffer(count)
        if not self._copy(self.handle, address, buf, count, None):
            raise LiveError("游戏场景已切换或不可读。")
        return buf.raw

    def _regions(self) -> list[tuple[int, int]]:
        region = _Region()
        addr = 0
        heaps, fallback = [], []
        while self._query(self.handle, addr, ctypes.byref(region), ctypes.sizeof(region)):
            addr = region.base + region.size
            if (region.state == _MEM_COMMIT and region.kind == _MEM_PRIVATE
                    and region.protect == _PAGE_READWRITE and 16384 <= region.size <= 64 << 20):
                # Check the small stand-alone managed heaps first. The rest of
                # the game's allocations need only an occasional fallback pass
                # while the user is still at the song picker.
                if (region.base == region.allocation and region.allocation_protect == _PAGE_READWRITE
                        and 256 << 10 <= region.size <= 8 << 20):
                    heaps.append((region.base, region.size))
                elif self._scan_number % 4 == 3:
                    fallback.append((region.base, region.size))
        self._scan_number += 1
        heaps.sort(key=lambda b: (b[1] % 65536 == 0, b[1] < 1 << 20))
        return heaps + fallback

    def candidates(self, check: Callable[[], None]) -> Iterator["Session"]:
        """Find the game's controller signature. Only validated sessions escape."""
        for base, length in self._regions():
            # Overlap by 15 bytes so a signature crossing a 1 MiB boundary
            # is found exactly once.
            for offset in range(0, length - len(_AXES) + 1, (1 << 20) - len(_AXES) + 1):
                check()
                start = base + offset
                try:
                    block = self._read(start, min(length - offset, 1 << 20))
                except LiveError:
                    continue
                pos = block.find(_AXES)
                while pos >= 0:
                    obj = start + pos - _AXES_OFFSET
                    pos = block.find(_AXES, pos + len(_AXES))
                    if obj % 8:
                        continue
                    try:
                        data = self._read(obj, _SIZE)
                    except LiveError:
                        continue
                    if _looks_like_session(data):
                        yield Session(self, obj, data)


def _looks_like_session(data: bytes) -> bool:
    if len(data) != _SIZE or data[_AXES_OFFSET:_AXES_OFFSET + 16] != _AXES:
        return False
    spacing = struct.unpack_from("<i", data, 1284)[0]
    bpm = struct.unpack_from("<f", data, 1320)[0]
    speed = struct.unpack_from("<d", data, 1360)[0]
    return (
        1 <= spacing <= 5000 and 1 <= bpm <= 3000
        and math.isclose(speed, spacing * bpm / 60, rel_tol=1e-5)
        and struct.unpack_from("<Q", data, 16)[0] != 0
        and struct.unpack_from("<Q", data, 528)[0] != 0
        and struct.unpack_from("<Q", data, 688)[0] != 0
        and data[1444:1448] == struct.pack("<f", 1.3)
        and data[1604:1608] == struct.pack("<f", 0.025)
        and data[1161] in (0, 1) and data[1162] == data[1205] == data[1206] == 0
        and not (data[1192] or data[1254] or data[1255])
    )


def _single(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _segments(rows, spacing: int, speed: float) -> tuple[Segment, ...]:
    """Use the loaded single-precision beats without rounding the intermediate sum."""
    notes = []
    previous_end = None
    for beat, duration, pitch, change in rows:
        if (not -0.1 <= beat <= 1e6 or not 0 < duration <= 1e6
                or not -200 <= pitch <= 200 or not -200 <= pitch + change <= 200):
            raise LiveError("游戏谱面未通过音符边界检查。")
        start = _single(beat * spacing) / speed
        end = _single((beat + duration) * spacing) / speed
        if not -0.01 <= start < end <= 86400 or (notes and start < notes[-1].start):
            raise LiveError("游戏谱面的时间顺序无效。")
        # The Mono build compares the entire expression in registers.
        # Rounding beat + duration a second time can swallow a .025 beat rest.
        gap = beat - previous_end if previous_end is not None else math.inf
        threshold = _single(0.025)
        # Scoring compares the signed gap, articulation uses its magnitude.
        notes.append(Segment(start, end, pitch, change, gap < threshold, gap <= -threshold))
        previous_end = beat + duration
    return tuple(notes)


def _playable_segments(rows, spacing: int, speed: float) -> tuple[tuple[Segment, ...], int]:
    """Keep the raw index of the first note on the playable timeline.

    Some exported charts contain discarded editor rows entirely before zero.
    The game may retain these in its arrays. Never aim or press for them, and
    never remove the game's actual judgments from the result.
    """
    first = 0
    for beat, duration, pitch, change in rows:
        if not (-1e6 <= beat < 0 and 0 < duration <= -beat
                and -200 <= pitch <= 200 and -200 <= pitch + change <= 200):
            break
        first += 1
    if first == len(rows):
        raise UnsupportedPlay("谱面没有可演奏的音符。")
    return _segments(rows[first:], spacing, speed), first


class Session:
    def __init__(self, game: Game, address: int, data: bytes):
        self.game = game
        self._address = address
        self._original = data
        self._speed = struct.unpack_from("<d", data, 1360)[0]
        self._list = struct.unpack_from("<Q", data, 688)[0]
        self.custom = bool(data[1161])

    def load(self) -> Performance:
        data = self._original
        if not self.custom:
            raise UnsupportedPlay("逐帧演奏仅支持本地自定义曲和工坊曲。")
        if data[1204]:
            raise UnsupportedPlay("请使用鼠标控制音高。")
        _, _, _, mode, direction, sensitivity, smoothing, _, auto, reverse, no_mouse = (
            struct.unpack_from("<2?2xf2i2fi3?", data, 1624)
        )
        if mode != 0 or direction not in range(4):
            raise UnsupportedPlay("请将游戏的鼠标移动方式设为绝对位置。")
        if auto or reverse:
            raise UnsupportedPlay("请在游戏设置中关闭自动吹奏和反向吹奏。")
        if not (0 <= smoothing <= 100 and 0 <= sensitivity <= 100):
            raise LiveError("游戏鼠标设置不在支持范围内。")
        rate, modifier = struct.unpack_from("<ff", data, 1172)
        bpm = struct.unpack_from("<f", data, 1320)[0]
        if not 0.05 <= rate * modifier <= 4:
            raise LiveError("无法确定游戏播放速度。")
        notes, first_index = self._read_notes()
        return Performance(notes, bpm, sensitivity, smoothing,
                           direction, rate * modifier, no_mouse, first_index)

    def _read_notes(self) -> tuple[tuple[Segment, ...], int]:
        # leveldata uses beats for ties. allnotevals uses scaled distances for
        # timing. Both lists must be complete before the clock can be followed.
        source = struct.unpack_from("<Q", self._original, 528)[0]
        spacing = struct.unpack_from("<i", self._original, 1284)[0]
        array, count = struct.unpack("<Qi", self.game._read(source + 16, 12))
        built = struct.unpack("<i", self.game._read(self._list + 24, 4))[0]
        if not 1 <= count <= MAX_NOTES or count != built:
            raise LiveError("本局谱面尚未就绪，或音符数量超出支持范围。")
        raw = self.game._read(array + 24, 8 + count * 8)
        if not count <= struct.unpack_from("<Q", raw)[0] <= 2 * MAX_NOTES:
            raise LiveError("无法验证本局谱面长度。")
        rows = []
        for (row,) in struct.iter_unpack("<Q", raw[8:]):
            length, beat, duration, pitch, change = struct.unpack("<Q4f", self.game._read(row + 24, 24))
            if not 5 <= length <= 16:
                raise LiveError("本局音符格式无法识别。")
            rows.append((beat, duration, pitch, change))
        return _playable_segments(rows, spacing, self._speed)

    def frame(self) -> Frame:
        data = self.game._read(self._address + _STATE, _SIZE - _STATE)
        if data[1] != self.custom or data[2] or data[45] or data[46]:
            raise LiveError("演奏模式已变更，已停止。")
        return _decode_frame(data, self._speed)


def _decode_frame(data: bytes, speed: float) -> Frame:
    if (len(data) != _SIZE - _STATE or data[292:308] != _AXES
            or struct.unpack_from("<d", data, 200)[0] != speed):
        raise LiveError("当前演奏场景已结束或发生变化。")
    audio = struct.unpack_from("<d", data, 208)[0]
    x = struct.unpack_from("<d", data, 424 if data[8] else 432)[0]
    resync_timer = struct.unpack_from("<f", data, 164)[0] if data[8] else 0.0
    at = (60 - x) / speed
    index = struct.unpack_from("<i", data, 224)[0]
    average, samples = struct.unpack_from("<ff", data, 256)
    if not (-5 <= at <= 86400 and 0 <= index <= MAX_NOTES and 0 <= audio <= 86400):
        raise LiveError("本局时间或音符序号无效。")
    return Frame(
        at, audio, index, bool(data[252]), average, samples, bool(data[312]), bool(data[280]),
        struct.unpack_from("<f", data, 104)[0], bool(data[313] or data[315]),
        struct.unpack_from("<i", data, 344)[0], struct.unpack_from("<i", data, 356)[0],
        struct.unpack_from("<5i", data, 400), bool(data[33]), bool(data[93]),
        bool(data[32] or data[94] or data[95]), resync_timer,
    )
