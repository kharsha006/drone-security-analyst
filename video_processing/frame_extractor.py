"""Sample frames from a video at a configurable interval and save them to disk."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import cv2

from .video_reader import VideoError, open_capture, read_video_info

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExtractedFrame:
    frame_id: str          # globally unique: "<video_id>_F<frame_number:06d>"
    video_id: str
    frame_number: int      # index in the source video
    offset_seconds: float  # position within the video
    timestamp: datetime    # video start time + offset
    image_path: Path


def extract_frames(
    video_path: str | Path,
    output_dir: str | Path,
    video_id: str,
    interval_seconds: float = 1.0,
    start_time: datetime | None = None,
) -> list[ExtractedFrame]:
    """Extract one frame every ``interval_seconds``.

    Frames that cannot be decoded are skipped and logged, not silently ignored.
    Raises VideoError for invalid videos and ValueError for a bad interval.
    """
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be > 0")
    if not video_id or any(c in video_id for c in "/\\"):
        raise ValueError("video_id must be a non-empty string without path separators")

    info = read_video_info(video_path)  # validates the file first
    start_time = start_time or datetime.now().replace(microsecond=0)
    step = max(1, round(info.fps * interval_seconds))
    out_dir = Path(output_dir) / video_id
    out_dir.mkdir(parents=True, exist_ok=True)

    frames: list[ExtractedFrame] = []
    skipped = 0
    with open_capture(video_path) as cap:
        index = 0
        while True:
            if not cap.grab():
                break
            if index % step == 0:
                ok, image = cap.retrieve()
                if not ok or image is None or image.size == 0:
                    skipped += 1
                    logger.warning("Empty/undecodable frame %d in %s", index, video_path)
                else:
                    frame_id = f"{video_id}_F{index:06d}"
                    path = out_dir / f"{frame_id}.jpg"
                    if not cv2.imwrite(str(path), image):
                        raise VideoError(f"Failed to write frame image: {path}")
                    offset = index / info.fps
                    frames.append(
                        ExtractedFrame(frame_id, video_id, index, offset,
                                       start_time + timedelta(seconds=offset), path)
                    )
            index += 1

    logger.info("Extracted %d frames (%d skipped) from %s", len(frames), skipped, video_path)
    if not frames:
        raise VideoError(f"No frames could be extracted from {video_path}")
    return frames
