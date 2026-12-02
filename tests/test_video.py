import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import cv2

from tests.helpers import make_synthetic_video
from video_processing.frame_extractor import extract_frames
from video_processing.video_reader import VideoError, read_video_info


class VideoTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # TC01
    def test_valid_upload_mp4_and_avi(self):
        for ext in (".mp4", ".avi"):
            v = make_synthetic_video(self.tmp / f"ok{ext}", seconds=5, fps=10)
            info = read_video_info(v)
            self.assertAlmostEqual(info.fps, 10, delta=0.5)
            self.assertEqual(info.frame_count, 50)
            self.assertEqual((info.width, info.height), (160, 120))

    # TC02
    def test_invalid_uploads(self):
        with self.assertRaises(VideoError):
            read_video_info(self.tmp / "missing.mp4")
        txt = self.tmp / "notes.txt"; txt.write_text("hi")
        with self.assertRaises(VideoError):
            read_video_info(txt)
        empty = self.tmp / "empty.mp4"; empty.write_bytes(b"")
        with self.assertRaises(VideoError):
            read_video_info(empty)
        corrupt = self.tmp / "corrupt.mp4"; corrupt.write_bytes(b"not a video" * 100)
        with self.assertRaises(VideoError):
            read_video_info(corrupt)

    # TC03
    def test_frame_extraction_interval(self):
        v = make_synthetic_video(self.tmp / "a.mp4", seconds=5, fps=10)
        start = datetime(2026, 12, 1, 9, 0, 0)
        f1 = extract_frames(v, self.tmp / "frames", "vid1", 1.0, start)
        self.assertEqual(len(f1), 5)
        self.assertEqual([f.frame_number for f in f1], [0, 10, 20, 30, 40])
        self.assertEqual(f1[2].timestamp, datetime(2026, 12, 1, 9, 0, 2))
        for f in f1:
            self.assertTrue(f.image_path.is_file())
            self.assertIsNotNone(cv2.imread(str(f.image_path)))
        f2 = extract_frames(v, self.tmp / "frames", "vid2", 2.0, start)
        self.assertEqual(len(f2), 3)
        with self.assertRaises(ValueError):
            extract_frames(v, self.tmp / "frames", "vid3", 0)

    # TC04
    def test_frame_ids_unique(self):
        v = make_synthetic_video(self.tmp / "a.mp4")
        ids = [f.frame_id for vid in ("vA", "vB")
               for f in extract_frames(v, self.tmp / "frames", vid, 0.5)]
        self.assertEqual(len(ids), len(set(ids)))
        with self.assertRaises(ValueError):
            extract_frames(v, self.tmp / "frames", "bad/id", 1)


if __name__ == "__main__":
    unittest.main()
