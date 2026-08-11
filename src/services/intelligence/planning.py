import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.agent import AgentTask, AgentTaskStatus
from src.models.memory import Memory, MemoryType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

PLANNING_SYSTEM_PROMPT = """You are a personal planning assistant. Given the user's goals, current tasks, and context, create an actionable plan.

## Rules
1. Break goals into concrete, achievable steps
2. Consider dependencies between steps
3. Estimate time/effort for each step
4. Prioritize based on urgency and importance
5. Be realistic about what can be accomplished
6. Output ONLY a JSON object

## Output Format
{{
  "plan_name": "Plan title",
  "reasoning": "Why this approach",
  "steps": [
    {{
      "step_number": 1,
      "title": "Step title",
      "description": "What to do",
      "estimated_effort": "low/medium/high",
      "priority": "low/medium/high",
      "depends_on": [],
      "due_offset_days": 0
    }}
  ]
}}"""


@dataclass
class PlannedStep:
    step_number: int
    title: str
    description: str
    estimated_effort: str
    priority: str
    depends_on: list[int] = field(default_factory=list)
    due_offset_days: int = 0


@dataclass
class Plan:
    plan_name: str
    reasoning: str
    steps: list[PlannedStep]
    created_at: str = ""

    def to_dict(self) -> dict:
        return {
            "plan_name": self.plan_name,
            "reasoning": self.reasoning,
            "steps": [
                {
                    "step_number": s.step_number,
                    "title": s.title,
                    "description": s.description,
                    "estimated_effort": s.estimated_effort,
                    "priority": s.priority,
                    "depends_on": s.depends_on,
                    "due_offset_days": s.due_offset_days,
                }
                for s in self.steps
            ],
        }


class PlanningService:
    async def create_plan(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        goal: str,
        constraints: dict | None = None,
    ) -> Plan:
        context = await self._gather_context(db, workspace_id, user_id)

        prompt = f"Goal: {goal}\n\n"
        if constraints:
            prompt += f"Constraints: {constraints}\n\n"
        prompt += f"Current Context:\n{context}"

        try:
            response = await llm_service.generate(
                system_prompt=PLANNING_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )

            return self._parse_plan(response, goal)

        except Exception as e:
            logger.error("plan_creation_failed", error=str(e))
            return Plan(
                plan_name=f"Plan for: {goal}",
                reasoning="Failed to generate plan",
                steps=[PlannedStep(
                    step_number=1,
                    title="Review goal",
                    description=goal,
                    estimated_effort="low",
                    priority="medium",
                )],
            )

    async def _gather_context(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> str:
        parts = []

        memories = await db.execute(
            select(Memory)
            .where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.is_active == True,
            )
            .order_by(Memory.importance.desc())
            .limit(10)
        )
        memory_list = memories.scalars().all()
        if memory_list:
            parts.append("Key Facts:")
            for m in memory_list:
                parts.append(f"- {m.content}")

        tasks = await db.execute(
            select(AgentTask)
            .where(
                AgentTask.workspace_id == workspace_id,
                AgentTask.user_id == user_id,
                AgentTask.status.in_([AgentTaskStatus.PENDING, AgentTaskStatus.RUNNING]),
            )
        )
        task_list = tasks.scalars().all()
        if task_list:
            parts.append("\nCurrent Tasks:")
            for t in task_list:
                parts.append(f"- {t.title} ({t.status.value})")

        return "\n".join(parts)

    def _parse_plan(self, response: str, fallback_goal: str) -> Plan:
        import json
        import re

        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if not json_match:
            return Plan(
                plan_name=f"Plan for: {fallback_goal}",
                reasoning="Could not parse plan",
                steps=[],
            )

        try:
            parsed = json.loads(json_match.group())
        except json.JSONDecodeError:
            return Plan(
                plan_name=f"Plan for: {fallback_goal}",
                reasoning="Could not parse plan",
                steps=[],
            )

        steps = [
            PlannedStep(
                step_number=s.get("step_number", i + 1),
                title=s.get("title", f"Step {i+1}"),
                description=s.get("description", ""),
                estimated_effort=s.get("estimated_effort", "medium"),
                priority=s.get("priority", "medium"),
                depends_on=s.get("depends_on", []),
                due_offset_days=s.get("due_offset_days", 0),
            )
            for i, s in enumerate(parsed.get("steps", []))
        ]

        return Plan(
            plan_name=parsed.get("plan_name", f"Plan for: {fallback_goal}"),
            reasoning=parsed.get("reasoning", ""),
            steps=steps,
            created_at=datetime.utcnow().isoformat(),
        )


planning_service = PlanningService()
