import uuid
from dataclasses import dataclass, field
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

CROSS_SOURCE_PROMPT = """You are a cross-source reasoning assistant. Given information from multiple sources, synthesize a comprehensive answer.

## Sources
{sources}

## Rules
1. Combine information from all relevant sources
2. Note agreements and disagreements between sources
3. Cite which source each piece of information comes from
4. If sources conflict, present both perspectives
5. Fill gaps where one source has info another lacks
6. Be explicit about confidence levels

## Output Format
{{
  "synthesized_answer": "Combined answer",
  "source_contributions": [
    {{"source": "source_name", "contribution": "what it added"}}
  ],
  "conflicts": ["any conflicting information"],
  "confidence": "high/medium/low",
  "gaps": ["missing information"]
}}"""


@dataclass
class SourceInfo:
    source_type: str
    source_name: str
    content: str
    confidence: float = 0.8
    timestamp: str = ""


@dataclass
class CrossSourceResult:
    synthesized_answer: str
    source_contributions: list[dict]
    conflicts: list[str]
    confidence: str
    gaps: list[str]


class CrossSourceReasoner:
    async def reason(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        query: str,
    ) -> CrossSourceResult:
        sources = await self._gather_sources(db, workspace_id, user_id, query)

        if not sources:
            return CrossSourceResult(
                synthesized_answer="No information available from any source.",
                source_contributions=[],
                conflicts=[],
                confidence="low",
                gaps=["No sources available"],
            )

        sources_text = self._format_sources(sources)

        try:
            response = await llm_service.generate(
                system_prompt=CROSS_SOURCE_PROMPT,
                messages=[{"role": "user", "content": f"Query: {query}\n\n{sources_text}"}],
                temperature=0.2,
            )

            return self._parse_response(response)

        except Exception as e:
            logger.error("cross_source_reasoning_failed", error=str(e))
            return CrossSourceResult(
                synthesized_answer=f"Error during reasoning: {str(e)}",
                source_contributions=[],
                conflicts=[],
                confidence="low",
                gaps=["Processing error"],
            )

    async def _gather_sources(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, query: str
    ) -> list[SourceInfo]:
        sources = []

        from src.services.retrieval import retriever
        kb_results = await retriever.retrieve(db, workspace_id, query, top_k=3)
        for r in kb_results:
            sources.append(SourceInfo(
                source_type="knowledge_base",
                source_name=r.document_title or "Unknown Document",
                content=r.content[:500],
                confidence=r.score,
            ))

        from src.services.memory import memory_service
        memories = await memory_service.retrieve_relevant(db, workspace_id, user_id, query, limit=3)
        for m in memories:
            sources.append(SourceInfo(
                source_type="memory",
                source_name=f"Memory ({m.memory_type.value})",
                content=m.content,
                confidence=m.importance,
            ))

        from src.models.knowledge import Entity
        entities = await db.execute(
            __import__('src.models.knowledge', fromlist=['Entity']).Entity.__table__.select().where(
                Entity.workspace_id == workspace_id,
                Entity.name.ilike(f"%{query}%"),
            ).limit(3)
        )
        for entity in entities.fetchall():
            sources.append(SourceInfo(
                source_type="knowledge_graph",
                source_name=f"Entity: {entity.name}",
                content=entity.description or "No description",
                confidence=entity.importance,
            ))

        return sources

    def _format_sources(self, sources: list[SourceInfo]) -> str:
        parts = []
        for i, source in enumerate(sources, 1):
            parts.append(
                f"### Source {i}: {source.source_name} (type: {source.source_type}, "
                f"confidence: {source.confidence:.2f})\n"
                f"{source.content}\n"
            )
        return "\n".join(parts)

    def _parse_response(self, response: str) -> CrossSourceResult:
        import json
        import re

        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if not json_match:
            return CrossSourceResult(
                synthesized_answer=response,
                source_contributions=[],
                conflicts=[],
                confidence="medium",
                gaps=[],
            )

        try:
            parsed = json.loads(json_match.group())
        except json.JSONDecodeError:
            return CrossSourceResult(
                synthesized_answer=response,
                source_contributions=[],
                conflicts=[],
                confidence="medium",
                gaps=[],
            )

        return CrossSourceResult(
            synthesized_answer=parsed.get("synthesized_answer", ""),
            source_contributions=parsed.get("source_contributions", []),
            conflicts=parsed.get("conflicts", []),
            confidence=parsed.get("confidence", "medium"),
            gaps=parsed.get("gaps", []),
        )


cross_source_reasoner = CrossSourceReasoner()
