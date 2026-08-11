import json
import uuid
from dataclasses import dataclass, field
from typing import Any

import structlog

from src.services.agent.tools import tool_registry
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

PLANNER_SYSTEM_PROMPT = """You are an AI planning assistant. Given a user request, create a step-by-step plan to accomplish it using the available tools.

## Rules
1. Break complex tasks into 2-5 clear steps
2. Each step should use exactly one tool
3. Steps should be ordered logically (dependencies first)
4. If the task is simple, use a single step
5. Consider what information is needed before taking actions
6. Output ONLY a JSON object, nothing else

## Output Format
{{
  "reasoning": "Brief explanation of the approach",
  "steps": [
    {{
      "step_number": 1,
      "tool": "tool_name",
      "params": {{"param1": "value1"}},
      "description": "What this step does",
      "depends_on": []
    }}
  ]
}}

## Available Tools
{tools}"""


@dataclass
class PlanStep:
    step_number: int
    tool: str
    params: dict
    description: str
    depends_on: list[int] = field(default_factory=list)
    result: Any = None
    status: str = "pending"


@dataclass
class Plan:
    reasoning: str
    steps: list[PlanStep]
    requires_approval: bool = False


class Planner:
    async def create_plan(self, user_request: str, context: dict | None = None) -> Plan:
        tools_description = self._format_tools_for_prompt()

        context_str = ""
        if context:
            context_str = f"\n## Context\n{json.dumps(context, indent=2)}\n"

        prompt = PLANNER_SYSTEM_PROMPT.format(tools=tools_description) + context_str

        try:
            response = await llm_service.generate(
                system_prompt=prompt,
                messages=[{"role": "user", "content": user_request}],
                temperature=0.2,
            )

            parsed = self._parse_response(response)

            steps = [
                PlanStep(
                    step_number=s.get("step_number", i + 1),
                    tool=s["tool"],
                    params=s.get("params", {}),
                    description=s.get("description", ""),
                    depends_on=s.get("depends_on", []),
                )
                for i, s in enumerate(parsed.get("steps", []))
            ]

            requires_approval = any(
                self._step_requires_approval(step) for step in steps
            )

            plan = Plan(
                reasoning=parsed.get("reasoning", ""),
                steps=steps,
                requires_approval=requires_approval,
            )

            logger.info(
                "plan_created",
                steps_count=len(steps),
                requires_approval=requires_approval,
            )

            return plan

        except Exception as e:
            logger.error("planning_failed", error=str(e))
            return Plan(
                reasoning=f"Failed to create plan: {str(e)}",
                steps=[PlanStep(
                    step_number=1,
                    tool="search_knowledge",
                    params={"query": user_request},
                    description="Fallback: search knowledge base",
                )],
            )

    def _format_tools_for_prompt(self) -> str:
        tools = tool_registry.list_tools()
        lines = []
        for tool in tools:
            params_str = ", ".join(
                f"{p.name}: {p.type}" for p in tool.parameters
            )
            lines.append(f"- {tool.name}({params_str}): {tool.description}")
        return "\n".join(lines)

    def _parse_response(self, response: str) -> dict:
        import re

        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        logger.warning("failed_to_parse_plan_response")
        return {"reasoning": "", "steps": []}

    def _step_requires_approval(self, step: PlanStep) -> bool:
        tool = tool_registry.get(step.tool)
        if tool and tool.permission_level.value == "approval_required":
            return True
        return False


planner = Planner()
