import tempfile
import unittest
from datetime import datetime, time, timedelta
from pathlib import Path

from alerts.alert_engine import AlertEngine, RulesConfig, is_night
from events.event_processor import Observation, group_observations


def evs(day_time, cls="person", loc="Main Gate", n=3, step=1, start_fid=0):
    t0 = datetime(2026, 12, 1) + timedelta(hours=day_time[0], minutes=day_time[1], seconds=day_time[2])
    obs = [Observation(f"{cls}_{day_time}_{start_fid + i}", t0 + timedelta(seconds=i * step), cls, 0.9, loc)
           for i in range(n)]
    return group_observations(obs, max_gap_seconds=max(5, step))


def types(alerts):
    return sorted(a.alert_type for a in alerts)


class AlertTests(unittest.TestCase):
    # TC12
    def test_night_activity(self):
        eng = AlertEngine(RulesConfig())
        a = eng.evaluate(evs((0, 1, 0)))
        self.assertEqual(types(a), ["night_activity"])
        al = a[0]
        for attr in ("alert_id", "alert_type", "severity", "timestamp", "location", "description",
                     "supporting_frame_ids", "event_id", "acknowledged"):
            self.assertIsNotNone(getattr(al, attr), attr)
        self.assertFalse(al.acknowledged); self.assertEqual(len(al.supporting_frame_ids), 3)
        self.assertEqual(eng.evaluate(evs((12, 0, 0))), [])                       # daytime
        self.assertEqual(eng.evaluate(evs((0, 1, 0), cls="truck")), [])           # not a person
        self.assertEqual(eng.evaluate(evs((0, 1, 0), loc=None)), [])              # zone unknown
        self.assertEqual(AlertEngine(RulesConfig(night_zones=("Storage Yard",))).evaluate(evs((0, 1, 0))), [])

    def test_night_window_wraparound(self):
        self.assertTrue(is_night(time(23, 0), time(22), time(6)))
        self.assertTrue(is_night(time(5, 59), time(22), time(6)))
        self.assertFalse(is_night(time(6, 0), time(22), time(6)))
        self.assertFalse(is_night(time(12), time(22), time(6)))
        self.assertTrue(is_night(time(2), time(1), time(3)))  # non-wrapping window

    # TC13
    def test_restricted_zone(self):
        eng = AlertEngine(RulesConfig(restricted_zones=("Perimeter Fence",)))
        a = eng.evaluate(evs((12, 0, 0), loc="perimeter fence"))  # case-insensitive match
        self.assertEqual(types(a), ["restricted_zone_entry"]); self.assertEqual(a[0].severity, "high")
        self.assertEqual(eng.evaluate(evs((12, 0, 0), loc="Main Gate")), [])
        self.assertEqual(eng.evaluate(evs((12, 0, 0), loc=None)), [])
        self.assertEqual(eng.evaluate(evs((12, 0, 0), cls="truck", loc="Perimeter Fence"))[0].severity, "medium")
        self.assertEqual(AlertEngine(RulesConfig()).evaluate(evs((12, 0, 0), loc="Perimeter Fence")), [])

    # TC14
    def test_loitering_requires_duration_and_multiple_frames(self):
        eng = AlertEngine(RulesConfig(loiter_seconds=60))
        self.assertEqual(eng.evaluate(evs((12, 0, 0), n=1)), [])                   # single frame
        self.assertEqual(eng.evaluate(evs((12, 0, 0), n=3, step=5)), [])           # 10 s < 60 s
        a = eng.evaluate(evs((12, 0, 0), n=15, step=5))                            # 70 s
        self.assertEqual(types(a), ["loitering"]); self.assertIn("no tracker", a[0].description)
        self.assertEqual(eng.evaluate(evs((12, 0, 0), cls="truck", n=15, step=5)), [])
        with self.assertRaises(ValueError):
            RulesConfig(loiter_min_observations=1)

    # TC15
    def test_duplicate_alert_prevention(self):
        eng = AlertEngine(RulesConfig(loiter_seconds=10))
        first = eng.evaluate(evs((0, 1, 0), n=5, step=5))
        self.assertEqual(types(first), ["loitering", "night_activity"])
        keys = {a.dedupe_key for a in first}
        self.assertEqual(eng.evaluate(evs((0, 1, 0), n=5, step=5), existing_keys=keys), [])
        # ongoing event grows: same event ID -> still no duplicates
        self.assertEqual(eng.evaluate(evs((0, 1, 0), n=9, step=5), existing_keys=keys), [])
        # same events passed twice in one batch -> still one alert each
        both = evs((0, 1, 0), n=5, step=5) * 2
        self.assertEqual(len(eng.evaluate(both)), 2)

    def test_repeated_vehicle_wording_and_threshold(self):
        eng = AlertEngine(RulesConfig())
        two = evs((9, 0, 0), cls="truck", n=2) + evs((12, 0, 0), cls="truck", n=2)
        a = eng.evaluate(two)
        self.assertEqual(types(a), ["repeated_vehicle_observation"])
        self.assertIn("cannot establish", a[0].description); self.assertIn("same physical vehicle", a[0].description)
        self.assertNotIn("the same truck", a[0].description.lower().replace("same physical", ""))
        self.assertEqual(len(a[0].supporting_frame_ids), 4)
        self.assertEqual(eng.evaluate(evs((9, 0, 0), cls="truck", n=2)), [])          # one event only
        close = evs((9, 0, 0), cls="truck", n=2) + evs((9, 2, 0), cls="truck", n=2)   # < 300 s apart
        self.assertEqual(eng.evaluate(close), [])
        mixed = evs((9, 0, 0), cls="truck", n=2) + evs((12, 0, 0), cls="car", n=2)
        self.assertEqual(eng.evaluate(mixed), [])                                      # different classes

    def test_configuration(self):
        e = evs((0, 1, 0))
        self.assertEqual(AlertEngine(RulesConfig(enabled={"night_activity": False})).evaluate(e), [])
        with self.assertRaises(ValueError):
            RulesConfig.from_dict({"nigth_start": "22:00"})        # typo rejected
        with self.assertRaises(ValueError):
            RulesConfig(enabled={"made_up": True})
        cfg = RulesConfig.from_dict({"night_start": "23:30", "night_end": "05:00", "restricted_zones": ["A"]})
        self.assertEqual((cfg.night_start, cfg.restricted_zones), (time(23, 30), ("A",)))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.yaml"; p.write_text("restricted_zones: [Gate]\nloiter_seconds: 30\n")
            self.assertEqual(RulesConfig.from_yaml(p).loiter_seconds, 30)
        shipped = RulesConfig.from_yaml(Path(__file__).parent.parent / "alerts" / "rules.yaml")
        self.assertEqual(shipped.restricted_zones, ("Perimeter Fence",))


if __name__ == "__main__":
    unittest.main()
