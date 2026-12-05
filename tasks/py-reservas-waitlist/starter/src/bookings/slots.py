"""Time slots on a given day, in minutes after midnight."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse_time(text: str) -> int:
    """``"19:30"`` becomes 1170."""
    match = _TIME_RE.match(text)
    if match is None:
        raise ValueError(f"invalid time {text!r}, expected HH:MM")
    return int(match.group(1)) * 60 + int(match.group(2))


def format_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass(frozen=True, order=True)
class Slot:
    day: str
    start: int
    end: int

    @classmethod
    def parse(cls, day: str, start: str, end: str) -> Slot:
        # Days are compared as text, so only one spelling of each day may get in.
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError(f"invalid day {day!r}, expected YYYY-MM-DD")
        slot = cls(day, parse_time(start), parse_time(end))
        if slot.end <= slot.start:
            raise ValueError("a slot must end after it starts")
        return slot

    @property
    def minutes(self) -> int:
        return self.end - self.start

    @property
    def week(self) -> tuple[int, int]:
        """ISO year and week number."""
        iso = date.fromisoformat(self.day).isocalendar()
        return iso.year, iso.week

    def overlaps(self, other: Slot) -> bool:
        return self.day == other.day and self.start < other.end and other.start < self.end

    def __str__(self) -> str:
        return f"{self.day} {format_time(self.start)}-{format_time(self.end)}"
