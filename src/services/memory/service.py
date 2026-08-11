import uuid
from datetime import datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.memory import Memory, MemoryType
from src.services.memory.consolidation import memory_consolidation
from src.services.memory.conflict import memory_conflict
from src.services.memory.expiration import memory_expiration
from src.services.memory.extraction import ExtractedMemory, memory_extraction

logger = structlog.get_logger(__name__)


class MemoryService:
    async def store(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        memory_type: MemoryType,
        content: str,
        importance: float = 0.5,
        source: str | None = None,
        metadata: dict | None = None,
        expires_at: datetime | None = None,
        check_conflicts: bool = True,
    ) -> tuple[Memory, list]:
        memory = Memory(
            workspace_id=workspace_id,
            user_id=user_id,
            memory_type=memory_type,
            content=content,
            importance=importance,
            source=source,
            metadata_=metadata or {},
            expires_at=expires_at,
        )
        db.add(memory)
        await db.flush()

        conflicts = []
        if check_conflicts:
            conflicts = await memory_conflict.check_memory_against_existing(
                db, workspace_id, user_id, memory
            )

        logger.info(
            "memory_stored",
            memory_id=str(memory.id),
            memory_type=memory_type.value,
            conflicts_found=len(conflicts),
        )
        return memory, conflicts

    async def store_extracted(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        extracted: ExtractedMemory,
        source: str = "conversation",
    ) -> Memory:
        memory = Memory(
            workspace_id=workspace_id,
            user_id=user_id,
            memory_type=extracted.memory_type,
            content=extracted.content,
            importance=extracted.importance,
            source=source,
        )
        db.add(memory)
        await db.flush()

        logger.info(
            "extracted_memory_stored",
            memory_id=str(memory.id),
            type=extracted.memory_type.value,
        )
        return memory

    async def extract_and_store(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        user_message: str,
        assistant_message: str | None = None,
    ) -> list[Memory]:
        extracted = await memory_extraction.extract_from_message(
            user_message, assistant_message
        )

        stored = []
        for ext in extracted:
            memory = await self.store_extracted(db, workspace_id, user_id, ext)
            stored.append(memory)

        return stored

    async def retrieve(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        memory_type: MemoryType | None = None,
        limit: int = 20,
    ) -> list[Memory]:
        query = (
            select(Memory)
            .where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.is_active == True,
            )
            .order_by(Memory.importance.desc(), Memory.created_at.desc())
            .limit(limit)
        )

        if memory_type:
            query = query.where(Memory.memory_type == memory_type)

        result = await db.execute(query)
        memories = list(result.scalars().all())

        now = datetime.utcnow()
        return [m for m in memories if m.expires_at is None or m.expires_at > now]

    async def retrieve_relevant(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        context: str,
        limit: int = 5,
    ) -> list[Memory]:
        all_memories = await self.retrieve(db, workspace_id, user_id, limit=50)

        if not all_memories:
            return []

        context_words = set(context.lower().split())

        scored = []
        for memory in all_memories:
            memory_words = set(memory.content.lower().split())
            overlap = len(context_words & memory_words)
            score = overlap * memory.importance
            scored.append((score, memory))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [m for _, m in scored[:limit] if _ > 0]

    async def update_memory(
        self,
        db: AsyncSession,
        memory_id: uuid.UUID,
        user_id: uuid.UUID,
        content: str | None = None,
        importance: float | None = None,
        is_active: bool | None = None,
    ) -> Memory | None:
        result = await db.execute(
            select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
        )
        memory = result.scalar_one_or_none()

        if not memory:
            return None

        if content is not None:
            memory.content = content
        if importance is not None:
            memory.importance = importance
        if is_active is not None:
            memory.is_active = is_active

        await db.flush()
        return memory

    async def deactivate(self, db: AsyncSession, memory_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        result = await db.execute(
            select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
        )
        memory = result.scalar_one_or_none()
        if memory:
            memory.is_active = False
            await db.flush()
            return True
        return False

    async def get_preferences(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[Memory]:
        return await self.retrieve(
            db, workspace_id, user_id, memory_type=MemoryType.PREFERENCE
        )

    async def consolidate_memories(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        memory_type: MemoryType | None = None,
    ) -> dict:
        candidates = await memory_consolidation.find_consolidation_candidates(
            db, workspace_id, user_id, memory_type
        )

        total_consolidated = 0
        for candidate in candidates:
            result = await memory_consolidation.consolidate(
                db, workspace_id, user_id, candidate
            )
            total_consolidated += result.consolidated_count

        return {"consolidated": total_consolidated, "candidates_found": len(candidates)}

    async def cleanup_expired(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> dict:
        result = await memory_expiration.cleanup_expired(db, workspace_id, user_id)
        return {
            "expired": result.expired_count,
            "deactivated": result.deactivated_count,
            "archived": len(result.archived_ids),
        }

    async def check_conflicts(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        memory_type: MemoryType | None = None,
    ) -> list[dict]:
        return await memory_conflict.find_all_conflicts(
            db, workspace_id, user_id, memory_type
        )


memory_service = MemoryService()
