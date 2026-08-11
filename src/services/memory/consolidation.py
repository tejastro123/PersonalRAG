import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, update, delete, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.memory import Memory, MemoryType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

CONSOLIDATION_SYSTEM_PROMPT = """You are a memory consolidation assistant. Given multiple related memories, merge them into a single coherent memory that preserves all important information.

Rules:
1. Combine overlapping information without redundancy
2. Preserve specific details and facts
3. If memories conflict, note the conflict in the merged version
4. Keep the merged memory concise but complete
5. Output ONLY the merged memory text, no commentary"""


@dataclass
class ConsolidationCandidate:
    memory_ids: list[uuid.UUID]
    memory_type: MemoryType
    similarity_score: float
    merged_content: str


@dataclass
class ConsolidationResult:
    consolidated_count: int
    deleted_ids: list[uuid.UUID]
    new_memory_id: uuid.UUID | None


class MemoryConsolidationService:
    SIMILARITY_THRESHOLD = 0.75
    MIN_MEMORIES_TO_CONSOLIDATE = 2
    MAX_MEMORIES_TO_CONSOLIDATE = 5

    async def find_consolidation_candidates(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        memory_type: MemoryType | None = None,
    ) -> list[ConsolidationCandidate]:
        query = (
            select(Memory)
            .where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.is_active == True,
            )
            .order_by(Memory.created_at.desc())
            .limit(100)
        )

        if memory_type:
            query = query.where(Memory.memory_type == memory_type)

        result = await db.execute(query)
        memories = list(result.scalars().all())

        if len(memories) < self.MIN_MEMORIES_TO_CONSOLIDATE:
            return []

        candidates = await self._group_similar_memories(memories)

        logger.info(
            "consolidation_candidates_found",
            count=len(candidates),
            memory_type=memory_type.value if memory_type else "all",
        )

        return candidates

    async def consolidate(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        candidate: ConsolidationCandidate,
    ) -> ConsolidationResult:
        merged_content = await self._merge_memories(candidate)

        if not merged_content:
            return ConsolidationResult(
                consolidated_count=0,
                deleted_ids=[],
                new_memory_id=None,
            )

        primary_memory = await db.execute(
            select(Memory).where(Memory.id == candidate.memory_ids[0])
        )
        primary = primary_memory.scalar_one()

        new_memory = Memory(
            workspace_id=workspace_id,
            user_id=user_id,
            memory_type=candidate.memory_type,
            content=merged_content,
            importance=min(1.0, primary.importance + 0.1),
            source="consolidation",
            metadata_={
                "consolidated_from": [str(mid) for mid in candidate.memory_ids],
                "consolidated_at": datetime.utcnow().isoformat(),
            },
        )
        db.add(new_memory)

        for memory_id in candidate.memory_ids:
            await db.execute(
                update(Memory)
                .where(Memory.id == memory_id)
                .values(is_active=False)
            )

        await db.flush()

        logger.info(
            "memories_consolidated",
            new_memory_id=str(new_memory.id),
            consolidated_count=len(candidate.memory_ids),
        )

        return ConsolidationResult(
            consolidated_count=len(candidate.memory_ids),
            deleted_ids=candidate.memory_ids,
            new_memory_id=new_memory.id,
        )

    async def _group_similar_memories(
        self, memories: list[Memory]
    ) -> list[ConsolidationCandidate]:
        groups: list[list[Memory]] = []
        used = set()

        for i, mem in enumerate(memories):
            if mem.id in used:
                continue

            group = [mem]
            used.add(mem.id)

            for j, other in enumerate(memories):
                if other.id in used or i == j:
                    continue

                similarity = self._text_similarity(mem.content, other.content)

                if similarity >= self.SIMILARITY_THRESHOLD:
                    group.append(other)
                    used.add(other.id)

                if len(group) >= self.MAX_MEMORIES_TO_CONSOLIDATE:
                    break

            if len(group) >= self.MIN_MEMORIES_TO_CONSOLIDATE:
                groups.append(group)

        candidates = []
        for group in groups:
            contents = [m.content for m in group]
            avg_similarity = self._group_similarity(contents)

            candidates.append(ConsolidationCandidate(
                memory_ids=[m.id for m in group],
                memory_type=group[0].memory_type,
                similarity_score=avg_similarity,
                merged_content="",
            ))

        return candidates

    async def _merge_memories(self, candidate: ConsolidationCandidate) -> str:
        combined = "\n".join(
            f"- [Memory {i+1}] {mid}"
            for i, mid in enumerate(candidate.memory_ids)
        )

        try:
            merged = await llm_service.generate(
                system_prompt=CONSOLIDATION_SYSTEM_PROMPT,
                messages=[{
                    "role": "user",
                    "content": f"Merge these {len(candidate.memory_ids)} memories:\n{combined}"
                }],
                temperature=0.2,
            )
            return merged.strip()
        except Exception as e:
            logger.warning("merge_failed", error=str(e))
            return ""

    def _text_similarity(self, text1: str, text2: str) -> float:
        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())

        if not words1 or not words2:
            return 0.0

        intersection = words1 & words2
        union = words1 | words2

        return len(intersection) / len(union)

    def _group_similarity(self, contents: list[str]) -> float:
        if len(contents) < 2:
            return 1.0

        total = 0.0
        count = 0

        for i in range(len(contents)):
            for j in range(i + 1, len(contents)):
                total += self._text_similarity(contents[i], contents[j])
                count += 1

        return total / count if count > 0 else 0.0


memory_consolidation = MemoryConsolidationService()
