"""Processing pipeline: video -> frames -> YOLO + BLIP (+ simulated telemetry) -> index ->
events -> alerts. Depends only on interfaces, so it is testable with fake models/stores."""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol, Sequence

from alerts.alert_engine import AlertDraft, AlertEngine
from events.event_processor import EventDraft, Observation, group_observations
from telemetry.simulator import DEFAULT_ZONES, TelemetryRecord, associate, generate_telemetry
from video_processing.frame_extractor import ExtractedFrame, extract_frames
from video_processing.interfaces import CaptionResult, Captioner, Detection, Detector, ModelUnavailableError
from video_processing.object_detection import draw_detections
from video_processing.tracker import ByteTracker
from video_processing.video_reader import VideoError, read_video_info

logger = logging.getLogger(__name__)


class PipelineError(RuntimeError):
    pass


class PipelineStore(Protocol):
    def set_video_status(self, video_id: str, status: str, error: str | None = None, **kw) -> None: ...
    def index_frame(self, frame: ExtractedFrame, detections: Sequence[Detection],
                    caption: CaptionResult, telemetry: TelemetryRecord | None = None, **kw) -> bool: ...
    def save_events(self, events: Sequence[EventDraft]) -> None: ...
    def all_event_drafts(self) -> list[EventDraft]: ...
    def existing_alert_keys(self) -> set[str]: ...
    def save_alerts(self, alerts: Sequence[AlertDraft]) -> None: ...


@dataclass(frozen=True)
class PipelineResult:
    video_id: str
    frames_extracted: int
    frames_indexed: int
    frames_failed: int
    caption_failures: int
    events: int
    new_alerts: int
    duration_seconds: float


class VideoPipeline:
    def __init__(self, store: PipelineStore, detector: Detector, captioner: Captioner | None,
                 frame_dir: str | Path, alert_engine: AlertEngine | None = None,
                 event_gap_seconds: float = 5.0, telemetry_tolerance_seconds: float = 2.0):
        self.store, self.detector, self.captioner = store, detector, captioner
        self.frame_dir = Path(frame_dir)
        self.engine = alert_engine or AlertEngine()
        self.gap, self.tolerance = event_gap_seconds, telemetry_tolerance_seconds

    @staticmethod
    def simulate_telemetry(start: datetime, duration: float, seed: int | None,
                           location: str | None,
                           zone_coords: dict[str, tuple[float, float]] | None = None) -> list[TelemetryRecord]:
        pool = zone_coords or DEFAULT_ZONES
        zones = None
        loc_src = "simulated"
        if location:
            match = next((z for z in pool if z.lower() == location.strip().lower()), None)
            if match is None:
                raise ValueError(f"unknown zone '{location}'. Known zones: {list(pool)}")
            zones = {match: pool[match]}
            loc_src = "configured_zone"
        return generate_telemetry(start, int(math.ceil(duration)) + 5, 1.0, seed, zones or pool,
                                  location_source=loc_src)

    def process_video(self, video_id: str, video_path: str | Path, interval_seconds: float = 1.0,
                      start_time: datetime | None = None, location: str | None = None,
                      seed: int | None = None,
                      telemetry: list[TelemetryRecord] | None = None,
                      simulate_telemetry: bool = True,
                      zone_coords: dict[str, tuple[float, float]] | None = None,
                      enable_tracking: bool = True,
                      min_confidence: float | None = None) -> PipelineResult:
        t0 = time.perf_counter()
        try:
            info = read_video_info(video_path)
            is_unassigned = bool(location and location.strip().lower() in {
                "unknown", "unknown location", "unassigned", "unknown / unassigned"
            })
            if telemetry is not None:
                loc_source = (telemetry[0].location_source if telemetry else "telemetry_provided")
            elif is_unassigned or not simulate_telemetry:
                loc_source = "configured_zone" if (location and not is_unassigned) else "unknown"
            elif location:
                loc_source = "configured_zone"
            else:
                loc_source = "simulated"

            try:
                self.store.set_video_status(
                    video_id, "processing", processing_interval=interval_seconds,
                    location_source=loc_source,
                    configured_zone=(None if is_unassigned else location),
                )
            except TypeError:
                self.store.set_video_status(video_id, "processing")

            start = start_time or datetime.now().replace(microsecond=0)
            frames = extract_frames(video_path, self.frame_dir, video_id, interval_seconds, start)
            if telemetry is None:  # SIMULATED telemetry; never real drone data
                if simulate_telemetry and not is_unassigned:
                    telemetry = self.simulate_telemetry(start, info.duration_seconds, seed, location, zone_coords)
                else:
                    telemetry = []
            high_conf = (
                min_confidence if min_confidence is not None
                else getattr(self.detector, "min_confidence", 0.35)
            )
            low_conf = min(0.15, high_conf)
            tracker = ByteTracker(prefix=video_id, high_thresh=high_conf, low_thresh=low_conf) if enable_tracking else None
            obs: list[Observation] = []
            indexed = failed = cap_failed = 0
            for fr in frames:
                try:
                    if tracker and hasattr(self.detector, "detect_candidates"):
                        dets = self.detector.detect_candidates(fr.image_path, low_conf)
                    else:
                        dets = self.detector.detect(fr.image_path)
                        if min_confidence is not None:
                            dets = [d for d in dets if d.confidence >= min_confidence]
                except ModelUnavailableError:
                    raise
                except Exception:
                    failed += 1
                    logger.exception("Detection failed for %s; frame not indexed", fr.frame_id)
                    continue
                if tracker is not None:
                    dets = tracker.update(dets, fr.timestamp)
                tel = associate(fr.timestamp, telemetry, self.tolerance)
                cap = (self.captioner.caption(fr.image_path) if self.captioner
                       else CaptionResult(None, "skipped", "none"))
                cap_failed += cap.status == "failed"
                self._annotate(fr, dets)
                frame_loc = tel.location if tel else (None if is_unassigned else location)
                frame_src = (
                    tel.location_source if tel
                    else ("configured_zone" if frame_loc else "unknown")
                )
                try:
                    self.store.index_frame(fr, dets, cap, tel, location=frame_loc, location_source=frame_src)
                except TypeError:
                    self.store.index_frame(fr, dets, cap, tel)
                indexed += 1
                obs += [Observation(fr.frame_id, fr.timestamp, d.class_name, d.confidence,
                                    frame_loc, getattr(d, "track_id", None),
                                    video_id, frame_src) for d in dets]
            if indexed == 0:
                raise PipelineError(f"no frame could be processed ({failed} failed)")
            events = group_observations(obs, self.gap)
            self.store.save_events(events)
            merged = {e.event_id: e for e in self.store.all_event_drafts()}
            merged.update({e.event_id: e for e in events})
            alerts = self.engine.evaluate(list(merged.values()), self.store.existing_alert_keys())
            self.store.save_alerts(alerts)
            notes = []
            if failed: notes.append(f"{failed} frame(s) failed detection and were not indexed")
            if cap_failed: notes.append(f"{cap_failed} frame(s) have no caption (captioning failed)")
            self.store.set_video_status(video_id, "completed", "; ".join(notes) or None)
            return PipelineResult(video_id, len(frames), indexed, failed, cap_failed, len(events),
                                  len(alerts), round(time.perf_counter() - t0, 3))
        except Exception as exc:
            logger.error("Pipeline failed for %s: %s", video_id, exc)
            try:
                self.store.set_video_status(video_id, "failed", f"{type(exc).__name__}: {exc}")
            except Exception:
                logger.exception("Could not record failure status for %s", video_id)
            raise

    def _annotate(self, fr: ExtractedFrame, dets: Sequence[Detection]) -> None:
        if not dets:
            return
        try:
            draw_detections(fr.image_path, dets, self.frame_dir / fr.video_id / "annotated" / f"{fr.frame_id}.jpg")
        except Exception:
            logger.exception("Could not write annotated image for %s", fr.frame_id)
