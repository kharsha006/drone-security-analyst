# Testing

Run: `python -m unittest discover -s tests -t . -v` (or `pytest tests`). Tests are `unittest.TestCase` classes so they
work with both runners. **Mocked** tests inject fake models/stores; **real** tests (tests/real_models) run actual
YOLO/BLIP and are skipped unless `RUN_REAL_MODELS=1` and `SAMPLE_IMAGE` is set. Videos in tests are synthetic
(drawn rectangles) and only exercise the pipeline.

## Executed verification results
- `pytest tests -v`: **64 passed, 3 skipped, 0 failed** (covers unit, ByteTrack tracker, telemetry, event grouping, alert rules, SQLite indexing, FastAPI multi-video Frame Explorer isolation, AI assistant, and all 7 Streamlit dashboard pages).
- `RUN_REAL_MODELS=1 SAMPLE_IMAGE=data/frames/VID3ca780b8/VID3ca780b8_F000690.jpg pytest tests/real_models -v`: **2 passed, 0 failed** (real YOLOv8n detection + BLIP captioning on extracted frame).
- `test_model_unavailable_handling` skips when `ultralytics` is installed.

## Test case matrix
Legend: **E** = executed and passed in the sandbox; **W** = written, not executed (needs a dependency the sandbox lacked); **R** = real-model test, not executed.

| TC | Scenario | Status | Where |
|---|---|---|---|
| 01 | Valid video upload | E (reader), W (API) | test_video, test_api |
| 02 | Invalid video upload | E (reader), W (API) | test_video, test_api |
| 03 | Frame extraction | E | test_video |
| 04 | Frame ID uniqueness | E | test_video |
| 05 | YOLO output validation | E (mocked parsing), R (real) | test_detection, real_models |
| 06 | Caption success/failure | E (injected generator), R (real BLIP) | test_detection, real_models |
| 07 | Telemetry validation | E | test_telemetry |
| 08 | Timestamp association | E | test_telemetry |
| 09 | Frame indexing | W | test_indexing |
| 10 | Search by object | W (DB), E (tool level, fake source) | test_indexing, test_agent |
| 11 | Search by timestamp | W (DB), E (tool level) | test_indexing, test_agent |
| 12 | Night-time alert | E | test_alerts |
| 13 | Restricted-zone alert | E | test_alerts |
| 14 | Loitering rule | E | test_alerts |
| 15 | Duplicate alert prevention | E | test_alerts, test_pipeline |
| 16 | Event grouping | E | test_events |
| 17 | Historical event retrieval | E (tool level), W (SQL) | test_agent, test_api |
| 18 | Agent database tool execution | E (fake source), W (SQL) | test_agent |
| 19 | Agent follow-up context | E, W (over API) | test_agent, test_api |
| 20 | Video summary | E | test_agent |
| 21 | Persistence after restart | W | test_indexing, test_api |
| 22 | API health | W | test_api |
| 23 | Empty database | E (agent), W (DB/API) | test_agent, test_indexing, test_api |
| 24 | Model unavailable | E | test_detection, test_pipeline |
| 25 | Multiple videos | E (pipeline), W (API) | test_pipeline, test_api |

## Scalability measurements
`python scripts/benchmark.py --models mock` (authoring sandbox: 1 vCPU, **no model inference**, in-memory store,
10 fps synthetic videos). These measure extraction + grouping + alert overhead only; the first row includes warm-up.

| video (s) | interval (s) | frames | events | seconds |
|---|---|---|---|---|
| 10 | 2.0 | 5 | 1 | 0.081 |
| 10 | 1.0 | 10 | 1 | 0.009 |
| 10 | 0.5 | 20 | 1 | 0.012 |
| 30 | 2.0 | 15 | 1 | 0.018 |
| 30 | 1.0 | 30 | 1 | 0.021 |
| 30 | 0.5 | 60 | 1 | 0.035 |
| 60 | 2.0 | 30 | 2 | 0.032 |
| 60 | 1.0 | 60 | 2 | 0.042 |
| 60 | 0.5 | 120 | 2 | 0.064 |

Frame count scales linearly with duration / interval, as expected. **Not yet measured:** real YOLO/BLIP cost per frame and
SQLite search latency with many frames. Run `--models real [--caption]` on your hardware (the script prints search
timing automatically when SQLAlchemy is installed) and record the results here.
