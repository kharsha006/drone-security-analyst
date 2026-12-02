"""Mocked/unit tests. No model weights are used here; see tests/real_models for real inference."""
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from video_processing.image_captioning import BlipCaptioner
from video_processing.interfaces import Detection, ModelUnavailableError
from video_processing.object_detection import YoloDetector, draw_detections, parse_yolo_output

NAMES = {0: "person", 2: "car", 7: "truck", 15: "cat"}


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.tmp = Path(self._t.name)
        self.img = self.tmp / "f.jpg"
        cv2.imwrite(str(self.img), np.full((120, 160, 3), 50, np.uint8))

    def tearDown(self):
        self._t.cleanup()

    # TC05 (mocked raw output -> validated Detection objects)
    def test_parse_filters_class_and_confidence(self):
        xyxy = np.array([[10, 10, 50, 80], [5, 5, 20, 20], [60, 30, 120, 90], [1, 1, 9, 9]])
        confs = np.array([0.91, 0.80, 0.10, 0.70])
        cls = np.array([0, 15, 7, 2])
        dets = parse_yolo_output(NAMES, xyxy, confs, cls, min_conf=0.25, model_name="mock")
        self.assertEqual([d.class_name for d in dets], ["person", "car"])  # cat excluded, low-conf truck excluded
        self.assertEqual(dets[0].bbox, (10.0, 10.0, 50.0, 80.0))
        self.assertTrue(all(0 <= d.confidence <= 1 for d in dets))

    def test_detector_config_and_missing_inputs(self):
        with self.assertRaises(ValueError):
            YoloDetector(min_confidence=1.5)
        with self.assertRaises(FileNotFoundError):
            YoloDetector().detect(self.tmp / "nope.jpg")

    def test_draw_detections(self):
        d = [Detection("person", 0.9, 10, 10, 60, 90)]
        out = draw_detections(self.img, d, self.tmp / "out" / "a.jpg")
        self.assertTrue(out.is_file())
        self.assertFalse(np.array_equal(cv2.imread(str(out)), cv2.imread(str(self.img))))

    # TC06 caption success (injected generator) and failure handling
    def test_caption_success_with_injected_generator(self):
        c = BlipCaptioner(generate_fn=lambda p: "a blue truck near a gate")
        r = c.caption(self.img)
        self.assertEqual((r.status, r.text), ("success", "a blue truck near a gate"))

    def test_caption_failures_never_fabricate(self):
        def oom(_): raise RuntimeError("CUDA out of memory")
        r = BlipCaptioner(generate_fn=oom).caption(self.img)
        self.assertEqual((r.status, r.text), ("failed", None)); self.assertIn("memory", r.error)
        def gone(_): raise ModelUnavailableError("weights missing")
        self.assertEqual(BlipCaptioner(generate_fn=gone).caption(self.img).status, "failed")
        self.assertEqual(BlipCaptioner(generate_fn=lambda p: "").caption(self.img).status, "failed")
        self.assertEqual(BlipCaptioner().caption(self.tmp / "nope.jpg").status, "failed")
        with self.assertRaises(ValueError):
            BlipCaptioner(device="tpu")

    # TC24 model unavailable (this is the REAL behaviour when libs are not installed)
    def test_model_unavailable_handling(self):
        try:
            import ultralytics  # noqa: F401
            self.skipTest("ultralytics installed; unavailability path not exercisable")
        except ImportError:
            pass
        with self.assertRaises(ModelUnavailableError):
            YoloDetector().detect(self.img)
        r = BlipCaptioner().caption(self.img)
        self.assertEqual((r.status, r.text), ("failed", None))
        self.assertIn("not installed", r.error)


if __name__ == "__main__":
    unittest.main()
