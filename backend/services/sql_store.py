"""SQLAlchemy-backed implementation of PipelineStore, the agent DataSource and ConversationStore."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import joinedload, selectinload

from alerts.alert_engine import AlertDraft
from database.db import Database
from database.models import (Alert, Conversation, ConversationMessage, Detection, Event, Frame,
                             MonitoringZone, Telemetry, Video)
from database.repositories import (MAX_LIMIT, StatsRepository, TelemetryRepository, VideoRepository,
                                   ZoneRepository, _check_range)
from events.event_processor import EventDraft
from indexing.frame_indexer import FrameIndexer
from telemetry.simulator import DEFAULT_ZONES


def _video_dict(v: Video, counts: dict | None = None) -> dict:
    c = counts or {}
    return {
        "video_id": v.video_id, "filename": v.filename, "status": v.status, "fps": v.fps,
        "frame_count": v.frame_count, "duration_seconds": v.duration_seconds,
        "start_time": v.start_time.isoformat(), "error": v.error,
        "processing_interval": getattr(v, "processing_interval", 1.0) or 1.0,
        "location_source": getattr(v, "location_source", "unknown") or "unknown",
        "configured_zone": getattr(v, "configured_zone", None),
        "created_at": v.created_at.isoformat() if getattr(v, "created_at", None) else None,
        "frames_indexed": c.get("frames_indexed", 0),
        "detections_count": c.get("detections_count", 0),
        "unique_tracked_vehicles": c.get("unique_tracked_vehicles", 0),
        "events_count": c.get("events_count", 0),
        "alerts_count": c.get("alerts_count", 0),
    }


def _event_dict(e: Event) -> dict:
    dets = sorted(e.detections, key=lambda d: d.frame.timestamp)
    frame_ids = list(dict.fromkeys(d.frame_id for d in dets))
    per_frame = Counter(d.frame_id for d in dets)
    track_ids = list(getattr(e, "track_ids", None) or [])
    if not track_ids:
        track_ids = list(dict.fromkeys(d.track_id for d in dets if d.track_id))
    vid = getattr(e, "video_id", None) or (dets[0].frame.video_id if dets and dets[0].frame else None)
    return {
        "event_id": e.event_id, "video_id": vid,
        "event_type": getattr(e, "event_type", "object_activity") or "object_activity",
        "severity": getattr(e, "severity", "low") or "low",
        "object_category": e.object_category, "location": e.location,
        "location_source": getattr(e, "location_source", "unknown") or "unknown",
        "start_time": e.start_time.isoformat(), "end_time": e.end_time.isoformat(),
        "description": e.description, "status": e.status, "confidence": e.confidence,
        "grouping_basis": e.grouping_basis, "frame_ids": frame_ids, "track_ids": track_ids,
        "observation_count": len(dets), "max_simultaneous": max(per_frame.values(), default=0),
    }


def _alert_dict(a: Alert) -> dict:
    status = getattr(a, "status", None) or ("acknowledged" if a.acknowledged else "new")
    return {
        "alert_id": a.alert_id, "alert_type": a.alert_type,
        "title": getattr(a, "title", None) or a.alert_type.replace("_", " ").title(),
        "severity": a.severity, "timestamp": a.timestamp.isoformat(),
        "location": a.location,
        "location_source": getattr(a, "location_source", "unknown") or "unknown",
        "description": a.description,
        "supporting_frame_ids": list(a.supporting_frame_ids or []),
        "event_id": a.event_id, "video_id": getattr(a, "video_id", None),
        "acknowledged": a.acknowledged, "status": status,
    }


class SqlRepository:
    def __init__(self, db: Database):
        self.db = db
        self.indexer = FrameIndexer(db)

    # ---- videos -----------------------------------------------------------------
    def register_video(self, video_id, info, start_time, status="pending", **kw):
        self.indexer.register_video(video_id, info, start_time, status, **kw)

    def set_video_status(self, video_id, status, error=None, **kw):
        self.indexer.set_video_status(video_id, status, error, **kw)

    def _video_counts(self, s) -> dict[str, dict[str, int]]:
        frames = dict(s.execute(select(Frame.video_id, func.count()).group_by(Frame.video_id)).all())
        dets = dict(s.execute(
            select(Frame.video_id, func.count(Detection.id))
            .join(Detection, Detection.frame_id == Frame.frame_id)
            .group_by(Frame.video_id)
        ).all())
        tracked_veh = dict(s.execute(
            select(Frame.video_id, func.count(func.distinct(Detection.track_id)))
            .join(Detection, Detection.frame_id == Frame.frame_id)
            .where(Detection.track_id.is_not(None),
                   Detection.class_name.in_(("car", "truck", "bus", "motorcycle")))
            .group_by(Frame.video_id)
        ).all())
        evs = dict(s.execute(
            select(Event.video_id, func.count()).where(Event.video_id.is_not(None)).group_by(Event.video_id)
        ).all())
        als = dict(s.execute(
            select(Alert.video_id, func.count()).where(Alert.video_id.is_not(None)).group_by(Alert.video_id)
        ).all())
        all_ids = set(frames) | set(dets) | set(evs) | set(als)
        return {vid: {
            "frames_indexed": frames.get(vid, 0),
            "detections_count": dets.get(vid, 0),
            "unique_tracked_vehicles": tracked_veh.get(vid, 0),
            "events_count": evs.get(vid, 0),
            "alerts_count": als.get(vid, 0),
        } for vid in all_ids}

    def get_video(self, video_id: str) -> dict | None:
        with self.db.session_scope() as s:
            v = VideoRepository(s).get(video_id)
            if not v:
                return None
            counts = self._video_counts(s).get(video_id)
            return _video_dict(v, counts)

    def list_videos(self) -> list[dict]:
        with self.db.session_scope() as s:
            counts = self._video_counts(s)
            return [_video_dict(v, counts.get(v.video_id)) for v in VideoRepository(s).list()]

    # ---- frames -------------------------------------------------------------------
    def index_frame(self, frame, detections, caption, telemetry=None, **kw) -> bool:
        return self.indexer.index_frame(frame, detections, caption, telemetry, **kw)

    def search_frames(self, **filters) -> list[dict]:
        return self.indexer.search(**filters)

    def get_frame(self, frame_id: str) -> dict | None:
        return self.indexer.get(frame_id)

    def paginated_frames(
        self, *, video_id: str | None = None, object_class: str | None = None,
        min_confidence: float = 0.0, location: str | None = None,
        description: str | None = None, start=None, end=None,
        track_id: str | None = None, event_category: str | None = None,
        alert_severity: str | None = None,
        offset: int = 0, limit: int = 24,
    ) -> dict:
        from database.repositories import FrameRepository
        with self.db.session_scope() as s:
            repo = FrameRepository(s)
            all_rows = repo.search(
                video_id=video_id, object_class=object_class,
                min_confidence=min_confidence, location=location,
                description=description, start=start, end=end,
                track_id=track_id, event_category=event_category,
                offset=0, limit=MAX_LIMIT,
            )
            if alert_severity and alert_severity.strip():
                sev_l = alert_severity.strip().lower()
                stmt = select(Alert).where(Alert.severity == sev_l)
                if video_id:
                    stmt = stmt.where(Alert.video_id == video_id)
                alert_fids: set[str] = set()
                for al in s.scalars(stmt):
                    alert_fids.update(al.supporting_frame_ids or [])
                all_rows = [f for f in all_rows if f.frame_id in alert_fids]
            total = len(all_rows)
            sliced = all_rows[offset: offset + limit]
            from indexing.frame_indexer import frame_to_dict
            return {"total": total, "offset": offset, "limit": limit,
                    "items": [frame_to_dict(f) for f in sliced]}

    def frame_details(self, frame_id: str) -> dict | None:
        fr = self.get_frame(frame_id)
        if fr is None:
            return None
        vid = fr["video_id"]
        with self.db.session_scope() as s:
            ordered_ids = list(s.scalars(
                select(Frame.frame_id).where(Frame.video_id == vid).order_by(Frame.timestamp, Frame.frame_number)
            ))
        idx = ordered_ids.index(frame_id) if frame_id in ordered_ids else -1
        prev_id = ordered_ids[idx - 1] if idx > 0 else None
        next_id = ordered_ids[idx + 1] if 0 <= idx < len(ordered_ids) - 1 else None
        events = [e for e in self.list_events(video_id=vid, limit=MAX_LIMIT) if frame_id in e["frame_ids"]]
        ev_ids = {e["event_id"] for e in events}
        alerts = [
            a for a in self.list_alerts(video_id=vid, limit=MAX_LIMIT)
            if frame_id in a["supporting_frame_ids"] or a.get("event_id") in ev_ids
        ]
        return {
            "frame": fr,
            "events": events,
            "alerts": alerts,
            "prev_frame_id": prev_id,
            "next_frame_id": next_id,
            "position": idx + 1 if idx >= 0 else 0,
            "total_in_video": len(ordered_ids),
        }

    def first_frame_for_video(self, video_id: str) -> dict | None:
        rows = self.search_frames(video_id=video_id, limit=1)
        return rows[0] if rows else None

    def video_file_path(self, video_id: str) -> str | None:
        with self.db.session_scope() as s:
            v = VideoRepository(s).get(video_id)
            return v.path if v else None

    def count_frames(self, *, video_id: str | None = None, object_class: str | None = None,
                     location: str | None = None, description: str | None = None,
                     start=None, end=None, min_confidence: float = 0.0,
                     track_id: str | None = None, event_category: str | None = None) -> int:
        with self.db.session_scope() as s:
            from database.repositories import FrameRepository
            # reuse query criteria up to MAX_LIMIT? Better: count directly
            rows = FrameRepository(s).search(
                video_id=video_id, object_class=object_class, location=location,
                description=description, start=start, end=end,
                min_confidence=min_confidence, track_id=track_id,
                event_category=event_category, limit=MAX_LIMIT,
            )
            return len(rows)

    # ---- zones --------------------------------------------------------------------
    def list_zones(self) -> list[dict]:
        with self.db.session_scope() as s:
            return [{
                "name": z.name, "description": z.description, "latitude": z.latitude,
                "longitude": z.longitude, "restricted": z.restricted, "source": z.source,
            } for z in ZoneRepository(s).list()]

    def upsert_zone(self, name: str, description: str | None = None, latitude: float | None = None,
                    longitude: float | None = None, restricted: bool = False) -> dict:
        with self.db.session_scope() as s:
            z = ZoneRepository(s).upsert(name, description, latitude, longitude, restricted)
            return {"name": z.name, "description": z.description, "latitude": z.latitude,
                    "longitude": z.longitude, "restricted": z.restricted, "source": z.source}

    def delete_zone(self, name: str) -> bool:
        with self.db.session_scope() as s:
            return ZoneRepository(s).delete(name)

    def zone_coords(self) -> dict[str, tuple[float, float]]:
        with self.db.session_scope() as s:
            zones = ZoneRepository(s).list()
            out = {z.name: (z.latitude, z.longitude)
                   for z in zones if z.latitude is not None and z.longitude is not None}
            return out or dict(DEFAULT_ZONES)

    # ---- events -------------------------------------------------------------------
    def save_events(self, events: Sequence[EventDraft]) -> None:
        with self.db.session_scope() as s:
            for e in events:
                row = s.get(Event, e.event_id)
                if row is None:
                    row = Event(event_id=e.event_id)
                    s.add(row)
                row.start_time, row.end_time, row.location = e.start_time, e.end_time, e.location
                row.object_category, row.description, row.status = e.object_category, e.description, e.status
                row.confidence, row.grouping_basis = e.confidence, e.grouping_basis
                row.video_id = getattr(e, "video_id", None) or row.video_id
                row.event_type = getattr(e, "event_type", "object_activity")
                row.severity = getattr(e, "severity", "low")
                row.location_source = getattr(e, "location_source", "unknown")
                row.track_ids = list(getattr(e, "track_ids", ()) or ())
                s.flush()  # event row must exist before detections reference it
                s.execute(update(Detection)
                          .where(Detection.frame_id.in_(e.frame_ids), Detection.class_name == e.object_category)
                          .values(event_id=e.event_id))

    def all_event_drafts(self) -> list[EventDraft]:
        with self.db.session_scope() as s:
            rows = s.scalars(select(Event).options(selectinload(Event.detections).joinedload(Detection.frame)))
            out = []
            for e in rows:
                d = _event_dict(e)
                out.append(EventDraft(
                    e.event_id, e.object_category, e.location, e.start_time, e.end_time,
                    tuple(d["frame_ids"]), d["observation_count"], d["max_simultaneous"], e.confidence,
                    e.grouping_basis, e.status, e.description,
                    track_id=(d["track_ids"][0] if len(d["track_ids"]) == 1 else None),
                    video_id=d["video_id"], event_type=d["event_type"], severity=d["severity"],
                    location_source=d["location_source"], track_ids=tuple(d["track_ids"])))
            return out

    def list_events(self, *, object_category=None, location=None, start=None, end=None,
                    limit=100, video_id=None, event_type=None, severity=None) -> list[dict]:
        _check_range(start, end, limit)
        stmt = (select(Event).options(selectinload(Event.detections).joinedload(Detection.frame))
                .order_by(Event.start_time).limit(limit))
        if object_category: stmt = stmt.where(Event.object_category == object_category.strip().lower())
        if event_type: stmt = stmt.where(Event.event_type == event_type.strip().lower())
        if severity: stmt = stmt.where(Event.severity == severity.strip().lower())
        if location: stmt = stmt.where(Event.location.ilike(f"%{location.strip()}%"))
        if start: stmt = stmt.where(Event.start_time >= start)
        if end: stmt = stmt.where(Event.start_time <= end)
        if video_id:
            stmt = stmt.where(
                (Event.video_id == video_id)
                | Event.detections.any(Detection.frame.has(Frame.video_id == video_id))
            )
        with self.db.session_scope() as s:
            return [_event_dict(e) for e in s.scalars(stmt)]

    def get_event(self, event_id: str) -> dict | None:
        with self.db.session_scope() as s:
            e = s.scalar(select(Event).where(Event.event_id == event_id)
                         .options(selectinload(Event.detections).joinedload(Detection.frame)))
            return _event_dict(e) if e else None

    # ---- alerts -------------------------------------------------------------------
    def existing_alert_keys(self) -> set[str]:
        with self.db.session_scope() as s:
            return set(s.scalars(select(Alert.dedupe_key)))

    def save_alerts(self, alerts: Sequence[AlertDraft]) -> None:
        with self.db.session_scope() as s:
            have = set(s.scalars(select(Alert.dedupe_key)))
            for a in alerts:
                if a.dedupe_key in have:
                    continue
                vid = getattr(a, "video_id", None)
                if not vid and a.supporting_frame_ids and "_F" in a.supporting_frame_ids[0]:
                    vid = a.supporting_frame_ids[0].split("_F", 1)[0]
                status = getattr(a, "status", None) or ("acknowledged" if a.acknowledged else "new")
                s.add(Alert(
                    alert_id=a.alert_id, alert_type=a.alert_type,
                    title=getattr(a, "title", None) or a.alert_type.replace("_", " ").title(),
                    severity=a.severity, timestamp=a.timestamp, location=a.location,
                    location_source=getattr(a, "location_source", "unknown"),
                    description=a.description, supporting_frame_ids=list(a.supporting_frame_ids),
                    event_id=a.event_id, video_id=vid,
                    acknowledged=(status in ("acknowledged", "resolved")),
                    status=status, dedupe_key=a.dedupe_key,
                ))
                s.flush()  # event FK must be valid; event rows are saved before alerts

    def list_alerts(self, *, alert_type=None, start=None, end=None, limit=100,
                    severity=None, status=None, video_id=None) -> list[dict]:
        _check_range(start, end, limit)
        stmt = select(Alert).order_by(Alert.timestamp).limit(limit)
        if alert_type: stmt = stmt.where(Alert.alert_type == alert_type)
        if severity: stmt = stmt.where(Alert.severity == severity.strip().lower())
        if status: stmt = stmt.where(Alert.status == status.strip().lower())
        if video_id: stmt = stmt.where(Alert.video_id == video_id)
        if start: stmt = stmt.where(Alert.timestamp >= start)
        if end: stmt = stmt.where(Alert.timestamp <= end)
        with self.db.session_scope() as s:
            return [_alert_dict(a) for a in s.scalars(stmt)]

    def acknowledge_alert(self, alert_id: str) -> bool:
        return self.set_alert_status(alert_id, "acknowledged")

    def set_alert_status(self, alert_id: str, status: str) -> bool:
        if status not in ("new", "acknowledged", "resolved"):
            raise ValueError("status must be 'new', 'acknowledged' or 'resolved'")
        with self.db.session_scope() as s:
            a = s.get(Alert, alert_id)
            if a is None:
                return False
            a.status = status
            a.acknowledged = status in ("acknowledged", "resolved")
            return True

    # ---- telemetry / stats --------------------------------------------------------
    def list_telemetry(self, *, start=None, end=None, limit=100, video_id=None) -> list[dict]:
        with self.db.session_scope() as s:
            return [{
                "timestamp": t.timestamp.isoformat(), "latitude": t.latitude, "longitude": t.longitude,
                "altitude": t.altitude, "location": t.location, "drone_status": t.drone_status,
                "speed": t.speed, "heading": t.heading, "battery_pct": t.battery_pct,
                "location_source": t.location_source or "simulated", "source": t.source,
            } for t in TelemetryRepository(s).list(start, end, limit, video_id=video_id)]

    def stats(self) -> dict:
        with self.db.session_scope() as s:
            totals = StatsRepository(s).totals()
            tracked_vehicles = s.scalar(
                select(func.count(func.distinct(Detection.track_id)))
                .where(Detection.track_id.is_not(None),
                       Detection.class_name.in_(("car", "truck", "bus", "motorcycle")))
            ) or 0
            totals["unique_tracked_vehicles"] = tracked_vehicles
            return totals

    def vehicle_analysis(self, video_id: str | None = None) -> dict:
        vehicle_classes = ("car", "truck", "bus", "motorcycle")
        with self.db.session_scope() as s:
            stmt = (
                select(Detection)
                .join(Frame, Detection.frame_id == Frame.frame_id)
                .options(joinedload(Detection.frame))
                .where(Detection.class_name.in_(vehicle_classes))
                .order_by(Frame.timestamp, Frame.frame_number)
            )
            if video_id:
                stmt = stmt.where(Frame.video_id == video_id)
            rows = list(s.scalars(stmt))

        by_class = Counter(d.class_name for d in rows)
        untracked = sum(1 for d in rows if not d.track_id)
        tracks_map: dict[str, dict] = {}
        for d in rows:
            if not d.track_id:
                continue
            fr = d.frame
            entry = tracks_map.setdefault(d.track_id, {
                "track_id": d.track_id,
                "vehicle_class": d.class_name,
                "video_id": fr.video_id,
                "first_seen": fr.timestamp.isoformat(),
                "last_seen": fr.timestamp.isoformat(),
                "max_confidence": d.confidence,
                "observation_count": 0,
                "frame_ids": [],
                "zones": [],
            })
            entry["last_seen"] = fr.timestamp.isoformat()
            entry["max_confidence"] = round(max(entry["max_confidence"], d.confidence), 4)
            entry["observation_count"] += 1
            if fr.frame_id not in entry["frame_ids"]:
                entry["frame_ids"].append(fr.frame_id)
            if fr.location and fr.location not in entry["zones"]:
                entry["zones"].append(fr.location)

        tracks = sorted(tracks_map.values(), key=lambda x: (x["first_seen"], x["track_id"]))
        return {
            "video_id": video_id,
            "total_vehicle_observations": len(rows),
            "unique_tracked_vehicles": len(tracks),
            "untracked_observations": untracked,
            "by_class": dict(by_class),
            "tracks": tracks,
        }

    def known_locations(self) -> list[str]:
        with self.db.session_scope() as s:
            found = set(s.scalars(select(Frame.location).where(Frame.location.is_not(None)).distinct()))
            zones = {z.name for z in ZoneRepository(s).list()}
        return sorted(found | zones | set(DEFAULT_ZONES))

    # ---- conversations (ConversationStore) -----------------------------------------
    def load(self, conversation_id: str) -> list[dict]:
        with self.db.session_scope() as s:
            rows = s.scalars(select(ConversationMessage).where(
                ConversationMessage.conversation_id == conversation_id).order_by(ConversationMessage.id))
            return [{"role": m.role, "content": m.content} for m in rows]

    def append(self, conversation_id: str, role: str, content: str) -> None:
        with self.db.session_scope() as s:
            if s.get(Conversation, conversation_id) is None:
                s.add(Conversation(conversation_id=conversation_id))
                s.flush()
            s.add(ConversationMessage(conversation_id=conversation_id, role=role, content=content))
