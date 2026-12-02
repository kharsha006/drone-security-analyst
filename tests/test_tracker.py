"""Tests for ByteTracker multi-object tracking and duplicate box suppression."""
import unittest
from datetime import datetime, timedelta

from video_processing.interfaces import Detection
from video_processing.object_detection import deduplicate_detections
from video_processing.tracker import ByteTracker

T0 = datetime(2026, 12, 2, 10, 0, 0)


class TrackerTests(unittest.TestCase):
    def test_maintains_track_across_frames_and_recovers_low_confidence(self):
        trk = ByteTracker(prefix="V1", high_thresh=0.40, low_thresh=0.15, match_iou_thresh=0.25, track_buffer=2)
        d1 = trk.update([Detection("car", 0.85, 10, 10, 110, 110, "yolo")], T0)
        d2 = trk.update([Detection("car", 0.25, 15, 12, 115, 112, "yolo")], T0 + timedelta(seconds=1))
        d3 = trk.update([Detection("car", 0.78, 20, 14, 120, 114, "yolo")], T0 + timedelta(seconds=2))

        self.assertEqual(len(d1), 1)
        self.assertEqual(len(d2), 1)
        self.assertEqual(len(d3), 1)
        self.assertEqual(d1[0].track_id, "V1_T0001")
        self.assertEqual(d2[0].track_id, "V1_T0001")
        self.assertEqual(d3[0].track_id, "V1_T0001")

        # Unmatched low-confidence noise does not spawn a fake track
        d4 = trk.update([Detection("car", 0.20, 500, 500, 550, 550, "yolo")], T0 + timedelta(seconds=3))
        self.assertEqual(d4, [])

    def test_separates_classes_and_retires_lost_tracks_after_buffer(self):
        trk = ByteTracker(prefix="V2", high_thresh=0.35, low_thresh=0.15, track_buffer=1)
        a = trk.update([
            Detection("car", 0.9, 0, 0, 100, 100, "yolo"),
            Detection("person", 0.8, 200, 200, 240, 290, "yolo"),
        ], T0)
        self.assertEqual({d.class_name: d.track_id for d in a}, {"car": "V2_T0001", "person": "V2_T0002"})

        # Miss 2 frames so track_buffer=1 expires both
        trk.update([], T0 + timedelta(seconds=1))
        trk.update([], T0 + timedelta(seconds=2))
        b = trk.update([Detection("car", 0.9, 0, 0, 100, 100, "yolo")], T0 + timedelta(seconds=3))
        self.assertEqual(b[0].track_id, "V2_T0003")

        summaries = trk.track_summaries()
        self.assertEqual(len(summaries), 3)

    def test_deduplicate_detections_suppresses_cross_class_overlap(self):
        dets = [
            Detection("car", 0.82, 100, 100, 300, 250, "yolo"),
            Detection("truck", 0.41, 102, 101, 298, 249, "yolo"),
            Detection("person", 0.75, 400, 100, 450, 220, "yolo"),
        ]
        deduped = deduplicate_detections(dets, iou_threshold=0.75)
        self.assertEqual([d.class_name for d in deduped], ["car", "person"])


if __name__ == "__main__":
    unittest.main()

