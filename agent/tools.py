"""Database-backed agent tools: validated inputs, structured outputs, explicit empty results."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data_source import DataSource
from .summary import build_summary

logger = logging.getLogger(__name__)

VEHICLE_CLASSES = ("car", "truck", "bus", "motorcycle")
KNOWN_CLASSES = ("person", "car", "truck", "bus", "motorcycle", "bicycle")
_ALIASES = {"people": "person", "persons": "person", "man": "person", "men": "person",
            "woman": "person", "women": "person", "pedestrian": "person", "pedestrians": "person"}
MAX_SCAN = 1000


def normalize_classes(name: str) -> tuple[str, ...]:
    n = name.strip().lower()
    if n in ("vehicle", "vehicles"):
        return VEHICLE_CLASSES
    n = _ALIASES.get(n, n)
    for cand in (n, n[:-1], n[:-2]):
        if cand in KNOWN_CLASSES:
            return (cand,)
    raise ValueError(f"unsupported object class '{name}'. Supported: {list(KNOWN_CLASSES)} or 'vehicle'")


def _dt(value: str | None, name: str) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"'{name}' must be an ISO-8601 datetime, got '{value}'") from None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    properties: dict
    required: tuple = ()


_S = lambda d: {"type": "string", "description": d}  # noqa: E731
_TIME = {"start": _S("ISO-8601 start datetime, e.g. 2026-12-01T09:00:00"),
         "end": _S("ISO-8601 end datetime")}
_LIMIT = {"limit": {"type": "integer", "description": "max results (1-200, default 20)"}}

SPECS = {s.name: s for s in [
    ToolSpec("search_videos", "List uploaded/processed videos and their metadata and counts.",
             {"status": _S("optional status: pending, processing, completed, failed")}),
    ToolSpec("search_frames", "Search indexed video frames by object class, location, video_id, caption text and time.",
             {"object_class": _S("person, car, truck, bus, motorcycle, bicycle or vehicle"),
              "location": _S("monitored zone, e.g. Main Gate"), "description": _S("text in the caption"),
              "video_id": _S("optional video ID"), **_TIME, **_LIMIT}),
    ToolSpec("search_events", "Search grouped security events.",
             {"object_category": _S("object class"), "location": _S("zone"),
              "video_id": _S("optional video ID"), **_TIME, **_LIMIT}),
    ToolSpec("count_detected_objects",
             "Count per-frame detections and unique tracked IDs of an object class.",
             {"object_class": _S("class or 'vehicle'; omit for all classes"),
              "location": _S("optional monitored zone filter"),
              "video_id": _S("optional video ID"), **_TIME}),
    ToolSpec("get_event_details", "Full details of one event by ID.", {"event_id": _S("event ID")}, ("event_id",)),
    ToolSpec("get_alerts", "Retrieve security alerts.",
             {"alert_type": _S("night_activity, restricted_zone_entry, loitering, repeated_vehicle_observation, sensitive_area_person, unusual_activity"),
              "severity": _S("optional severity: critical, high, medium, low"),
              "video_id": _S("optional video ID"), **_TIME, **_LIMIT}),
    ToolSpec("get_telemetry", "Retrieve (simulated) drone telemetry records.",
             {"video_id": _S("optional video ID"), **_TIME, **_LIMIT}),
    ToolSpec("summarize_activity", "Summarize events, alerts and captions for a period.",
             {"location": _S("optional monitored zone filter"),
              "video_id": _S("optional video ID"), **_TIME}),
    ToolSpec("get_historical_observations", "Chronological per-frame observations (detections).",
             {"object_class": _S("class or 'vehicle'"), "location": _S("zone"),
              "video_id": _S("optional video ID"), **_TIME, **_LIMIT}),
]}


def _frame_view(f: dict) -> dict:
    return {k: f.get(k) for k in ("frame_id", "video_id", "timestamp", "location", "location_source",
                                  "caption", "detected_objects", "track_ids")}


class SecurityTools:
    def __init__(self, ds: DataSource):
        self.ds = ds

    # ---- schema exposure -------------------------------------------------
    def openai_schemas(self) -> list[dict]:
        return [{"type": "function", "function": {
            "name": s.name, "description": s.description,
            "parameters": {"type": "object", "properties": s.properties,
                           "required": list(s.required), "additionalProperties": False}}}
            for s in SPECS.values()]

    # ---- validated dispatch ---------------------------------------------
    def call(self, name: str, args: dict | None = None) -> dict:
        spec = SPECS.get(name)
        if spec is None:
            return {"ok": False, "error": f"unknown tool '{name}'"}
        args = dict(args or {})
        try:
            self._validate(spec, args)
            return getattr(self, f"_{name}")(args)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # never crash the agent; surface the failure
            logger.exception("Tool %s failed", name)
            return {"ok": False, "error": f"internal error in {name}: {exc}"}

    @staticmethod
    def _validate(spec: ToolSpec, args: dict) -> None:
        extra = set(args) - set(spec.properties)
        if extra:
            raise ValueError(f"unexpected argument(s): {sorted(extra)}")
        for r in spec.required:
            if not args.get(r):
                raise ValueError(f"missing required argument '{r}'")
        for k, v in args.items():
            if v is None:
                continue
            want = spec.properties[k]["type"]
            if want == "string" and not isinstance(v, str):
                raise ValueError(f"'{k}' must be a string")
            if want == "integer" and (isinstance(v, bool) or not isinstance(v, int)):
                raise ValueError(f"'{k}' must be an integer")
        if "limit" in args and args["limit"] is not None and not 1 <= args["limit"] <= 200:
            raise ValueError("'limit' must be between 1 and 200")

    # ---- helpers ----------------------------------------------------------
    @staticmethod
    def _range(a: dict):
        s, e = _dt(a.get("start"), "start"), _dt(a.get("end"), "end")
        if s and e and s > e:
            raise ValueError("'start' must not be after 'end'")
        return s, e

    def _frames(self, a: dict, limit: int) -> list[dict]:
        s, e = self._range(a)
        classes = normalize_classes(a["object_class"]) if a.get("object_class") else (None,)
        merged: dict[str, dict] = {}
        for c in classes:
            for f in self.ds.search_frames(
                object_class=c, location=a.get("location"),
                description=a.get("description"), video_id=a.get("video_id"),
                start=s, end=e, limit=limit,
            ):
                merged[f["frame_id"]] = f
        return sorted(merged.values(), key=lambda f: f["timestamp"])[:limit]

    @staticmethod
    def _wrap(items: list, label: str, **extra) -> dict:
        msg = f"Found {len(items)} {label}." if items else f"No matching {label} found."
        return {"ok": True, "count": len(items), "results": items, "message": msg, **extra}

    # ---- tools --------------------------------------------------------------
    def _search_videos(self, a):
        if not hasattr(self.ds, "list_videos"):
            return self._wrap([], "videos")
        vids = self.ds.list_videos()
        if a.get("status"):
            st_f = a["status"].strip().lower()
            vids = [v for v in vids if v.get("status", "").lower() == st_f]
        return self._wrap(vids, "videos")

    def _search_frames(self, a):
        return self._wrap([_frame_view(f) for f in self._frames(a, a.get("limit") or 20)], "frames")

    def _search_events(self, a):
        s, e = self._range(a)
        classes = normalize_classes(a["object_category"]) if a.get("object_category") else (None,)
        evs: dict[str, dict] = {}
        for c in classes:
            kw = {"object_category": c, "location": a.get("location"), "start": s, "end": e,
                  "limit": a.get("limit") or 20}
            if a.get("video_id"):
                kw["video_id"] = a["video_id"]
            for ev in self.ds.list_events(**kw):
                evs[ev["event_id"]] = ev
        return self._wrap(sorted(evs.values(), key=lambda x: x["start_time"]), "events")

    def _count_detected_objects(self, a):
        loc = a.get("location")
        vid = a.get("video_id")
        frames = self._frames({**a, "description": None, "location": loc, "video_id": vid}, MAX_SCAN)
        classes = normalize_classes(a["object_class"]) if a.get("object_class") else None
        by_class: dict[str, int] = {}
        unique_tracks: set[str] = set()
        frames_with, peak = 0, 0
        for f in frames:
            objs = f.get("detected_objects", [])
            tids = f.get("track_ids") or [None] * len(objs)
            inframe = []
            for c, tid in zip(objs, tids):
                if classes is None or c in classes:
                    inframe.append(c)
                    if tid:
                        unique_tracks.add(tid)
            for c in inframe:
                by_class[c] = by_class.get(c, 0) + 1
            if inframe:
                frames_with += 1
                peak = max(peak, len(inframe))
        s, e = self._range(a)
        n_events = 0
        for c in (classes or (None,)):
            ev_kw = {"object_category": c, "location": loc, "start": s, "end": e, "limit": MAX_SCAN}
            if vid:
                ev_kw["video_id"] = vid
            n_events += len(self.ds.list_events(**ev_kw))
        total = sum(by_class.values())
        return {"ok": True, "detections_total": total, "by_class": by_class,
                "frames_with_class": frames_with, "max_in_single_frame": peak,
                "unique_tracked_objects": len(unique_tracks),
                "events": n_events, "truncated": len(frames) >= MAX_SCAN,
                "frame_ids": [f["frame_id"] for f in frames
                              if any(c in (classes or by_class) for c in f.get("detected_objects", []))][:50],
                "message": (f"{total} detection(s) across {frames_with} frame(s). These are per-frame "
                            f"detections, not a count of unique people or vehicles.")}

    def _get_event_details(self, a):
        ev = self.ds.get_event(a["event_id"])
        if ev is None:
            return {"ok": False, "error": f"no event with ID '{a['event_id']}'"}
        return {"ok": True, "event": ev}

    def _get_alerts(self, a):
        s, e = self._range(a)
        kw = {"alert_type": a.get("alert_type"), "start": s, "end": e, "limit": a.get("limit") or 20}
        if a.get("video_id"):
            kw["video_id"] = a["video_id"]
        if a.get("severity"):
            kw["severity"] = a["severity"]
        rows = self.ds.list_alerts(**kw)
        if a.get("severity") and not hasattr(self.ds, "list_videos"):  # InMemoryDataSource fallback filter
            sev_l = a["severity"].strip().lower()
            rows = [r for r in rows if r.get("severity", "").lower() == sev_l]
        return self._wrap(rows, "alerts")

    def _get_telemetry(self, a):
        s, e = self._range(a)
        kw = {"start": s, "end": e, "limit": a.get("limit") or 20}
        if a.get("video_id"):
            kw["video_id"] = a["video_id"]
        recs = self.ds.list_telemetry(**kw)
        return self._wrap(recs, "telemetry records",
                          note="Telemetry is SIMULATED; no real drone hardware is connected.")

    def _summarize_activity(self, a):
        s, e = self._range(a)
        loc = a.get("location")
        vid = a.get("video_id")
        ev_kw = {"location": loc, "start": s, "end": e, "limit": MAX_SCAN}
        al_kw = {"start": s, "end": e, "limit": MAX_SCAN}
        fr_kw = {"location": loc, "video_id": vid, "start": s, "end": e, "limit": MAX_SCAN}
        if vid:
            ev_kw["video_id"] = vid
            al_kw["video_id"] = vid
        events = self.ds.list_events(**ev_kw)
        alerts = self.ds.list_alerts(**al_kw)
        if loc:
            loc_l = loc.strip().lower()
            alerts = [x for x in alerts if loc_l in (x.get("location") or "").lower()]
        frames = self.ds.search_frames(**fr_kw)
        return {"ok": True, "summary": build_summary(events, alerts, frames, s, e),
                "event_ids": [x["event_id"] for x in events], "alert_ids": [x["alert_id"] for x in alerts],
                "frame_ids": [f["frame_id"] for f in frames][:50]}

    def _get_historical_observations(self, a):
        classes = normalize_classes(a["object_class"]) if a.get("object_class") else None
        obs = []
        for f in self._frames(a, a.get("limit") or 20):
            objs = f.get("detected_objects", [])
            confs = f.get("confidence_scores", [])
            tids = f.get("track_ids") or [None] * len(objs)
            for c, conf, tid in zip(objs, confs, tids):
                if classes is None or c in classes:
                    obs.append({"frame_id": f["frame_id"], "video_id": f.get("video_id"),
                                "timestamp": f["timestamp"], "object_class": c,
                                "confidence": conf, "track_id": tid, "location": f.get("location")})
        return self._wrap(obs, "observations")


def collect_evidence(obj: Any, out: dict | None = None) -> dict:
    """Recursively gather frame/event/alert IDs referenced in tool outputs."""
    out = out if out is not None else {"frame_ids": [], "event_ids": [], "alert_ids": []}
    def add(key, val):
        if val and val not in out[key]:
            out[key].append(val)
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "frame_id": add("frame_ids", v)
            elif k in ("frame_ids", "supporting_frame_ids"):
                for x in v: add("frame_ids", x)
            elif k == "event_id": add("event_ids", v)
            elif k == "event_ids":
                for x in v: add("event_ids", x)
            elif k == "alert_id": add("alert_ids", v)
            elif k == "alert_ids":
                for x in v: add("alert_ids", x)
            else: collect_evidence(v, out)
    elif isinstance(obj, list):
        for v in obj: collect_evidence(v, out)
    return out
