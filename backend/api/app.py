"""FastAPI application factory. Long video processing runs in a background task."""
from __future__ import annotations

import importlib.util
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from agent.context_manager import ConversationContext
from agent.llm import build_llm_client
from agent.security_agent import SecurityAgent
from agent.summary import build_structured_summary, build_summary
from alerts.alert_engine import AlertEngine, RulesConfig
from backend.schemas.schemas import (AlertStatusIn, ChatRequest, ChatResponse, HealthOut,
                                     ProcessAccepted, ProcessRequest, VideoOut, ZoneIn)
from backend.services.pipeline import VideoPipeline
from backend.services.sql_store import SqlRepository
from config import Settings
from config import settings as default_settings
from database.db import Database
from video_processing.image_captioning import BlipCaptioner
from video_processing.object_detection import YoloDetector
from video_processing.video_reader import SUPPORTED_EXTENSIONS, VideoError, read_video_info

logger = logging.getLogger(__name__)


def _dt(value: str | None, name: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, f"'{name}' must be an ISO-8601 datetime") from None


def create_app(settings: Settings | None = None, detector=None, captioner=None, llm=None) -> FastAPI:
    """Model/LLM arguments allow dependency injection (used by mocked tests)."""
    cfg = settings or default_settings
    logging.basicConfig(level=cfg.log_level)
    db = Database(cfg.database_url)
    db.init_db()
    repo = SqlRepository(db)
    cfg.video_dir.mkdir(parents=True, exist_ok=True)
    cfg.frame_dir.mkdir(parents=True, exist_ok=True)

    det = detector or YoloDetector(cfg.yolo_weights, cfg.min_confidence)  # models load lazily
    cap = captioner if captioner is not None else (
        BlipCaptioner(cfg.caption_model, cfg.caption_device) if cfg.enable_captioning else None)
    llm_client = llm if llm is not None else build_llm_client(cfg.llm_provider, cfg.llm_api_key, cfg.llm_model)
    try:
        rules = RulesConfig.from_yaml(cfg.rules_path)
    except FileNotFoundError:
        logger.warning("Rules file %s not found; using defaults", cfg.rules_path)
        rules = RulesConfig()
    contexts: dict[str, ConversationContext] = {}

    @asynccontextmanager
    async def lifespan(_app):
        yield
        db.dispose()  # graceful shutdown

    app = FastAPI(title="Drone Security Analyst API", version="1.0.0", lifespan=lifespan)
    extra_origins = [o.strip().rstrip("/") for o in getattr(cfg, "cors_origins", "").split(",") if o.strip()]
    allowed_origins = list(dict.fromkeys([
        "http://localhost:8501",
        "http://127.0.0.1:8501",
        *extra_origins,
    ]))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=r"^https://[a-zA-Z0-9-]+\.onrender\.com$",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.repo = repo

    def run_pipeline(video_id: str, req: ProcessRequest, start: datetime) -> None:
        pipe = VideoPipeline(repo, det, cap, cfg.frame_dir, AlertEngine(rules),
                             cfg.event_gap_seconds, cfg.telemetry_tolerance_seconds)
        try:
            pipe.process_video(
                video_id, cfg.video_dir / repo_path(video_id), req.interval_seconds,
                start, req.location, req.seed,
                simulate_telemetry=req.simulate_telemetry,
                zone_coords=repo.zone_coords(),
                enable_tracking=req.enable_tracking,
                min_confidence=req.min_confidence,
            )
        except Exception:  # status already recorded as failed by the pipeline
            logger.exception("Background processing failed for %s", video_id)

    def repo_path(video_id: str) -> str:
        v = repo.get_video(video_id)
        return v["filename"] if v else ""

    # ---------------------------------------------------------------- health
    @app.get("/api/health", response_model=HealthOut)
    def health():
        try:
            repo.stats(); database = "ok"
        except Exception:
            logger.exception("Health check: database error"); database = "error"
        deps = {m: importlib.util.find_spec(m) is not None
                for m in ("ultralytics", "transformers", "torch", "langchain")}
        return HealthOut(status="ok" if database == "ok" else "degraded", database=database,
                         dependencies=deps, llm_configured=llm_client is not None)

    # ---------------------------------------------------------------- videos
    @app.post("/api/videos/upload", response_model=VideoOut, status_code=201)
    async def upload_video(file: UploadFile = File(...), recording_start: str | None = Form(None)):
        ext = Path(file.filename or "").suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise HTTPException(415, f"Unsupported format '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}")
        start = _dt(recording_start, "recording_start") or datetime.now().replace(microsecond=0)
        video_id = "VID" + uuid.uuid4().hex[:8]
        dest = cfg.video_dir / f"{video_id}{ext}"
        limit, size = cfg.max_upload_mb * 1024 * 1024, 0
        try:
            with open(dest, "wb") as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"File exceeds {cfg.max_upload_mb} MB limit")
                    out.write(chunk)
            info = read_video_info(dest)
        except VideoError as exc:
            dest.unlink(missing_ok=True)
            raise HTTPException(400, str(exc)) from exc
        except HTTPException:
            dest.unlink(missing_ok=True)
            raise
        repo.register_video(video_id, info, start, "pending")
        return repo.get_video(video_id)

    @app.post("/api/videos/{video_id}/process", response_model=ProcessAccepted, status_code=202)
    def process_video(video_id: str, req: ProcessRequest, background: BackgroundTasks):
        v = repo.get_video(video_id)
        if v is None:
            raise HTTPException(404, f"Video '{video_id}' not found")
        if v["status"] == "processing":
            raise HTTPException(409, "Video is already being processed")
        unassigned = bool(req.location and req.location.strip().lower() in {
            "unknown", "unknown location", "unassigned", "unknown / unassigned"
        })
        if req.location and not unassigned and req.location.strip().lower() not in {
            z.lower() for z in repo.known_locations()
        }:
            raise HTTPException(422, f"Unknown zone '{req.location}'. Known: {repo.known_locations()}")
        repo.set_video_status(video_id, "processing", processing_interval=req.interval_seconds)
        background.add_task(run_pipeline, video_id, req, datetime.fromisoformat(v["start_time"]))
        return ProcessAccepted(video_id=video_id)

    # ---------------------------------------------------------------- zones
    @app.get("/api/zones")
    def list_zones():
        return repo.list_zones()

    @app.post("/api/zones", status_code=201)
    def upsert_zone(zone: ZoneIn):
        try:
            return repo.upsert_zone(zone.name, zone.description, zone.latitude, zone.longitude, zone.restricted)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.delete("/api/zones/{name}")
    def delete_zone(name: str):
        if not repo.delete_zone(name):
            raise HTTPException(404, f"Zone '{name}' not found")
        return {"deleted": name}

    @app.get("/api/videos", response_model=list[VideoOut])
    def list_videos():
        return repo.list_videos()

    @app.get("/api/videos/{video_id}", response_model=VideoOut)
    def get_video(video_id: str):
        v = repo.get_video(video_id)
        if v is None:
            raise HTTPException(404, f"Video '{video_id}' not found")
        return v

    @app.get("/api/videos/{video_id}/thumbnail")
    def video_thumbnail(video_id: str):
        if repo.get_video(video_id) is None:
            raise HTTPException(404, f"Video '{video_id}' not found")
        first = repo.first_frame_for_video(video_id)
        if first is None:
            raise HTTPException(404, "No indexed frames available for thumbnail")
        return frame_image(first["frame_id"], annotated=False, max_width=480)

    @app.get("/api/videos/{video_id}/file")
    def video_file(video_id: str):
        p = repo.video_file_path(video_id)
        if not p or not Path(p).is_file():
            raise HTTPException(404, f"Video file for '{video_id}' not found")
        return FileResponse(Path(p))

    @app.get("/api/videos/{video_id}/summary")
    def video_summary(video_id: str):
        v = repo.get_video(video_id)
        if v is None:
            raise HTTPException(404, f"Video '{video_id}' not found")
        frames = repo.search_frames(video_id=video_id, limit=1000)
        events = repo.list_events(video_id=video_id, limit=1000)
        ids = {e["event_id"] for e in events}
        alerts = [a for a in repo.list_alerts(limit=1000) if a["event_id"] in ids or a.get("video_id") == video_id]
        return build_structured_summary(v, events, alerts, frames)

    # ---------------------------------------------------------------- frames
    def _search(object_class, location, video_id, description, start, end, limit,
                min_confidence=0.0, track_id=None, event_category=None, offset=0):
        try:
            return repo.search_frames(
                object_class=object_class, location=location, video_id=video_id,
                description=description, start=_dt(start, "start"),
                end=_dt(end, "end"), limit=limit, min_confidence=min_confidence,
                track_id=track_id, event_category=event_category, offset=offset,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/frames")
    def list_frames(video_id: str | None = None, limit: int = Query(100, ge=1, le=1000)):
        return _search(None, None, video_id, None, None, None, limit)

    @app.get("/api/frames/search")
    def search_frames(object_class: str | None = None, location: str | None = None,
                      video_id: str | None = None, description: str | None = None,
                      start: str | None = None, end: str | None = None,
                      min_confidence: float = Query(0.0, ge=0.0, le=1.0),
                      track_id: str | None = None, event_category: str | None = None,
                      offset: int = Query(0, ge=0),
                      limit: int = Query(100, ge=1, le=1000)):
        return _search(object_class, location, video_id, description, start, end, limit,
                       min_confidence, track_id, event_category, offset)

    @app.get("/api/videos/{video_id}/frames")
    def video_frames_paginated(
        video_id: str,
        object_class: str | None = None, location: str | None = None,
        description: str | None = None, start: str | None = None, end: str | None = None,
        min_confidence: float = Query(0.0, ge=0.0, le=1.0),
        track_id: str | None = None, event_category: str | None = None,
        alert_severity: str | None = None,
        offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=200),
    ):
        if repo.get_video(video_id) is None:
            raise HTTPException(404, f"Video '{video_id}' not found")
        try:
            return repo.paginated_frames(
                video_id=video_id, object_class=object_class, location=location,
                description=description, start=_dt(start, "start"), end=_dt(end, "end"),
                min_confidence=min_confidence, track_id=track_id,
                event_category=event_category, alert_severity=alert_severity,
                offset=offset, limit=limit,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/frames/{frame_id}")
    def get_frame(frame_id: str):
        f = repo.get_frame(frame_id)
        if f is None:
            raise HTTPException(404, f"Frame '{frame_id}' not found")
        return f

    @app.get("/api/frames/{frame_id}/details")
    def get_frame_details(frame_id: str):
        d = repo.frame_details(frame_id)
        if d is None:
            raise HTTPException(404, f"Frame '{frame_id}' not found")
        return d

    @app.get("/api/frames/{frame_id}/image")
    def frame_image(frame_id: str, annotated: bool = False,
                    max_width: int | None = Query(None, ge=64, le=1920)):
        f = repo.get_frame(frame_id)
        if f is None:
            raise HTTPException(404, f"Frame '{frame_id}' not found")
        path = Path(f["image_path"])
        if annotated:
            ann = cfg.frame_dir / f["video_id"] / "annotated" / f"{frame_id}.jpg"
            path = ann if ann.is_file() else path
        if not path.is_file():
            raise HTTPException(404, "Frame image file is missing on disk")
        if max_width:
            import io
            from fastapi.responses import Response
            from PIL import Image
            with Image.open(path) as im:
                if im.width > max_width:
                    h = max(1, int(im.height * (max_width / im.width)))
                    im = im.resize((max_width, h), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.convert("RGB").save(buf, format="JPEG", quality=82)
            return Response(content=buf.getvalue(), media_type="image/jpeg")
        return FileResponse(path, media_type="image/jpeg")

    # ---------------------------------------------------------------- events / alerts / telemetry
    @app.get("/api/events")
    def list_events(object_category: str | None = None, location: str | None = None,
                    video_id: str | None = None, event_type: str | None = None,
                    severity: str | None = None, start: str | None = None,
                    end: str | None = None, limit: int = Query(100, ge=1, le=1000)):
        try:
            return repo.list_events(
                object_category=object_category, location=location, video_id=video_id,
                event_type=event_type, severity=severity,
                start=_dt(start, "start"), end=_dt(end, "end"), limit=limit,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/events/{event_id}")
    def get_event(event_id: str):
        e = repo.get_event(event_id)
        if e is None:
            raise HTTPException(404, f"Event '{event_id}' not found")
        return e

    @app.get("/api/alerts")
    def list_alerts(alert_type: str | None = None, severity: str | None = None,
                    status: str | None = None, video_id: str | None = None,
                    start: str | None = None, end: str | None = None,
                    limit: int = Query(100, ge=1, le=1000)):
        try:
            return repo.list_alerts(
                alert_type=alert_type, severity=severity, status=status, video_id=video_id,
                start=_dt(start, "start"), end=_dt(end, "end"), limit=limit,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/alerts/{alert_id}/acknowledge")
    def acknowledge(alert_id: str):
        if not repo.acknowledge_alert(alert_id):
            raise HTTPException(404, f"Alert '{alert_id}' not found")
        return {"alert_id": alert_id, "acknowledged": True, "status": "acknowledged"}

    @app.post("/api/alerts/{alert_id}/status")
    def update_alert_status(alert_id: str, body: AlertStatusIn):
        if not repo.set_alert_status(alert_id, body.status):
            raise HTTPException(404, f"Alert '{alert_id}' not found")
        return {"alert_id": alert_id, "status": body.status,
                "acknowledged": body.status in ("acknowledged", "resolved")}

    @app.get("/api/telemetry")
    def telemetry(video_id: str | None = None, start: str | None = None,
                  end: str | None = None, limit: int = Query(100, ge=1, le=1000)):
        try:
            return repo.list_telemetry(
                start=_dt(start, "start"), end=_dt(end, "end"), limit=limit, video_id=video_id
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/stats")
    def stats():
        return repo.stats()

    @app.get("/api/vehicles/analysis")
    def vehicle_analysis(video_id: str | None = None):
        return repo.vehicle_analysis(video_id=video_id)

    # ---------------------------------------------------------------- agent
    @app.post("/api/agent/chat", response_model=ChatResponse)
    def chat(req: ChatRequest):
        cid = req.conversation_id or uuid.uuid4().hex[:12]
        ctx = contexts.setdefault(cid, ConversationContext(cid, repo))
        agent = SecurityAgent(repo, llm=llm_client, context=ctx,
                              reference_date=req.reference_date or date.today(),
                              known_locations=repo.known_locations())
        ans = agent.answer(req.message)
        return ChatResponse(conversation_id=cid, answer=ans.text, mode=ans.mode,
                            evidence=ans.evidence, tool_calls=[
                                {"name": c["name"], "args": c["args"]} for c in ans.tool_calls])

    return app
