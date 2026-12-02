"""TEST-ONLY in-memory DataSource seeded with a small scenario. Never used by the application."""
from datetime import datetime, timedelta

from alerts.alert_engine import AlertEngine, RulesConfig
from events.event_processor import Observation, group_observations

D = datetime(2026, 12, 1)


def at(h, m, s=0):
    return D + timedelta(hours=h, minutes=m, seconds=s)


# (frame_id, time, location, caption, [(class, confidence), ...])
FRAMES = [
    ("F1", at(9, 0, 0), "Main Gate", "a blue truck parked near a gate", [("truck", 0.9)]),
    ("F2", at(9, 30, 0), "Parking Area", "two people standing in a parking lot", [("person", 0.8), ("person", 0.7)]),
    ("F3", at(12, 0, 0), "Main Gate", "a truck near the entrance", [("truck", 0.85)]),
    ("F4", at(0, 1, 0), "Main Gate", "a person standing near a gate", [("person", 0.75)]),
]


class InMemoryDataSource:
    def __init__(self, frames=FRAMES, rules=None):
        self.frames = [{"frame_id": f, "video_id": "v1", "timestamp": t.isoformat(), "caption": c,
                        "location": loc, "detected_objects": [d[0] for d in dets],
                        "confidence_scores": [d[1] for d in dets]} for f, t, loc, c, dets in frames]
        obs = [Observation(f, t, cl, conf, loc) for f, t, loc, _, dets in frames for cl, conf in dets]
        self.events = [{
            "event_id": e.event_id, "object_category": e.object_category, "location": e.location,
            "start_time": e.start_time.isoformat(), "end_time": e.end_time.isoformat(),
            "description": e.description, "status": e.status, "frame_ids": list(e.frame_ids),
            "confidence": e.confidence, "max_simultaneous": e.max_simultaneous}
            for e in group_observations(obs)]
        drafts = group_observations(obs)
        self.alerts = [{"alert_id": a.alert_id, "alert_type": a.alert_type, "severity": a.severity,
                        "timestamp": a.timestamp.isoformat(), "location": a.location,
                        "description": a.description, "supporting_frame_ids": list(a.supporting_frame_ids),
                        "event_id": a.event_id, "acknowledged": a.acknowledged}
                       for a in AlertEngine(rules or RulesConfig()).evaluate(drafts)]
        self.telemetry = [{"timestamp": t.isoformat(), "latitude": 17.385, "longitude": 78.486,
                           "altitude": 25.0, "location": loc, "drone_status": "Hovering",
                           "source": "simulated"} for _, t, loc, _, _ in frames]

    @staticmethod
    def _in(ts, start, end):
        t = datetime.fromisoformat(ts)
        return (start is None or t >= start) and (end is None or t <= end)

    def search_frames(self, *, object_class=None, location=None, description=None, video_id=None,
                      start=None, end=None, limit=100):
        out = [f for f in self.frames if self._in(f["timestamp"], start, end)
               and (object_class is None or object_class in f["detected_objects"])
               and (not location or location.lower() in (f["location"] or "").lower())
               and (not description or description.lower() in (f["caption"] or "").lower())]
        return sorted(out, key=lambda f: f["timestamp"])[:limit]

    def list_events(self, *, object_category=None, location=None, start=None, end=None, limit=100):
        out = [e for e in self.events if self._in(e["start_time"], start, end)
               and (object_category is None or e["object_category"] == object_category)
               and (not location or location.lower() in (e["location"] or "").lower())]
        return sorted(out, key=lambda e: e["start_time"])[:limit]

    def get_event(self, event_id):
        return next((e for e in self.events if e["event_id"] == event_id), None)

    def list_alerts(self, *, alert_type=None, start=None, end=None, limit=100):
        return [a for a in self.alerts if self._in(a["timestamp"], start, end)
                and (alert_type is None or a["alert_type"] == alert_type)][:limit]

    def list_telemetry(self, *, start=None, end=None, limit=100):
        return [t for t in self.telemetry if self._in(t["timestamp"], start, end)][:limit]


class FakeStore:
    """TEST-ONLY in-memory PipelineStore."""
    def __init__(self):
        self.videos, self.frames, self.events, self.alerts = {}, {}, {}, {}

    def set_video_status(self, video_id, status, error=None):
        self.videos[video_id] = (status, error)

    def index_frame(self, frame, detections, caption, telemetry=None):
        if frame.frame_id in self.frames:
            return False
        self.frames[frame.frame_id] = (frame, list(detections), caption, telemetry)
        return True

    def save_events(self, events):
        for e in events:
            self.events[e.event_id] = e

    def all_event_drafts(self):
        return list(self.events.values())

    def existing_alert_keys(self):
        return {a.dedupe_key for a in self.alerts.values()}

    def save_alerts(self, alerts):
        for a in alerts:
            self.alerts.setdefault(a.dedupe_key, a)
