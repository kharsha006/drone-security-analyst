"""Extract a time range from a natural-language question (explicit rules, no guessing)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

_CLOCK = r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?"


@dataclass(frozen=True)
class TimeRange:
    start: datetime
    end: datetime


def _to_time(h: str, m: str | None, ap: str | None) -> time:
    hour, minute = int(h), int(m or 0)
    if ap:
        if not 1 <= hour <= 12:
            raise ValueError(f"invalid hour: {h}{ap}")
        hour = hour % 12 + (12 if ap == "pm" else 0)
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"invalid time: {h}:{m}")
    return time(hour, minute)


def parse_time_range(text: str, reference_date: date) -> TimeRange | None:
    """Supports: today, yesterday, YYYY-MM-DD, 'between A and B', 'at HH:MM' (+-5 min),
    'midnight'/'noon' (+-30 min). Raises ValueError for an invalid/reversed range."""
    t = text.lower()
    day, day_given = reference_date, False
    if re.search(r"\byesterday\b", t):
        day, day_given = reference_date - timedelta(days=1), True
    elif re.search(r"\btoday\b", t):
        day_given = True
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        day, day_given = date(int(m[1]), int(m[2]), int(m[3])), True

    def at(tm: time) -> datetime:
        return datetime.combine(day, tm)

    m = re.search(rf"between\s+{_CLOCK}\s+and\s+{_CLOCK}", t)
    if m:
        start, end = at(_to_time(*m.group(1, 2, 3))), at(_to_time(*m.group(4, 5, 6)))
        if end <= start:
            raise ValueError("time range end must be after start")
        return TimeRange(start, end)
    for word, tm, pad in (("midnight", time(0, 0), 30), ("noon", time(12, 0), 30)):
        if re.search(rf"\b{word}\b", t):
            c = at(tm)
            return TimeRange(c - timedelta(minutes=pad), c + timedelta(minutes=pad))
    m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", t)
    if m and (m[2] or m[3]):
        c = at(_to_time(*m.group(1, 2, 3)))
        return TimeRange(c - timedelta(minutes=5), c + timedelta(minutes=5))
    if day_given:
        return TimeRange(at(time(0, 0)), at(time(23, 59, 59)))
    return None
