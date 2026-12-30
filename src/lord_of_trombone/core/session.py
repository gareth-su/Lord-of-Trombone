"""Small, versioned player-to-panel messages. CLI output stays human readable."""

from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, replace

from lord_of_trombone.platform.live import MAX_NOTES, Frame, Performance

PREFIX = "@slidepilot/1 "
EVENT_ENV = "SLIDEPILOT_EVENTS"
GRADE_NAMES = ("完美", "优秀", "不错", "还行", "差劲")


@dataclass(frozen=True, slots=True)
class Progress:
    total: int
    bpm: float
    first: float
    grades: tuple[int, ...] | None = None
    combo: int | None = None
    score: int | None = None
    complete: bool = False
    position: float | None = None
    last: float | None = None

    @property
    def judged(self) -> int:
        return sum(self.grades or ())

    @property
    def perfect(self) -> bool:
        return bool(self.complete and self.grades and self.grades[0] == self.total)

    def encode(self) -> str:
        return PREFIX + json.dumps(asdict(self), allow_nan=False, separators=(",", ":"))

    @classmethod
    def decode(cls, line: str) -> Progress | None:
        """Reject partial, malformed or inconsistent result data."""
        if not line.startswith(PREFIX) or len(line) > 1024:
            return None
        try:
            item = cls(**json.loads(line[len(PREFIX):]))
            if type(item.total) is not int or not 1 <= item.total <= MAX_NOTES or type(item.complete) is not bool:
                return None
            if not all(type(n) in (float, int) and math.isfinite(n) for n in (item.bpm, item.first)):
                return None
            if item.position is not None and (
                type(item.position) not in (int, float) or not -5 <= item.position <= 86400
            ):
                return None
            if item.last is not None and (
                type(item.last) not in (int, float) or not item.first < item.last <= 86400
            ):
                return None
            if not 1 <= item.bpm <= 3000 or not -.01 <= item.first <= 86400:
                return None
            if item.grades is None:
                return item if not item.complete and item.score is item.combo is None else None
            if not isinstance(item.grades, list) or len(item.grades) != len(GRADE_NAMES):
                return None
            if not all(type(n) is int and 0 <= n <= 2**31 - 1 for n in (*item.grades, item.score, item.combo)):
                return None
            if item.combo > item.judged or item.judged > item.total or (item.complete and item.judged != item.total):
                return None
            return replace(item, grades=tuple(item.grades))
        except (ValueError, TypeError, OverflowError, RecursionError):
            return None


def publish(music: Performance, total: int, frame: Frame | None = None, *,
            complete: bool = False, last: float | None = None) -> None:
    """Send snapshots between notes, never one message per game frame."""
    if os.environ.get(EVENT_ENV) != "1":
        return
    progress = Progress(
        total, music.bpm, music.notes[0].start,
        frame.grades if frame else None, frame.combo if frame else None,
        frame.score if frame else None, complete, frame.at if frame else None, last,
    )
    print(progress.encode(), flush=True)
