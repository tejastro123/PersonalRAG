import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.conversation import Conversation, Message, MessageRole
from src.models.memory import Memory, MemoryType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)


@dataclass
class SessionSummary:
    conversation_id: uuid.UUID
    title: str
    summary: str
    key_topics: list[str]
    action_items: list[str]
    timestamp: str


@dataclass
class LongTermContext:
    recent_summaries: list[SessionSummary]
    persistent_themes: list[str]
    user_goals: list[str]
    open_questions: list[str]
    context_text: str


class LongTermReasoner:
    SUMMARIZATION_PROMPT = """Summarize the following conversation, extracting key information for long-term context.

## Rules
1. Identify main topics discussed
2. Extract any decisions made or conclusions reached
3. Note action items or follow-ups
4. Capture questions that remain unanswered
5. Keep it concise (under 200 words)
6. Output ONLY a JSON object

## Output Format
{{
  "summary": "Brief summary",
  "key_topics": ["topic1", "topic2"],
  "action_items": ["action1"],
  "open_questions": ["question1"],
  "goals_mentioned": ["goal1"]
}}"""

    async def summarize_conversation(
        self, db: AsyncSession, conversation_id: uuid.UUID
    ) -> SessionSummary | None:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()

        if not conversation or not conversation.messages:
            return None

        messages_text = "\n".join(
            f"{msg.role.value}: {msg.content}"
            for msg in conversation.messages[-20:]
        )

        try:
            response = await llm_service.generate(
                system_prompt=self.SUMMARIZATION_PROMPT,
                messages=[{"role": "user", "content": messages_text}],
                temperature=0.2,
            )

            parsed = self._parse_summary(response)

            return SessionSummary(
                conversation_id=conversation_id,
                title=conversation.title,
                summary=parsed.get("summary", ""),
                key_topics=parsed.get("key_topics", []),
                action_items=parsed.get("action_items", []),
                timestamp=conversation.updated_at.isoformat() if conversation.updated_at else datetime.utcnow().isoformat(),
            )

        except Exception as e:
            logger.warning("conversation_summarization_failed", error=str(e))
            return None

    async def build_long_term_context(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> LongTermContext:
        recent_conversations = await db.execute(
            select(Conversation)
            .where(
                Conversation.workspace_id == workspace_id,
                Conversation.user_id == user_id,
            )
            .order_by(Conversation.updated_at.desc())
            .limit(10)
        )
        conversations = recent_conversations.scalars().all()

        summaries = []
        for conv in conversations[:3]:
            summary = await self.summarize_conversation(db, conv.id)
            if summary:
                summaries.append(summary)

        memories = await db.execute(
            select(Memory)
            .where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.is_active == True,
            )
            .order_by(Memory.importance.desc())
            .limit(20)
        )
        memory_list = memories.scalars().all()

        all_topics = []
        all_goals = []
        all_questions = []
        all_actions = []

        for s in summaries:
            all_topics.extend(s.key_topics)
            all_questions.extend(s.open_questions)
            all_actions.extend(s.action_items)

        for m in memory_list:
            if m.memory_type == MemoryType.TASK:
                all_actions.append(m.content)
            elif m.memory_type == MemoryType.SEMANTIC:
                all_goals.append(m.content)

        persistent_themes = self._extract_themes(all_topics)

        context_text = self._build_context_text(summaries, persistent_themes, all_goals, all_questions)

        return LongTermContext(
            recent_summaries=summaries,
            persistent_themes=persistent_themes,
            user_goals=all_goals[:10],
            open_questions=all_questions[:10],
            context_text=context_text,
        )

    def _parse_summary(self, response: str) -> dict:
        import json
        import re

        json_match = re.search(r'\{.*?\}', response, re.DOTALL)
        if not json_match:
            return {}

        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            return {}

    def _extract_themes(self, topics: list[str]) -> list[str]:
        if not topics:
            return []

        from collections import Counter
        counter = Counter(t.lower() for t in topics)
        return [item for item, count in counter.most_common(5) if count >= 1]

    def _build_context_text(
        self,
        summaries: list[SessionSummary],
        themes: list[str],
        goals: list[str],
        questions: list[str],
    ) -> str:
        parts = []

        if themes:
            parts.append(f"Recurring Themes: {', '.join(themes)}")

        if goals:
            parts.append(f"Known Goals: {'; '.join(goals[:5])}")

        if questions:
            parts.append(f"Open Questions: {'; '.join(questions[:5])}")

        if summaries:
            parts.append(f"Recent Activity: {summaries[0].summary}")

        return "\n".join(parts)


long_term_reasoner = LongTermReasoner()
