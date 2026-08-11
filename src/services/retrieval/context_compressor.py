from dataclasses import dataclass
from typing import Sequence

import structlog

from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

COMPRESS_SYSTEM_PROMPT = """You are a context compression assistant. Given a user query and a document chunk, extract ONLY the sentences that are directly relevant to answering the query.

Rules:
1. Return ONLY relevant sentences, verbatim from the input
2. If nothing is relevant, return "[NO RELEVANT INFORMATION]"
3. Do not add any commentary or formatting
4. Preserve the exact wording from the original
5. Aim for brevity — only include what helps answer the query"""


@dataclass
class CompressedResult:
    original: str
    compressed: str
    compression_ratio: float
    is_relevant: bool


class ContextCompressor:
    async def compress(
        self,
        query: str,
        context: str,
        max_tokens: int = 200,
    ) -> CompressedResult:
        if not context.strip():
            return CompressedResult(
                original=context,
                compressed="[NO RELEVANT INFORMATION]",
                compression_ratio=0.0,
                is_relevant=False,
            )

        if self._estimate_tokens(context) <= max_tokens:
            return CompressedResult(
                original=context,
                compressed=context,
                compression_ratio=1.0,
                is_relevant=True,
            )

        try:
            response = await llm_service.generate(
                system_prompt=COMPRESS_SYSTEM_PROMPT,
                messages=[{
                    "role": "user",
                    "content": f"Query: {query}\n\nDocument:\n{context}"
                }],
                temperature=0.1,
            )

            compressed = response.strip()

            if "[NO RELEVANT INFORMATION]" in compressed:
                return CompressedResult(
                    original=context,
                    compressed="",
                    compression_ratio=0.0,
                    is_relevant=False,
                )

            ratio = len(compressed) / max(len(context), 1)

            return CompressedResult(
                original=context,
                compressed=compressed,
                compression_ratio=ratio,
                is_relevant=True,
            )

        except Exception as e:
            logger.warning("compression_failed", error=str(e))
            return CompressedResult(
                original=context,
                compressed=context[:max_tokens * 4],
                compression_ratio=0.5,
                is_relevant=True,
            )

    async def compress_batch(
        self,
        query: str,
        contexts: Sequence[str],
        max_tokens_per_chunk: int = 200,
    ) -> list[CompressedResult]:
        results = []
        for ctx in contexts:
            result = await self.compress(query, ctx, max_tokens_per_chunk)
            results.append(result)
        return results

    def _estimate_tokens(self, text: str) -> int:
        return int(len(text.split()) * 1.3)


context_compressor = ContextCompressor()
