"""REAL model inference tests. Skipped unless explicitly enabled.

Run on a machine with network access (first run downloads weights):
    pip install ultralytics torch transformers
    RUN_REAL_MODELS=1 SAMPLE_IMAGE=/path/to/frame_with_person_or_vehicle.jpg \
        python -m unittest tests.real_models.test_real_inference -v     (or: pytest tests/real_models)
"""
import os
import unittest
from pathlib import Path

ENABLED = os.getenv("RUN_REAL_MODELS") == "1"
IMAGE = os.getenv("SAMPLE_IMAGE", "")


@unittest.skipUnless(ENABLED and Path(IMAGE).is_file(),
                     "set RUN_REAL_MODELS=1 and SAMPLE_IMAGE=<existing image> to run")
class RealInferenceTests(unittest.TestCase):
    def test_real_yolo(self):
        from video_processing.object_detection import YoloDetector
        dets = YoloDetector().detect(IMAGE)
        for d in dets:  # structural validation only; content depends on your image
            self.assertIn(d.class_name, ("person", "car", "truck", "bus", "motorcycle", "bicycle"))
            self.assertTrue(0 <= d.confidence <= 1 and d.x2 > d.x1 and d.y2 > d.y1)
        print("YOLO detections:", [(d.class_name, d.confidence) for d in dets])

    def test_real_blip(self):
        from video_processing.image_captioning import BlipCaptioner
        r = BlipCaptioner().caption(IMAGE)
        self.assertEqual(r.status, "success", r.error)
        self.assertTrue(r.text and len(r.text) > 3)
        print("BLIP caption:", r.text)


if __name__ == "__main__":
    unittest.main()
