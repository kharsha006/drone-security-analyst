# Drone Security Analyst Agent

An AI-assisted security analysis platform for drone and surveillance footage. It ingests video, detects objects with YOLOv8, assigns multi-frame track IDs via a ByteTrack-style tracker, captions frames with BLIP, associates optional simulated telemetry with explicit location provenance, indexes frames in SQLite, groups observations into deduplicated security events, evaluates configurable alert rules, and answers natural-language questions through a database-grounded assistant. A redesigned dark enterprise Streamlit dashboard sits on top of a FastAPI backend.

## Features
- **Video Ingestion & Processing**: Upload MP4/AVI/MOV/MKV footage, configure recording timestamp, sampling interval, confidence threshold, ByteTrack toggle, and zone/telemetry provenance.
- **Computer Vision (Real Inference)**:
  - YOLOv8 (`yolov8n.pt`) detection (`person`, `car`, `truck`, `bus`, `motorcycle`, `bicycle`) with cross-class overlap deduplication (`deduplicate_detections`) and annotated bounding boxes + track IDs.
  - ByteTrack-style two-stage IoU + damped-velocity multi-object tracker (`video_processing/tracker.py`) for track continuity across consecutive frames without claiming license-plate or physical identity verification.
  - BLIP (`Salesforce/blip-image-captioning-base`) scene captioning stored with explicit `success`/`failed` status (never fabricated on failure).
- **Configurable Monitoring Zones & Location Provenance**:
  - Manage zones (`Main Gate`, `Parking Area`, `Building Entrance`, `Restricted Zone`, `Perimeter Fence`, `Loading Area`, `Storage Yard`, or custom zones) via `/api/zones` and the dashboard.
  - Every video, frame, telemetry record, event, and alert records explicit `location_source` (`telemetry_provided`, `configured_zone`, `simulated`, `inferred`, or `unknown`). Unmapped/highway footage can be processed as `Unknown / Unassigned` without claiming a property location.
- **Simulated Telemetry**: Deterministic seed-based patrol simulation (`source="simulated"`) with coherent zone transitions, `Hovering`/`Moving`/`Returning`/`Landing` states, speed, heading, altitude, and battery progression — always labeled **SIMULATED TELEMETRY**.
- **Security Events & Evidence-Based Alerts**:
  - Event grouping by `(class, zone, track_id)` and time proximity, with severity (`critical`, `high`, `medium`, `low`), event types, and track IDs.
  - Configurable YAML rules (`alerts/rules.yaml`): `night_activity`, `restricted_zone_entry`, `loitering`, `repeated_vehicle_observation`, `sensitive_area_person`, and `unusual_activity`, with deduplication and `new` / `acknowledged` / `resolved` lifecycle. Safe footage produces zero alerts.
- **Video Library & Independent Per-Video Frame Explorer**:
  - Separate Video Library cards with real preview thumbnails, counts, and status.
  - Isolated per-video exploration view with video preview, visual timeline (frames/events/alerts), paginated frame gallery, multi-criteria filters, and side-by-side Original vs. Annotated frame inspection with Prev/Next navigation.
- **Database-Grounded AI Security Assistant**:
  - 9 validated tools (`search_videos`, `search_frames`, `search_events`, `count_detected_objects`, `get_event_details`, `get_alerts`, `get_telemetry`, `summarize_activity`, `get_historical_observations`), conversation history, context follow-ups, and deterministic offline fallback when `LLM_PROVIDER=none`.

## Architecture (summary)
`Video -> OpenCV frames -> YOLOv8 + ByteTrack + BLIP -> observations (+ optional simulated telemetry) -> SQLite frame index -> events -> alerts -> agent tools -> FastAPI -> Streamlit`. Diagrams: [docs/architecture.md](docs/architecture.md).

## Requirements
Python 3.11 or 3.12. 8 GB RAM recommended (BLIP). GPU optional. First run downloads YOLOv8n (~6 MB) and
BLIP-base (~1 GB) and therefore needs internet; afterwards everything runs offline.

## Install
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt                         # version ranges are unverified together; report conflicts
cp .env.example .env                                    # edit as needed
```
Optional LLM for nicer answers: install one provider package (e.g. `pip install langchain-openai`) and set
`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` in `.env`. With `LLM_PROVIDER=none` the assistant answers from the
database via a deterministic fallback.

## Environment variables
| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///data/database/security.db` | SQLite file |
| `FRAME_INTERVAL_SECONDS` | `1.0` | default sampling interval |
| `MIN_CONFIDENCE` | `0.35` | YOLO confidence threshold |
| `YOLO_WEIGHTS` | `yolov8n.pt` | YOLO weights |
| `CAPTION_MODEL` / `CAPTION_DEVICE` | BLIP-base / `auto` | `auto`, `cpu` or `cuda` |
| `ENABLE_CAPTIONING` | `true` | set `false` to skip BLIP |
| `EVENT_GAP_SECONDS` | `5.0` | max gap inside one event |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` | `none` | optional assistant LLM (never hardcode keys) |
| `API_URL` | `http://127.0.0.1:8000` | backend URL used by the dashboard |

Alert rules live in `alerts/rules.yaml` (night window, restricted zones, loiter duration, repeat thresholds).

## Run
```bash
uvicorn main:app --host 127.0.0.1 --port 8000     # backend; docs at http://127.0.0.1:8000/docs
streamlit run app.py                               # dashboard (second terminal)
```

## Process a sample video
Dashboard: **Video Analysis** -> upload -> set the recording date/time (use a night time such as 00:01 to exercise
the night rule) -> *Upload and start processing* -> refresh. Or via CLI:
```bash
python scripts/run_pipeline.py data/videos/sample.mp4 --start 2026-12-01T00:00:00 --interval 1 --location "Main Gate"
```
Or via API: `POST /api/videos/upload` then `POST /api/videos/{video_id}/process`.

## Tests
```bash
python -m unittest discover -s tests -t . -v        # or: pytest tests
# real model inference (needs network on first run and an image containing a person/vehicle):
RUN_REAL_MODELS=1 SAMPLE_IMAGE=/path/to/frame.jpg python -m unittest tests.real_models.test_real_inference -v
python scripts/benchmark.py --models mock           # or --models real [--caption]
```
Tests needing SQLAlchemy/FastAPI/httpx/python-multipart skip automatically when those are not installed. Details: [docs/testing.md](docs/testing.md).

## API
`GET /api/health`, `GET /api/zones`, `POST /api/zones`, `DELETE /api/zones/{name}`, `POST /api/videos/upload`, `POST /api/videos/{id}/process`, `GET /api/videos`, `GET /api/videos/{id}`, `GET /api/videos/{id}/thumbnail`, `GET /api/videos/{id}/file`, `GET /api/videos/{id}/frames`, `GET /api/videos/{id}/summary`, `GET /api/frames`, `GET /api/frames/search`, `GET /api/frames/{id}`, `GET /api/frames/{id}/details`, `GET /api/frames/{id}/image`, `GET /api/events`, `GET /api/events/{id}`, `GET /api/alerts`, `POST /api/alerts/{id}/acknowledge`, `POST /api/alerts/{id}/status`, `GET /api/telemetry`, `GET /api/stats`, `GET /api/vehicles/analysis`, `POST /api/agent/chat`.
Interactive docs at `/docs`.

## Known limitations
- YOLOv8n classifies COCO categories only (`person`, `car`, `truck`, `bus`, `motorcycle`, `bicycle`) and does not read license plates or recognize specific vehicle models/identities.
- ByteTrack-style tracking maintains frame-to-frame IoU + damped-velocity continuity per video, not cross-video re-identification; older pre-existing frames without `track_id` remain untracked unless re-processed.
- Zone-based rules use the configured zone or drone telemetry location at capture time, not per-object GPS coordinates.
- Telemetry is simulated (`source="simulated"`); no real drone hardware is connected.
- Agent follow-up filters are held in server memory (message history is persisted in SQLite).
- Optional CLIP semantic search is **not implemented**.
