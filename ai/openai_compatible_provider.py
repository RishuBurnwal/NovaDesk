"""Shared adapter for providers implementing OpenAI chat-completions."""

from dataclasses import dataclass
from typing import AsyncIterator, List

from openai import AsyncOpenAI

from ai.base_provider import BaseLLMProvider, Message
from config import cfg


@dataclass(frozen=True)
class ProviderSettings:
    name: str
    api_key: str | None
    base_url: str
    default_model: str


def provider_settings(name: str) -> ProviderSettings:
    table = {
        "groq": ProviderSettings("groq", cfg.groq_api_key, "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
        "openrouter": ProviderSettings("openrouter", cfg.openrouter_api_key, "https://openrouter.ai/api/v1", "openrouter/auto"),
        "perplexity": ProviderSettings("perplexity", cfg.perplexity_api_key, "https://api.perplexity.ai", "sonar-pro"),
        "nvidia": ProviderSettings("nvidia", cfg.nvidia_api_key, "https://integrate.api.nvidia.com/v1", "meta/llama-3.1-70b-instruct"),
    }
    if name not in table:
        raise ValueError(f"Unsupported OpenAI-compatible provider: {name}")
    return table[name]


class OpenAICompatibleProvider(BaseLLMProvider):
    def __init__(self, provider: str):
        self.settings = provider_settings(provider)
        if not self.settings.api_key:
            raise ValueError(f"{provider.upper()}_API_KEY is not configured")
        self._client = AsyncOpenAI(
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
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
        content = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}}
            for image in screenshots_b64
        ]
        content.append({"type": "text", "text": user_text})
        messages.append({"role": "user", "content": content})
        stream = await self._client.chat.completions.create(
            model=model or self.settings.default_model,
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
