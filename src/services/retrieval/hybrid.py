import uuid
from dataclasses import dataclass
from typing import Sequence

import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from src.models.document import DocumentChunk
from src.services.embeddings import embedding_service

logger = structlog.get_logger(__name__)


@dataclass
class RetrievalResult:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    content: str
    score: float
    metadata: dict
    document_title: str | None = None


class HybridRetriever:
    async def retrieve(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str,
        top_k: int | None = None,
        filters: dict | None = None,
    ) -> list[RetrievalResult]:
        settings = get_settings()
        top_k = top_k or settings.retrieval_top_k

        query_embedding = await embedding_service.embed(query)

        vector_results = await self._vector_search(
            db, workspace_id, query_embedding, top_k, filters
        )
        keyword_results = await self._keyword_search(
            db, workspace_id, query, top_k, filters
        )

        fused = self._reciprocal_rank_fusion(vector_results, keyword_results)
        fused = fused[: settings.rerank_top_k]

        logger.info(
            "retrieval_complete",
            query=query[:50],
            vector_results=len(vector_results),
            keyword_results=len(keyword_results),
            fused_results=len(fused),
        )

        return fused

    async def _vector_search(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        embedding: list[float],
        top_k: int,
        filters: dict | None,
    ) -> list[RetrievalResult]:
        embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"

        where_clauses = [
            "d.workspace_id = :workspace_id",
            "d.status = 'indexed'",
        ]
        params: dict = {
            "embedding": embedding_str,
            "workspace_id": str(workspace_id),
            "limit": top_k * 2,
        }

        self._apply_filters(where_clauses, params, filters)

        where_sql = " AND ".join(where_clauses)

        sql = f"""
            SELECT
                dc.id as chunk_id,
                dc.document_id,
                dc.content,
                dc.metadata as chunk_metadata,
                d.title as document_title,
                1 - (dc.embedding <=> :embedding) AS score
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE {where_sql}
            ORDER BY dc.embedding <=> :embedding
            LIMIT :limit
        """

        result = await db.execute(text(sql), params)

        return [
            RetrievalResult(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                content=row.content,
                score=float(row.score),
                metadata=row.chunk_metadata or {},
                document_title=row.document_title,
            )
            for row in result.mappings()
        ]

    async def _keyword_search(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str,
        top_k: int,
        filters: dict | None,
    ) -> list[RetrievalResult]:
        query_tsquery = " & ".join(query.split())

        where_clauses = [
            "d.workspace_id = :workspace_id",
            "d.status = 'indexed'",
            "to_tsvector('english', dc.content) @@ to_tsquery('english', :tsquery)",
        ]
        params: dict = {
            "tsquery": query_tsquery,
            "workspace_id": str(workspace_id),
            "limit": top_k * 2,
        }

        self._apply_filters(where_clauses, params, filters)

        where_sql = " AND ".join(where_clauses)

        sql = f"""
            SELECT
                dc.id as chunk_id,
                dc.document_id,
                dc.content,
                dc.metadata as chunk_metadata,
                d.title as document_title,
                ts_rank(to_tsvector('english', dc.content), to_tsquery('english', :tsquery)) AS score
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE {where_sql}
            ORDER BY score DESC
            LIMIT :limit
        """

        result = await db.execute(text(sql), params)

        return [
            RetrievalResult(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                content=row.content,
                score=float(row.score),
                metadata=row.chunk_metadata or {},
                document_title=row.document_title,
            )
            for row in result.mappings()
        ]

    def _apply_filters(
        self,
        where_clauses: list[str],
        params: dict,
        filters: dict | None,
    ):
        if not filters:
            return

        if "content_type" in filters:
            where_clauses.append("d.content_type = :content_type")
            params["content_type"] = filters["content_type"]

        if "document_ids" in filters:
            placeholders = ", ".join(f":doc_id_{i}" for i in range(len(filters["document_ids"])))
            where_clauses.append(f"d.id IN ({placeholders})")
            for i, doc_id in enumerate(filters["document_ids"]):
                params[f"doc_id_{i}"] = str(doc_id)

        if "created_after" in filters:
            where_clauses.append("d.created_at >= :created_after")
            params["created_after"] = filters["created_after"]

        if "created_before" in filters:
            where_clauses.append("d.created_at <= :created_before")
            params["created_before"] = filters["created_before"]

        if "metadata" in filters:
            for key, value in filters["metadata"].items():
                param_name = f"meta_{key}"
                where_clauses.append(f"dc.metadata->>:{param_name}_key = :{param_name}_value")
                params[f"{param_name}_key"] = key
                params[f"{param_name}_value"] = str(value)

    def _reciprocal_rank_fusion(
        self,
        vector_results: Sequence[RetrievalResult],
        keyword_results: Sequence[RetrievalResult],
        k: int = 60,
    ) -> list[RetrievalResult]:
        scores: dict[uuid.UUID, float] = {}
        result_map: dict[uuid.UUID, RetrievalResult] = {}

        for rank, result in enumerate(vector_results):
            scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + 1.0 / (k + rank + 1)
            result_map[result.chunk_id] = result

        for rank, result in enumerate(keyword_results):
            scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + 1.0 / (k + rank + 1)
            if result.chunk_id not in result_map:
                result_map[result.chunk_id] = result

        fused = sorted(scores.items(), key=lambda x: x[1], reverse=True)

        for chunk_id, score in fused:
            result_map[chunk_id].score = score

        return [result_map[chunk_id] for chunk_id, _ in fused]


retriever = HybridRetriever()
