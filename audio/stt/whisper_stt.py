"""
OpenAI Whisper STT — uses the official openai-whisper package directly.

Provides local, offline speech-to-text using OpenAI's Whisper model.
No API key required. Runs entirely on CPU or GPU.

The official Whisper uses a Transformer sequence-to-sequence architecture
trained on 30-second audio segments with log-Mel spectrogram features.

Installation:
    pip install openai-whisper
    + ffmpeg in PATH (for audio file loading — not needed for PCM input)
"""

from __future__ import annotations

import asyncio
import os

import numpy as np

from audio.stt.base_stt import BaseSTT
from audio.capture import SAMPLE_RATE


# Global model cache — loaded once, reused across calls
_model_cache: dict[str, object] = {}

# Default model — turbo is fast and accurate, ~6 GB VRAM
# Fall back to "base" if memory is constrained
DEFAULT_MODEL = os.getenv("WHISPER_MODEL", "turbo")


def _get_model(model_name: str = DEFAULT_MODEL):
    """Get or create a Whisper model instance (lazy-loaded, globally cached)."""
    global _model_cache
    if model_name not in _model_cache:
        import whisper
        _model_cache[model_name] = whisper.load_model(
            model_name,
            device="cpu",  # change to "cuda" if GPU available
        )
    return _model_cache[model_name]


class WhisperSTT(BaseSTT):
    """
    Local, offline speech-to-text using the official OpenAI Whisper model.

    Accepts raw PCM16 audio bytes (16 kHz, mono) and returns transcribed text.
    The model handles language auto-detection or respects the provided language code.
    Long audio is automatically handled via Whisper's internal sliding window.
    """

    def __init__(self, model_name: str = DEFAULT_MODEL):
        self._model_name = model_name

    async def transcribe(
        self,
        pcm_bytes: bytes,
        sample_rate: int = SAMPLE_RATE,
        language: str = "en",
    ) -> str:
        """
        Transcribe raw PCM16 audio bytes to text using the official Whisper.

        Args:
            pcm_bytes: Raw 16-bit PCM audio data (16 kHz, mono).
            sample_rate: Sample rate of the audio (must be 16 kHz for Whisper).
            language: ISO 639-1 language code ("en", "hi", "auto" for auto-detect).

        Returns:
            Transcribed text string.
        """
        if not pcm_bytes or len(pcm_bytes) < 3200:  # < 0.1s of audio
            return ""

        # Convert PCM16 bytes to float32 numpy array (normalized to [-1, 1])
        audio_array = (
            np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        )

        # Resample if needed (Whisper expects 16 kHz)
        if sample_rate != SAMPLE_RATE:
            try:
                import scipy.signal
                ratio = SAMPLE_RATE / sample_rate
                new_len = int(len(audio_array) * ratio)
                audio_array = scipy.signal.resample(audio_array, new_len)
            except ImportError:
                # scipy not available — can't resample, return empty
                return ""

        model = _get_model(self._model_name)

        # Run transcription in a thread to avoid blocking the event loop
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            self._sync_transcribe,
            audio_array,
            language,
            model,
        )
        return result

    @staticmethod
    def _sync_transcribe(
        audio_array: np.ndarray,
        language: str,
        model: object,
    ) -> str:
        """Synchronous transcription wrapper (runs in thread pool)."""
        try:
            kwargs = {
                "verbose": None,
                "temperature": 0.0,
                "beam_size": 5,
                "condition_on_previous_text": False,
                "compression_ratio_threshold": 2.4,
                "logprob_threshold": -1.0,
                "no_speech_threshold": 0.6,
            }
            if language and language != "auto":
                kwargs["language"] = language
            # language=auto: omit language param — Whisper auto-detects

            result = model.transcribe(audio_array, **kwargs)
            return (result.get("text", "") or "").strip()
        except Exception:
            return ""
