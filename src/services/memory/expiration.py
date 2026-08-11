import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.memory import Memory, MemoryType

logger = structlog.get_logger(__name__)


@dataclass
class ExpirationPolicy:
    memory_type: MemoryType
    ttl_days: int | None
    stale_threshold_days: int
    auto_deactivate: bool


DEFAULT_POLICIES: dict[MemoryType, ExpirationPolicy] = {
    MemoryType.EPISODIC: ExpirationPolicy(
        memory_type=MemoryType.EPISODIC,
        ttl_days=90,
        stale_threshold_days=30,
        auto_deactivate=True,
    ),
    MemoryType.SEMANTIC: ExpirationPolicy(
        memory_type=MemoryType.SEMANTIC,
        ttl_days=None,
        stale_threshold_days=365,
        auto_deactivate=False,
    ),
    MemoryType.PREFERENCE: ExpirationPolicy(
        memory_type=MemoryType.PREFERENCE,
        ttl_days=None,
        stale_threshold_days=180,
        auto_deactivate=False,
    ),
    MemoryType.PROCEDURAL: ExpirationPolicy(
        memory_type=MemoryType.PROCEDURAL,
        ttl_days=None,
        stale_threshold_days=365,
        auto_deactivate=False,
    ),
    MemoryType.TASK: ExpirationPolicy(
        memory_type=MemoryType.TASK,
        ttl_days=30,
        stale_threshold_days=14,
        auto_deactivate=True,
    ),
}


@dataclass
class CleanupResult:
    expired_count: int
    deactivated_count: int
    archived_ids: list[uuid.UUID]


class MemoryExpirationService:
    async def cleanup_expired(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        policies: dict[MemoryType, ExpirationPolicy] | None = None,
    ) -> CleanupResult:
        policies = policies or DEFAULT_POLICIES
        now = datetime.utcnow()

        expired_count = 0
        deactivated_count = 0
        archived_ids: list[uuid.UUID] = []

        for memory_type, policy in policies.items():
            if policy.ttl_days is not None:
                ttl_cutoff = now - timedelta(days=policy.ttl_days)

                result = await db.execute(
                    select(Memory).where(
                        Memory.workspace_id == workspace_id,
                        Memory.user_id == user_id,
                        Memory.memory_type == memory_type,
                        Memory.is_active == True,
                        Memory.created_at < ttl_cutoff,
                    )
                )
                expired_memories = result.scalars().all()

                for mem in expired_memories:
                    if policy.auto_deactivate:
                        mem.is_active = False
                        deactivated_count += 1
                    else:
                        archived_ids.append(mem.id)

                    expired_count += 1

            if policy.stale_threshold_days is not None:
                stale_cutoff = now - timedelta(days=policy.stale_threshold_days)

                result = await db.execute(
                    select(Memory).where(
                        Memory.workspace_id == workspace_id,
                        Memory.user_id == user_id,
                        Memory.memory_type == memory_type,
                        Memory.is_active == True,
                        Memory.updated_at < stale_cutoff,
                        Memory.importance < 0.3,
                    )
                )
                stale_memories = result.scalars().all()

                for mem in stale_memories:
                    if policy.auto_deactivate:
                        mem.is_active = False
                        deactivated_count += 1

        await db.flush()

        logger.info(
            "memory_cleanup_complete",
            expired=expired_count,
            deactivated=deactivated_count,
            archived=len(archived_ids),
        )

        return CleanupResult(
            expired_count=expired_count,
            deactivated_count=deactivated_count,
            archived_ids=archived_ids,
        )

    async def get_expiring_soon(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        within_days: int = 7,
    ) -> list[Memory]:
        policies = DEFAULT_POLICIES
        now = datetime.utcnow()
        expiring = []

        for memory_type, policy in policies.items():
            if policy.ttl_days is not None:
                warning_cutoff = now - timedelta(days=policy.ttl_days - within_days)
                hard_cutoff = now - timedelta(days=policy.ttl_days)

                result = await db.execute(
                    select(Memory).where(
                        Memory.workspace_id == workspace_id,
                        Memory.user_id == user_id,
                        Memory.memory_type == memory_type,
                        Memory.is_active == True,
                        Memory.created_at < warning_cutoff,
                        Memory.created_at > hard_cutoff,
                    )
                )
                expiring.extend(result.scalars().all())

        return expiring


memory_expiration = MemoryExpirationService()
