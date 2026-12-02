"""Model-agnostic interfaces so pipelines and tests can swap real/mock models."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence


class ModelUnavailableError(RuntimeError):
    """Model, weights or a required dependency is missing or cannot be loaded."""


@dataclass(frozen=True)
class Detection:
    class_name: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float
    model_name: str = "unknown"
    track_id: str | None = None

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (self.x1, self.y1, self.x2, self.y2)


@dataclass(frozen=True)
class CaptionResult:
    text: str | None          # None whenever inference did not succeed (never fabricated)
    status: str               # "success" | "failed"
    model_name: str
    error: str | None = None


class Detector(Protocol):
    model_name: str
    def detect(self, image_path: str | Path) -> list[Detection]: ...


class Captioner(Protocol):
    model_name: str
    def caption(self, image_path: str | Path) -> CaptionResult: ...
