from dataclasses import dataclass
from typing import Sequence

import structlog

from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

DECOMPOSE_SYSTEM_PROMPT = """You are a query decomposition assistant. Given a complex user query, break it down into simpler sub-queries that can be answered independently.

Rules:
1. Only decompose if the query has multiple distinct parts or conditions
2. If the query is simple, return it as a single sub-query
3. Each sub-query should be self-contained and searchable
4. Output ONLY a JSON array of strings, nothing else
5. Maximum 4 sub-queries

Example:
Input: "Compare the performance of Python and Rust for web servers and tell me which is faster for I/O bound tasks"
Output: ["Python web server performance benchmarks", "Rust web server performance benchmarks", "Python vs Rust I/O bound task performance comparison"]"""


@dataclass
class DecomposedQuery:
    original: str
    sub_queries: list[str]
    is_composed: bool


class QueryDecomposer:
    DECOMPOSITION_SIGNALS = [
        "and", "compare", "versus", "vs", "difference between",
        "pros and cons", "advantages", "disadvantages",
        "first", "second", "then", "also", "additionally",
        "what about", "how about", "versus",
    ]

    async def decompose(self, query: str) -> DecomposedQuery:
        if not self._should_decompose(query):
            return DecomposedQuery(
                original=query,
                sub_queries=[query],
                is_composed=False,
            )

        try:
            response = await llm_service.generate(
                system_prompt=DECOMPOSE_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": query}],
                temperature=0.2,
            )

            sub_queries = self._parse_response(response, query)

            logger.info(
                "query_decomposed",
                original=query[:50],
                sub_queries_count=len(sub_queries),
            )

            return DecomposedQuery(
                original=query,
                sub_queries=sub_queries,
                is_composed=len(sub_queries) > 1,
            )

        except Exception as e:
            logger.warning("query_decomposition_failed", error=str(e))
            return DecomposedQuery(
                original=query,
                sub_queries=[query],
                is_composed=False,
            )

    def _should_decompose(self, query: str) -> bool:
        words = query.lower().split()

        if len(words) < 10:
            return False

        signal_count = sum(1 for signal in self.DECOMPOSITION_SIGNALS if signal in query.lower())
        has_multiple_questions = query.count("?") > 1
        has_enumeration = any(indicator in query.lower() for indicator in ["first", "second", "third", "1.", "2."])

        return signal_count >= 2 or has_multiple_questions or has_enumeration

    def _parse_response(self, response: str, fallback: str) -> list[str]:
        import json
        import re

        try:
            json_match = re.search(r'\[.*?\]', response, re.DOTALL)
            if json_match:
                sub_queries = json.loads(json_match.group())
                if isinstance(sub_queries, list) and sub_queries:
                    return [q.strip() for q in sub_queries if isinstance(q, str) and q.strip()][:4]
        except (json.JSONDecodeError, ValueError):
            pass

        lines = [l.strip().strip('"').strip("'").lstrip("-").lstrip("*").strip()
                 for l in response.split("\n") if l.strip()]
        return lines if lines else [fallback]


query_decomposer = QueryDecomposer()
