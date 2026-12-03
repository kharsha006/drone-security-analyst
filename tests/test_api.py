"""API tests using MOCKED models (injected fakes). Require fastapi, sqlalchemy, httpx, python-multipart."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

try:
    import fastapi, httpx, multipart, sqlalchemy  # noqa: F401,E401
    from fastapi.testclient import TestClient
    HAVE = True
except ImportError:
    HAVE = False

from tests.helpers import make_synthetic_video
from tests.test_pipeline import FakeCaptioner, FakeDetector


@unittest.skipUnless(HAVE, "fastapi/sqlalchemy/httpx/python-multipart not installed")
class ApiTests(unittest.TestCase):
    def setUp(self):
        from backend.api.app import create_app
        from config import Settings
        self._t = tempfile.TemporaryDirectory(); self.tmp = Path(self._t.name)
        cfg = Settings(video_dir=self.tmp / "v", frame_dir=self.tmp / "f",
                       database_url=f"sqlite:///{self.tmp / 'db' / 't.db'}", enable_captioning=True)
        self.det = FakeDetector({n: ["person"] for n in range(20, 70, 10)})
        self.app = create_app(cfg, detector=self.det, captioner=FakeCaptioner())
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.state.repo.db.dispose(); self._t.cleanup()

    def _upload(self, name="a.mp4", start="2026-12-01T00:00:00"):
        v = make_synthetic_video(self.tmp / name, seconds=10, fps=10)
        return self.client.post("/api/videos/upload", files={"file": (name, v.read_bytes())},
                                data={"recording_start": start})

    def test_tc22_health_and_tc23_empty_db(self):
        h = self.client.get("/api/health").json()
        self.assertEqual((h["status"], h["database"]), ("ok", "ok"))
        for path in ("/api/videos", "/api/frames", "/api/frames/search?object_class=person", "/api/events",
                     "/api/alerts", "/api/telemetry"):
            r = self.client.get(path); self.assertEqual((r.status_code, r.json()), (200, []), path)
        self.assertEqual(self.client.get("/api/stats").json()["frames"], 0)
        r = self.client.post("/api/agent/chat", json={"message": "Show all frames containing people"})
        self.assertEqual(r.status_code, 200); self.assertIn("No indexed frames", r.json()["answer"])

    def test_tc01_tc02_upload(self):
        r = self._upload(); self.assertEqual(r.status_code, 201); self.assertEqual(r.json()["status"], "pending")
        bad = self.client.post("/api/videos/upload", files={"file": ("x.mp4", b"not a video" * 50)})
        self.assertEqual(bad.status_code, 400)
        txt = self.client.post("/api/videos/upload", files={"file": ("x.txt", b"hi")})
        self.assertEqual(txt.status_code, 415)
        self.assertEqual(len(self.client.get("/api/videos").json()), 1)  # failed uploads leave no record
        self.assertEqual(len(list((self.tmp / "v").iterdir())), 1)       # ...and no leftover files

    def test_full_flow_search_alerts_agent(self):
        vid = self._upload().json()["video_id"]
        r = self.client.post(f"/api/videos/{vid}/process", json={"interval_seconds": 1.0, "location": "Main Gate", "seed": 1})
        self.assertEqual(r.status_code, 202)  # TestClient runs background tasks before returning
        v = self.client.get("/api/videos").json()[0]; self.assertEqual(v["status"], "completed")
        frames = self.client.get("/api/frames/search", params={"object_class": "person"}).json()
        self.assertEqual(len(frames), 5)
        self.assertEqual(len(self.client.get("/api/frames/search", params={"start": "2026-12-01T00:00:03", "end": "2026-12-01T00:00:04"}).json()), 2)
        ev = self.client.get("/api/events").json(); self.assertEqual(len(ev), 1)
        self.assertEqual(self.client.get(f"/api/events/{ev[0]['event_id']}").json()["frame_ids"], [f["frame_id"] for f in frames])
        al = self.client.get("/api/alerts").json(); self.assertEqual([a["alert_type"] for a in al], ["night_activity"])
        self.assertEqual(self.client.post(f"/api/alerts/{al[0]['alert_id']}/acknowledge").status_code, 200)
        self.assertTrue(self.client.get("/api/alerts").json()[0]["acknowledged"])
        self.assertEqual(self.client.get(f"/api/frames/{frames[0]['frame_id']}/image?annotated=true").status_code, 200)
        self.assertIn("1 event(s)", self.client.get(f"/api/videos/{vid}/summary").json()["summary"])
        a = self.client.post("/api/agent/chat", json={"message": "Show all frames containing people", "reference_date": "2026-12-01"}).json()
        cid = a["conversation_id"]; self.assertIn(frames[0]["frame_id"], a["answer"])
        b = self.client.post("/api/agent/chat", json={"message": "What about near the main gate?", "conversation_id": cid}).json()
        self.assertIn("person", b["answer"])  # TC19 over the API

    def test_error_codes(self):
        self.assertEqual(self.client.post("/api/videos/nope/process", json={}).status_code, 404)
        vid = self._upload().json()["video_id"]
        self.assertEqual(self.client.post(f"/api/videos/{vid}/process", json={"location": "Moon"}).status_code, 422)
        self.assertEqual(self.client.post(f"/api/videos/{vid}/process", json={"interval_seconds": 0}).status_code, 422)
        self.assertEqual(self.client.get("/api/frames/search?start=bad").status_code, 422)
        self.assertEqual(self.client.get("/api/frames/nope").status_code, 404)
        self.assertEqual(self.client.get("/api/events/nope").status_code, 404)
        self.assertEqual(self.client.post("/api/agent/chat", json={"message": ""}).status_code, 422)

    def test_tc21_api_state_survives_restart(self):
        vid = self._upload().json()["video_id"]
        self.client.post(f"/api/videos/{vid}/process", json={"location": "Main Gate", "seed": 1})
        self.app.state.repo.db.dispose()
        from backend.api.app import create_app
        from config import Settings
        cfg = Settings(video_dir=self.tmp / "v", frame_dir=self.tmp / "f",
                       database_url=f"sqlite:///{self.tmp / 'db' / 't.db'}")
        app2 = create_app(cfg, detector=self.det, captioner=FakeCaptioner())
        try:
            self.assertEqual(len(TestClient(app2).get("/api/frames").json()), 10)
        finally:
            app2.state.repo.db.dispose()

    def test_tc25_multiple_videos(self):
        ids = [self._upload(f"{i}.mp4", f"2026-12-01T{9 + 3 * i:02d}:00:00").json()["video_id"] for i in range(2)]
        for v in ids:
            self.client.post(f"/api/videos/{v}/process", json={"location": "Main Gate", "seed": 1})
        self.assertEqual(self.client.get("/api/stats").json()["videos"], 2)
        self.assertEqual(len(self.client.get("/api/frames").json()), 20)

    def test_three_videos_frame_explorer_isolation_zones_and_tracking(self):
        vids = [
            self._upload(f"v{i}.mp4", f"2026-12-02T{10 + i:02d}:00:00").json()["video_id"]
            for i in range(3)
        ]
        # Video 0: Unknown / Unassigned (no fake location)
        self.client.post(f"/api/videos/{vids[0]}/process", json={
            "location": "Unknown / Unassigned", "simulate_telemetry": False, "seed": 1,
        })
        # Video 1: Configured Main Gate with ByteTrack enabled
        self.client.post(f"/api/videos/{vids[1]}/process", json={
            "location": "Main Gate", "simulate_telemetry": True, "seed": 2, "enable_tracking": True,
        })
        # Video 2: Restricted Zone (Perimeter Fence) -> triggers restricted_zone_entry alert
        self.client.post(f"/api/videos/{vids[2]}/process", json={
            "location": "Perimeter Fence", "simulate_telemetry": True, "seed": 3, "enable_tracking": True,
        })

        # Each video appears separately with accurate counts and provenance
        all_vids = {v["video_id"]: v for v in self.client.get("/api/videos").json()}
        self.assertEqual(len(all_vids), 3)
        self.assertEqual(all_vids[vids[0]]["location_source"], "unknown")
        self.assertEqual(all_vids[vids[1]]["location_source"], "configured_zone")

        # Strict video-to-frame isolation + pagination
        for vid in vids:
            page1 = self.client.get(f"/api/videos/{vid}/frames", params={"offset": 0, "limit": 4}).json()
            page2 = self.client.get(f"/api/videos/{vid}/frames", params={"offset": 4, "limit": 4}).json()
            self.assertEqual(page1["total"], 10)
            self.assertTrue(all(f["video_id"] == vid for f in page1["items"]))
            self.assertTrue(all(f["video_id"] == vid for f in page2["items"]))
            self.assertEqual(self.client.get(f"/api/videos/{vid}/thumbnail").status_code, 200)

        # Frame details & prev/next stay strictly within the same video
        f_list = self.client.get(f"/api/videos/{vids[1]}/frames", params={"limit": 10}).json()["items"]
        det0 = self.client.get(f"/api/frames/{f_list[0]['frame_id']}/details").json()
        self.assertIsNone(det0["prev_frame_id"])
        self.assertEqual(det0["next_frame_id"], f_list[1]["frame_id"])
        self.assertEqual(det0["frame"]["video_id"], vids[1])

        # Zones CRUD
        self.assertEqual(self.client.post("/api/zones", json={"name": "Helipad", "restricted": True}).status_code, 201)
        self.assertIn("Helipad", {z["name"] for z in self.client.get("/api/zones").json()})
        self.assertEqual(self.client.delete("/api/zones/Helipad").status_code, 200)

        # Alert status transitions (new -> acknowledged -> resolved)
        al = self.client.get("/api/alerts", params={"video_id": vids[2]}).json()
        self.assertEqual(len(al), 1)
        aid = al[0]["alert_id"]
        r_res = self.client.post(f"/api/alerts/{aid}/status", json={"status": "resolved"}).json()
        self.assertEqual(r_res["status"], "resolved")
        self.assertTrue(r_res["acknowledged"])

        # Vehicle analysis endpoint
        va = self.client.get("/api/vehicles/analysis").json()
        self.assertIn("unique_tracked_vehicles", va)

    def test_cors_and_missing_optional_llm_credentials(self):
        from backend.api.app import create_app
        from config import Settings

        cfg = Settings(
            video_dir=self.tmp / "v2",
            frame_dir=self.tmp / "f2",
            database_url=f"sqlite:///{self.tmp / 'db2' / 't2.db'}",
            llm_provider="openai",
            llm_api_key="",  # missing key must not crash app startup or chat
            cors_origins="https://custom-ui.example.com/",
        )
        app2 = create_app(cfg, detector=self.det, captioner=FakeCaptioner())
        try:
            client2 = TestClient(app2)
            health = client2.get("/api/health").json()
            self.assertEqual(health["status"], "ok")
            self.assertFalse(health["llm_configured"])

            chat = client2.post("/api/agent/chat", json={"message": "Show alerts"}).json()
            self.assertEqual(chat["mode"], "fallback")

            for origin in (
                "http://localhost:8501",
                "https://drone-ui.onrender.com",
                "https://custom-ui.example.com",
            ):
                r = client2.get("/api/health", headers={"Origin": origin})
                self.assertEqual(r.headers.get("access-control-allow-origin"), origin)

            disallowed = client2.get("/api/health", headers={"Origin": "https://evil.example.org"})
            self.assertIsNone(disallowed.headers.get("access-control-allow-origin"))
        finally:
            app2.state.repo.db.dispose()


if __name__ == "__main__":
    unittest.main()
