from typing import AsyncIterator, Sequence

import httpx
import structlog

from config.settings import get_settings

logger = structlog.get_logger(__name__)


class OllamaLLMService:
    def __init__(self):
        self.settings = get_settings()
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.settings.ollama_base_url,
                timeout=120.0,
            )
        return self._client

    async def generate(
        self,
        system_prompt: str,
        messages: Sequence[dict],
        temperature: float = 0.7,
    ) -> str:
        client = await self._get_client()

        ollama_messages = [{"role": "system", "content": system_prompt}]
        for msg in messages:
            ollama_messages.append({
                "role": msg["role"],
                "content": msg["content"],
            })

        response = await client.post(
            "/api/chat",
            json={
                "model": self.settings.chat_model,
                "messages": ollama_messages,
                "stream": False,
                "options": {
                    "temperature": temperature,
                    "num_ctx": 8192,
                },
            },
        )
        response.raise_for_status()
        data = response.json()
        return data["message"]["content"]

    async def generate_stream(
        self,
        system_prompt: str,
        messages: Sequence[dict],
        temperature: float = 0.7,
    ) -> AsyncIterator[str]:
        client = await self._get_client()

        ollama_messages = [{"role": "system", "content": system_prompt}]
        for msg in messages:
            ollama_messages.append({
                "role": msg["role"],
                "content": msg["content"],
            })

        async with client.stream(
            "POST",
            "/api/chat",
            json={
                "model": self.settings.chat_model,
                "messages": ollama_messages,
                "stream": True,
                "options": {
                    "temperature": temperature,
                    "num_ctx": 8192,
                },
            },
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line:
                    import json
                    chunk = json.loads(line)
                    if not chunk.get("done"):
                        yield chunk["message"]["content"]

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.close()


llm_service = OllamaLLMService()
