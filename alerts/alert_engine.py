"""Configurable rule-based alert engine. An alert is produced only if its rule is satisfied."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, fields
from datetime import datetime, time
from pathlib import Path
from typing import Iterable, Sequence

from events.event_processor import EventDraft

SEVERITIES = {"low", "medium", "high", "critical"}
RULES = (
    "night_activity",
    "restricted_zone_entry",
    "loitering",
    "repeated_vehicle_observation",
    "sensitive_area_person",
    "unusual_activity",
)
VEHICLES = ("car", "truck", "bus", "motorcycle")


def _norm(v: str | None) -> str | None:
    return v.strip().lower() if v else None


@dataclass(frozen=True)
class RulesConfig:
    night_start: time = time(22, 0)
    night_end: time = time(6, 0)
    night_classes: tuple[str, ...] = ("person",)
    night_zones: tuple[str, ...] | None = None
    restricted_zones: tuple[str, ...] = ()
    restricted_classes: tuple[str, ...] = ("person",) + VEHICLES + ("bicycle",)
    sensitive_zones: tuple[str, ...] = ()
    loiter_classes: tuple[str, ...] = ("person",)
    loiter_zones: tuple[str, ...] | None = None
    loiter_seconds: float = 60.0
    loiter_min_observations: int = 2
    vehicle_classes: tuple[str, ...] = VEHICLES
    repeated_min_count: int = 2
    repeated_min_separation_seconds: float = 300.0
    unusual_person_count: int = 5
    enabled: dict = field(default_factory=lambda: {r: True for r in RULES})

    def __post_init__(self) -> None:
        if self.loiter_seconds <= 0 or self.repeated_min_separation_seconds < 0:
            raise ValueError("durations must be positive")
        if self.loiter_min_observations < 2:
            raise ValueError("loitering needs >= 2 observations (never a single frame)")
        if self.repeated_min_count < 2:
            raise ValueError("repeated_min_count must be >= 2")
        if self.unusual_person_count < 2:
            raise ValueError("unusual_person_count must be >= 2")
        bad = set(self.enabled) - set(RULES)
        if bad:
            raise ValueError(f"unknown rule(s) in 'enabled': {sorted(bad)}")

    @classmethod
    def from_dict(cls, data: dict) -> "RulesConfig":
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown config key(s): {sorted(unknown)}")
        kw = dict(data)
        for k in ("night_start", "night_end"):
            if k in kw:
                kw[k] = time.fromisoformat(str(kw[k]))
        for k in ("night_classes", "night_zones", "restricted_zones", "restricted_classes",
                  "sensitive_zones", "loiter_classes", "loiter_zones", "vehicle_classes"):
            if kw.get(k) is not None:
                kw[k] = tuple(kw[k])
        if "enabled" in kw:
            kw["enabled"] = {**{r: True for r in RULES}, **kw["enabled"]}
        return cls(**kw)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "RulesConfig":
        import yaml
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(yaml.safe_load(fh) or {})


@dataclass(frozen=True)
class AlertDraft:
    alert_id: str
    alert_type: str
    severity: str
    timestamp: datetime
    location: str | None
    description: str
    supporting_frame_ids: tuple[str, ...]
    event_id: str | None
    dedupe_key: str
    acknowledged: bool = False
    title: str = ""
    video_id: str | None = None
    location_source: str = "unknown"
    status: str = "new"

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"invalid severity: {self.severity}")


def is_night(t: time, start: time, end: time) -> bool:
    return start <= t < end if start <= end else (t >= start or t < end)


def _alert(kind, severity, ts, loc, desc, frames, event_id, key,
           title: str = "", video_id: str | None = None, location_source: str = "unknown") -> AlertDraft:
    clean_title = title or kind.replace("_", " ").title()
    return AlertDraft(
        "ALT-" + hashlib.sha1(key.encode()).hexdigest()[:10], kind, severity,
        ts, loc, desc, tuple(frames), event_id, key,
        title=clean_title, video_id=video_id, location_source=location_source,
    )


class AlertEngine:
    def __init__(self, rules: RulesConfig | None = None):
        self.rules = rules or RulesConfig()

    def _on(self, name: str) -> bool:
        return bool(self.rules.enabled.get(name, True))

    def evaluate(self, events: Sequence[EventDraft],
                 existing_keys: Iterable[str] = ()) -> list[AlertDraft]:
        """Return new alerts only; keys already present (ongoing/known events) are skipped."""
        drafts: list[AlertDraft] = []
        for e in events:
            if self._on("night_activity"):
                drafts += self._night(e)
            if self._on("restricted_zone_entry"):
                drafts += self._restricted(e)
            if self._on("sensitive_area_person"):
                drafts += self._sensitive(e)
            if self._on("loitering"):
                drafts += self._loiter(e)
            if self._on("unusual_activity"):
                drafts += self._unusual(e)
        if self._on("repeated_vehicle_observation"):
            drafts += self._repeated(events)
        seen, out = set(existing_keys), []
        for d in sorted(drafts, key=lambda a: (a.timestamp, a.alert_id)):
            if d.dedupe_key not in seen:
                seen.add(d.dedupe_key)
                out.append(d)
        return out

    def _in_zones(self, loc: str | None, zones: tuple[str, ...] | None) -> bool:
        if not loc:  # location must be established for any zone-based rule
            return False
        return zones is None or _norm(loc) in {_norm(z) for z in zones}

    def _night(self, e: EventDraft) -> list[AlertDraft]:
        r = self.rules
        if (e.object_category in r.night_classes and self._in_zones(e.location, r.night_zones)
                and is_night(e.start_time.time(), r.night_start, r.night_end)):
            return [_alert("night_activity", "high", e.start_time, e.location,
                           f"{e.object_category} detected near {e.location} at "
                           f"{e.start_time:%H:%M:%S}, inside nighttime hours "
                           f"({r.night_start:%H:%M}-{r.night_end:%H:%M}).",
                           e.frame_ids, e.event_id, f"night_activity:{e.event_id}",
                           title=f"Nighttime {e.object_category.title()} Activity — {e.location}",
                           video_id=e.video_id, location_source=e.location_source)]
        return []

    def _restricted(self, e: EventDraft) -> list[AlertDraft]:
        r = self.rules
        if (r.restricted_zones and e.object_category in r.restricted_classes
                and self._in_zones(e.location, r.restricted_zones)):
            sev = "high" if e.object_category == "person" else "medium"
            return [_alert("restricted_zone_entry", sev, e.start_time, e.location,
                           f"{e.object_category} observed in restricted zone '{e.location}' at "
                           f"{e.start_time:%H:%M:%S}. Zone is the drone's monitored location "
                           f"at capture time, not a per-object position.",
                           e.frame_ids, e.event_id, f"restricted_zone:{e.event_id}",
                           title=f"Restricted Zone Entry — {e.location}",
                           video_id=e.video_id, location_source=e.location_source)]
        return []

    def _sensitive(self, e: EventDraft) -> list[AlertDraft]:
        r = self.rules
        if (r.sensitive_zones and e.object_category == "person"
                and self._in_zones(e.location, r.sensitive_zones)):
            return [_alert("sensitive_area_person", "high", e.start_time, e.location,
                           f"Person detected in configured sensitive area '{e.location}' at "
                           f"{e.start_time:%H:%M:%S}.",
                           e.frame_ids, e.event_id, f"sensitive_area:{e.event_id}",
                           title=f"Sensitive Area Person Detection — {e.location}",
                           video_id=e.video_id, location_source=e.location_source)]
        return []

    def _loiter(self, e: EventDraft) -> list[AlertDraft]:
        r = self.rules
        if (e.object_category in r.loiter_classes and self._in_zones(e.location, r.loiter_zones)
                and len(e.frame_ids) >= r.loiter_min_observations
                and e.duration_seconds >= r.loiter_seconds):
            basis = (f"tracked by ID {e.track_id}" if e.track_id else
                     "continuity assumed from time proximity (no tracker)")
            return [_alert("loitering", "medium", e.start_time, e.location,
                           f"{e.object_category} present near {e.location} for "
                           f"{e.duration_seconds:.0f}s (threshold {r.loiter_seconds:g}s) across "
                           f"{len(e.frame_ids)} frames; {basis}.",
                           e.frame_ids, e.event_id, f"loitering:{e.event_id}",
                           title=f"Loitering Detected — {e.location}",
                           video_id=e.video_id, location_source=e.location_source)]
        return []

    def _unusual(self, e: EventDraft) -> list[AlertDraft]:
        r = self.rules
        if e.object_category == "person" and e.max_simultaneous >= r.unusual_person_count:
            where = e.location or "Unknown location"
            return [_alert("unusual_activity", "medium", e.start_time, e.location,
                           f"Unusual crowd/group activity: up to {e.max_simultaneous} people "
                           f"detected simultaneously near {where} at {e.start_time:%H:%M:%S}.",
                           e.frame_ids, e.event_id, f"unusual_activity:{e.event_id}",
                           title=f"Unusual Crowd Activity — {where}",
                           video_id=e.video_id, location_source=e.location_source)]
        return []

    def _repeated(self, events: Sequence[EventDraft]) -> list[AlertDraft]:
        r = self.rules
        groups: dict[tuple, list[EventDraft]] = {}
        for e in events:
            if e.object_category in r.vehicle_classes:
                groups.setdefault((e.object_category, e.location), []).append(e)
        out = []
        for (cls, loc), evs in groups.items():
            evs.sort(key=lambda e: e.start_time)
            counted = [evs[0]]
            for e in evs[1:]:
                if (e.start_time - counted[-1].end_time).total_seconds() >= r.repeated_min_separation_seconds:
                    counted.append(e)
            if len(counted) >= r.repeated_min_count:
                where = f"near {loc}" if loc else "at an unknown location"
                times = ", ".join(f"{e.start_time:%H:%M:%S}" for e in counted)
                out.append(_alert(
                    "repeated_vehicle_observation", "medium", counted[-1].start_time, loc,
                    f"{len(counted)} separate {cls} observations {where} at {times}. These are "
                    f"similar-vehicle observations only; the system cannot establish whether "
                    f"they are the same physical vehicle without tracking or identification "
                    f"evidence.",
                    [f for e in counted for f in e.frame_ids], counted[-1].event_id,
                    f"repeated_vehicle:{cls}:{loc}:{counted[0].start_time:%Y-%m-%d}",
                    title=f"Repeated {cls.title()} Sightings — {loc or 'Unknown location'}",
                    video_id=counted[-1].video_id, location_source=counted[-1].location_source))
        return out
