import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.knowledge import Entity, Fact
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

CONTRADICTION_SYSTEM_PROMPT = """You are a fact verification assistant. Given two statements about the same entity, determine if they contradict each other.

Rules:
1. Return "contradiction" if the statements cannot both be true
2. return "consistent" if they can both be true
3. return "uncertain" if you cannot determine
4. Provide a brief explanation
5. Output ONLY a JSON object: {"verdict": "contradiction|consistent|uncertain", "explanation": "..."}"""


@dataclass
class ContradictionResult:
    is_contradiction: bool
    confidence: float
    explanation: str


class ContradictionDetector:
    async def check_facts(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        entity_id: uuid.UUID,
    ) -> list[dict]:
        result = await db.execute(
            select(Fact).where(
                Fact.workspace_id == workspace_id,
                Fact.entity_id == entity_id,
                Fact.is_active == True,
            )
        )
        facts = result.scalars().all()

        if len(facts) < 2:
            return []

        contradictions = []
        for i in range(len(facts)):
            for j in range(i + 1, len(facts)):
                check = await self._check_pair(facts[i].content, facts[j].content)
                if check.is_contradiction:
                    contradictions.append({
                        "fact_1": facts[i].content,
                        "fact_2": facts[j].content,
                        "confidence": check.confidence,
                        "explanation": check.explanation,
                    })

        return contradictions

    async def check_new_fact(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        entity_id: uuid.UUID,
        new_fact: str,
    ) -> ContradictionResult:
        result = await db.execute(
            select(Fact).where(
                Fact.workspace_id == workspace_id,
                Fact.entity_id == entity_id,
                Fact.is_active == True,
            )
        )
        existing_facts = result.scalars().all()

        if not existing_facts:
            return ContradictionResult(
                is_contradiction=False,
                confidence=1.0,
                explanation="No existing facts to compare against",
            )

        for fact in existing_facts:
            check = await self._check_pair(fact.content, new_fact)
            if check.is_contradiction:
                return check

        return ContradictionResult(
            is_contradiction=False,
            confidence=0.9,
            explanation="No contradictions found with existing facts",
        )

    async def _check_pair(self, fact_1: str, fact_2: str) -> ContradictionResult:
        try:
            response = await llm_service.generate(
                system_prompt=CONTRADICTION_SYSTEM_PROMPT,
                messages=[{
                    "role": "user",
                    "content": f"Statement 1: {fact_1}\n\nStatement 2: {fact_2}"
                }],
                temperature=0.1,
            )

            import json
            import re
            json_match = re.search(r'\{.*?\}', response, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                verdict = parsed.get("verdict", "uncertain")
                return ContradictionResult(
                    is_contradiction=verdict == "contradiction",
                    confidence=0.9 if verdict != "uncertain" else 0.5,
                    explanation=parsed.get("explanation", ""),
                )

        except Exception as e:
            logger.warning("contradiction_check_failed", error=str(e))

        return ContradictionResult(
            is_contradiction=False,
            confidence=0.0,
            explanation="Could not determine",
        )


contradiction_detector = ContradictionDetector()
