import json
import uuid
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.agent import AgentTask, AgentTaskStatus
from src.services.agent.planner import Plan

logger = structlog.get_logger(__name__)


class TaskService:
    async def create_task(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        title: str,
        plan: Plan | None = None,
    ) -> uuid.UUID:
        task = AgentTask(
            workspace_id=workspace_id,
            user_id=user_id,
            title=title,
            status=AgentTaskStatus.PENDING,
            plan_json={
                "reasoning": plan.reasoning if plan else "",
                "steps": [
                    {
                        "step_number": s.step_number,
                        "tool": s.tool,
                        "params": s.params,
                        "description": s.description,
                    }
                    for s in (plan.steps if plan else [])
                ],
            },
        )
        db.add(task)
        await db.flush()

        logger.info("task_created", task_id=str(task.id), title=title)
        return task.id

    async def update_status(
        self,
        db: AsyncSession,
        task_id: uuid.UUID,
        status: str,
        current_step: int | None = None,
        result: dict | None = None,
    ):
        result_query = await db.execute(
            select(AgentTask).where(AgentTask.id == task_id)
        )
        task = result_query.scalar_one_or_none()

        if not task:
            return

        task.status = AgentTaskStatus(status)
        task.updated_at = datetime.utcnow()

        if current_step is not None:
            task.current_step = current_step

        if result:
            task.result_json = result

        if status == AgentTaskStatus.COMPLETED.value:
            task.completed_at = datetime.utcnow()

        await db.flush()

    async def get_task(
        self, db: AsyncSession, task_id: uuid.UUID, user_id: uuid.UUID
    ) -> AgentTask | None:
        result = await db.execute(
            select(AgentTask).where(
                AgentTask.id == task_id,
                AgentTask.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_tasks(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        status: str | None = None,
        limit: int = 20,
    ) -> list[AgentTask]:
        query = (
            select(AgentTask)
            .where(
                AgentTask.workspace_id == workspace_id,
                AgentTask.user_id == user_id,
            )
            .order_by(AgentTask.created_at.desc())
            .limit(limit)
        )

        if status:
            query = query.where(AgentTask.status == status)

        result = await db.execute(query)
        return list(result.scalars().all())

    async def approve_step(
        self,
        db: AsyncSession,
        task_id: uuid.UUID,
        user_id: uuid.UUID,
        step_number: int,
    ) -> bool:
        result = await db.execute(
            select(AgentTask).where(
                AgentTask.id == task_id,
                AgentTask.user_id == user_id,
            )
        )
        task = result.scalar_one_or_none()

        if not task or task.status != AgentTaskStatus.AWAITING_APPROVAL:
            return False

        task.status = AgentTaskStatus.RUNNING
        task.updated_at = datetime.utcnow()
        await db.flush()

        logger.info("task_approved", task_id=str(task_id), step=step_number)
        return True

    async def cancel_task(
        self,
        db: AsyncSession,
        task_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        result = await db.execute(
            select(AgentTask).where(
                AgentTask.id == task_id,
                AgentTask.user_id == user_id,
            )
        )
        task = result.scalar_one_or_none()

        if not task:
            return False

        task.status = AgentTaskStatus.CANCELLED
        task.updated_at = datetime.utcnow()
        await db.flush()

        return True


task_service = TaskService()
