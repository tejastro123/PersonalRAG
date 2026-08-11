import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.agent.planner import Plan, PlanStep, planner
from src.services.agent.task import task_service
from src.services.agent.tools import PermissionLevel, tool_registry

logger = structlog.get_logger(__name__)


@dataclass
class StepResult:
    step_number: int
    tool: str
    params: dict
    result: Any
    success: bool
    error: str | None = None
    latency_ms: float = 0.0


@dataclass
class ExecutionResult:
    task_id: uuid.UUID
    success: bool
    steps_completed: int
    total_steps: int
    step_results: list[StepResult]
    final_output: str
    total_latency_ms: float
    requires_approval: bool = False
    approval_step: int | None = None


class AgentExecutor:
    async def execute_plan(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        plan: Plan,
        task_id: uuid.UUID | None = None,
    ) -> ExecutionResult:
        start_time = time.monotonic()

        if task_id is None:
            task_id = await task_service.create_task(
                db, workspace_id, user_id,
                title=f"Agent task: {plan.reasoning[:50]}",
                plan=plan,
            )

        step_results: list[StepResult] = []
        context: dict = {}

        for step in plan.steps:
            if step.depends_on:
                for dep in step.depends_on:
                    dep_result = next(
                        (r for r in step_results if r.step_number == dep), None
                    )
                    if dep_result and dep_result.success:
                        context[f"step_{dep}_result"] = dep_result.result

            step_result = await self._execute_step(step, context)
            step_results.append(step_result)

            if not step_result.success:
                logger.warning(
                    "step_failed",
                    step=step.step_number,
                    tool=step.tool,
                    error=step_result.error,
                )

            if self._needs_approval(step):
                await task_service.update_status(
                    db, task_id, "awaiting_approval",
                    current_step=step.step_number,
                )
                return ExecutionResult(
                    task_id=task_id,
                    success=False,
                    steps_completed=len(step_results),
                    total_steps=len(plan.steps),
                    step_results=step_results,
                    final_output="Awaiting user approval",
                    total_latency_ms=(time.monotonic() - start_time) * 1000,
                    requires_approval=True,
                    approval_step=step.step_number,
                )

        final_output = self._synthesize_output(step_results)

        await task_service.update_status(db, task_id, "completed")

        return ExecutionResult(
            task_id=task_id,
            success=True,
            steps_completed=len(step_results),
            total_steps=len(plan.steps),
            step_results=step_results,
            final_output=final_output,
            total_latency_ms=(time.monotonic() - start_time) * 1000,
        )

    async def _execute_step(self, step: PlanStep, context: dict) -> StepResult:
        start = time.monotonic()

        try:
            params = self._resolve_params(step.params, context)
            result = await tool_registry.execute(step.tool, **params)

            return StepResult(
                step_number=step.step_number,
                tool=step.tool,
                params=params,
                result=result,
                success=True,
                latency_ms=(time.monotonic() - start) * 1000,
            )

        except PermissionError as e:
            return StepResult(
                step_number=step.step_number,
                tool=step.tool,
                params=step.params,
                result=None,
                success=False,
                error=f"Permission denied: {str(e)}",
                latency_ms=(time.monotonic() - start) * 1000,
            )

        except Exception as e:
            return StepResult(
                step_number=step.step_number,
                tool=step.tool,
                params=step.params,
                result=None,
                success=False,
                error=str(e),
                latency_ms=(time.monotonic() - start) * 1000,
            )

    def _resolve_params(self, params: dict, context: dict) -> dict:
        resolved = {}
        for key, value in params.items():
            if isinstance(value, str) and value.startswith("$"):
                ref_key = value[1:]
                resolved[key] = context.get(ref_key, value)
            else:
                resolved[key] = value
        return resolved

    def _needs_approval(self, step: PlanStep) -> bool:
        tool = tool_registry.get(step.tool)
        if tool and tool.permission_level == PermissionLevel.APPROVAL_REQUIRED:
            return True
        return False

    def _synthesize_output(self, step_results: list[StepResult]) -> str:
        outputs = []
        for sr in step_results:
            if sr.success and sr.result:
                outputs.append(f"Step {sr.step_number} ({sr.tool}): {sr.result}")

        if not outputs:
            return "Task completed with no output."

        return "\n".join(outputs)


agent_executor = AgentExecutor()
