"""SQLAlchemy 2.x ORM models. Images are stored on disk; only paths live in SQLite."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class MonitoringZone(Base):
    __tablename__ = "monitoring_zones"
    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    restricted: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(40), default="configured_zone")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Video(Base):
    __tablename__ = "videos"
    video_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(1024))
    fps: Mapped[float] = mapped_column(Float, default=0.0)
    frame_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    start_time: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|completed|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_interval: Mapped[float] = mapped_column(Float, default=1.0)
    location_source: Mapped[str] = mapped_column(String(40), default="unknown")
    configured_zone: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    frames: Mapped[list["Frame"]] = relationship(back_populates="video")


class Telemetry(Base):
    __tablename__ = "telemetry"
    __table_args__ = (UniqueConstraint("timestamp", "source", name="uq_telemetry_ts_source"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    altitude: Mapped[float] = mapped_column(Float)
    location: Mapped[str] = mapped_column(String(100), index=True)
    drone_status: Mapped[str] = mapped_column(String(20))
    speed: Mapped[float | None] = mapped_column(Float, nullable=True)
    heading: Mapped[float | None] = mapped_column(Float, nullable=True)
    battery_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_source: Mapped[str] = mapped_column(String(40), default="simulated")
    source: Mapped[str] = mapped_column(String(20), default="simulated")


class Frame(Base):
    __tablename__ = "frames"
    __table_args__ = (UniqueConstraint("video_id", "frame_number", name="uq_frame_video_number"),
                      Index("ix_frames_video_ts", "video_id", "timestamp"))
    frame_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.video_id"), index=True)
    frame_number: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    image_path: Mapped[str] = mapped_column(String(1024))
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    caption_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    caption_status: Mapped[str] = mapped_column(String(20), default="failed")  # success|failed
    caption_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    telemetry_id: Mapped[int | None] = mapped_column(ForeignKey("telemetry.id"), nullable=True)
    location: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    location_source: Mapped[str] = mapped_column(String(40), default="unknown")
    processing_status: Mapped[str] = mapped_column(String(20), default="completed")  # completed|partial
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    video: Mapped[Video] = relationship(back_populates="frames")
    telemetry: Mapped[Telemetry | None] = relationship()
    detections: Mapped[list["Detection"]] = relationship(back_populates="frame",
                                                         cascade="all, delete-orphan")


class Event(Base):
    __tablename__ = "events"
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    video_id: Mapped[str | None] = mapped_column(ForeignKey("videos.video_id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50), default="object_activity", index=True)
    severity: Mapped[str] = mapped_column(String(20), default="low", index=True)
    start_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    location: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    location_source: Mapped[str] = mapped_column(String(40), default="unknown")
    object_category: Mapped[str] = mapped_column(String(50), index=True)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|closed
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    grouping_basis: Mapped[str] = mapped_column(String(100), default="time_proximity")
    track_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    detections: Mapped[list["Detection"]] = relationship(back_populates="event")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="event")


class Detection(Base):
    __tablename__ = "detections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    frame_id: Mapped[str] = mapped_column(ForeignKey("frames.frame_id"), index=True)
    class_name: Mapped[str] = mapped_column(String(50), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    x1: Mapped[float] = mapped_column(Float)
    y1: Mapped[float] = mapped_column(Float)
    x2: Mapped[float] = mapped_column(Float)
    y2: Mapped[float] = mapped_column(Float)
    model_name: Mapped[str] = mapped_column(String(100), default="unknown")
    event_id: Mapped[str | None] = mapped_column(ForeignKey("events.event_id"), nullable=True, index=True)
    track_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    frame: Mapped[Frame] = relationship(back_populates="detections")
    event: Mapped[Event | None] = relationship(back_populates="detections")


class Alert(Base):
    __tablename__ = "alerts"
    alert_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    alert_type: Mapped[str] = mapped_column(String(50), index=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    location: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location_source: Mapped[str] = mapped_column(String(40), default="unknown")
    description: Mapped[str] = mapped_column(Text)
    supporting_frame_ids: Mapped[list] = mapped_column(JSON, default=list)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("events.event_id"), nullable=True, index=True)
    video_id: Mapped[str | None] = mapped_column(ForeignKey("videos.video_id"), nullable=True, index=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)  # new|acknowledged|resolved
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)  # prevents duplicate alerts
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    event: Mapped[Event | None] = relationship(back_populates="alerts")


class Conversation(Base):
    __tablename__ = "conversations"
    conversation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation", order_by="ConversationMessage.id")


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.conversation_id"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user|assistant
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    conversation: Mapped[Conversation] = relationship(back_populates="messages")
