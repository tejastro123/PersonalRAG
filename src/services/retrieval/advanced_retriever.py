import uuid
from dataclasses import dataclass
from typing import Sequence

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from src.services.embeddings import embedding_service
from src.services.retrieval.context_compressor import context_compressor
from src.services.retrieval.hybrid import retriever as hybrid_retriever
from src.services.retrieval.query_decomposer import query_decomposer
from src.services.retrieval.query_rewriter import query_rewriter

logger = structlog.get_logger(__name__)


@dataclass
class RetrievalStep:
    name: str
    query: str
    results_count: int
    latency_ms: float


@dataclass
class AdvancedRetrievalResult:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str | None
    content: str
    compressed_content: str | None
    score: float
    metadata: dict
    retrieval_trace: list[RetrievalStep]


@dataclass
class RetrievalContext:
    results: list[AdvancedRetrievalResult]
    trace: list[RetrievalStep]
    total_latency_ms: float


class AdvancedRetriever:
    async def retrieve(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str,
        top_k: int | None = None,
        enable_rewrite: bool = True,
        enable_decomposition: bool = True,
        enable_compression: bool = True,
        filters: dict | None = None,
    ) -> RetrievalContext:
        import time
        start_time = time.monotonic()
        settings = get_settings()
        top_k = top_k or settings.retrieval_top_k

        trace: list[RetrievalStep] = []
        all_results: dict[uuid.UUID, AdvancedRetrievalResult] = {}

        if enable_decomposition:
            decomposed = await query_decomposer.decompose(query)
            if decomposed.is_composed:
                for sub_query in decomposed.sub_queries:
                    sub_results = await self._retrieve_single(
                        db, workspace_id, sub_query, top_k, filters
                    )
                    trace.append(RetrievalStep(
                        name="decomposed",
                        query=sub_query,
                        results_count=len(sub_results),
                        latency_ms=(time.monotonic() - start_time) * 1000,
                    ))
                    for r in sub_results:
                        if r.chunk_id not in all_results or r.score > all_results[r.chunk_id].score:
                            all_results[r.chunk_id] = r

                if all_results:
                    results = sorted(all_results.values(), key=lambda x: x.score, reverse=True)[:top_k]

                    if enable_compression:
                        results = await self._compress_results(query, results)

                    total_time = (time.monotonic() - start_time) * 1000
                    return RetrievalContext(results=results, trace=trace, total_latency_ms=total_time)

        queries = [query]
        if enable_rewrite:
            rewritten = await query_rewriter.rewrite(query)
            queries.extend(rewritten.variations[:2])
            trace.append(RetrievalStep(
                name="rewrite",
                query=query,
                results_count=len(rewritten.variations),
                latency_ms=(time.monotonic() - start_time) * 1000,
            ))

        for q in queries:
            results = await self._retrieve_single(db, workspace_id, q, top_k, filters)
            for r in results:
                if r.chunk_id not in all_results or r.score > all_results[r.chunk_id].score:
                    all_results[r.chunk_id] = r

        trace.append(RetrievalStep(
            name="hybrid_search",
            query=query,
            results_count=len(all_results),
            latency_ms=(time.monotonic() - start_time) * 1000,
        ))

        final_results = sorted(all_results.values(), key=lambda x: x.score, reverse=True)[:top_k]

        if enable_compression:
            final_results = await self._compress_results(query, final_results)

        total_time = (time.monotonic() - start_time) * 1000
        return RetrievalContext(results=final_results, trace=trace, total_latency_ms=total_time)

    async def _retrieve_single(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str,
        top_k: int,
        filters: dict | None,
    ) -> list[AdvancedRetrievalResult]:
        base_results = await hybrid_retriever.retrieve(
            db, workspace_id, query, top_k, filters
        )

        return [
            AdvancedRetrievalResult(
                chunk_id=r.chunk_id,
                document_id=r.document_id,
                document_title=r.document_title,
                content=r.content,
                compressed_content=None,
                score=r.score,
                metadata=r.metadata,
                retrieval_trace=[],
            )
            for r in base_results
        ]

    async def _compress_results(
        self,
        query: str,
        results: list[AdvancedRetrievalResult],
    ) -> list[AdvancedRetrievalResult]:
        compressed = await context_compressor.compress_batch(
            query, [r.content for r in results]
        )

        output = []
        for result, comp in zip(results, compressed):
            if comp.is_relevant and comp.compressed:
                result.compressed_content = comp.compressed
                result.score *= 1.05
            output.append(result)

        return output


advanced_retriever = AdvancedRetriever()
