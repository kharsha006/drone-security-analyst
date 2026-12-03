"""Central configuration, loaded from environment variables (.env supported)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv is optional at import time
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    frame_interval_seconds: float = float(os.getenv("FRAME_INTERVAL_SECONDS", "1.0"))
    telemetry_tolerance_seconds: float = float(os.getenv("TELEMETRY_TOLERANCE_SECONDS", "2.0"))
    video_dir: Path = Path(os.getenv("VIDEO_DIR", BASE_DIR / "data" / "videos"))
    frame_dir: Path = Path(os.getenv("FRAME_DIR", BASE_DIR / "data" / "frames"))
    database_url: str = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'data' / 'database' / 'security.db'}")
    yolo_weights: str = os.getenv("YOLO_WEIGHTS", "yolov8n.pt")
    min_confidence: float = float(os.getenv("MIN_CONFIDENCE", "0.35"))
    caption_model: str = os.getenv("CAPTION_MODEL", "Salesforce/blip-image-captioning-base")
    caption_device: str = os.getenv("CAPTION_DEVICE", "auto")
    enable_captioning: bool = os.getenv("ENABLE_CAPTIONING", "true").lower() == "true"
    event_gap_seconds: float = float(os.getenv("EVENT_GAP_SECONDS", "5.0"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "500"))
    rules_path: str = os.getenv("RULES_PATH", str(BASE_DIR / "alerts" / "rules.yaml"))
    llm_model: str = os.getenv("LLM_MODEL", "")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    # Secrets are read from the environment only; never hardcoded.
    llm_provider: str = os.getenv("LLM_PROVIDER", "none")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    cors_origins: str = os.getenv("CORS_ORIGINS", "")


settings = Settings()
