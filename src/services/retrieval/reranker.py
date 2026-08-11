from dataclasses import dataclass
from typing import Sequence

import structlog

from config.settings import get_settings
from src.services.embeddings import embedding_service

logger = structlog.get_logger(__name__)


@dataclass
class RerankResult:
    content: str
    score: float
    metadata: dict


class Reranker:
    async def rerank(
        self,
        query: str,
        documents: Sequence[str],
        top_k: int | None = None,
    ) -> list[RerankResult]:
        settings = get_settings()
        top_k = top_k or settings.rerank_top_k

        if not documents:
            return []

        query_embedding = await embedding_service.embed(query)
        doc_embeddings = await embedding_service.embed_batch(list(documents))

        import numpy as np
        query_vec = np.array(query_embedding)

        results = []
        for doc_text, doc_emb in zip(documents, doc_embeddings):
            doc_vec = np.array(doc_emb)
            similarity = float(
                np.dot(query_vec, doc_vec) / (np.linalg.norm(query_vec) * np.linalg.norm(doc_vec))
            )
            results.append(RerankResult(
                content=doc_text,
                score=similarity,
                metadata={},
            ))

        results.sort(key=lambda x: x.score, reverse=True)
        return results[:top_k]


reranker = Reranker()
