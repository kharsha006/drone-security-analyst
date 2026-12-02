"""Persists extracted frames + model outputs + telemetry, and exposes frame search."""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Sequence

from database.db import Database
from database.models import Detection as DetectionRow, Frame, Video
from database.repositories import FrameRepository, TelemetryRepository
from telemetry.simulator import TelemetryRecord
from video_processing.frame_extractor import ExtractedFrame
from video_processing.interfaces import CaptionResult, Detection
from video_processing.video_reader import VideoInfo

logger = logging.getLogger(__name__)


def frame_to_dict(f: Frame) -> dict:
    """Plain-dict view so results stay valid after the session closes."""
    tel = f.telemetry
    return {
        "frame_id": f.frame_id,
        "video_id": f.video_id,
        "frame_number": f.frame_number,
        "timestamp": f.timestamp.isoformat(),
        "image_path": f.image_path,
        "caption": f.caption,
        "caption_status": f.caption_status,
        "location": f.location,
        "location_source": f.location_source or "unknown",
        "telemetry_id": f.telemetry_id,
        "telemetry": ({
            "timestamp": tel.timestamp.isoformat(),
            "latitude": tel.latitude,
            "longitude": tel.longitude,
            "altitude": tel.altitude,
            "speed": tel.speed,
            "heading": tel.heading,
            "battery_pct": tel.battery_pct,
            "drone_status": tel.drone_status,
            "location": tel.location,
            "location_source": tel.location_source,
            "source": tel.source,
        } if tel else None),
        "processing_status": f.processing_status,
        "detected_objects": [d.class_name for d in f.detections],
        "confidence_scores": [d.confidence for d in f.detections],
        "track_ids": [d.track_id for d in f.detections],
        "detections": [{
            "class_name": d.class_name,
            "confidence": d.confidence,
            "bbox": [d.x1, d.y1, d.x2, d.y2],
            "track_id": d.track_id,
            "event_id": d.event_id,
            "model_name": d.model_name,
        } for d in f.detections],
    }


class FrameIndexer:
    def __init__(self, db: Database):
        self.db = db

    def register_video(self, video_id: str, info: VideoInfo, start_time: datetime,
                       status: str = "pending", processing_interval: float = 1.0,
                       location_source: str = "unknown",
                       configured_zone: str | None = None) -> None:
        with self.db.session_scope() as s:
            if s.get(Video, video_id) is not None:
                raise ValueError(f"video_id already registered: {video_id}")
            s.add(Video(video_id=video_id, filename=info.path.name, path=str(info.path),
                        fps=info.fps, frame_count=info.frame_count,
                        duration_seconds=info.duration_seconds, start_time=start_time,
                        status=status, processing_interval=processing_interval,
                        location_source=location_source, configured_zone=configured_zone))

    def set_video_status(self, video_id: str, status: str, error: str | None = None,
                         processing_interval: float | None = None,
                         location_source: str | None = None,
                         configured_zone: str | None = None) -> None:
        with self.db.session_scope() as s:
            v = s.get(Video, video_id)
            if v is None:
                raise ValueError(f"unknown video_id: {video_id}")
            v.status, v.error = status, error
            if processing_interval is not None:
                v.processing_interval = processing_interval
            if location_source is not None:
                v.location_source = location_source
            if configured_zone is not None:
                v.configured_zone = configured_zone

    def index_frame(self, frame: ExtractedFrame, detections: Sequence[Detection],
                    caption: CaptionResult, telemetry: TelemetryRecord | None = None,
                    location: str | None = None, location_source: str | None = None) -> bool:
        """Index one frame. Returns False (no change) if the frame is already indexed."""
        with self.db.session_scope() as s:
            if s.get(Frame, frame.frame_id) is not None:
                logger.info("Frame %s already indexed; skipping", frame.frame_id)
                return False
            if s.get(Video, frame.video_id) is None:
                raise ValueError(f"video not registered: {frame.video_id}")
            tid = TelemetryRepository(s).get_or_create(telemetry) if telemetry else None
            eff_loc = telemetry.location if telemetry else location
            eff_src = (
                location_source
                or (getattr(telemetry, "location_source", "simulated") if telemetry else None)
                or ("configured_zone" if eff_loc else "unknown")
            )
            s.add(Frame(
                frame_id=frame.frame_id, video_id=frame.video_id, frame_number=frame.frame_number,
                timestamp=frame.timestamp, image_path=str(frame.image_path),
                caption=caption.text, caption_model=caption.model_name,
                caption_status=caption.status, caption_error=caption.error,
                telemetry_id=tid, location=eff_loc, location_source=eff_src,
                processing_status="partial" if caption.status == "failed" else "completed",
                detections=[DetectionRow(class_name=d.class_name, confidence=d.confidence,
                                         x1=d.x1, y1=d.y1, x2=d.x2, y2=d.y2,
                                         model_name=d.model_name,
                                         track_id=getattr(d, "track_id", None)) for d in detections]))
            return True

    def search(self, **filters) -> list[dict]:
        with self.db.session_scope() as s:
            return [frame_to_dict(f) for f in FrameRepository(s).search(**filters)]

    def get(self, frame_id: str) -> dict | None:
        with self.db.session_scope() as s:
            f = FrameRepository(s).get(frame_id)
            return frame_to_dict(f) if f else None
