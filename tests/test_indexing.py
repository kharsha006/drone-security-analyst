"""Indexing tests. Require SQLAlchemy (pip install sqlalchemy); skipped otherwise."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

try:
    import sqlalchemy  # noqa: F401
    HAVE_SA = True
except ImportError:
    HAVE_SA = False

from telemetry.simulator import TelemetryRecord
from video_processing.frame_extractor import ExtractedFrame
from video_processing.interfaces import CaptionResult, Detection
from video_processing.video_reader import VideoInfo

T0 = datetime(2026, 12, 1, 9, 0, 0)


@unittest.skipUnless(HAVE_SA, "sqlalchemy not installed")
class IndexingTests(unittest.TestCase):
    def setUp(self):
        from database.db import Database
        from indexing.frame_indexer import FrameIndexer
        self._t = tempfile.TemporaryDirectory(); self.tmp = Path(self._t.name)
        self.url = f"sqlite:///{self.tmp / 'db' / 'test.db'}"
        self.db = Database(self.url); self.db.init_db()
        self.idx = FrameIndexer(self.db)
        info = VideoInfo(Path("a.mp4"), 10.0, 100, 160, 120)
        self.idx.register_video("v1", info, T0)

    def tearDown(self):
        self.db.dispose(); self._t.cleanup()

    def _frame(self, n, vid="v1"):
        return ExtractedFrame(f"{vid}_F{n:06d}", vid, n, float(n), T0 + timedelta(seconds=n),
                              self.tmp / f"{n}.jpg")

    def _populate(self):
        tel = TelemetryRecord(T0, 17.385, 78.486, 25, "Main Gate", "Hovering")
        self.idx.index_frame(self._frame(0), [Detection("truck", 0.9, 1, 1, 50, 50)],
                             CaptionResult("a blue truck near a gate", "success", "m"), tel)
        self.idx.index_frame(self._frame(1), [Detection("person", 0.8, 1, 1, 9, 9),
                                              Detection("person", 0.7, 20, 1, 29, 9)],
                             CaptionResult("two people walking", "success", "m"),
                             TelemetryRecord(T0 + timedelta(seconds=1), 17.3856, 78.4868, 25,
                                             "Parking Area", "Hovering"))
        self.idx.index_frame(self._frame(2), [], CaptionResult(None, "failed", "m", "oom"), None)

    def test_tc09_index_and_duplicates(self):  # TC09
        self._populate()
        f = self.idx.get("v1_F000000")
        self.assertEqual(f["detected_objects"], ["truck"]); self.assertEqual(f["location"], "Main Gate")
        self.assertEqual(self.idx.get("v1_F000002")["processing_status"], "partial")
        self.assertIsNone(self.idx.get("v1_F000002")["caption"])
        self.assertFalse(self.idx.index_frame(self._frame(0), [], CaptionResult("x", "success", "m")))
        with self.assertRaises(ValueError):
            self.idx.index_frame(self._frame(5, "ghost"), [], CaptionResult("x", "success", "m"))

    def test_tc10_search_by_object(self):  # TC10
        self._populate()
        self.assertEqual([f["frame_id"] for f in self.idx.search(object_class="truck")], ["v1_F000000"])
        self.assertEqual(len(self.idx.search(object_class="Person")), 1)
        self.assertEqual(self.idx.search(object_class="person", min_confidence=0.95), [])
        self.assertEqual(self.idx.search(object_class="person' OR '1'='1"), [])  # injection-safe

    def test_tc11_search_by_time_location_text(self):  # TC11
        self._populate()
        r = self.idx.search(start=T0, end=T0 + timedelta(seconds=1))
        self.assertEqual(len(r), 2)
        self.assertEqual(len(self.idx.search(location="main gate")), 1)
        self.assertEqual(len(self.idx.search(description="people")), 1)
        self.assertEqual(len(self.idx.search(video_id="v1")), 3)
        with self.assertRaises(ValueError):
            self.idx.search(start=T0 + timedelta(hours=1), end=T0)
        with self.assertRaises(ValueError):
            self.idx.search(limit=0)

    def test_tc21_persistence_after_restart(self):  # TC21
        self._populate(); self.db.dispose()
        from database.db import Database
        from indexing.frame_indexer import FrameIndexer
        db2 = Database(self.url); db2.init_db()
        try:
            self.assertEqual(len(FrameIndexer(db2).search()), 3)
        finally:
            db2.dispose()

    def test_tc23_empty_database(self):  # TC23
        self.assertEqual(self.idx.search(object_class="person"), [])
        from database.repositories import StatsRepository
        with self.db.session_scope() as s:
            self.assertEqual(StatsRepository(s).totals()["frames"], 0)


if __name__ == "__main__":
    unittest.main()
