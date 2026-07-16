"""
Whisper.cpp STT — same engine [Handy](https://github.com/cjpais/Handy) uses.

3-5× faster than faster-whisper on the same hardware because it ships with
GPU acceleration (CUDA on NVIDIA, Vulkan on AMD/Intel) and uses quantised
GGML weights instead of CTranslate2.

Setup:
    pip install pywhispercpp

The first call auto-downloads the model GGML file (~150 MB for `base.en`)
into ~/.cache/whisper.cpp/. After that it's fully offline.

If pywhispercpp isn't installed, this provider raises ImportError so the
manager can fall back to faster-whisper without crashing.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import wave
from pathlib import Path
from typing import Optional

from audio.stt.base_stt import BaseSTT
from config import cfg


# Model size:  tiny / base / small / medium / large
# Append `.en` for English-only (smaller, faster, more accurate for English).
DEFAULT_MODEL = os.getenv("WHISPERCPP_MODEL", "base.en")


def _model_for_language(base_model: str, language: str) -> str:
    """Strip .en suffix for non-English languages so the multilingual model is used.

    For "auto" detection, also strip .en so the multilingual model is loaded
    — the user might be speaking Hindi, Spanish, etc.
    """
    if language and language != "en":
        # Remove .en suffix if present (e.g., "base.en" -> "base")
        if base_model.endswith(".en"):
            return base_model[:-3]
    return base_model


class WhisperCppSTT(BaseSTT):
    """Local STT via whisper.cpp + pywhispercpp."""

    def __init__(self, model: Optional[str] = None):
        try:
            from pywhispercpp.model import Model    # type: ignore
        except ImportError as e:
            raise ImportError(
                "whisper.cpp not installed. Run:  pip install pywhispercpp"
            ) from e

        self._Model = Model
        self._base_model = model or DEFAULT_MODEL
        self._models: dict[str, object] = {}  # model_name -> instance

    def _load(self, model_name: str):
        """Get or create a Model instance for the given model name."""
        if model_name not in self._models:
            try:
                cores = max(1, (os.cpu_count() or 4) - 1)
            except Exception:
                cores = 4
            self._models[model_name] = self._Model(
                model_name,
                n_threads=cores,
                print_realtime=False,
                print_progress=False,
            )
        return self._models[model_name]

    async def transcribe(self, pcm_bytes: bytes, sample_rate: int = 16000, language: str = "en") -> str:
        """Convert raw 16-bit mono PCM @ 16 kHz → text.

        Args:
            pcm_bytes: Raw 16-bit PCM audio data.
            sample_rate: Sample rate (ignored — read from WAV header).
            language: ISO 639-1 language code ("en", "hi", "auto", etc.).
        """
        if not pcm_bytes:
            return ""

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._sync_transcribe, pcm_bytes, language)

    def _sync_transcribe(self, pcm_bytes: bytes, language: str = "en") -> str:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            with wave.open(tmp_path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)        # 16-bit
                w.setframerate(16000)    # AmbientListener captures at 16 kHz
                w.writeframes(pcm_bytes)
            # Select the right model for the language
            model_name = _model_for_language(self._base_model, language)
            model = self._load(model_name)
            # pywhispercpp.Model.transcribe accepts a language parameter
            kwargs = {}
            if language != "auto":
                kwargs["language"] = language
            segments = model.transcribe(tmp_path, **kwargs)
            return " ".join(s.text.strip() for s in segments).strip()
        finally:
            try:
                Path(tmp_path).unlink()
            except Exception:
                pass
