"""Video validation and metadata reading (OpenCV)."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import cv2

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}


class VideoError(Exception):
    """Raised when a video is missing, unsupported, corrupt or empty."""


@dataclass(frozen=True)
class VideoInfo:
    path: Path
    fps: float
    frame_count: int
    width: int
    height: int

    @property
    def duration_seconds(self) -> float:
        return self.frame_count / self.fps if self.fps > 0 else 0.0


def validate_path(path: str | Path) -> Path:
    p = Path(path)
    if not p.is_file():
        raise VideoError(f"Video file not found: {p}")
    if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise VideoError(
            f"Unsupported video format '{p.suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )
    if p.stat().st_size == 0:
        raise VideoError(f"Video file is empty: {p}")
    return p


@contextmanager
def open_capture(path: str | Path) -> Iterator[cv2.VideoCapture]:
    """Open a validated video and always release the capture."""
    p = validate_path(path)
    cap = cv2.VideoCapture(str(p))
    try:
        if not cap.isOpened():
            raise VideoError(f"Could not decode video (corrupt or unsupported codec): {p}")
        yield cap
    finally:
        cap.release()


def read_video_info(path: str | Path) -> VideoInfo:
    with open_capture(path) as cap:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if fps <= 0 or frame_count <= 0 or width <= 0 or height <= 0:
            raise VideoError(
                f"Video metadata invalid (fps={fps}, frames={frame_count}, size={width}x{height}): {path}"
            )
        # Confirm at least one frame can actually be decoded.
        ok, frame = cap.read()
        if not ok or frame is None:
            raise VideoError(f"Video has no decodable frames: {path}")
    return VideoInfo(Path(path), fps, frame_count, width, height)
