"""Dashboard timestamp parsing and page rendering tests."""
import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pandas as pd

from dashboard import dashboard as dashboard_shell
from dashboard.pages import (
    alerts,
    assistant,
    event_history,
    frame_explorer,
    overview,
    telemetry,
    video_analysis,
)
from dashboard.timestamps import parse_timestamps


class FakeApi:
    def __init__(self, responses: dict | None = None):
        self.responses = responses or {}

    def get(self, path: str, **_params):
        return self.responses.get(path, [])

    def post(self, _path: str, **_kw):
        return {}

    def image(self, _frame_id: str, annotated: bool = True, max_width: int | None = None) -> bytes:
        return b""

    def video_thumbnail(self, _video_id: str) -> bytes:
        return b""

    def video_bytes(self, _video_id: str) -> bytes:
        return b""


def _configure_widget_mock(m: MagicMock) -> MagicMock:
    for ctx_name in ("expander", "container", "form"):
        ctx = getattr(m, ctx_name)
        ctx.return_value.__enter__ = MagicMock(return_value=m)
        ctx.return_value.__exit__ = MagicMock(return_value=False)
    m.button.return_value = False
    m.form_submit_button.return_value = False
    m.selectbox.side_effect = lambda _label, opts, **_kw: opts[0]
    m.radio.side_effect = lambda _label, opts, **_kw: opts[0]
    m.text_input.return_value = ""
    m.date_input.return_value = datetime(2026, 12, 2).date()
    m.time_input.return_value = datetime(2026, 12, 2, 21, 17).time()
    m.number_input.return_value = 1.0
    m.slider.return_value = 0.0
    m.checkbox.return_value = True
    m.file_uploader.return_value = None
    return m


def _fake_st():
    st = _configure_widget_mock(MagicMock())
    st.session_state = {}
    st.columns.side_effect = lambda spec: [
        _configure_widget_mock(MagicMock()) for _ in range(spec if isinstance(spec, int) else len(spec))
    ]
    return st


class TimestampParsingTests(unittest.TestCase):
    def test_mixed_fractional_and_whole_seconds(self):
        s = parse_timestamps(["2026-12-02T21:17:00", "2026-12-02T21:17:01.997385"])
        self.assertEqual(str(s.dt.tz), "Asia/Kolkata")
        self.assertEqual(s.iloc[0], pd.Timestamp("2026-12-02 21:17:00", tz="Asia/Kolkata"))
        self.assertEqual(s.iloc[1], pd.Timestamp("2026-12-02 21:17:01.997385", tz="Asia/Kolkata"))
        self.assertEqual(s.dt.floor("h").iloc[1], pd.Timestamp("2026-12-02 21:00:00", tz="Asia/Kolkata"))

    def test_missing_and_invalid_values(self):
        s = parse_timestamps([None, "", "   ", float("nan"), "not-a-date", 12345, "2026-12-02T21:17:01.997385"])
        self.assertTrue(s.iloc[:6].isna().all())
        self.assertEqual(s.iloc[6], pd.Timestamp("2026-12-02 21:17:01.997385", tz="Asia/Kolkata"))

    def test_timezone_aware_and_mixed_timezones_preserve_asia_kolkata(self):
        utc_only = parse_timestamps(["2026-12-02T15:47:00Z", "2026-12-02T15:47:01.997385+00:00"])
        self.assertEqual(utc_only.iloc[0], pd.Timestamp("2026-12-02 21:17:00", tz="Asia/Kolkata"))
        self.assertEqual(utc_only.iloc[1], pd.Timestamp("2026-12-02 21:17:01.997385", tz="Asia/Kolkata"))

        mixed = parse_timestamps([
            "2026-12-02T21:17:00",
            "2026-12-02T15:47:01.997385Z",
            "2026-12-02T21:17:02+05:30",
            "bad",
            None,
        ])
        self.assertEqual(mixed.iloc[0], pd.Timestamp("2026-12-02 21:17:00", tz="Asia/Kolkata"))
        self.assertEqual(mixed.iloc[1], pd.Timestamp("2026-12-02 21:17:01.997385", tz="Asia/Kolkata"))
        self.assertEqual(mixed.iloc[2], pd.Timestamp("2026-12-02 21:17:02", tz="Asia/Kolkata"))
        self.assertTrue(pd.isna(mixed.iloc[3]))
        self.assertTrue(pd.isna(mixed.iloc[4]))

    def test_python_datetimes_and_preparsed_series(self):
        py_dt = parse_timestamps([
            datetime(2026, 12, 2, 21, 17, 0),
            datetime(2026, 12, 2, 15, 47, 1, 997385, tzinfo=UTC),
        ])
        self.assertEqual(py_dt.iloc[0], pd.Timestamp("2026-12-02 21:17:00", tz="Asia/Kolkata"))
        self.assertEqual(py_dt.iloc[1], pd.Timestamp("2026-12-02 21:17:01.997385", tz="Asia/Kolkata"))

        naive_series = pd.Series(pd.to_datetime(["2026-12-02T21:17:00", "2026-12-02T21:17:01"]))
        localized = parse_timestamps(naive_series)
        self.assertEqual(str(localized.dt.tz), "Asia/Kolkata")
        self.assertEqual(localized.iloc[0], pd.Timestamp("2026-12-02 21:17:00", tz="Asia/Kolkata"))

    def test_empty_and_all_invalid(self):
        empty = parse_timestamps([])
        self.assertTrue(empty.empty)
        self.assertEqual(str(empty.dt.tz), "Asia/Kolkata")
        all_bad = parse_timestamps([None, "", "bad"])
        self.assertTrue(all_bad.isna().all())
        self.assertEqual(str(all_bad.dt.tz), "Asia/Kolkata")


class DashboardPagesTests(unittest.TestCase):
    def test_overview_handles_fractional_missing_invalid_and_tz_aware_events(self):
        api = FakeApi({
            "/api/health": {"status": "ok", "database": "ok", "llm_configured": False},
            "/api/vehicles/analysis": {"unique_tracked_vehicles": 0, "total_vehicle_observations": 2},
            "/api/zones": [{"name": "Main Gate", "restricted": False, "latitude": 17.385,
                            "longitude": 78.486, "source": "configured_zone"}],
            "/api/stats": {"videos": 1, "frames": 25, "detections": 10, "events": 4, "alerts": 0,
                           "people": 4, "vehicles": 6, "by_class": {"person": 4, "car": 6}},
            "/api/events": [
                {"event_id": "EVT-1", "start_time": "2026-12-02T21:17:00", "object_category": "person"},
                {"event_id": "EVT-2", "start_time": "2026-12-02T21:17:01.997385", "object_category": "car"},
                {"event_id": "EVT-3", "start_time": "2026-12-02T15:47:02.500000Z", "object_category": "car"},
                {"event_id": "EVT-4", "start_time": None, "object_category": "person"},
                {"event_id": "EVT-5", "start_time": "invalid-ts", "object_category": "person"},
            ],
        })
        st = _fake_st()
        with patch.object(overview, "st", st):
            overview.render(api)
        self.assertEqual(st.plotly_chart.call_count, 2)
        bar_fig = st.plotly_chart.call_args_list[0].args[0]
        counts = {trace.name: list(trace.y) for trace in bar_fig.data}
        self.assertEqual(counts, {"car": [2], "person": [1]})
        self.assertEqual(pd.Timestamp(bar_fig.data[0].x[0]), pd.Timestamp("2026-12-02 21:00:00"))

    def test_overview_all_invalid_timestamps_shows_info(self):
        api = FakeApi({
            "/api/stats": {},
            "/api/vehicles/analysis": {},
            "/api/events": [{"event_id": "EVT-1", "start_time": "bad", "object_category": "person"}],
        })
        st = _fake_st()
        with patch.object(overview, "st", st):
            overview.render(api)
        st.info.assert_any_call("No events with valid timestamps recorded yet.")

    def test_other_dashboard_pages_render_with_fractional_timestamps(self):
        api = FakeApi({
            "/api/health": {"status": "ok", "database": "ok", "llm_configured": False},
            "/api/vehicles/analysis": {"unique_tracked_vehicles": 1, "total_vehicle_observations": 0},
            "/api/zones": [{"name": "Main Gate", "restricted": False, "latitude": 17.385,
                            "longitude": 78.486, "source": "configured_zone"}],
            "/api/events": [{
                "event_id": "EVT-1", "video_id": "VID1", "event_type": "person_detection",
                "severity": "low", "start_time": "2026-12-02T21:17:00",
                "end_time": "2026-12-02T21:17:23.968625", "object_category": "person",
                "location": "Main Gate", "location_source": "configured_zone",
                "grouping_basis": "track_id", "observation_count": 2, "max_simultaneous": 1,
                "track_ids": ["VID1_T0001"], "description": "desc", "frame_ids": ["F1"],
            }],
            "/api/alerts": [{
                "alert_id": "ALT-1", "title": "Nighttime Person Activity",
                "alert_type": "night_activity", "severity": "high", "status": "new",
                "timestamp": "2026-12-02T21:17:01.997385", "location": "Main Gate",
                "location_source": "configured_zone", "video_id": "VID1",
                "description": "desc", "supporting_frame_ids": ["F1"], "acknowledged": False,
            }],
            "/api/telemetry": [{
                "timestamp": "2026-12-02T21:17:00", "latitude": 17.385, "longitude": 78.486,
                "altitude": 25.0, "speed": 1.2, "heading": 90.0, "battery_pct": 94.5,
                "location": "Main Gate", "location_source": "simulated",
                "drone_status": "Hovering", "source": "simulated",
            }],
            "/api/videos/VID1/frames": {
                "total": 1, "offset": 0, "limit": 12,
                "items": [{
                    "frame_id": "F1", "video_id": "VID1", "frame_number": 0,
                    "timestamp": "2026-12-02T21:17:00.998693", "location": "Main Gate",
                    "location_source": "configured_zone", "detected_objects": ["person"],
                    "confidence_scores": [0.9], "track_ids": ["VID1_T0001"],
                    "caption": "a person", "caption_status": "success",
                }],
            },
            "/api/frames/F1/details": {
                "frame": {
                    "frame_id": "F1", "video_id": "VID1", "frame_number": 0,
                    "timestamp": "2026-12-02T21:17:00.998693", "location": "Main Gate",
                    "location_source": "configured_zone", "caption": "a person",
                    "caption_status": "success", "detections": [{
                        "class_name": "person", "confidence": 0.9, "bbox": [1, 2, 30, 40],
                        "track_id": "VID1_T0001", "event_id": "EVT-1",
                    }],
                    "telemetry": None,
                },
                "events": [], "alerts": [], "prev_frame_id": None, "next_frame_id": None,
                "position": 1, "total_in_video": 1,
            },
            "/api/videos": [{
                "video_id": "VID1", "filename": "VID1.mp4", "status": "completed", "fps": 30.04,
                "frame_count": 750, "duration_seconds": 25.0, "start_time": "2026-12-02T21:17:00",
                "created_at": "2026-12-02T21:17:00", "processing_interval": 1.0,
                "location_source": "configured_zone", "configured_zone": "Main Gate",
                "frames_indexed": 1, "detections_count": 1, "unique_tracked_vehicles": 0,
                "events_count": 1, "alerts_count": 1, "error": None,
            }],
            "/api/videos/VID1/summary": {
                "summary": "1 event", "duration_seconds": 25.0, "frames": 1,
                "objects_detected": {"person": 1},
                "vehicle_observations": 0, "unique_track_count": 1, "events": 1, "alerts": 1,
                "monitoring_zones": [{"location": "Main Gate", "location_source": "configured_zone"}],
            },
            "/api/frames": [{
                "frame_id": "F1", "video_id": "VID1", "frame_number": 0,
                "timestamp": "2026-12-02T21:17:00.998693", "location": "Main Gate",
                "location_source": "configured_zone", "caption": "a person",
                "caption_status": "success", "detected_objects": ["person"],
                "confidence_scores": [0.9], "track_ids": ["VID1_T0001"],
            }],
        })
        for mod in (event_history, alerts, telemetry, frame_explorer, video_analysis, assistant):
            st = _fake_st()
            with patch.object(mod, "st", st):
                mod.render(api)
        # Also test Frame Explorer in selected-video + frame-details mode
        st_fx = _fake_st()
        st_fx.session_state = {"fx_video_id": "VID1", "fx_frame_id": "F1", "fx_offset": 0}
        with patch.object(frame_explorer, "st", st_fx):
            frame_explorer.render(api)

    def test_resolve_api_url_env_handling(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(dashboard_shell._resolve_api_url(), "http://127.0.0.1:8000")
        with patch.dict("os.environ", {"API_URL": "   "}, clear=True):
            self.assertEqual(dashboard_shell._resolve_api_url(), "http://127.0.0.1:8000")
        with patch.dict("os.environ", {"API_URL": "https://drone-api.onrender.com/"}, clear=True):
            self.assertEqual(dashboard_shell._resolve_api_url(), "https://drone-api.onrender.com")
        with patch.dict("os.environ", {"API_URL": "drone-api.onrender.com"}, clear=True):
            self.assertEqual(dashboard_shell._resolve_api_url(), "https://drone-api.onrender.com")


if __name__ == "__main__":
    unittest.main()
