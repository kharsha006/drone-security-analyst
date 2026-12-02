"""Pipeline orchestration with FAKE models and a FAKE store (mocked; no real inference)."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from backend.services.pipeline import PipelineError, VideoPipeline
from tests.fakes import FakeStore
from tests.helpers import make_synthetic_video
from video_processing.interfaces import CaptionResult, Detection, ModelUnavailableError
from video_processing.video_reader import VideoError


class FakeDetector:
    model_name = "fake-yolo"
    def __init__(self, plan, fail_on=(), unavailable=False):
        self.plan, self.fail_on, self.unavailable, self.calls = plan, set(fail_on), unavailable, 0
    def detect(self, image_path):
        self.calls += 1
        if self.unavailable:
            raise ModelUnavailableError("weights missing")
        n = int(Path(image_path).stem.rsplit("_F", 1)[1])
        if n in self.fail_on:
            raise RuntimeError("boom")
        return [Detection(c, 0.9, 5, 5, 40, 80, self.model_name) for c in self.plan.get(n, [])]


class FakeCaptioner:
    model_name = "fake-blip"
    def __init__(self, fail=False): self.fail = fail
    def caption(self, p):
        return CaptionResult(None, "failed", self.model_name, "oom") if self.fail else \
            CaptionResult("a scene", "success", self.model_name)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.tmp = Path(self._t.name)
        self.video = make_synthetic_video(self.tmp / "a.mp4", seconds=10, fps=10)
        self.store = FakeStore()

    def tearDown(self): self._t.cleanup()

    def pipe(self, det, cap=None):
        return VideoPipeline(self.store, det, cap, self.tmp / "frames")

    def run_it(self, det, cap=None, vid="v1", video=None, start=datetime(2026, 12, 1, 0, 0, 0), **kw):
        return self.pipe(det, cap).process_video(vid, video or self.video, 1.0, start, location="Main Gate", seed=1, **kw)

    def test_end_to_end_events_alerts_and_idempotence(self):
        det = FakeDetector({n: ["person"] for n in range(20, 70, 10)})  # seconds 2..6
        r = self.run_it(det, FakeCaptioner())
        self.assertEqual((r.frames_extracted, r.frames_indexed, r.frames_failed, r.events), (10, 10, 0, 1))
        self.assertEqual(self.store.videos["v1"], ("completed", None))
        ev = next(iter(self.store.events.values()))
        self.assertEqual((ev.location, len(ev.frame_ids)), ("Main Gate", 5))
        self.assertEqual([a.alert_type for a in self.store.alerts.values()], ["night_activity"])
        fr, dets, cap, tel = self.store.frames["v1_F000020"]
        self.assertEqual((tel.source, tel.location, cap.text), ("simulated", "Main Gate", "a scene"))
        self.assertTrue((self.tmp / "frames" / "v1" / "annotated" / "v1_F000020.jpg").is_file())
        self.assertFalse((self.tmp / "frames" / "v1" / "annotated" / "v1_F000000.jpg").exists())
        r2 = self.run_it(det, FakeCaptioner())  # re-run: no duplicate frames/events/alerts
        self.assertEqual((r2.new_alerts, len(self.store.alerts), len(self.store.events), len(self.store.frames)),
                         (0, 1, 1, 10))

    def test_sampling_interval_changes_frame_count(self):
        det = FakeDetector({})
        r = self.pipe(det).process_video("v2", self.video, 2.0, datetime(2026, 12, 1, 12), seed=1)
        self.assertEqual((r.frames_extracted, det.calls), (5, 5))
        self.assertEqual(r.events, 0)
        self.assertEqual(next(iter(self.store.frames.values()))[2].status, "skipped")  # captioner disabled

    def test_failure_handling(self):
        r = self.run_it(FakeDetector({}, fail_on={10, 30}), FakeCaptioner(fail=True))
        self.assertEqual((r.frames_indexed, r.frames_failed, r.caption_failures), (8, 2, 8))
        status, err = self.store.videos["v1"]
        self.assertEqual(status, "completed"); self.assertIn("2 frame(s) failed", err); self.assertIn("no caption", err)
        self.assertNotIn("v1_F000010", self.store.frames)  # failed frame not silently faked
        s2 = FakeStore(); self.store = s2
        with self.assertRaises(PipelineError):
            self.run_it(FakeDetector({}, fail_on=range(0, 100, 10)), vid="v3")
        self.assertEqual(s2.videos["v3"][0], "failed")
        s3 = FakeStore(); self.store = s3
        with self.assertRaises(ModelUnavailableError):
            self.run_it(FakeDetector({}, unavailable=True), vid="v4")
        self.assertEqual((s3.videos["v4"][0], len(s3.frames)), ("failed", 0))
        with self.assertRaises(VideoError):
            self.run_it(FakeDetector({}), vid="v5", video=self.tmp / "missing.mp4")
        with self.assertRaises(ValueError):
            self.pipe(FakeDetector({})).process_video("v6", self.video, 1.0, location="Moon Base")
        self.assertEqual(self.store.videos["v6"][0], "failed")

    def test_tc25_multiple_videos_cross_video_alert(self):
        v2 = make_synthetic_video(self.tmp / "b.mp4", seconds=10, fps=10)
        det = FakeDetector({n: ["truck"] for n in range(0, 30, 10)})
        a = self.run_it(det, vid="vA", start=datetime(2026, 12, 1, 9, 0, 0))
        b = self.run_it(det, vid="vB", video=v2, start=datetime(2026, 12, 1, 12, 0, 0))
        self.assertEqual((a.new_alerts, b.new_alerts), (0, 1))
        alert = next(iter(self.store.alerts.values()))
        self.assertEqual(alert.alert_type, "repeated_vehicle_observation")
        self.assertIn("cannot establish", alert.description)
        self.assertEqual({f.split("_")[0] for f in alert.supporting_frame_ids}, {"vA", "vB"})
        self.assertEqual(len(self.store.events), 2)
        self.assertGreater(b.duration_seconds, 0)


if __name__ == "__main__":
    unittest.main()
