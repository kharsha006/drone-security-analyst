import unittest
from datetime import datetime, timedelta

from events.event_processor import Observation, group_observations

T0 = datetime(2026, 12, 1, 9, 0, 0)


def ob(sec, cls="person", loc="Main Gate", fid=None, track=None, conf=0.8):
    return Observation(fid or f"F{sec:04d}", T0 + timedelta(seconds=sec), cls, conf, loc, track)


class EventTests(unittest.TestCase):
    # TC16
    def test_consecutive_observations_form_one_event(self):
        ev = group_observations([ob(1), ob(2), ob(3)])
        self.assertEqual(len(ev), 1)
        e = ev[0]
        self.assertEqual((e.start_time, e.end_time), (T0 + timedelta(seconds=1), T0 + timedelta(seconds=3)))
        self.assertEqual(e.frame_ids, ("F0001", "F0002", "F0003"))
        self.assertEqual(e.grouping_basis, "time_proximity_assumed")
        self.assertIn("cannot confirm", e.description)

    def test_splits_on_gap_class_location_and_track(self):
        self.assertEqual(len(group_observations([ob(1), ob(30)], max_gap_seconds=5)), 2)
        self.assertEqual(len(group_observations([ob(1), ob(2, cls="truck")])), 2)
        self.assertEqual(len(group_observations([ob(1), ob(2, loc="Parking Area")])), 2)
        ev = group_observations([ob(1, track="t1"), ob(2, track="t2")])
        self.assertEqual(len(ev), 2)
        self.assertTrue(all(e.grouping_basis == "track_id" for e in ev))

    def test_simultaneous_detections_and_confidence(self):
        ev = group_observations([ob(1, fid="A", conf=0.6), ob(1, fid="A", conf=0.8), ob(2, fid="B", conf=1.0)])
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].max_simultaneous, 2)
        self.assertEqual(ev[0].frame_ids, ("A", "B"))
        self.assertEqual(ev[0].observation_count, 3)
        self.assertAlmostEqual(ev[0].confidence, 0.8, places=3)

    def test_deterministic_ids_and_input_order_independence(self):
        a = group_observations([ob(1), ob(2), ob(3)])
        b = group_observations([ob(3), ob(1), ob(2)])
        self.assertEqual(a[0].event_id, b[0].event_id)
        extended = group_observations([ob(1), ob(2), ob(3), ob(4)])
        self.assertEqual(extended[0].event_id, a[0].event_id)  # ongoing event keeps its ID

    def test_status_unknown_location_and_validation(self):
        o = [ob(1), ob(2)]
        self.assertEqual(group_observations(o, now=T0 + timedelta(seconds=4))[0].status, "open")
        self.assertEqual(group_observations(o, now=T0 + timedelta(minutes=5))[0].status, "closed")
        e = group_observations([ob(1, loc=None)])[0]
        self.assertIsNone(e.location); self.assertIn("unknown location", e.description)
        self.assertEqual(group_observations([]), [])
        with self.assertRaises(ValueError):
            group_observations([], max_gap_seconds=0)
        with self.assertRaises(ValueError):
            Observation("F", T0, "person", 1.5)


if __name__ == "__main__":
    unittest.main()
