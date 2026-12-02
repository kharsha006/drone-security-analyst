"""Groups per-frame observations into events.

Observation = one detection in one frame. Event = a meaningful activity spanning observations.
Without a tracker we only know "same class, same zone, close in time"; we never claim the
same physical person/vehicle. When a ``track_id`` is supplied it is used as grouping evidence.
"""
from __future__ import annotations

import hashlib
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable


@dataclass(frozen=True)
class Observation:
    frame_id: str
    timestamp: datetime
    class_name: str
    confidence: float
    location: str | None = None
    track_id: str | None = None
    video_id: str | None = None
    location_source: str = "unknown"

    def __post_init__(self) -> None:
        if not self.class_name:
            raise ValueError("class_name must be non-empty")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence out of range: {self.confidence}")


@dataclass(frozen=True)
class EventDraft:
    event_id: str
    object_category: str
    location: str | None
    start_time: datetime
    end_time: datetime
    frame_ids: tuple[str, ...]        # evidence references, in time order
    observation_count: int
    max_simultaneous: int             # most detections of this class in a single frame
    confidence: float                 # mean detection confidence
    grouping_basis: str               # "track_id" | "time_proximity_assumed"
    status: str                       # "open" | "closed"
    description: str
    track_id: str | None = None
    video_id: str | None = None
    event_type: str = "object_activity"
    severity: str = "low"
    location_source: str = "unknown"
    track_ids: tuple[str, ...] = ()

    @property
    def duration_seconds(self) -> float:
        return (self.end_time - self.start_time).total_seconds()


_VEHICLE_CLASSES = {"car", "truck", "bus", "motorcycle"}


def _event_id(category: str, location: str | None, track: str | None, start: datetime) -> str:
    # Deterministic: re-grouping the same observations never creates a new event ID.
    raw = f"{category}|{location}|{track}|{start.isoformat()}"
    return "EVT-" + hashlib.sha1(raw.encode()).hexdigest()[:10]


def _fmt(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S")


def _classify_event(cls: str, duration: float, peak: int) -> tuple[str, str]:
    if cls == "person":
        if peak >= 5:
            return "unusual_activity", "medium"
        if duration >= 60.0:
            return "loitering", "medium"
        return "person_detection", "low"
    if cls in _VEHICLE_CLASSES:
        return "vehicle_observation", "low"
    return "object_activity", "low"


def _build(run: list[Observation], gap: float, now: datetime | None) -> EventDraft:
    first, last = run[0], run[-1]
    frame_ids = tuple(dict.fromkeys(o.frame_id for o in run))
    per_frame = Counter(o.frame_id for o in run)
    peak = max(per_frame.values())
    basis = "track_id" if first.track_id else "time_proximity_assumed"
    where = f"near {first.location}" if first.location else "at an unknown location"
    basis_text = (f"Grouped by tracker ID {first.track_id}." if first.track_id else
                  f"Grouped by time proximity (gap <= {gap:g}s); the system cannot confirm "
                  f"that the same individual or object was present throughout.")
    desc = (f"{first.class_name} observed {where} from {_fmt(first.timestamp)} to "
            f"{_fmt(last.timestamp)} ({len(frame_ids)} frame(s), up to "
            f"{peak} detected at once). {basis_text}")
    open_ = now is not None and (now - last.timestamp).total_seconds() <= gap
    duration = (last.timestamp - first.timestamp).total_seconds()
    ev_type, sev = _classify_event(first.class_name, duration, peak)
    track_ids = tuple(dict.fromkeys(o.track_id for o in run if o.track_id))
    vid = first.video_id or (first.frame_id.split("_F", 1)[0] if "_F" in first.frame_id else None)
    return EventDraft(
        event_id=_event_id(first.class_name, first.location, first.track_id, first.timestamp),
        object_category=first.class_name, location=first.location,
        start_time=first.timestamp, end_time=last.timestamp, frame_ids=frame_ids,
        observation_count=len(run), max_simultaneous=peak,
        confidence=round(statistics.fmean(o.confidence for o in run), 3),
        grouping_basis=basis, status="open" if open_ else "closed",
        description=desc, track_id=first.track_id,
        video_id=vid, event_type=ev_type, severity=sev,
        location_source=first.location_source, track_ids=track_ids,
    )


def group_observations(observations: Iterable[Observation], max_gap_seconds: float = 5.0,
                       now: datetime | None = None) -> list[EventDraft]:
    """Group by (class, location, track_id), splitting where the time gap exceeds the limit."""
    if max_gap_seconds <= 0:
        raise ValueError("max_gap_seconds must be > 0")
    buckets: dict[tuple, list[Observation]] = defaultdict(list)
    for o in observations:
        buckets[(o.class_name, o.location, o.track_id)].append(o)
    events: list[EventDraft] = []
    for obs in buckets.values():
        obs.sort(key=lambda o: o.timestamp)
        run = [obs[0]]
        for o in obs[1:]:
            if (o.timestamp - run[-1].timestamp).total_seconds() > max_gap_seconds:
                events.append(_build(run, max_gap_seconds, now))
                run = [o]
            else:
                run.append(o)
        events.append(_build(run, max_gap_seconds, now))
    events.sort(key=lambda e: (e.start_time, e.event_id))
    return events
