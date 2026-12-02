import unittest
from datetime import datetime, timedelta

from telemetry.simulator import (TelemetryRecord, TelemetryValidationError,
                                 associate, generate_telemetry)

T0 = datetime(2026, 12, 1, 0, 1, 0)


def rec(**kw):
    base = dict(timestamp=T0, latitude=17.385, longitude=78.486, altitude=25,
                location="Main Gate", drone_status="Flying")
    base.update(kw)
    return TelemetryRecord(**base)


class TelemetryTests(unittest.TestCase):
    # TC07
    def test_validation(self):
        self.assertEqual(rec().source, "simulated")
        for bad in (dict(latitude=91), dict(longitude=-181), dict(altitude=-1),
                    dict(location=" "), dict(drone_status="Teleporting"),
                    dict(speed=-1), dict(heading=360)):
            with self.assertRaises(TelemetryValidationError, msg=str(bad)):
                rec(**bad)
        with self.assertRaises(TelemetryValidationError):
            generate_telemetry(T0, 0)

    def test_deterministic_with_seed(self):
        a = generate_telemetry(T0, 60, seed=7)
        b = generate_telemetry(T0, 60, seed=7)
        c = generate_telemetry(T0, 60, seed=8)
        self.assertEqual([r.to_dict() for r in a], [r.to_dict() for r in b])
        self.assertNotEqual([r.to_dict() for r in a], [r.to_dict() for r in c])
        self.assertTrue(all(r.source == "simulated" for r in a))

    # TC08
    def test_timestamp_association(self):
        records = generate_telemetry(T0, 10, interval_seconds=1, seed=1)
        hit = associate(T0 + timedelta(seconds=3.4), records, tolerance_seconds=2)
        self.assertEqual(hit.timestamp, T0 + timedelta(seconds=3))
        # outside tolerance -> missing telemetry handled as None
        self.assertIsNone(associate(T0 + timedelta(minutes=5), records, 2))
        self.assertIsNone(associate(T0, [], 2))


if __name__ == "__main__":
    unittest.main()
