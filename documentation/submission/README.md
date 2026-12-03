# Drone Security Analyst — Aerial Vision & Telemetry Intelligence

An AI-assisted security analysis platform for drone and fixed-camera surveillance footage. The platform ingests recorded video, extracts frames at configurable intervals, detects people and vehicles with **YOLOv8n**, maintains per-video multi-frame track IDs via a **ByteTrack-style** two-stage IoU + damped-velocity tracker, generates scene descriptions with **BLIP**, associates optional **simulated** telemetry with explicit location provenance, indexes structured evidence in **SQLite**, groups observations into deduplicated security events, evaluates configurable **YAML alert rules**, and answers natural-language questions through a database-grounded **AI Security Assistant** backed by **FastAPI** and a 7-page dark-mode **Streamlit** SOC dashboard.

---

## Key Capabilities

- **Video Ingestion & Validation (`video_processing/`)**: Accepts `.mp4`, `.avi`, `.mov`, and `.mkv` uploads (up to `MAX_UPLOAD_MB=500`), validates container metadata and decodability with OpenCV, samples frames at configurable `interval_seconds`, and assigns globally unique frame IDs (`<video_id>_F<frame_number:06d>`).
- **Object Detection & Tracking (`video_processing/object_detection.py`, `tracker.py`)**:
  - **YOLOv8n** (`yolov8n.pt`) detection across 6 COCO security classes (`person`, `car`, `truck`, `bus`, `motorcycle`, `bicycle`) with cross-class overlap deduplication (`deduplicate_detections`, IoU >= `0.75`).
  - **ByteTracker**: Two-stage high/low-confidence IoU association with damped-velocity prediction (`0.5 * velocity`) and `track_buffer` persistence, assigning per-video IDs (`<video_id>_T0001`). Generates annotated frame copies with bounding boxes, confidence scores, and track IDs.
- **Vision-Language Captioning (`video_processing/image_captioning.py`)**: Uses `Salesforce/blip-image-captioning-base` (CPU or CUDA) with explicit `success` / `failed` tracking. Failed captions remain `NULL` in SQLite—captions are never fabricated.
- **Monitoring Zones & Location Provenance (`telemetry/simulator.py`, `database/models.py`)**:
  - Manages 7 default zones (`Main Gate`, `Parking Area`, `Building Entrance`, `Restricted Zone`, `Perimeter Fence`, `Loading Area`, `Storage Yard`) plus custom zones via `/api/zones`.
  - Records explicit `location_source` (`telemetry_provided`, `configured_zone`, `simulated`, `inferred`, `unknown`) on videos, telemetry, frames, events, and alerts. Unmapped/highway footage can be processed as `Unknown / Unassigned` with simulated telemetry disabled so locations are never falsely assigned.
- **Simulated Telemetry (`telemetry/simulator.py`)**: Seed-deterministic patrol generator (`source="simulated"`) modeling `Hovering`, `Moving`, `Returning`, and `Landing` states, speed, heading, altitude, and battery drain, matched to frame timestamps within `telemetry_tolerance_seconds` (`2.0s`). **No real drone hardware is connected.**
- **Event Grouping & Rule-Based Alerts (`events/`, `alerts/`)**:
  - Groups per-frame observations by `(class_name, location, track_id)` and `EVENT_GAP_SECONDS` (`5.0s`), classifying events (`person_detection`, `vehicle_observation`, `loitering`, `unusual_activity`, `object_activity`) with deterministic SHA-1 IDs (`EVT-*`).
  - Evaluates 6 configurable rules in `alerts/rules.yaml` (`night_activity`, `restricted_zone_entry`, `loitering`, `repeated_vehicle_observation`, `sensitive_area_person`, `unusual_activity`) with SHA-1 `dedupe_key` uniqueness (`ALT-*`) and `new` -> `acknowledged` -> `resolved` triage lifecycle.
- **Two-Stage Frame Explorer (`dashboard/pages/frame_explorer.py`)**:
  - **Stage A (Video Library)**: Searchable, sortable cards with thumbnails, per-video counts, and provenance badges.
  - **Stage B (Isolated Per-Video Explorer)**: Strictly scoped to the selected `video_id`, featuring a visual timeline, multi-criteria filters, pagination (`12` frames/page), Original vs. Annotated toggle, and side-by-side Frame Inspection with `Prev`/`Next` navigation.
- **Database-Grounded AI Security Assistant (`agent/`)**:
  - Exposes 9 validated tools (`search_videos`, `search_frames`, `search_events`, `count_detected_objects`, `get_event_details`, `get_alerts`, `get_telemetry`, `summarize_activity`, `get_historical_observations`).
  - Supports optional LangChain chat models (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`) with ungrounded-answer rejection, plus a deterministic **Offline Database Fallback** router when `LLM_PROVIDER=none` or the LLM errors.

---

## System Architecture

```text
Video Upload (MP4/AVI/MOV/MKV)
   │
   ▼
OpenCV Validation & Frame Sampling (video_reader.py, frame_extractor.py)
   ├──► YOLOv8n + Cross-Class IoU Dedup ──► ByteTracker (tracker.py) ──► Annotated JPGs
   ├──► BLIP Image Captioner (Salesforce/blip-image-captioning-base)
   └──► Optional Simulated Telemetry & Nearest-Time Association (<= 2.0s)
          │
          ▼
FrameIndexer & SqlRepository (SQLite: data/database/security.db — 9 tables)
   ├──► Event Processor (group_observations -> EVT-*)
   │       └──► Alert Engine (rules.yaml + dedupe_key -> ALT-*)
   └──► SecurityAgent (9 Validated Tools · LangChain Loop OR Offline Fallback)
          │
          ▼
FastAPI REST Backend (main.py :8000) ◄──HTTP/JSON──► Streamlit SOC Dashboard (app.py :8501)
```

Layering boundaries:
- `video_processing/` and `telemetry/` have zero database dependencies.
- `events/` and `alerts/` operate purely on Python dataclasses.
- `database/`, `indexing/`, and `backend/services/sql_store.py` encapsulate all SQLAlchemy 2.x usage.
- `agent/` depends only on the read-only `DataSource` protocol.
- `dashboard/` communicates exclusively with FastAPI over HTTP (`dashboard/api_client.py`).

See `documentation/submission/Drone_Security_Analyst_Architecture.png`, `Drone_Security_Analyst_ER_Diagram.png`, and `Drone_Security_Analyst_Data_Flow.png` (and `docs/architecture.md`) for full diagrams.

---

## Requirements & Installation

- **Python**: `3.11` or `3.12` (verified on Python `3.12.10`)
- **Hardware**: 8 GB RAM recommended for BLIP-base; GPU (CUDA) optional (`CAPTION_DEVICE=auto`)
- **Network**: Required on first run to download `yolov8n.pt` (~6 MB) and `Salesforce/blip-image-captioning-base` (~1 GB); offline thereafter.

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env
```

Optional LLM mode: install a LangChain provider package (e.g., `pip install langchain-openai`) and set `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY` in `.env`. Keep `LLM_PROVIDER=none` to run entirely offline using the deterministic database-backed fallback router.

---

## Configuration Variables

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///data/database/security.db` | SQLAlchemy SQLite connection URL |
| `FRAME_INTERVAL_SECONDS` | `1.0` | Default frame sampling interval (seconds) |
| `TELEMETRY_TOLERANCE_SECONDS` | `2.0` | Max delta for frame-to-telemetry matching (seconds) |
| `MIN_CONFIDENCE` | `0.35` | Default YOLOv8n confidence threshold |
| `YOLO_WEIGHTS` | `yolov8n.pt` | Path or model name for Ultralytics YOLO |
| `CAPTION_MODEL` | `Salesforce/blip-image-captioning-base` | Hugging Face BLIP model identifier |
| `CAPTION_DEVICE` | `auto` | Inference device (`auto`, `cpu`, `cuda`) |
| `ENABLE_CAPTIONING` | `true` | Set `false` to skip BLIP captioning |
| `EVENT_GAP_SECONDS` | `5.0` | Maximum gap before splitting an event |
| `MAX_UPLOAD_MB` | `500` | Maximum uploaded video size in MB |
| `RULES_PATH` | `alerts/rules.yaml` | YAML file defining alert rules & thresholds |
| `LLM_PROVIDER` | `none` | Optional LangChain provider (e.g., `openai`, `anthropic`, `google_genai`) |
| `LLM_MODEL` | `""` | Chat model name for the configured provider |
| `LLM_API_KEY` | `""` | Provider API key (loaded from environment only) |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `API_URL` | `http://127.0.0.1:8000` | Backend base URL read by `dashboard/dashboard.py` |

---

## Running the Application

Start the backend API and Streamlit dashboard in two terminals:

```bash
# Terminal 1 — FastAPI backend (interactive Swagger docs at http://127.0.0.1:8000/docs)
uvicorn main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Streamlit SOC Dashboard (opens at http://localhost:8501)
streamlit run app.py
```

### CLI Video Processing (Optional)

```bash
python scripts/run_pipeline.py data/videos/sample.mp4 --start 2026-12-01T00:00:00 --interval 1 --location "Main Gate"
```

---

## API Endpoints Overview

Interactive OpenAPI docs are served at `http://127.0.0.1:8000/docs`.

- **Health**: `GET /api/health`
- **Videos**: `POST /api/videos/upload`, `POST /api/videos/{video_id}/process`, `GET /api/videos`, `GET /api/videos/{video_id}`, `GET /api/videos/{video_id}/thumbnail`, `GET /api/videos/{video_id}/file`, `GET /api/videos/{video_id}/summary`
- **Frames**: `GET /api/frames`, `GET /api/frames/search`, `GET /api/videos/{video_id}/frames`, `GET /api/frames/{frame_id}`, `GET /api/frames/{frame_id}/details`, `GET /api/frames/{frame_id}/image`
- **Zones**: `GET /api/zones`, `POST /api/zones`, `DELETE /api/zones/{name}`
- **Events & Analytics**: `GET /api/events`, `GET /api/events/{event_id}`, `GET /api/stats`, `GET /api/vehicles/analysis`
- **Alerts**: `GET /api/alerts`, `POST /api/alerts/{alert_id}/acknowledge`, `POST /api/alerts/{alert_id}/status`
- **Telemetry**: `GET /api/telemetry`
- **AI Assistant**: `POST /api/agent/chat`

---

## Testing & Benchmarking

```bash
# Standard unit & integration test suite (64 passed, 3 skipped, 0 failed)
pytest tests -v
# or:
python -m unittest discover -s tests -t . -v

# Real-model inference tests (YOLOv8n + BLIP; 2 passed, 0 failed)
# Windows PowerShell:
$env:RUN_REAL_MODELS="1"; $env:SAMPLE_IMAGE="data\frames\VID3ca780b8\VID3ca780b8_F000690.jpg"; pytest tests/real_models -v

# Scalability overhead benchmark (mock detector + SQLite)
python scripts/benchmark.py --models mock

# Static linting
ruff check .
```

See `documentation/submission/TESTING_REPORT.md` for full execution records.

---

## Known Limitations

- **Simulated Telemetry**: No physical drone hardware or MAVLink/FlytBase SDK telemetry stream is connected; telemetry is deterministically simulated (`source="simulated"`).
- **Category-Level Detection Only**: YOLOv8n predicts COCO object classes (`person`, `car`, `truck`, `bus`, `motorcycle`, `bicycle`); it does not perform ANPR/license-plate reading, facial recognition, or vehicle make/model identification.
- **Per-Video Tracking Scope**: `ByteTracker` maintains frame-to-frame continuity within a single video (`<video_id>_T0001`), not cross-video re-identification. Older records processed before tracking was enabled remain untracked (`track_id=NULL`).
- **Zone-Level Geolocation**: Alert rules evaluate the drone/configured zone at capture time rather than per-object GPS bounding polygons.
- **In-Memory Follow-Up Filters**: Conversation message history is persisted in SQLite (`conversations`, `conversation_messages`), while `QueryFilters` for follow-up queries are stored in FastAPI process memory (`contexts` dict).
- **CLIP Semantic Search Not Implemented**: Frame text search uses SQLite `ILIKE` on BLIP captions (`Frame.caption`); vector embedding search via CLIP is not implemented.
- **Live LLM Provider**: Requires installing a LangChain provider integration package and supplying an API key; tested via `FakeLLM` and offline fallback mode.
