"""Scalability measurements. Reports only what it measures.

  python scripts/benchmark.py --models mock      # extraction + pipeline overhead, no model inference
  python scripts/benchmark.py --models real      # adds real YOLO (+BLIP with --caption) inference cost

Store: SQLite via SQLAlchemy when installed (also times searches), otherwise an in-memory store.
"""
import argparse
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services.pipeline import VideoPipeline  # noqa: E402
from tests.helpers import make_synthetic_video  # noqa: E402
from video_processing.interfaces import CaptionResult, Detection  # noqa: E402


class MockDetector:
    """Benchmark-only: emits a person detection on every other sampled frame (NOT inference)."""
    model_name = "mock"
    def detect(self, p):
        n = int(Path(p).stem.rsplit("_F", 1)[1])
        return [Detection("person", 0.9, 5, 5, 40, 80, "mock")] if (n // 10) % 2 == 0 else []


def make_store(tmp: Path):
    try:
        from backend.services.sql_store import SqlRepository
        from database.db import Database
        db = Database(f"sqlite:///{tmp / 'bench.db'}"); db.init_db()
        return SqlRepository(db), "sqlite+sqlalchemy", db
    except ImportError:
        from tests.fakes import FakeStore
        return FakeStore(), "in-memory (SQLAlchemy not installed)", None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", choices=["mock", "real"], default="mock")
    ap.add_argument("--caption", action="store_true")
    ap.add_argument("--durations", type=int, nargs="+", default=[10, 30, 60])
    ap.add_argument("--intervals", type=float, nargs="+", default=[2.0, 1.0, 0.5])
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        store, store_name, db = make_store(tmp)
        if a.models == "real":
            from config import settings
            from video_processing.image_captioning import BlipCaptioner
            from video_processing.object_detection import YoloDetector
            det = YoloDetector(settings.yolo_weights, settings.min_confidence)
            cap = BlipCaptioner(settings.caption_model, settings.caption_device) if a.caption else None
        else:
            det, cap = MockDetector(), None
        print(f"models={a.models} caption={bool(cap)} store={store_name}")
        print(f"{'video_s':>8} {'interval':>8} {'frames':>7} {'events':>7} {'seconds':>8} {'frames/s':>9}")
        k = 0
        for dur in a.durations:
            video = make_synthetic_video(tmp / f"b{dur}.mp4", seconds=dur, fps=10)
            for iv in a.intervals:
                k += 1
                pipe = VideoPipeline(store, det, cap, tmp / "frames")
                if hasattr(store, "indexer"):
                    from video_processing.video_reader import read_video_info
                    store.register_video(f"B{k}", read_video_info(video), datetime(2026, 12, 1, 9, 0, 0))
                r = pipe.process_video(f"B{k}", video, iv, datetime(2026, 12, 1, 9, 0, 0), seed=1)
                print(f"{dur:>8} {iv:>8} {r.frames_indexed:>7} {r.events:>7} {r.duration_seconds:>8} "
                      f"{r.frames_indexed / max(r.duration_seconds, 1e-9):>9.1f}")
        if hasattr(store, "search_frames"):
            total = len(store.search_frames(limit=1000))
            t0 = time.perf_counter()
            for _ in range(20):
                store.search_frames(object_class="person", limit=1000)
            ms = (time.perf_counter() - t0) / 20 * 1000
            print(f"search_frames(object_class=person, limit=1000): {ms:.1f} ms avg over 20 runs "
                  f"(<= {total} frames matched/returned)")
        if db:
            db.dispose()


if __name__ == "__main__":
    main()
