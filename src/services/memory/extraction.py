import uuid
from dataclasses import dataclass
from typing import Any

import structlog

from src.models.memory import MemoryType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

EXTRACTION_SYSTEM_PROMPT = """You are a memory extraction assistant. Given a conversation turn, extract any information worth remembering about the user.

## Memory Types
- episodic: Events, experiences, things that happened ("User had a meeting with John yesterday")
- semantic: Facts, knowledge about the user ("User knows Python and FastAPI")
- preference: User preferences and likes ("User prefers concise responses")
- procedural: How the user works ("User always reviews PRs before merging")
- task: Current tasks and todos ("User needs to finish the report by Friday")

## Rules
1. Only extract information explicitly stated or strongly implied
2. Do NOT extract trivial or temporary information
3. Each memory should be a single, clear statement
4. If nothing is worth remembering, return an empty list
5. Output ONLY a JSON array, nothing else

## Output Format
[
  {"type": "memory_type", "content": "memory text", "importance": 0.5}
]

Importance scale: 0.0 (trivial) to 1.0 (critical)"""


@dataclass
class ExtractedMemory:
    memory_type: MemoryType
    content: str
    importance: float


class MemoryExtractionService:
    async def extract_from_message(
        self,
        user_message: str,
        assistant_message: str | None = None,
        conversation_context: str | None = None,
    ) -> list[ExtractedMemory]:
        text = f"User: {user_message}"
        if assistant_message:
            text += f"\nAssistant: {assistant_message}"
        if conversation_context:
            text += f"\n\nContext:\n{conversation_context}"

        try:
            response = await llm_service.generate(
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": text}],
                temperature=0.2,
            )

            return self._parse_response(response)

        except Exception as e:
            logger.warning("memory_extraction_failed", error=str(e))
            return []

    async def extract_from_conversation(
        self,
        messages: list[dict],
    ) -> list[ExtractedMemory]:
        if len(messages) < 2:
            return []

        conversation_text = "\n\n".join(
            f"{msg.get('role', 'unknown').capitalize()}: {msg.get('content', '')}"
            for msg in messages[-10:]
        )

        try:
            response = await llm_service.generate(
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": conversation_text}],
                temperature=0.2,
            )

            return self._parse_response(response)

        except Exception as e:
            logger.warning("conversation_memory_extraction_failed", error=str(e))
            return []

    def _parse_response(self, response: str) -> list[ExtractedMemory]:
        import json
        import re

        json_match = re.search(r'\[.*?\]', response, re.DOTALL)
        if not json_match:
            return []

        try:
            items = json.loads(json_match.group())
        except json.JSONDecodeError:
            return []

        memories = []
        for item in items:
            if not isinstance(item, dict):
                continue

            content = item.get("content", "").strip()
            if not content:
                continue

            memory_type = self._resolve_type(item.get("type", "semantic"))
            importance = float(item.get("importance", 0.5))
            importance = max(0.0, min(1.0, importance))

            memories.append(ExtractedMemory(
                memory_type=memory_type,
                content=content,
                importance=importance,
            ))

        return memories

    def _resolve_type(self, type_str: str) -> MemoryType:
        type_map = {t.value: t for t in MemoryType}
        return type_map.get(type_str.lower(), MemoryType.SEMANTIC)


memory_extraction = MemoryExtractionService()
