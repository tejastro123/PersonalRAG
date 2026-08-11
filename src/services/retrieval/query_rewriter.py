from dataclasses import dataclass
from typing import Sequence

import structlog

from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

REWRITE_SYSTEM_PROMPT = """You are a query rewriting assistant. Given a user query, generate alternative phrasings that would help retrieve relevant documents from a search index.

Rules:
1. Generate 2-3 alternative queries that capture different aspects of the original
2. Include synonyms, related terms, and different phrasings
3. Keep queries concise (under 15 words each)
4. Output ONLY a JSON array of strings, nothing else
5. If the query is already optimal, return it as the only element

Example:
Input: "How do I deploy to kubernetes?"
Output: ["kubernetes deployment guide", "deploying applications on k8s", "k8s deployment steps"]"""


@dataclass
class RewrittenQuery:
    original: str
    variations: list[str]
    expanded_terms: list[str]


class QueryRewriter:
    async def rewrite(self, query: str) -> RewrittenQuery:
        if len(query.split()) <= 3:
            return RewrittenQuery(
                original=query,
                variations=[query],
                expanded_terms=[],
            )

        try:
            response = await llm_service.generate(
                system_prompt=REWRITE_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": query}],
                temperature=0.3,
            )

            variations = self._parse_response(response, query)
            expanded = self._extract_expanded_terms(query, variations)

            logger.info(
                "query_rewritten",
                original=query[:50],
                variations_count=len(variations),
            )

            return RewrittenQuery(
                original=query,
                variations=variations,
                expanded_terms=expanded,
            )

        except Exception as e:
            logger.warning("query_rewrite_failed", error=str(e))
            return RewrittenQuery(
                original=query,
                variations=[query],
                expanded_terms=[],
            )

    def _parse_response(self, response: str, fallback: str) -> list[str]:
        import json
        import re

        try:
            json_match = re.search(r'\[.*?\]', response, re.DOTALL)
            if json_match:
                variations = json.loads(json_match.group())
                if isinstance(variations, list):
                    return [fallback] + [v.strip() for v in variations if isinstance(v, str) and v.strip()][:3]
        except (json.JSONDecodeError, ValueError):
            pass

        lines = [l.strip().strip('"').strip("'") for l in response.split("\n") if l.strip()]
        return [fallback] + lines[:3]

    def _extract_expanded_terms(self, original: str, variations: list[str]) -> list[str]:
        original_words = set(original.lower().split())
        expanded = set()

        for var in variations[1:]:
            for word in var.lower().split():
                if word not in original_words and len(word) > 3:
                    expanded.add(word)

        return list(expanded)[:10]


query_rewriter = QueryRewriter()
