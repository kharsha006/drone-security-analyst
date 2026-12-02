# Technical Report: Intelligent Drone Security Analyst Agent

> Verification status of each claim is in `verification_report.md`. Items marked *(unverified)* were written but not executed by the author.

## 1. Introduction
A docked drone patrols a fixed property. Property owners need to know what was seen, when, where, and whether it was suspicious. This prototype turns raw video and telemetry into searchable, explainable security knowledge.

## 2. Problem definition
Given video, timestamps, location and telemetry: detect and describe objects, store observations over time, keep historical context, raise rule-based alerts, index frames for search, answer natural-language questions, and summarize activity.

## 3. Proposed solution
A modular pipeline (OpenCV -> YOLOv8 + BLIP -> observations -> SQLite frame index -> events -> alerts) with a tool-using agent over the database, exposed through FastAPI and a Streamlit dashboard.

## 4. Functional requirements
Upload and validate video; sample frames; detect objects; caption frames; simulate and associate telemetry; index and search frames; group events; generate alerts with duplicate prevention; answer questions with evidence and follow-ups; summarize video; persist everything across restarts.

## 5. System architecture
See `architecture.md` for system, data-flow and agent diagrams. Layers: video/telemetry -> events/alerts (pure Python) -> persistence (SQLAlchemy) -> agent (protocol-based) -> API -> dashboard.

## 6. Technology selection
Python 3.11/3.12; FastAPI + Pydantic for validated APIs; SQLAlchemy + SQLite for zero-infrastructure persistence; OpenCV for decoding; Ultralytics YOLOv8n for fast CPU-friendly detection; Hugging Face Transformers for BLIP; LangChain for provider-agnostic chat models; Streamlit + Plotly for rapid dashboards. No distributed infrastructure was added because a single-property prototype does not justify it.

## 7. VLM selection: why BLIP, and the role of CLIP
**BLIP (`Salesforce/blip-image-captioning-base`)** produces free-form natural-language captions locally, is small enough for CPU, needs no paid API (a hard requirement for core processing), and loads through standard Transformers APIs. Trade-offs: captions are generic, can miss small objects, and are not reliable for colour or identity; they are stored as AI-generated text with model name and status, and are never used to assert vehicle identity. Larger VLMs would give richer descriptions but need more memory or paid APIs.
**CLIP** would enable semantic image search ("person near a fence") by embedding frames and queries into a shared space. It was an optional extension and is **not implemented** in this submission; it would be added as an independent module storing embeddings alongside frame IDs so the core system never depends on it.

## 8. Database design
Eight tables (videos, frames, telemetry, detections, events, alerts, conversations, conversation_messages) with PK/FK, indexes and uniqueness constraints (see `database_schema.md`). Images stay on disk; SQLite stores paths. Frame->event relations are preserved through `detections.event_id`.

## 9. Agent architecture
Eight tools: search frames, search events, count detected objects, event details, alerts, telemetry, summarize activity, historical observations. Each has a JSON-schema argument spec, validation (types, ranges, ISO dates, class names) and a structured result (`ok`, `count`, `results`, `message`) with explicit empty-result messages. The agent runs in two modes: an LLM tool-calling loop through a LangChain chat model (any provider via environment variables) and a deterministic fallback router that calls the same tools. An LLM answer that does not use any tool is rejected and replaced by the database-backed answer; an LLM error produces a visible note plus a database-backed answer.

## 10. Context management
`ConversationContext` stores message history (persisted through the `ConversationStore`, SQL-backed in the API) and the last query filters (intent, object classes, zone, time range). A follow-up ("What about the parking area?") inherits missing filters; a self-contained question does not. Limitation: the last filters are held in server memory.

## 11. Implementation details
- **Frames:** sampling by `round(fps * interval)`; IDs `<video_id>_F<frame_number>`; frame timestamp = recording start + offset.
- **Telemetry:** validated dataclass, `source="simulated"`, seed-deterministic patrol across zones; nearest-in-time association within a tolerance, `None` when missing.
- **Events:** group by (class, zone, optional track ID); split when the gap exceeds a threshold; deterministic ID; peak simultaneous count and mean confidence; descriptions state that identity is not confirmed unless a tracker ID was used.
- **Alerts:** night window (wrap-around aware), restricted zones, loitering (>= 2 frames and a minimum duration), repeated vehicle sightings (separate events at least N seconds apart); all configurable; `dedupe_key` unique per alert; ongoing events keep their ID so they cannot re-alert.
- **Failure handling:** model-unavailable errors fail the video visibly; per-frame detection errors are counted and reported; caption errors leave `caption=NULL, status=failed`.
- **Background processing:** uploads return immediately; processing runs as a background task with `pending/processing/completed/failed` status.

## 12. Test cases and results
42 tests executed and passed in the authoring sandbox; 13 are written but need dependencies the sandbox lacked. Full matrix: `testing.md`. No test is reported as passed unless it was executed.

## 13. Demonstration examples
With the test scenario (truck 09:00 and 12:00 at the Main Gate, two people at the Parking Area 09:30, a person at the Main Gate 00:01) the executed agent tests produce, for example: "2 separate observations ... cannot establish whether they are the same physical vehicle", a night-time alert for 00:01, and a summary "4 frame(s) indexed, 4 event(s) recorded, 2 alert(s) raised ...". See `demo_script.md` for the live walkthrough.

## 14. Scalability experiments
Measured (mock models, in-memory store, 1 vCPU): frame count scales linearly with video length / interval, and pipeline overhead without inference is on the order of tens of milliseconds for 120 frames (`testing.md`). **Real-model throughput and SQLite search latency at scale have not been measured**; `scripts/benchmark.py` is provided for that.

## 15. Limitations
Category-level detection only; no tracking or re-identification; zone from drone location, not object position; simulated telemetry; per-video event grouping; in-memory follow-up filters; CLIP not implemented; unverified dependency version combination; LangChain adapter, SQL layer, API and dashboard not executed by the author.

## 16. Future improvements
Add a tracker (e.g. ByteTrack) to populate `track_id` and make loitering evidence-based; per-object zone polygons; CLIP semantic search; migrations (Alembic); authentication; streaming ingestion; persisted follow-up filters; stronger VLM for richer descriptions; real telemetry adapters.

## 17. AI-assisted development documentation
See `ai_assistance.md`.
