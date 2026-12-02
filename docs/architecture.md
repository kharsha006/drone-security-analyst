# Architecture and design artifacts

## System architecture
```mermaid
flowchart TD
  V[Video upload] --> R[OpenCV reader + validation]
  R --> F[Frame extraction<br/>configurable interval]
  F --> Y[YOLOv8 detection + NMS dedup]
  Y --> TR[ByteTrack-style tracker]
  F --> B[BLIP captioning]
  T[Telemetry simulator<br/>SIMULATED / optional] --> A[Timestamp association]
  TR --> O[Observation builder<br/>+ location provenance]
  B --> O
  A --> O
  O --> I[Frame index<br/>SQLite]
  O --> E[Event processor<br/>grouping]
  E --> L[Alert engine<br/>rules.yaml]
  E --> D[(SQLite)]
  L --> D
  I --> D
  D --> G[Agent tools + context]
  G --> AG[Security agent<br/>LLM loop or fallback router]
  D --> API[FastAPI]
  AG --> API
  API --> UI[Streamlit dashboard]
```

## Data flow
```mermaid
flowchart LR
  subgraph Per frame
    FR[Frame image] -->|YOLO| DET[Detections<br/>class, conf, bbox]
    FR -->|BLIP| CAP[Caption + status]
    TS[Frame timestamp] -->|nearest within tolerance| TEL[Telemetry record or none]
  end
  DET --> OBS[Observations<br/>frame, time, class, zone]
  TEL --> OBS
  CAP --> IDX[(frames table)]
  DET --> IDX
  OBS -->|class + zone + gap <= N s| EVT[Events<br/>deterministic ID, evidence frames]
  EVT --> RUL{Rules}
  RUL -->|dedupe_key unique| ALT[(alerts table)]
  EVT --> DB[(events table)]
```

## Agent workflow
```mermaid
flowchart TD
  Q[User question] --> CTX[Add to conversation context]
  CTX --> LLM{LLM configured?}
  LLM -- yes --> LOOP[LLM requests tool calls]
  LOOP --> VAL[Validate args + run DB tool]
  VAL --> LOOP
  LOOP -->|answer after >=1 tool call| ANS[Answer + evidence IDs]
  LOOP -->|no tool used / error / too many rounds| FB
  LLM -- no --> FB[Fallback router:<br/>parse class, zone, time, intent<br/>inherit filters on follow-ups]
  FB --> VAL2[Same DB tools]
  VAL2 --> FMT[Template answer from records]
  FMT --> ANS
  ANS --> HIST[Store message history]
```

## Layering rules
`video_processing` and `telemetry` know nothing about the database. `events` and `alerts` are pure Python over
dataclasses. `database` / `indexing` / `backend.services.sql_store` are the only SQLAlchemy users. The `agent`
depends on the `DataSource` protocol, not on SQLAlchemy. The dashboard talks to the API only.

## Key design decisions
- **Observation vs event:** an observation is one detection in one frame; an event is a grouped activity with start/end and evidence frames.
- **Deterministic IDs:** event IDs hash (class, zone, track, start time); alert IDs hash a dedupe key. Re-processing cannot create duplicates.
- **No fabrication:** failed captions are `NULL` with a `failed` status; failed detections are not indexed and are reported on the video record.
- **Identity honesty:** vehicle sightings are class-level; wording enforced in alert and agent templates.
- **LangChain role:** LangChain provides the chat model (`init_chat_model`) and tool binding (`bind_tools`); the tool-calling loop and grounding guard are our own code behind an `LLMClient` interface.
