"""Read-only data interface the agent tools depend on (keeps the agent decoupled from the DB).

All methods return plain dicts. Timestamps in results are ISO-8601 strings.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol


class DataSource(Protocol):
    def search_frames(self, *, object_class: str | None = None, location: str | None = None,
                      description: str | None = None, video_id: str | None = None,
                      start: datetime | None = None, end: datetime | None = None,
                      limit: int = 100) -> list[dict]: ...
    def list_events(self, *, object_category: str | None = None, location: str | None = None,
                    start: datetime | None = None, end: datetime | None = None,
                    limit: int = 100) -> list[dict]: ...
    def get_event(self, event_id: str) -> dict | None: ...
    def list_alerts(self, *, alert_type: str | None = None, start: datetime | None = None,
                    end: datetime | None = None, limit: int = 100) -> list[dict]: ...
    def list_telemetry(self, *, start: datetime | None = None, end: datetime | None = None,
                       limit: int = 100) -> list[dict]: ...
