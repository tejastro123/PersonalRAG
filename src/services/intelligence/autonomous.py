import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.agent import AgentTask, AgentTaskStatus
from src.models.memory import Memory, MemoryType
from src.services.agent import agent_executor, planner
from src.services.agent.task import task_service

logger = structlog.get_logger(__name__)


@dataclass
class AutonomousTask:
    task_type: str
    description: str
    trigger: str
    priority: str


class AutonomousTaskRunner:
    AUTONOMOUS_TRIGGERS = [
        "daily_summary",
        "memory_cleanup",
        "knowledge_graph_update",
        "document_index_check",
        "integration_sync_check",
    ]

    async def run_autonomous_tasks(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[dict]:
        results = []

        tasks_to_run = await self._identify_tasks(db, workspace_id, user_id)

        for task in tasks_to_run:
            try:
                result = await self._execute_autonomous_task(db, workspace_id, user_id, task)
                results.append(result)
            except Exception as e:
                logger.error("autonomous_task_failed", task=task.task_type, error=str(e))
                results.append({
                    "task_type": task.task_type,
                    "success": False,
                    "error": str(e),
                })

        return results

    async def _identify_tasks(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[AutonomousTask]:
        tasks = []

        last_cleanup = await db.execute(
            select(Memory)
            .where(
                Memory.workspace_id == workspace_id,
                Memory.user_id == user_id,
                Memory.source == "autonomous_cleanup",
            )
            .order_by(Memory.created_at.desc())
            .limit(1)
        )
        last_cleanup_mem = last_cleanup.scalar_one_or_none()

        if not last_cleanup_mem or (
            last_cleanup_mem.created_at and
            (datetime.utcnow() - last_cleanup_mem.created_at.replace(tzinfo=None)).total_seconds() > 86400
        ):
            tasks.append(AutonomousTask(
                task_type="memory_cleanup",
                description="Clean up expired and stale memories",
                trigger="daily_schedule",
                priority="low",
            ))

        stale_tasks = await db.execute(
            select(AgentTask)
            .where(
                AgentTask.workspace_id == workspace_id,
                AgentTask.user_id == user_id,
                AgentTask.status == AgentTaskStatus.PENDING,
                AgentTask.created_at < datetime.utcnow() - timedelta(days=7),
            )
        )
        if stale_tasks.scalars().first():
            tasks.append(AutonomousTask(
                task_type="stale_task_review",
                description="Review and update stale pending tasks",
                trigger="stale_detection",
                priority="medium",
            ))

        return tasks

    async def _execute_autonomous_task(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, task: AutonomousTask
    ) -> dict:
        if task.task_type == "memory_cleanup":
            from src.services.memory import memory_service
            result = await memory_service.cleanup_expired(db, workspace_id, user_id)

            cleanup_memory = Memory(
                workspace_id=workspace_id,
                user_id=user_id,
                memory_type=MemoryType.PROCEDURAL,
                content=f"Autonomous cleanup: expired={result['expired']}, deactivated={result['deactivated']}",
                source="autonomous_cleanup",
                importance=0.2,
            )
            db.add(cleanup_memory)
            await db.flush()

            return {"task_type": task.task_type, "success": True, "result": result}

        elif task.task_type == "stale_task_review":
            stale_tasks = await db.execute(
                select(AgentTask)
                .where(
                    AgentTask.workspace_id == workspace_id,
                    AgentTask.user_id == user_id,
                    AgentTask.status == AgentTaskStatus.PENDING,
                    AgentTask.created_at < datetime.utcnow() - timedelta(days=7),
                )
            )
            stale_list = stale_tasks.scalars().all()

            return {
                "task_type": task.task_type,
                "success": True,
                "stale_tasks_found": len(stale_list),
            }

        return {"task_type": task.task_type, "success": False, "error": "Unknown task type"}


autonomous_runner = AutonomousTaskRunner()
