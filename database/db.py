"""Engine/session management with transactional scope and SQLite foreign keys enabled."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .models import Base, MonitoringZone

logger = logging.getLogger(__name__)

_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "videos": [
        ("processing_interval", "FLOAT DEFAULT 1.0"),
        ("location_source", "VARCHAR(40) DEFAULT 'unknown'"),
        ("configured_zone", "VARCHAR(100)"),
    ],
    "telemetry": [
        ("battery_pct", "FLOAT"),
        ("location_source", "VARCHAR(40) DEFAULT 'simulated'"),
    ],
    "frames": [
        ("location_source", "VARCHAR(40) DEFAULT 'unknown'"),
    ],
    "events": [
        ("video_id", "VARCHAR(64)"),
        ("event_type", "VARCHAR(50) DEFAULT 'object_activity'"),
        ("severity", "VARCHAR(20) DEFAULT 'low'"),
        ("location_source", "VARCHAR(40) DEFAULT 'unknown'"),
        ("track_ids", "JSON"),
    ],
    "alerts": [
        ("title", "VARCHAR(200)"),
        ("location_source", "VARCHAR(40) DEFAULT 'unknown'"),
        ("video_id", "VARCHAR(64)"),
        ("status", "VARCHAR(20) DEFAULT 'new'"),
    ],
}

_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS ix_events_video_id ON events (video_id)",
    "CREATE INDEX IF NOT EXISTS ix_events_event_type ON events (event_type)",
    "CREATE INDEX IF NOT EXISTS ix_events_severity ON events (severity)",
    "CREATE INDEX IF NOT EXISTS ix_detections_track_id ON detections (track_id)",
    "CREATE INDEX IF NOT EXISTS ix_alerts_video_id ON alerts (video_id)",
    "CREATE INDEX IF NOT EXISTS ix_alerts_status ON alerts (status)",
)

_SEED_ZONES = (
    ("Main Gate", "Primary vehicle and pedestrian access checkpoint (configurable label)", 17.3850, 78.4860, False),
    ("Parking Area", "Monitored parking lot bays (configurable label)", 17.3856, 78.4868, False),
    ("Building Entrance", "Main facility entrance corridor (configurable label)", 17.3853, 78.4863, False),
    ("Restricted Zone", "High-security restricted perimeter sector", 17.3860, 78.4857, True),
    ("Perimeter Fence", "Outer boundary fence line", 17.3862, 78.4854, True),
    ("Loading Area", "Freight and delivery bay", 17.3848, 78.4870, False),
    ("Storage Yard", "Outdoor equipment storage yard", 17.3846, 78.4872, False),
)


class Database:
    def __init__(self, url: str):
        if url.startswith("sqlite:///") and ":memory:" not in url:
            Path(url.replace("sqlite:///", "", 1)).parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(url, future=True)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def _fk_on(dbapi_conn, _):  # SQLite ignores FKs unless enabled per connection
                dbapi_conn.execute("PRAGMA foreign_keys=ON")
        self._factory = sessionmaker(self.engine, expire_on_commit=False)

    def init_db(self) -> None:
        Base.metadata.create_all(self.engine)  # idempotent; never drops existing data
        self._apply_additive_migrations()
        self._seed_default_zones()

    def _apply_additive_migrations(self) -> None:
        if not self.engine.url.drivername.startswith("sqlite"):
            return
        with self.engine.begin() as conn:
            for table, cols in _MIGRATIONS.items():
                existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()}
                for col, ddl in cols:
                    if col not in existing:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
            for ddl in _INDEX_DDL:
                conn.execute(text(ddl))
            # Safe idempotent backfills for pre-existing records (never deletes data)
            conn.execute(text(
                "UPDATE alerts SET status = CASE WHEN acknowledged = 1 THEN 'acknowledged' ELSE 'new' END "
                "WHERE status IS NULL OR status = ''"
            ))
            conn.execute(text(
                "UPDATE events SET video_id = ("
                "  SELECT f.video_id FROM detections d JOIN frames f ON f.frame_id = d.frame_id "
                "  WHERE d.event_id = events.event_id LIMIT 1"
                ") WHERE video_id IS NULL"
            ))
            conn.execute(text(
                "UPDATE frames SET location_source = 'simulated' "
                "WHERE location IS NOT NULL AND (location_source IS NULL OR location_source = 'unknown') "
                "AND telemetry_id IN (SELECT id FROM telemetry WHERE source = 'simulated')"
            ))
            conn.execute(text(
                "UPDATE events SET location_source = 'simulated' "
                "WHERE location IS NOT NULL AND (location_source IS NULL OR location_source = 'unknown')"
            ))
            conn.execute(text(
                "UPDATE videos SET location_source = 'simulated' "
                "WHERE (location_source IS NULL OR location_source = 'unknown') "
                "AND EXISTS (SELECT 1 FROM frames f WHERE f.video_id = videos.video_id AND f.location_source = 'simulated')"
            ))

    def _seed_default_zones(self) -> None:
        with self.session_scope() as s:
            if s.query(MonitoringZone).count() > 0:
                return
            for name, desc, lat, lon, restricted in _SEED_ZONES:
                s.add(MonitoringZone(name=name, description=desc, latitude=lat, longitude=lon,
                                     restricted=restricted, source="configured_zone"))

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        session = self._factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("Database transaction rolled back")
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()
