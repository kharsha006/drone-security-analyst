from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class VideoOut(BaseModel):
    video_id: str
    filename: str
    status: str
    fps: float
    frame_count: int
    duration_seconds: float
    start_time: datetime
    error: str | None = None
    processing_interval: float = 1.0
    location_source: str = "unknown"
    configured_zone: str | None = None
    created_at: datetime | None = None
    frames_indexed: int = 0
    detections_count: int = 0
    unique_tracked_vehicles: int = 0
    events_count: int = 0
    alerts_count: int = 0


class ProcessRequest(BaseModel):
    interval_seconds: float = Field(1.0, gt=0, le=3600)
    location: str | None = Field(None, max_length=100, description="Configured monitoring zone or 'Unknown / Unassigned'")
    seed: int | None = None
    simulate_telemetry: bool = Field(True, description="Generate simulated telemetry when real telemetry is absent")
    min_confidence: float | None = Field(None, ge=0.0, le=1.0)
    enable_tracking: bool = Field(True, description="Enable ByteTrack-style multi-frame object tracking")


class ZoneIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    restricted: bool = False


class AlertStatusIn(BaseModel):
    status: str = Field(..., pattern="^(new|acknowledged|resolved)$")


class ProcessAccepted(BaseModel):
    video_id: str
    status: str = "processing"


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = Field(None, max_length=64)
    reference_date: date | None = Field(None, description="Date that 'today' refers to")


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    mode: str
    evidence: dict[str, list[str]]
    tool_calls: list[dict[str, Any]]


class HealthOut(BaseModel):
    status: str
    database: str
    dependencies: dict[str, bool]
    llm_configured: bool
