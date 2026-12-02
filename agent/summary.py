"""Deterministic summaries built ONLY from stored events, alerts and frame captions."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

VEHICLES = {"car", "truck", "bus", "motorcycle"}


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def build_summary(events: list[dict], alerts: list[dict], frames: list[dict],
                  start: datetime | None = None, end: datetime | None = None) -> str:
    if not events and not frames:
        return "No indexed frames or events were found for this period, so there is nothing to summarize."
    if not events:
        return (f"{len(frames)} frame(s) were indexed but no events were recorded "
                f"in this period.")
    s = start or min(_t(e["start_time"]) for e in events)
    e_ = end or max(_t(e["end_time"]) for e in events)
    head = (f"Between {s:%Y-%m-%d %H:%M:%S} and {e_:%Y-%m-%d %H:%M:%S}: {len(frames)} frame(s) "
            f"indexed, {len(events)} event(s) recorded, {len(alerts)} alert(s) raised.")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for ev in sorted(events, key=lambda x: x["start_time"]):
        groups[(ev["object_category"], ev.get("location"))].append(ev)
    parts = []
    for (cat, loc), evs in sorted(groups.items(), key=lambda kv: kv[1][0]["start_time"]):
        where = f"near {loc}" if loc else "at an unknown location"
        times = []
        for ev in evs:
            a, b = _t(ev["start_time"]), _t(ev["end_time"])
            times.append(f"{a:%H:%M:%S}" if a == b else f"{a:%H:%M:%S}-{b:%H:%M:%S}")
        peak = max(ev.get("max_simultaneous", 1) for ev in evs)
        extra = f"; up to {peak} detected at once" if peak > 1 else ""
        parts.append(f"{len(evs)} {cat} event{'s' if len(evs) != 1 else ''} {where} "
                     f"({', '.join(times)}{extra})")
    text = [head, "Events: " + "; ".join(parts) + "."]
    if alerts:
        al = [f"{a['alert_type']} ({a['severity']})"
              + (f" near {a['location']}" if a.get("location") else "")
              + f" at {_t(a['timestamp']):%H:%M:%S}" for a in sorted(alerts, key=lambda x: x["timestamp"])]
        text.append("Alerts: " + "; ".join(al) + ".")
    caps = list(dict.fromkeys(f["caption"] for f in frames if f.get("caption")))[:3]
    if caps:
        text.append("AI-generated frame descriptions include: " + "; ".join(f'"{c}"' for c in caps) + ".")
    tracked_ids = {tid for f in frames for tid in (f.get("track_ids") or []) if tid}
    if any(cat in VEHICLES for cat, _ in groups):
        if tracked_ids:
            text.append(
                f"Tracking assigned {len(tracked_ids)} distinct track ID(s) across frames; "
                "track continuity helps group continuous motion but does not verify physical vehicle identity."
            )
        else:
            text.append("Vehicle observations are class-level sightings; whether any of them are the "
                        "same physical vehicle has not been established.")
    return " ".join(text)


def build_structured_summary(video: dict, events: list[dict], alerts: list[dict], frames: list[dict]) -> dict:
    """Structured post-processing summary built strictly from stored DB records."""
    obj_counts = Counter(obj for f in frames for obj in (f.get("detected_objects") or []))
    vehicle_obs = sum(obj_counts.get(c, 0) for c in VEHICLES)

    unique_tracks_by_class: dict[str, set[str]] = defaultdict(set)
    for f in frames:
        for cls, tid in zip(f.get("detected_objects") or [], f.get("track_ids") or []):
            if tid:
                unique_tracks_by_class[cls].add(tid)
    all_tracks = sorted({tid for tids in unique_tracks_by_class.values() for tid in tids})

    zones: list[dict] = []
    seen_z: set[tuple] = set()
    for f in frames:
        key = (f.get("location") or "Unknown location", f.get("location_source") or "unknown")
        if key not in seen_z:
            seen_z.add(key)
            zones.append({"location": key[0], "location_source": key[1]})

    important_timestamps = [
        {"kind": "alert", "id": a["alert_id"], "timestamp": a["timestamp"],
         "label": f"{a.get('title') or a['alert_type']} ({a['severity']})"}
        for a in sorted(alerts, key=lambda x: x["timestamp"])
    ] + [
        {"kind": "event", "id": e["event_id"], "timestamp": e["start_time"],
         "label": f"{e['object_category']} near {e.get('location') or 'unknown location'}"}
        for e in sorted(events, key=lambda x: x["start_time"])[:10]
    ]

    return {
        "video_id": video["video_id"],
        "filename": video.get("filename"),
        "duration_seconds": video.get("duration_seconds", 0.0),
        "frames": len(frames),
        "events": len(events),
        "alerts": len(alerts),
        "objects_detected": dict(obj_counts),
        "vehicle_observations": vehicle_obs,
        "unique_tracked_objects": {k: len(v) for k, v in unique_tracks_by_class.items()},
        "unique_track_count": len(all_tracks),
        "monitoring_zones": zones,
        "important_timestamps": important_timestamps,
        "summary": build_summary(events, alerts, frames),
    }
