# Database schema (SQLite via SQLAlchemy 2.x)

```mermaid
erDiagram
  VIDEOS ||--o{ FRAMES : contains
  TELEMETRY ||--o{ FRAMES : "associated with"
  FRAMES ||--o{ DETECTIONS : has
  EVENTS ||--o{ DETECTIONS : groups
  EVENTS ||--o{ ALERTS : triggers
  CONVERSATIONS ||--o{ CONVERSATION_MESSAGES : has
  VIDEOS { string video_id PK  string filename  string path  float fps  int frame_count  float duration_seconds  datetime start_time  string status  text error  datetime created_at }
  FRAMES { string frame_id PK  string video_id FK  int frame_number  datetime timestamp  string image_path  text caption  string caption_model  string caption_status  text caption_error  int telemetry_id FK  string location  string processing_status }
  TELEMETRY { int id PK  datetime timestamp  float latitude  float longitude  float altitude  string location  string drone_status  float speed  float heading  string source }
  DETECTIONS { int id PK  string frame_id FK  string class_name  float confidence  float x1  float y1  float x2  float y2  string model_name  string event_id FK  string track_id }
  EVENTS { string event_id PK  datetime start_time  datetime end_time  string location  string object_category  text description  string status  float confidence  string grouping_basis }
  ALERTS { string alert_id PK  string alert_type  string severity  datetime timestamp  string location  text description  json supporting_frame_ids  string event_id FK  bool acknowledged  string dedupe_key UK }
  CONVERSATIONS { string conversation_id PK  datetime created_at }
  CONVERSATION_MESSAGES { int id PK  string conversation_id FK  string role  text content  datetime created_at }
```

## Constraints and indexes

- `frames`: unique `(video_id, frame_number)`; indexes on `video_id`, `timestamp`, `location`, `(video_id, timestamp)`.
- `detections`: indexes on `frame_id`, `class_name`, `event_id`. Frame -> event links are derived through detections.
- `telemetry`: unique `(timestamp, source)`; indexes on `timestamp`, `location`.
- `alerts`: unique `dedupe_key` (duplicate prevention); indexes on `alert_type`, `timestamp`, `event_id`.
- SQLite foreign keys are enabled per connection (`PRAGMA foreign_keys=ON`).
- Images are stored on disk (`data/frames/<video_id>/`); the database stores paths only. Annotated images live in `annotated/`.
- `init_db()` uses `create_all` plus idempotent SQLite `PRAGMA table_info` / `ALTER TABLE ... ADD COLUMN` additive migrations and safe backfills (preserving all existing records).
- Additional tables/columns: `monitoring_zones` (configurable site labels), `videos.{processing_interval, location_source, configured_zone}`, `telemetry.{battery_pct, location_source}`, `frames.location_source`, `events.{video_id, event_type, severity, location_source, track_ids}`, `alerts.{title, video_id, location_source, status}`.
- All stored timestamps represent naive local site time (`Asia/Kolkata` in this deployment); dashboard charts normalize naive and timezone-aware timestamps to `Asia/Kolkata`.
