import hashlib
from typing import Sequence

import httpx
import structlog

from config.settings import get_settings

logger = structlog.get_logger(__name__)


class OllamaEmbeddingService:
    def __init__(self):
        self.settings = get_settings()
        self._client: httpx.AsyncClient | None = None
        self._cache: dict[str, list[float]] = {}

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.settings.ollama_base_url,
                timeout=60.0,
            )
        return self._client

    def _cache_key(self, text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    async def embed(self, text: str) -> list[float]:
        cache_key = self._cache_key(text)
        if cache_key in self._cache:
            return self._cache[cache_key]

        client = await self._get_client()
        response = await client.post(
            "/api/embed",
            json={
                "model": self.settings.embedding_model,
                "input": text,
            },
        )
        response.raise_for_status()
        data = response.json()
        embedding = data["embeddings"][0]

        self._cache[cache_key] = embedding
        return embedding

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        results = []
        batch_size = 10

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            client = await self._get_client()
            response = await client.post(
                "/api/embed",
                json={
                    "model": self.settings.embedding_model,
                    "input": list(batch),
                },
            )
            response.raise_for_status()
            data = response.json()
            results.extend(data["embeddings"])

        return results

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.close()


embedding_service = OllamaEmbeddingService()
