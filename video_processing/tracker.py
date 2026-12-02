"""ByteTrack-style multi-object tracker using two-stage IoU association and damped velocity."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

import numpy as np

from .interfaces import Detection


def _iou_matrix(boxes_a: np.ndarray, boxes_b: np.ndarray) -> np.ndarray:
    """Compute pairwise IoU matrix of shape (len(boxes_a), len(boxes_b))."""
    if len(boxes_a) == 0 or len(boxes_b) == 0:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=float)
    ax1, ay1, ax2, ay2 = boxes_a[:, 0:1], boxes_a[:, 1:2], boxes_a[:, 2:3], boxes_a[:, 3:4]
    bx1, by1, bx2, by2 = boxes_b[:, 0], boxes_b[:, 1], boxes_b[:, 2], boxes_b[:, 3]
    ix1 = np.maximum(ax1, bx1)
    iy1 = np.maximum(ay1, by1)
    ix2 = np.minimum(ax2, bx2)
    iy2 = np.minimum(ay2, by2)
    inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
    area_a = np.maximum(0.0, ax2 - ax1) * np.maximum(0.0, ay2 - ay1)
    area_b = np.maximum(0.0, bx2 - bx1) * np.maximum(0.0, by2 - by1)
    union = area_a + area_b - inter
    return np.where(union > 0, inter / union, 0.0)


def _greedy_match(iou: np.ndarray, threshold: float) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Highest-IoU-first bipartite matching above ``threshold``."""
    n_tracks, n_dets = iou.shape
    if n_tracks == 0 or n_dets == 0:
        return [], list(range(n_tracks)), list(range(n_dets))
    pairs: list[tuple[float, int, int]] = []
    for t_idx in range(n_tracks):
        for d_idx in range(n_dets):
            val = float(iou[t_idx, d_idx])
            if val >= threshold:
                pairs.append((val, t_idx, d_idx))
    pairs.sort(reverse=True)
    used_t: set[int] = set()
    used_d: set[int] = set()
    matches: list[tuple[int, int]] = []
    for _, t_idx, d_idx in pairs:
        if t_idx in used_t or d_idx in used_d:
            continue
        used_t.add(t_idx)
        used_d.add(d_idx)
        matches.append((t_idx, d_idx))
    unmatched_t = [i for i in range(n_tracks) if i not in used_t]
    unmatched_d = [i for i in range(n_dets) if i not in used_d]
    return matches, unmatched_t, unmatched_d


@dataclass
class TrackState:
    track_id: str
    class_name: str
    bbox: np.ndarray
    velocity: np.ndarray
    first_seen: datetime
    last_seen: datetime
    max_confidence: float
    hit_count: int = 1
    lost_frames: int = 0
    state: str = "active"  # active | lost

    def predict(self) -> np.ndarray:
        return self.bbox + 0.5 * self.velocity

    def update(self, bbox: np.ndarray, confidence: float, timestamp: datetime) -> None:
        self.velocity = 0.6 * (bbox - self.bbox) + 0.4 * self.velocity
        self.bbox = bbox
        self.last_seen = timestamp
        self.max_confidence = max(self.max_confidence, confidence)
        self.hit_count += 1
        self.lost_frames = 0
        self.state = "active"

    def mark_lost(self) -> None:
        self.lost_frames += 1
        self.state = "lost"


class ByteTracker:
    """Two-stage ByteTrack-inspired tracker scoped to one video."""

    def __init__(
        self,
        prefix: str = "T",
        high_thresh: float = 0.35,
        low_thresh: float = 0.15,
        match_iou_thresh: float = 0.25,
        second_iou_thresh: float = 0.15,
        track_buffer: int = 5,
    ):
        if not 0.0 <= low_thresh <= high_thresh <= 1.0:
            raise ValueError("thresholds must satisfy 0 <= low_thresh <= high_thresh <= 1")
        self.prefix = prefix
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.match_iou_thresh = match_iou_thresh
        self.second_iou_thresh = second_iou_thresh
        self.track_buffer = max(1, track_buffer)
        self._seq = 0
        self._tracks: list[TrackState] = []
        self._retired: list[TrackState] = []

    def _next_id(self) -> str:
        self._seq += 1
        return f"{self.prefix}_T{self._seq:04d}"

    def update(self, detections: list[Detection], timestamp: datetime) -> list[Detection]:
        """Associate detections with tracks and return tracked Detection objects."""
        out: list[Detection] = []
        by_class: dict[str, list[Detection]] = {}
        for d in detections:
            if d.confidence >= self.low_thresh:
                by_class.setdefault(d.class_name, []).append(d)

        active_classes = set(by_class) | {t.class_name for t in self._tracks}
        kept_tracks: list[TrackState] = []

        for cls in sorted(active_classes):
            cls_dets = by_class.get(cls, [])
            high = [d for d in cls_dets if d.confidence >= self.high_thresh]
            low = [d for d in cls_dets if self.low_thresh <= d.confidence < self.high_thresh]
            cls_tracks = [t for t in self._tracks if t.class_name == cls]

            pred_boxes = np.array([t.predict() for t in cls_tracks], dtype=float) if cls_tracks else np.empty((0, 4))
            high_boxes = np.array([d.bbox for d in high], dtype=float) if high else np.empty((0, 4))
            matches1, un_t1, un_d1 = _greedy_match(_iou_matrix(pred_boxes, high_boxes), self.match_iou_thresh)

            matched_tracks: set[int] = set()
            for t_idx, d_idx in matches1:
                trk = cls_tracks[t_idx]
                det = high[d_idx]
                trk.update(np.array(det.bbox, dtype=float), det.confidence, timestamp)
                out.append(replace(det, track_id=trk.track_id))
                matched_tracks.add(t_idx)

            # Stage 2: associate low-confidence detections with remaining active tracks
            rem_active = [i for i in un_t1 if cls_tracks[i].state == "active"]
            if rem_active and low:
                rem_boxes = np.array([cls_tracks[i].predict() for i in rem_active], dtype=float)
                low_boxes = np.array([d.bbox for d in low], dtype=float)
                matches2, _, _ = _greedy_match(_iou_matrix(rem_boxes, low_boxes), self.second_iou_thresh)
                for r_idx, d_idx in matches2:
                    t_idx = rem_active[r_idx]
                    trk = cls_tracks[t_idx]
                    det = low[d_idx]
                    trk.update(np.array(det.bbox, dtype=float), det.confidence, timestamp)
                    out.append(replace(det, track_id=trk.track_id))
                    matched_tracks.add(t_idx)

            for t_idx, trk in enumerate(cls_tracks):
                if t_idx in matched_tracks:
                    kept_tracks.append(trk)
                else:
                    trk.mark_lost()
                    if trk.lost_frames <= self.track_buffer:
                        kept_tracks.append(trk)
                    else:
                        self._retired.append(trk)

            for d_idx in un_d1:
                det = high[d_idx]
                tid = self._next_id()
                trk = TrackState(
                    track_id=tid,
                    class_name=cls,
                    bbox=np.array(det.bbox, dtype=float),
                    velocity=np.zeros(4, dtype=float),
                    first_seen=timestamp,
                    last_seen=timestamp,
                    max_confidence=det.confidence,
                )
                kept_tracks.append(trk)
                out.append(replace(det, track_id=tid))

        self._tracks = kept_tracks
        return out

    def track_summaries(self) -> list[dict]:
        all_tracks = self._retired + self._tracks
        return sorted(
            [{
                "track_id": t.track_id,
                "class_name": t.class_name,
                "first_seen": t.first_seen.isoformat(),
                "last_seen": t.last_seen.isoformat(),
                "observations": t.hit_count,
                "max_confidence": round(t.max_confidence, 4),
            } for t in all_tracks],
            key=lambda x: (x["first_seen"], x["track_id"]),
        )

