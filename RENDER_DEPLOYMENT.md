# Render Free-Tier Deployment Guide — Drone Security Analyst

This guide prepares the **Drone Security Analyst** platform for deployment on **Render** as two separate **Web Services** (FastAPI backend + Streamlit dashboard) while keeping local development unchanged.

---

## 1. Verified Service Entry Points

| Service | Entry Point | Dependency File | Default Local URL |
|---|---|---|---|
| **Backend API (FastAPI)** | `main.py` (`app = create_app()`) | `requirements-render-api.txt` | `http://127.0.0.1:8000` |
| **Frontend Dashboard (Streamlit)** | `app.py` (`dashboard.dashboard.run()`) | `requirements-render-dashboard.txt` | `http://localhost:8501` |

- `requirements-render-api.txt` includes only backend, OpenCV headless, SQLAlchemy, CV/tracking/captioning, and LangChain dependencies (no `streamlit`, `plotly`, `pandas`, `httpx`, `pytest`, or `ruff`).
- `requirements-render-dashboard.txt` includes only `streamlit`, `httpx`, `pandas`, and `plotly` (no ML libraries, OpenCV, or SQLAlchemy).

---

## 2. Important Render Free-Tier Limitations & Blockers

Before deploying on Render's **Free** Web Service plan (`512 MB RAM`, `0.1 CPU`), understand these verified constraints:

1. **No Persistent Local Storage (Ephemeral Filesystem):**
   - Render's free plan does **not** include persistent disks.
   - `DATABASE_URL` defaults to `sqlite:///data/database/security.db`, `VIDEO_DIR` defaults to `data/videos`, and `FRAME_DIR` defaults to `data/frames`.
   - Any uploaded videos, extracted/annotated frames, SQLite database records, and runtime-downloaded model weights (`yolov8n.pt`, Hugging Face cache) **will be lost** whenever a service restarts, redeploys, or spins down after inactivity.
   - For persistent production storage, migrate to an external PostgreSQL database + object storage (e.g., S3/R2) or upgrade to a paid Render plan with a Persistent Disk.

2. **512 MB RAM Limit & Heavy Model Loading (Unverified on Live 512 MB Container):**
   - `YoloDetector` (`yolov8n.pt`, ~6 MB) and `BlipCaptioner` (`Salesforce/blip-image-captioning-base`, ~990 MB download) are **lazy-loaded** on the first video-processing request, not during FastAPI startup—so `/api/health` boots cleanly.
   - **BLIP captioning (`ENABLE_CAPTIONING=true`) requires >1 GB RAM** for model weights and PyTorch inference in float32 and **will almost certainly exceed Render's 512 MB free-tier memory limit (OOM / SIGKILL)**.
   - Set **`ENABLE_CAPTIONING=false`** on the Free plan so `BlipCaptioner` is skipped (`caption_status='skipped'`) while object detection, ByteTrack tracking, telemetry simulation, event grouping, alerts, and the AI Security Assistant remain functional.
   - Even with `ENABLE_CAPTIONING=false`, loading `torch` + `ultralytics` (`yolov8n.pt`) + `opencv-python-headless` + FastAPI during active video inference has **not** been memory-profiled inside a live 512 MB Render Free container. Heavy or long videos may still hit memory limits; use short clips or upgrade to a Render Starter/Standard instance (`2 GB+` RAM) for reliable inference.

3. **Cold Starts / Spin-Down:**
   - Render Free services spin down after ~15 minutes of inactivity and can take 30–50 seconds to cold-start. `dashboard/api_client.py` uses a `90.0s` default HTTP timeout to accommodate wake-up latency.

---

## 3. Deploy Service 1: FastAPI Backend (`drone-security-api`)

Create a **New Web Service** on Render pointing to this repository (set **Root Directory** to `drone-security-analyst` if `main.py` is inside that subfolder).

- **Runtime:** `Python 3` (Python `3.11` or `3.12`)
- **Instance Type:** `Free`
- **Build Command** *(pre-installs CPU-only PyTorch so Render does not download ~2.5 GB of CUDA/NVIDIA GPU wheels)*:
  ```bash
  pip install --upgrade pip && pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements-render-api.txt
  ```
- **Start Command:**
  ```bash
  uvicorn main:app --host 0.0.0.0 --port $PORT
  ```
  *(Note: `python main.py` also binds `0.0.0.0:$PORT` via `os.getenv("PORT", "8000")`.)*
- **Health Check Path:** `/api/health`

### Backend Environment Variables

Do **not** hardcode `PORT`; Render injects `$PORT` automatically.

| Variable | Recommended Value on Render Free | Default in Code (`config.py`) | Purpose |
|---|---|---|---|
| `ENABLE_CAPTIONING` | `false` *(recommended for 512 MB RAM)* | `true` | Skip BLIP download/inference to avoid OOM on 512 MB instances |
| `DATABASE_URL` | `sqlite:///data/database/security.db` | `sqlite:///data/database/security.db` | Ephemeral SQLite DB path |
| `VIDEO_DIR` | *(optional override)* | `data/videos` | Directory for uploaded video files |
| `FRAME_DIR` | *(optional override)* | `data/frames` | Directory for extracted & annotated JPGs |
| `YOLO_WEIGHTS` | `yolov8n.pt` | `yolov8n.pt` | Ultralytics YOLO weights (auto-downloaded on first inference) |
| `MIN_CONFIDENCE` | `0.35` | `0.35` | YOLO detection confidence threshold |
| `FRAME_INTERVAL_SECONDS` | `1.0` | `1.0` | Default frame sampling interval |
| `TELEMETRY_TOLERANCE_SECONDS` | `2.0` | `2.0` | Max time delta for frame-to-telemetry matching |
| `EVENT_GAP_SECONDS` | `5.0` | `5.0` | Max gap before splitting grouped events |
| `MAX_UPLOAD_MB` | `500` *(keep uploads small on Free plan)* | `500` | Maximum video upload size in MB |
| `CAPTION_MODEL` | `Salesforce/blip-image-captioning-base` | `Salesforce/blip-image-captioning-base` | Used only if `ENABLE_CAPTIONING=true` |
| `CAPTION_DEVICE` | `cpu` | `auto` | Inference device (`auto`, `cpu`, `cuda`) |
| `RULES_PATH` | `alerts/rules.yaml` | `alerts/rules.yaml` | Alert rules YAML path |
| `LLM_PROVIDER` | `none` *(or `openai` / `anthropic` / `google_genai`)* | `none` | Optional LangChain provider; `none` uses offline DB fallback |
| `LLM_MODEL` | *(leave blank if `LLM_PROVIDER=none`)* | `""` | Optional chat model name |
| `LLM_API_KEY` | *(leave blank if `LLM_PROVIDER=none`)* | `""` | Optional provider API key (missing key falls back safely without crashing) |
| `CORS_ORIGINS` | *(optional, e.g. `https://drone-security-ui.onrender.com`)* | `""` | Comma-separated extra allowed CORS origins (`localhost:8501` and `https://*.onrender.com` are already allowed) |
| `LOG_LEVEL` | `INFO` | `INFO` | Python logging level |

After deployment, verify `https://<your-api-service>.onrender.com/api/health` returns `{"status":"ok","database":"ok",...}`.

---

## 4. Deploy Service 2: Streamlit Frontend (`drone-security-dashboard`)

Create a second **New Web Service** on Render pointing to the same repository (with the same Root Directory if applicable).

- **Runtime:** `Python 3` (Python `3.11` or `3.12`)
- **Instance Type:** `Free`
- **Build Command:**
  ```bash
  pip install --upgrade pip && pip install -r requirements-render-dashboard.txt
  ```
- **Start Command:**
  ```bash
  streamlit run app.py --server.address 0.0.0.0 --server.port $PORT --server.headless true
  ```
  *(`.streamlit/config.toml` also sets `headless = true` and `address = "0.0.0.0"`.)*

### Frontend Environment Variables

| Variable | Required? | Value on Render | Default Locally (`dashboard/dashboard.py`) |
|---|---|---|---|
| `API_URL` | **Yes (on Render)** | `https://<your-api-service>.onrender.com` | `http://127.0.0.1:8000` |

> **Note:** Wait for the Backend API service to finish deploying first so you can copy its exact `https://...onrender.com` URL into the Frontend's `API_URL` environment variable. If the backend service is asleep, the first dashboard load may pause while the backend cold-starts.

---

## 5. Local Development (Preserved Unchanged)

Local development continues to work with `.env` and `127.0.0.1`:

```bash
# Terminal 1 — FastAPI backend
uvicorn main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Streamlit dashboard (reads API_URL from .env or defaults to http://127.0.0.1:8000)
streamlit run app.py
```
