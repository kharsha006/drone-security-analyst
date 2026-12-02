"""Process a video from the command line (real YOLO + BLIP; needs the model dependencies).

    python scripts/run_pipeline.py data/videos/sample.mp4 --start 2026-12-01T00:00:00 --interval 1
"""
import argparse
import logging
import sys
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alerts.alert_engine import AlertEngine, RulesConfig  # noqa: E402
from backend.services.pipeline import VideoPipeline  # noqa: E402
from backend.services.sql_store import SqlRepository  # noqa: E402
from config import settings  # noqa: E402
from database.db import Database  # noqa: E402
from video_processing.image_captioning import BlipCaptioner  # noqa: E402
from video_processing.object_detection import YoloDetector  # noqa: E402
from video_processing.video_reader import read_video_info  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("--interval", type=float, default=settings.frame_interval_seconds)
    ap.add_argument("--start", default=None, help="ISO recording start time"); ap.add_argument("--location")
    ap.add_argument("--seed", type=int); ap.add_argument("--no-caption", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=settings.log_level)
    db = Database(settings.database_url); db.init_db(); repo = SqlRepository(db)
    start = datetime.fromisoformat(a.start) if a.start else datetime.now().replace(microsecond=0)
    vid = "VID" + uuid.uuid4().hex[:8]
    repo.register_video(vid, read_video_info(a.video), start)
    cap = None if a.no_caption else BlipCaptioner(settings.caption_model, settings.caption_device)
    rules = RulesConfig.from_yaml(settings.rules_path)
    pipe = VideoPipeline(repo, YoloDetector(settings.yolo_weights, settings.min_confidence), cap,
                         settings.frame_dir, AlertEngine(rules), settings.event_gap_seconds)
    print(pipe.process_video(vid, a.video, a.interval, start, a.location, a.seed))
    db.dispose()


if __name__ == "__main__":
    main()
