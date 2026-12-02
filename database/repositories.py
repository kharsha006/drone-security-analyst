"""Query layer. All filters are bound parameters (no string-built SQL)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from .models import Alert, Detection, Event, Frame, MonitoringZone, Telemetry, Video

MAX_LIMIT = 1000


def _contains(value: str) -> str:
    esc = value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


class ZoneRepository:
    def __init__(self, s: Session):
        self.s = s

    def list(self) -> list[MonitoringZone]:
        return list(self.s.scalars(select(MonitoringZone).order_by(MonitoringZone.name)))

    def get(self, name: str) -> MonitoringZone | None:
        return self.s.scalar(
            select(MonitoringZone).where(func.lower(MonitoringZone.name) == name.strip().lower())
        )

    def upsert(self, name: str, description: str | None = None, latitude: float | None = None,
               longitude: float | None = None, restricted: bool = False,
               source: str = "configured_zone") -> MonitoringZone:
        clean = name.strip()
        if not clean:
            raise ValueError("zone name must be non-empty")
        row = self.get(clean)
        if row is None:
            row = MonitoringZone(name=clean, description=description, latitude=latitude,
                                 longitude=longitude, restricted=restricted, source=source)
            self.s.add(row)
        else:
            row.description = description
            row.latitude = latitude
            row.longitude = longitude
            row.restricted = restricted
            row.source = source
        self.s.flush()
        return row

    def delete(self, name: str) -> bool:
        row = self.get(name)
        if row is None:
            return False
        self.s.delete(row)
        return True


class VideoRepository:
    def __init__(self, s: Session):
        self.s = s

    def get(self, video_id: str) -> Video | None:
        return self.s.get(Video, video_id)

    def list(self) -> list[Video]:
        return list(self.s.scalars(select(Video).order_by(Video.created_at)))


class TelemetryRepository:
    def __init__(self, s: Session):
        self.s = s

    def get_or_create(self, rec) -> int:
        """rec: telemetry.simulator.TelemetryRecord. Duplicate (timestamp, source) is reused."""
        row = self.s.scalar(select(Telemetry).where(
            Telemetry.timestamp == rec.timestamp, Telemetry.source == rec.source))
        if row is None:
            row = Telemetry(
                timestamp=rec.timestamp, latitude=rec.latitude, longitude=rec.longitude,
                altitude=rec.altitude, location=rec.location,
                drone_status=rec.drone_status, speed=rec.speed,
                heading=rec.heading,
                battery_pct=getattr(rec, "battery_pct", None),
                location_source=getattr(rec, "location_source", "simulated"),
                source=rec.source,
            )
            self.s.add(row)
            self.s.flush()
        return row.id

    def list(self, start: datetime | None = None, end: datetime | None = None,
             limit: int = 100, video_id: str | None = None) -> list[Telemetry]:
        _check_range(start, end, limit)
        stmt = select(Telemetry).order_by(Telemetry.timestamp)
        if video_id:
            stmt = stmt.where(Telemetry.id.in_(
                select(Frame.telemetry_id).where(Frame.video_id == video_id, Frame.telemetry_id.is_not(None))
            ))
        if start:
            stmt = stmt.where(Telemetry.timestamp >= start)
        if end:
            stmt = stmt.where(Telemetry.timestamp <= end)
        return list(self.s.scalars(stmt.limit(limit)))


def _check_range(start, end, limit):
    if start and end and start > end:
        raise ValueError("start must not be after end")
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")


class FrameRepository:
    def __init__(self, s: Session):
        self.s = s

    def get(self, frame_id: str) -> Frame | None:
        return self.s.get(
            Frame, frame_id,
            options=[selectinload(Frame.detections), joinedload(Frame.telemetry)],
        )

    def search(self, *, object_class: str | None = None, min_confidence: float = 0.0,
               location: str | None = None, video_id: str | None = None,
               description: str | None = None, start: datetime | None = None,
               end: datetime | None = None, track_id: str | None = None,
               event_category: str | None = None, offset: int = 0,
               limit: int = 100) -> list[Frame]:
        _check_range(start, end, limit)
        if offset < 0:
            raise ValueError("offset must be >= 0")
        if not 0.0 <= min_confidence <= 1.0:
            raise ValueError("min_confidence must be within [0, 1]")
        stmt = (
            select(Frame)
            .options(selectinload(Frame.detections), joinedload(Frame.telemetry))
            .order_by(Frame.timestamp, Frame.frame_number)
        )
        if object_class and object_class.strip():
            stmt = stmt.where(Frame.detections.any(and_(
                Detection.class_name == object_class.strip().lower(),
                Detection.confidence >= min_confidence)))
        elif min_confidence > 0.0:
            stmt = stmt.where(Frame.detections.any(Detection.confidence >= min_confidence))
        if track_id and track_id.strip():
            stmt = stmt.where(Frame.detections.any(Detection.track_id == track_id.strip()))
        if event_category and event_category.strip():
            cat = event_category.strip().lower()
            stmt = stmt.where(Frame.detections.any(
                Detection.event.has(or_cond := (Event.event_type == cat))
            ))
            _ = or_cond
        if location and location.strip():
            loc_clean = location.strip()
            if loc_clean.lower() in ("unknown", "unknown location", "unassigned", "unknown / unassigned"):
                stmt = stmt.where(Frame.location.is_(None))
            else:
                stmt = stmt.where(Frame.location.ilike(_contains(loc_clean), escape="\\"))
        if video_id:
            stmt = stmt.where(Frame.video_id == video_id)
        if description and description.strip():
            stmt = stmt.where(Frame.caption.ilike(_contains(description), escape="\\"))
        if start:
            stmt = stmt.where(Frame.timestamp >= start)
        if end:
            stmt = stmt.where(Frame.timestamp <= end)
        return list(self.s.scalars(stmt.offset(offset).limit(limit)))


class StatsRepository:
    def __init__(self, s: Session):
        self.s = s

    def totals(self) -> dict[str, int]:
        count = lambda m: self.s.scalar(select(func.count()).select_from(m)) or 0  # noqa: E731
        by_class = dict(self.s.execute(
            select(Detection.class_name, func.count()).group_by(Detection.class_name)).all())
        return {"videos": count(Video), "frames": count(Frame), "detections": count(Detection),
                "events": count(Event), "alerts": count(Alert), "by_class": by_class,
                "people": by_class.get("person", 0),
                "vehicles": sum(by_class.get(c, 0) for c in ("car", "truck", "bus", "motorcycle"))}
