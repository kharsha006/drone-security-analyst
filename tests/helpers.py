"""Test helpers. Videos created here are SYNTHETIC (drawn shapes), used only for pipeline tests."""
from pathlib import Path

import cv2
import numpy as np


def make_synthetic_video(path: Path, seconds: int = 5, fps: int = 10, size=(160, 120)) -> Path:
    path = Path(path)
    fourcc = cv2.VideoWriter_fourcc(*("MJPG" if path.suffix == ".avi" else "mp4v"))
    writer = cv2.VideoWriter(str(path), fourcc, fps, size)
    assert writer.isOpened(), "VideoWriter failed to open"
    for i in range(seconds * fps):
        img = np.full((size[1], size[0], 3), 40, np.uint8)
        cv2.rectangle(img, (i % size[0], 30), (i % size[0] + 20, 60), (200, 100, 50), -1)
        writer.write(img)
    writer.release()
    return path
