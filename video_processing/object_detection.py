"""YOLOv8 object detection (real inference via ultralytics, loaded lazily)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, Sequence

import cv2
import numpy as np

from .interfaces import Detection, ModelUnavailableError

logger = logging.getLogger(__name__)

DEFAULT_CLASSES = ("person", "car", "truck", "bus", "motorcycle", "bicycle")  # COCO names


def _box_iou(a: Detection, b: Detection) -> float:
    ix1, iy1 = max(a.x1, b.x1), max(a.y1, b.y1)
    ix2, iy2 = min(a.x2, b.x2), min(a.y2, b.y2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, a.x2 - a.x1) * max(0.0, a.y2 - a.y1)
    area_b = max(0.0, b.x2 - b.x1) * max(0.0, b.y2 - b.y1)
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def deduplicate_detections(detections: Sequence[Detection], iou_threshold: float = 0.75) -> list[Detection]:
    """Suppress duplicate/overlapping boxes (including cross-class overlaps on the same object)."""
    ordered = sorted(detections, key=lambda d: d.confidence, reverse=True)
    kept: list[Detection] = []
    for det in ordered:
        if any(_box_iou(det, k) >= iou_threshold for k in kept):
            continue
        kept.append(det)
    return kept


def parse_yolo_output(
    names: dict[int, str],
    xyxy: np.ndarray,
    confs: np.ndarray,
    cls_ids: np.ndarray,
    allowed: Iterable[str] = DEFAULT_CLASSES,
    min_conf: float = 0.25,
    model_name: str = "yolo",
    dedup_iou: float = 0.75,
) -> list[Detection]:
    """Convert raw model arrays into Detection objects, filtering class, confidence, and duplicates."""
    allowed_set = set(allowed)
    out: list[Detection] = []
    for box, conf, cid in zip(xyxy, confs, cls_ids):
        label = names.get(int(cid))
        if label is None or label not in allowed_set or float(conf) < min_conf:
            continue
        x1, y1, x2, y2 = (float(v) for v in box)
        if x2 <= x1 or y2 <= y1:
            continue
        out.append(Detection(label, round(float(conf), 4), x1, y1, x2, y2, model_name))
    return deduplicate_detections(out, dedup_iou) if dedup_iou > 0 else out


class YoloDetector:
    def __init__(self, weights: str = "yolov8n.pt", min_confidence: float = 0.25,
                 classes: Sequence[str] = DEFAULT_CLASSES, device: str | None = None,
                 imgsz: int = 640, nms_iou: float = 0.45, dedup_iou: float = 0.75):
        if not 0.0 <= min_confidence <= 1.0:
            raise ValueError("min_confidence must be within [0, 1]")
        self.model_name = weights
        self.min_confidence = min_confidence
        self.classes = tuple(classes)
        self.device = device  # None = ultralytics auto-select; "cpu" or "cuda:0" to force
        self.imgsz = imgsz
        self.nms_iou = nms_iou
        self.dedup_iou = dedup_iou
        self._model = None

    def _load(self):
        if self._model is None:  # load once, reuse for every frame
            try:
                from ultralytics import YOLO
            except ImportError as exc:
                raise ModelUnavailableError(
                    "ultralytics is not installed (pip install ultralytics)") from exc
            try:
                self._model = YOLO(self.model_name)
            except Exception as exc:  # weights missing / download failed
                raise ModelUnavailableError(
                    f"Could not load YOLO weights '{self.model_name}': {exc}") from exc
            logger.info("Loaded YOLO model %s", self.model_name)
        return self._model

    def detect_candidates(self, image_path: str | Path, min_conf: float) -> list[Detection]:
        p = Path(image_path)
        if not p.is_file():
            raise FileNotFoundError(f"Image not found: {p}")
        model = self._load()
        result = model.predict(
            str(p), conf=min_conf, iou=self.nms_iou, imgsz=self.imgsz,
            device=self.device, verbose=False,
        )[0]
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return []
        return parse_yolo_output(
            result.names, boxes.xyxy.cpu().numpy(), boxes.conf.cpu().numpy(),
            boxes.cls.cpu().numpy(), self.classes, min_conf, self.model_name, self.dedup_iou,
        )

    def detect(self, image_path: str | Path) -> list[Detection]:
        return self.detect_candidates(image_path, self.min_confidence)


def draw_detections(image_path: str | Path, detections: Sequence[Detection],
                    output_path: str | Path) -> Path:
    """Write a copy of the image with bounding boxes, labels, confidence, and optional track IDs."""
    img = cv2.imread(str(image_path))
    if img is None:
        raise FileNotFoundError(f"Cannot read image: {image_path}")
    for d in detections:
        p1, p2 = (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2))
        cv2.rectangle(img, p1, p2, (56, 189, 248), 2)
        tag = f"{d.class_name} #{d.track_id} {d.confidence:.2f}" if d.track_id else f"{d.class_name} {d.confidence:.2f}"
        cv2.putText(img, tag, (p1[0], max(12, p1[1] - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (56, 189, 248), 1, cv2.LINE_AA)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(out), img):
        raise OSError(f"Failed to write annotated image: {out}")
    return out
