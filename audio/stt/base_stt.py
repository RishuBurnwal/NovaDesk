from abc import ABC, abstractmethod


class BaseSTT(ABC):

    @abstractmethod
    async def transcribe(self, pcm_bytes: bytes, sample_rate: int = 16000, language: str = "en") -> str:
        """Transcribe raw PCM16 audio bytes to text.

        Args:
            pcm_bytes: Raw 16-bit PCM audio data.
            sample_rate: Sample rate of the audio (default 16000 Hz).
            language: ISO 639-1 language code (e.g., "en", "hi", "auto" for auto-detect).
        """
        ...
