import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.memory import Memory, MemoryType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

CONFLICT_SYSTEM_PROMPT = """You are a memory conflict detection assistant. Given two memories, determine if they contradict each other.

Rules:
1. Return "contradiction" if the memories cannot both be true
2. Return "update" if the second memory updates/refines the first
3. Return "consistent" if they can coexist
4. Provide a brief explanation
5. Output ONLY a JSON object: {"verdict": "contradiction|update|consistent", "explanation": "..."}"""


@dataclass
class ConflictResult:
    is_conflict: bool
    is_update: bool
    explanation: str
    resolution: str | None = None


class MemoryConflictService:
    async def check_memory_against_existing(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        new_memory: Memory,
    ) -> list[ConflictResult]:
        result = await db.execute(
            select(Memory).where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.memory_type == new_memory.memory_type,
                Memory.is_active == True,
                Memory.id != new_memory.id,
            ).order_by(Memory.importance.desc()).limit(20)
        )
        existing_memories = result.scalars().all()

        conflicts = []
        for existing in existing_memories:
            check = await self._check_pair(existing.content, new_memory.content)
            if check.is_conflict or check.is_update:
                conflicts.append(check)

        return conflicts

    async def find_all_conflicts(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        memory_type: MemoryType | None = None,
    ) -> list[dict]:
        query = select(Memory).where(
            Memory.workspace_id == workspace_id,
            Memory.user_id == user_id,
            Memory.is_active == True,
        ).order_by(Memory.created_at.desc()).limit(50)

        if memory_type:
            query = query.where(Memory.memory_type == memory_type)

        result = await db.execute(query)
        memories = list(result.scalars().all())

        conflicts = []
        for i in range(len(memories)):
            for j in range(i + 1, len(memories)):
                check = await self._check_pair(memories[i].content, memories[j].content)
                if check.is_conflict:
                    conflicts.append({
                        "memory_1_id": str(memories[i].id),
                        "memory_1_content": memories[i].content,
                        "memory_2_id": str(memories[j].id),
                        "memory_2_content": memories[j].content,
                        "explanation": check.explanation,
                    })

        return conflicts

    async def _check_pair(self, content1: str, content2: str) -> ConflictResult:
        try:
            response = await llm_service.generate(
                system_prompt=CONFLICT_SYSTEM_PROMPT,
                messages=[{
                    "role": "user",
                    "content": f"Memory 1: {content1}\n\nMemory 2: {content2}"
                }],
                temperature=0.1,
            )

            import json
            import re
            json_match = re.search(r'\{.*?\}', response, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                verdict = parsed.get("verdict", "consistent")
                return ConflictResult(
                    is_conflict=verdict == "contradiction",
                    is_update=verdict == "update",
                    explanation=parsed.get("explanation", ""),
                )

        except Exception as e:
            logger.warning("conflict_check_failed", error=str(e))

        return ConflictResult(
            is_conflict=False,
            is_update=False,
            explanation="Could not determine",
        )


memory_conflict = MemoryConflictService()
