"""
Chaty API provider — Anthropic-compatible API at api.chaty.lol.

Uses raw httpx SSE streaming (same format as Claude Messages API).
Supports all models listed at https://api.chaty.lol/v1/models.
"""

from __future__ import annotations

import json
from typing import AsyncIterator, List

import httpx

from ai.base_provider import BaseLLMProvider, Message
from config import cfg

BASE_URL = "https://api.chaty.lol/v1"
DEFAULT_MODEL = "auto"
MAX_TOKENS = 1024


class ChatyProvider(BaseLLMProvider):

    def __init__(self):
        self._api_key = cfg.chaty_api_key

    async def stream_response(
        self,
        user_text: str,
        screenshots_b64: List[str],
        history: List[Message],
        system_prompt: str,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        model = model or DEFAULT_MODEL

        messages: list[dict] = []
        for msg in history:
            messages.append({"role": msg.role, "content": msg.content})

        # Build current user message with optional screenshots
        content: list = []
        for img_b64 in screenshots_b64:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": img_b64,
                },
            })
        content.append({"type": "text", "text": user_text})
        messages.append({"role": "user", "content": content})

        body = {
            "model": model,
            "max_tokens": MAX_TOKENS,
            "system": system_prompt,
            "messages": messages,
            "stream": True,
        }

        headers = {
            "Content-Type": "application/json",
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }

        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream("POST", f"{BASE_URL}/messages", json=body, headers=headers) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    # Anthropic SSE format: {"type": "content_block_delta", "delta": {"text": "..."}}
                    if obj.get("type") == "content_block_delta":
                        delta = obj.get("delta", {})
                        text = delta.get("text", "")
                        if text:
                            yield text
                    # Some Chaty models may use OpenAI-compatible delta format as well
                    choices = obj.get("choices", [])
                    for choice in choices:
                        delta = choice.get("delta", {})
                        text = delta.get("content", "")
                        if text:
                            yield text

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(
                    f"{BASE_URL}/models",
                    headers={"x-api-key": self._api_key},
                )
                return r.status_code == 200
        except Exception:
            return False
