import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.memory import Memory, MemoryType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

PROACTIVE_SYSTEM_PROMPT = """You are a proactive assistant. Given the user's recent activity, memories, and context, suggest helpful actions or information.

## Rules
1. Only suggest if there is genuinely useful information or an actionable insight
2. Be specific and actionable
3. Do not be annoying - skip if nothing useful to suggest
4. Consider time sensitivity (deadlines, upcoming events)
5. Output ONLY a JSON object

## Output Format
{{
  "should_suggest": true/false,
  "suggestion": "The suggestion text",
  "reasoning": "Why this is relevant now",
  "priority": "low/medium/high",
  "action_type": "inform/remind/prepare/act"
}}"""


@dataclass
class ProactiveSuggestion:
    should_suggest: bool
    suggestion: str
    reasoning: str
    priority: str
    action_type: str
    trigger: str


class ProactiveEngine:
    async def generate_suggestions(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        recent_activity: list[dict] | None = None,
    ) -> list[ProactiveSuggestion]:
        memories = await self._get_recent_memories(db, workspace_id, user_id)
        tasks = await self._get_pending_tasks(db, workspace_id, user_id)
        upcoming = await self._get_upcoming_events(db, workspace_id, user_id)

        if not memories and not tasks and not upcoming:
            return []

        context = self._build_context(memories, tasks, upcoming, recent_activity)

        try:
            response = await llm_service.generate(
                system_prompt=PROACTIVE_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": context}],
                temperature=0.3,
            )

            return self._parse_suggestions(response)

        except Exception as e:
            logger.warning("proactive_suggestion_failed", error=str(e))
            return []

    async def _get_recent_memories(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, limit: int = 10
    ) -> list[Memory]:
        result = await db.execute(
            select(Memory)
            .where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.is_active == True,
            )
            .order_by(Memory.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def _get_pending_tasks(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[dict]:
        from src.models.agent import AgentTask, AgentTaskStatus

        result = await db.execute(
            select(AgentTask)
            .where(
                AgentTask.workspace_id == workspace_id,
                AgentTask.user_id == user_id,
                AgentTask.status.in_([AgentTaskStatus.PENDING, AgentTaskStatus.RUNNING]),
            )
        )
        return [
            {"title": t.title, "status": t.status.value}
            for t in result.scalars().all()
        ]

    async def _get_upcoming_events(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[dict]:
        from src.models.integration import SyncedItem

        now = datetime.utcnow()
        later = now + timedelta(days=7)

        result = await db.execute(
            select(SyncedItem)
            .where(
                SyncedItem.item_type == "calendar_event",
                SyncedItem.synced_at >= now,
            )
            .limit(10)
        )
        return [
            {"title": item.title, "metadata": item.metadata_}
            for item in result.scalars().all()
        ]

    def _build_context(
        self,
        memories: list[Memory],
        tasks: list[dict],
        upcoming: list[dict],
        recent_activity: list[dict] | None,
    ) -> str:
        parts = []

        if memories:
            parts.append("Recent Memories:")
            for m in memories[:5]:
                parts.append(f"- [{m.memory_type.value}] {m.content}")

        if tasks:
            parts.append("\nPending Tasks:")
            for t in tasks:
                parts.append(f"- {t['title']} ({t['status']})")

        if upcoming:
            parts.append("\nUpcoming Events:")
            for e in upcoming:
                parts.append(f"- {e['title']}")

        if recent_activity:
            parts.append("\nRecent Activity:")
            for a in recent_activity[-5:]:
                parts.append(f"- {a.get('description', 'Unknown activity')}")

        return "\n".join(parts)

    def _parse_suggestions(self, response: str) -> list[ProactiveSuggestion]:
        import json
        import re

        json_match = re.search(r'\{.*?\}', response, re.DOTALL)
        if not json_match:
            return []

        try:
            parsed = json.loads(json_match.group())
        except json.JSONDecodeError:
            return []

        if not parsed.get("should_suggest", False):
            return []

        return [ProactiveSuggestion(
            should_suggest=True,
            suggestion=parsed.get("suggestion", ""),
            reasoning=parsed.get("reasoning", ""),
            priority=parsed.get("priority", "low"),
            action_type=parsed.get("action_type", "inform"),
            trigger="proactive_engine",
        )]


proactive_engine = ProactiveEngine()
