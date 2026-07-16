"""Grok (xAI) provider — OpenAI-compatible endpoint at https://api.x.ai/v1."""
from __future__ import annotations

from typing import AsyncIterator, List

from openai import AsyncOpenAI

from ai.base_provider import BaseLLMProvider, Message
from config import cfg


_BASE_URL = "https://api.x.ai/v1"
_DEFAULT_MODEL = "grok-3-mini"


class GrokProvider(BaseLLMProvider):
    """xAI Grok via its OpenAI-compatible chat completions API."""

    def __init__(self, model: str | None = None):
        api_key = cfg.xai_api_key or ""
        if not api_key:
            raise ValueError("XAI_API_KEY is not configured")
        self._model = model or _DEFAULT_MODEL
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=_BASE_URL,
        )

    async def stream_response(
        self,
        user_text: str,
        screenshots_b64: List[str],
        history: List[Message],
        system_prompt: str,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend({"role": item.role, "content": item.content} for item in history)
        content: list = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}"}}
            for img in screenshots_b64
        ]
        content.append({"type": "text", "text": user_text})
        messages.append({"role": "user", "content": content})
        stream = await self._client.chat.completions.create(
            model=model or self._model,
            messages=messages,
            max_tokens=1024,
            stream=True,
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def health_check(self) -> bool:
        try:
            await self._client.models.list()
            return True
        except Exception:
            return False
