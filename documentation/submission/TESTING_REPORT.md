# Testing and Validation Report — Drone Security Analyst

**Project:** Drone Security Analyst – Aerial Vision & Telemetry Intelligence  
**Prepared for:** FlytBase – Agentic AI Engineer Assignment  
**Verification Date:** December 3, 2026  
**Environment:** Windows (`win32`), Python `3.12.10` (`.venv`), `pytest 9.2.0`, `ruff 0.17.6`, `ultralytics 8.4.225`, `transformers 5.25.0`, `torch 2.15.0`, `fastapi 0.165.0`, `SQLAlchemy 2.0.58`, `streamlit 1.68.0`, `opencv-python-headless 5.1.0.95`.

---

## 1. Executive Test Summary

| Check | Command | Outcome | Scope / Notes |
|---|---|---|---|
| Full unit & integration suite (`pytest`) | `.\.venv\Scripts\pytest.exe tests -v` | **64 passed, 3 skipped, 0 failed** (20.57s) | Covers video validation/extraction, YOLO parsing, ByteTracker, BLIP failure/injection, simulated telemetry, event grouping, alert rules, SQLite indexing, FastAPI REST API, AI agent (fallback + mocked LLM), and mocked Streamlit page rendering. |
| Full test discovery (`unittest`) | `.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v` | **67 collected, 64 passed, 3 skipped, 0 failed** (13.617s) | Confirms cross-runner compatibility (`unittest.TestCase` classes). |
| Real-model inference (`YOLOv8n` + `BLIP`) | `$env:RUN_REAL_MODELS="1"; $env:SAMPLE_IMAGE="data\frames\VID3ca780b8\VID3ca780b8_F000690.jpg"; .\.venv\Scripts\pytest.exe tests\real_models -v -s` | **2 passed, 0 failed** (16.99s) | Executed real `YoloDetector` (`yolov8n.pt`) and `BlipCaptioner` (`Salesforce/blip-image-captioning-base`) on an extracted surveillance frame. |
| Pipeline scalability benchmark (`--models mock`) | `.\.venv\Scripts\python.exe scripts\benchmark.py --models mock` | **Completed (exit code 0)** | Measured extraction, grouping, alert overhead, and SQLite `search_frames` latency (`18.4 ms` avg over 20 runs) with mock detector and SQLAlchemy store. |
| Static lint check (`ruff`) | `.\.venv\Scripts\ruff.exe check .` | **69 lint findings (exit code 1)** | Style/import modernization issues only (`I001`, `UP035`, `UP037`, `F401`, `C408`, `RUF100`); zero syntax or runtime errors. |
| Live FastAPI + Streamlit UI verification | `uvicorn main:app` + `streamlit run app.py` + live browser walkthrough | **Verified operational (HTTP 200)** | All 7 dashboard pages (`Overview`, `Video Analysis`, `Frame Explorer` Stage A & Stage B + Frame Inspection, `Event History`, `Security Alerts`, `Telemetry`, `AI Security Assistant`) rendered cleanly against live SQLite data (`3` videos, `149` frames, `1214` detections). |
| Live external LLM provider (`LangChainLLMClient`) | Not executed (`LLM_PROVIDER=none`) | **Not executed with live API key** | Tested via `FakeLLM` in `AgentLLMTests`; real external provider network invocation requires a user-supplied API key and provider package (e.g., `langchain-openai`). |
| Real-model benchmark (`--models real`) | Not executed | **Not measured** | `scripts/benchmark.py --models real [--caption]` was not run; real per-frame inference throughput benchmark remains unmeasured via the benchmark script. |

---

## 2. Detailed Breakdown of Automated Test Suite

### 2.1 Breakdown by Test Module (`pytest tests -v`)

| Test File | Test Class(es) | Passed | Skipped | Failed | What Is Verified |
|---|---|---:|---:|---:|---|
| `tests/test_video.py` | `VideoTests` | 4 | 0 | 0 | `.mp4`/`.avi` validation (`read_video_info`), invalid/empty/corrupt/unsupported rejection (`VideoError`), configurable interval sampling (`extract_frames`), globally unique `frame_id` generation (`<video_id>_F<frame_number:06d>`). |
| `tests/test_detection.py` | `DetectionTests` | 5 | 1 | 0 | `parse_yolo_output` class/confidence filtering, invalid `min_confidence`/missing file errors, `draw_detections` bounding-box rendering, `BlipCaptioner` injected generator success & failure handling (`status='failed'`, `text=None`), `test_model_unavailable_handling` **skipped** because `ultralytics` is installed. |
| `tests/test_tracker.py` | `TrackerTests` | 3 | 0 | 0 | `ByteTracker` multi-frame track ID continuity, Stage 2 low-confidence recovery, noise suppression, per-class separation, `track_buffer` expiration, and `deduplicate_detections` cross-class overlap suppression (`iou_threshold=0.75`). |
| `tests/test_telemetry.py` | `TelemetryTests` | 3 | 0 | 0 | `TelemetryRecord` field bounds validation (`TelemetryValidationError`), seed-deterministic patrol generation (`source='simulated'`), nearest-in-time `associate()` within `tolerance_seconds` and `None` outside tolerance. |
| `tests/test_events.py` | `EventTests` | 5 | 0 | 0 | `group_observations` consecutive grouping, splitting on time gap/class/location/`track_id`, simultaneous counts & mean confidence, deterministic SHA-1 `event_id`s independent of input order, `open`/`closed` status & `None` location handling. |
| `tests/test_alerts.py` | `AlertTests` | 7 | 0 | 0 | `night_activity` & wrap-around `is_night()`, `restricted_zone_entry` (case-insensitive matching & person vs. vehicle severity), `loitering` multi-frame + duration requirement, `dedupe_key` duplicate prevention, `repeated_vehicle_observation` separation & identity disclaimer, YAML loading & unknown-key rejection. |
| `tests/test_indexing.py` | `IndexingTests` | 5 | 0 | 0 | `FrameIndexer` registration/indexing, duplicate `frame_id` idempotency, `partial` status on caption failure, parameterized SQLAlchemy search by object/confidence/SQL-injection string/time/location/caption/`video_id`, persistence across `Database` dispose/reopen, empty DB behavior. |
| `tests/test_pipeline.py` | `PipelineTests` | 4 | 0 | 0 | End-to-end `VideoPipeline` orchestration with `FakeStore`/`FakeDetector`/`FakeCaptioner`, re-run idempotency, interval impact on frame count, per-frame vs. total failure & `ModelUnavailableError` handling, cross-video `repeated_vehicle_observation` alerts. |
| `tests/test_api.py` | `ApiTests` | 7 | 0 | 0 | FastAPI `TestClient` checks: `/api/health` & empty DB, upload validation (`201`/`400`/`415`) & cleanup on failure, full ingest→process→search→event→alert acknowledge→annotated image→summary→chat flow, HTTP error codes (`404`/`422`), restart persistence, multi-video isolation (`/api/videos/{id}/frames`, `/details` prev/next), zones CRUD, alert status transitions, `/api/vehicles/analysis`. |
| `tests/test_agent.py` | `TimeParserTests`, `ToolTests`, `AgentFallbackTests`, `AgentLLMTests`, `SummaryTests` | 13 | 0 | 0 | `parse_time_range` expressions & error bounds, all `SecurityTools` validation & outputs, fallback intent routing & follow-up context inheritance (`ConversationContext`), unanswerable general-knowledge rejection, `FakeLLM` grounded tool loop / ungrounded rejection / error fallback, deterministic `build_summary`. |
| `tests/test_dashboard.py` | `TimestampParsingTests`, `DashboardPagesTests` | 8 | 0 | 0 | Mixed/fractional/TZ-aware/missing/invalid timestamp parsing into `Asia/Kolkata`, `overview` Plotly chart counts & empty/invalid timestamp messages, mocked Streamlit rendering of all 7 dashboard pages plus Stage B Frame Inspection. |
| `tests/real_models/test_real_inference.py` | `RealInferenceTests` | 0 (2 in separate run) | 2 | 0 | Skipped in default `pytest tests -v` unless `RUN_REAL_MODELS=1` and `SAMPLE_IMAGE` are set; both `test_real_yolo` and `test_real_blip` passed when invoked explicitly. |
| **Total** | | **64** | **3** | **0** | **67 collected** |

### 2.2 Why 3 Tests Were Skipped in Default `pytest tests -v`

1. `tests/real_models/test_real_inference.py::RealInferenceTests::test_real_blip` — Gated by `@unittest.skipUnless(ENABLED and Path(IMAGE).is_file(), ...)` to avoid downloading/running ~1 GB models during standard offline unit test runs. Executed separately and **PASSED**.
2. `tests/real_models/test_real_inference.py::RealInferenceTests::test_real_yolo` — Same opt-in gate. Executed separately and **PASSED**.
3. `tests/test_detection.py::DetectionTests::test_model_unavailable_handling` — Skips dynamically (`self.skipTest("ultralytics installed; unavailability path not exercisable")`) when `ultralytics` is present in the active virtual environment.

---

## 3. Real-Model Inference Test Execution

Command executed on December 3, 2026:

```powershell
$env:RUN_REAL_MODELS="1"
$env:SAMPLE_IMAGE="data\frames\VID3ca780b8\VID3ca780b8_F000690.jpg"
.\.venv\Scripts\pytest.exe tests\real_models -v -s
```

Observed output:
- **`test_real_blip`**: **PASSED** — Loaded `Salesforce/blip-image-captioning-base` (473 weight tensors) and produced caption: `"a parking lot with many cars parked in it"`.
- **`test_real_yolo`**: **PASSED** — Loaded `yolov8n.pt` and returned 33 validated detections (`car`, `person`, `truck`) with confidence scores ranging from `0.7756` down to `0.2609` and valid `(x1, y1, x2, y2)` bounding boxes.
- **Total**: **2 passed in 16.99s**.

---

## 4. Scalability Benchmark (`scripts/benchmark.py --models mock`)

Executed on December 3, 2026 against `SqlRepository` backed by SQLite (`store=sqlite+sqlalchemy`), `models=mock`, `caption=False`, 10 fps synthetic videos:

```text
models=mock caption=False store=sqlite+sqlalchemy
 video_s interval  frames  events  seconds  frames/s
      10      2.0       5       1    0.177      28.2
      10      1.0      10       1     0.18      55.6
      10      0.5      20       1    0.379      52.8
      30      2.0      15       1    0.448      33.5
      30      1.0      30       1    0.439      68.3
      30      0.5      60       1    0.912      65.8
      60      2.0      30       2     0.64      46.9
      60      1.0      60       2    0.787      76.2
      60      0.5     120       2    1.625      73.8
search_frames(object_class=person, limit=1000): 18.4 ms avg over 20 runs (<= 350 frames matched/returned)
```

*Note:* This benchmark isolates frame extraction, SQLite indexing, event grouping, and alert evaluation overhead; it does **not** include real YOLOv8n or BLIP inference latency.

---

## 5. Static Linting (`ruff check .`)

Command executed: `.\.venv\Scripts\ruff.exe check .`  
Outcome: **69 style/lint findings** (exit code 1; 54 auto-fixable with `--fix`). Representative categories:
- `I001`: Unsorted import blocks (e.g., `agent/llm.py`, `backend/api/app.py`)
- `UP035` / `UP037`: Legacy `typing` imports (`Iterable`, `Sequence`, `Callable`, `Iterator`) and quoted forward annotations instead of `collections.abc` / unquoted annotations (e.g., `alerts/alert_engine.py`, `video_processing/interfaces.py`)
- `F401`: Unused `dataclasses.field` in `agent/llm.py` and `agent/tools.py`; unused `typing.Sequence` in `video_processing/interfaces.py`
- `RUF100`: Unused `# noqa: E731` directive in `agent/tools.py`
- `C408`: `dict(...)` calls in `tests/test_telemetry.py`

No syntax errors or undefined-name errors were reported.

---

## 6. Live Application & Dashboard Verification

Both services were started from the project virtual environment and verified in a live browser session:
- **FastAPI Backend**: `.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000`
- **Streamlit Dashboard**: `.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501 --server.headless true`

Verified on `http://localhost:8501`:
- **System Health**: `FastAPI Service: OK`, `SQLite Index: OK`, `Assistant Mode: FALLBACK`.
- **Database State Observed**: 3 completed videos (`VID3ca780b8.mp4`, `VID95ea6c47.mp4`, `VIDbb381ab7.mp4`), 149 indexed frames, 1,214 per-frame detections (`1,029` cars, `139` trucks, `37` buses, `9` persons), 190 unique ByteTrack IDs (189 vehicle tracks + 1 person track on `VIDbb381ab7`), 202 events, 4 active alerts (`3` `repeated_vehicle_observation`, `1` `night_activity`), 7 monitoring zones, and 46 simulated telemetry records.
- **All 7 Dashboard Views Verified**: `Overview`, `Video Analysis`, `Frame Explorer` (Stage A Video Library, Stage B Isolated Per-Video Explorer, and Side-by-Side Frame Inspection), `Event History`, `Security Alerts`, `Telemetry`, and `AI Security Assistant` (interactive query `"How many vehicles were detected?"` returned `1205 detection(s) in 136 frame(s)...` with expanded `Evidence & Tool Trace` citing 50 `frame_ids`).
