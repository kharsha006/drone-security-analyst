"""BLIP image captioning via Hugging Face Transformers (loaded lazily, once)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from .interfaces import CaptionResult, ModelUnavailableError

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "Salesforce/blip-image-captioning-base"


class BlipCaptioner:
    """``generate_fn`` lets tests inject a fake generator; production leaves it None."""

    def __init__(self, model_name: str = DEFAULT_MODEL, device: str = "auto",
                 max_new_tokens: int = 40,
                 generate_fn: Callable[[Path], str] | None = None):
        if device not in {"auto", "cpu", "cuda"}:
            raise ValueError("device must be 'auto', 'cpu' or 'cuda'")
        self.model_name = model_name
        self.device = device
        self.max_new_tokens = max_new_tokens
        self._generate_fn = generate_fn
        self._processor = None
        self._model = None
        self._torch = None

    def _load(self) -> None:
        if self._model is not None:
            return
        try:
            import torch
            from transformers import BlipForConditionalGeneration, BlipProcessor
        except ImportError as exc:
            raise ModelUnavailableError(
                "torch/transformers not installed (pip install torch transformers)") from exc
        try:
            dev = self.device
            if dev == "auto":
                dev = "cuda" if torch.cuda.is_available() else "cpu"
            if dev == "cuda" and not torch.cuda.is_available():
                raise ModelUnavailableError("CUDA requested but not available")
            self._processor = BlipProcessor.from_pretrained(self.model_name)
            self._model = BlipForConditionalGeneration.from_pretrained(self.model_name).to(dev)
            self._model.eval()
            self._torch, self.device = torch, dev
            logger.info("Loaded BLIP %s on %s", self.model_name, dev)
        except ModelUnavailableError:
            raise
        except (OSError, RuntimeError, MemoryError) as exc:
            raise ModelUnavailableError(f"Could not load BLIP '{self.model_name}': {exc}") from exc

    def _run_model(self, path: Path) -> str:
        from PIL import Image
        with Image.open(path) as im:
            image = im.convert("RGB")
        inputs = self._processor(images=image, return_tensors="pt").to(self.device)
        with self._torch.inference_mode():
            ids = self._model.generate(**inputs, max_new_tokens=self.max_new_tokens)
        return self._processor.decode(ids[0], skip_special_tokens=True).strip()

    def caption(self, image_path: str | Path) -> CaptionResult:
        """Never raises for model problems; returns status='failed' with text=None."""
        p = Path(image_path)
        if not p.is_file():
            return CaptionResult(None, "failed", self.model_name, f"Image not found: {p}")
        try:
            text = self._generate_fn(p) if self._generate_fn else (self._load(), self._run_model(p))[1]
        except ModelUnavailableError as exc:
            logger.error("Caption unavailable: %s", exc)
            return CaptionResult(None, "failed", self.model_name, str(exc))
        except (RuntimeError, MemoryError, OSError) as exc:  # includes CUDA OOM
            logger.error("Caption inference failed for %s: %s", p, exc)
            return CaptionResult(None, "failed", self.model_name, f"Inference failed: {exc}")
        if not text:
            return CaptionResult(None, "failed", self.model_name, "Model returned empty caption")
        return CaptionResult(text, "success", self.model_name)
