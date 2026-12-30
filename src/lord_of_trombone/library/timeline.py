"""Read-only chart view model, shared by offline checks and the desktop inspector."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from lord_of_trombone.core import cli as helper


@dataclass
class Timeline:
    notes: list[helper.Note]
    span: float = 16
    start: float = field(init=False)
    left: float = field(init=False)
    right: float = field(init=False)
    first_index: int = field(init=False)

    def __post_init__(self):
        self.left = min(0.0, self.notes[0].start)
        self.right = max(note.end for note in self.notes) + .5
        if (not 0 < self.duration or not math.isfinite(self.duration)
                or math.ulp(max(abs(self.left), abs(self.right))) > .001):
            raise helper.AutoplayError("谱面时间范围无效。")
        # Keep all original rows visible. Center Home on the first playable segment.
        self.first_index = next((i for i, n in enumerate(self.notes) if n.end > 0), len(self.notes))
        self.first()

    @property
    def end(self):
        return min(self.right, self.start + self.span)

    @property
    def duration(self):
        return self.right - self.left

    def move(self, position):
        self.start = max(self.left, min(position, self.right - self.span))

    def first(self):
        index = self.first_index if self.first_index < len(self.notes) else 0
        self.move(self.notes[index].start - .75)

    def zoom(self, span: float, anchor: float = .5):
        position = self.start + (self.end - self.start) * anchor
        self.span = min(span, self.duration)
        self.move(position - self.span * anchor)

    def visible(self):
        for note in self.notes:
            if note.start >= self.end:
                break
            if note.end > self.start:
                yield note

    def overview(self, bins: int):
        counts = [0] * bins
        for n in self.notes:
            index = int((n.start - self.left) / self.duration * bins)
            counts[max(0, min(index, bins - 1))] += 1
        return counts


def clock(seconds):
    mins, secs = divmod(round(abs(seconds) * 10), 600)
    return f"{'-' if seconds < 0 else ''}{mins}:{secs / 10:04.1f}"


def pitch_name(steps):
    octave, note = divmod(round(steps), 12)
    return ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")[note] + str(octave + 4)
