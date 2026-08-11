import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.conversation import Conversation, Message, MessageRole
from src.models.memory import Memory, MemoryType

logger = structlog.get_logger(__name__)


@dataclass
class WorkflowPattern:
    pattern_type: str
    description: str
    frequency: int
    confidence: float
    example: str
    suggested_automation: str | None = None


class WorkflowLearner:
    async def detect_patterns(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[WorkflowPattern]:
        patterns = []

        query_patterns = await self._detect_query_patterns(db, workspace_id, user_id)
        patterns.extend(query_patterns)

        action_patterns = await self._detect_action_patterns(db, workspace_id, user_id)
        patterns.extend(action_patterns)

        temporal_patterns = await self._detect_temporal_patterns(db, workspace_id, user_id)
        patterns.extend(temporal_patterns)

        return sorted(patterns, key=lambda p: p.confidence, reverse=True)

    async def _detect_query_patterns(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[WorkflowPattern]:
        conversations = await db.execute(
            select(Conversation)
            .where(
                Conversation.workspace_id == workspace_id,
                Conversation.user_id == user_id,
            )
            .order_by(Conversation.created_at.desc())
            .limit(50)
        )
        conv_list = conversations.scalars().all()

        query_counter = Counter()
        for conv in conv_list:
            for msg in conv.messages:
                if msg.role == MessageRole.USER:
                    words = msg.content.lower().split()
                    for word in words:
                        if len(word) > 4:
                            query_counter[word] += 1

        patterns = []
        for term, count in query_counter.most_common(5):
            if count >= 3:
                confidence = min(count / 10, 0.95)
                patterns.append(WorkflowPattern(
                    pattern_type="frequent_query",
                    description=f"User frequently asks about '{term}'",
                    frequency=count,
                    confidence=confidence,
                    example=f"Query containing '{term}'",
                    suggested_automation=f"Create a saved search or document about '{term}'",
                ))

        return patterns

    async def _detect_action_patterns(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[WorkflowPattern]:
        tasks = await db.execute(
            select(__import__('src.models.agent', fromlist=['AgentTask']).AgentTask)
            .where(
                __import__('src.models.agent', fromlist=['AgentTask']).AgentTask.workspace_id == workspace_id,
                __import__('src.models.agent', fromlist=['AgentTask']).AgentTask.user_id == user_id,
            )
        )
        task_list = tasks.scalars().all()

        title_words = Counter()
        for task in task_list:
            for word in task.title.lower().split():
                if len(word) > 3:
                    title_words[word] += 1

        patterns = []
        for term, count in title_words.most_common(3):
            if count >= 2:
                patterns.append(WorkflowPattern(
                    pattern_type="recurring_task",
                    description=f"User repeatedly creates tasks related to '{term}'",
                    frequency=count,
                    confidence=min(count / 5, 0.9),
                    example=f"Task: {term}",
                    suggested_automation=f"Create a template for '{term}' tasks",
                ))

        return patterns

    async def _detect_temporal_patterns(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[WorkflowPattern]:
        conversations = await db.execute(
            select(Conversation)
            .where(
                Conversation.workspace_id == workspace_id,
                Conversation.user_id == user_id,
            )
            .order_by(Conversation.created_at.desc())
            .limit(100)
        )
        conv_list = conversations.scalars().all()

        hour_counter = Counter()
        for conv in conv_list:
            if conv.created_at:
                hour_counter[conv.created_at.hour] += 1

        patterns = []
        for hour, count in hour_counter.most_common(3):
            if count >= 5:
                patterns.append(WorkflowPattern(
                    pattern_type="temporal",
                    description=f"User is most active around {hour}:00",
                    frequency=count,
                    confidence=min(count / 20, 0.85),
                    example=f"Activity at {hour}:00",
                    suggested_automation=f"Schedule proactive suggestions around {hour}:00",
                ))

        return patterns


workflow_learner = WorkflowLearner()
