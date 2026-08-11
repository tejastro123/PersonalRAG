import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.models.user import WorkspaceMember
from src.services.agent import planner, agent_executor, task_service, tool_registry
from src.services.agent.tool_handlers import bind_all_tools

router = APIRouter()


class AgentRequest(BaseModel):
    message: str = Field(..., min_length=1)
    workspace_id: uuid.UUID
    task_id: uuid.UUID | None = None


class AgentResponse(BaseModel):
    task_id: uuid.UUID
    success: bool
    output: str
    steps_completed: int
    total_steps: int
    requires_approval: bool = False


class ApprovalRequest(BaseModel):
    task_id: uuid.UUID
    step_number: int


@router.post("/run", response_model=AgentResponse)
async def run_agent(
    data: AgentRequest,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    member = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == data.workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if not member.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    await bind_all_tools(db, data.workspace_id, user.id)

    plan = await planner.create_plan(data.message)

    result = await agent_executor.execute_plan(
        db, data.workspace_id, user.id, plan, data.task_id
    )

    return AgentResponse(
        task_id=result.task_id,
        success=result.success,
        output=result.final_output,
        steps_completed=result.steps_completed,
        total_steps=result.total_steps,
        requires_approval=result.requires_approval,
    )


@router.post("/approve")
async def approve_step(
    data: ApprovalRequest,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    success = await task_service.approve_step(db, data.task_id, user.id, data.step_number)
    if not success:
        raise HTTPException(status_code=400, detail="Task not found or not awaiting approval")
    return {"status": "approved"}


@router.post("/cancel/{task_id}")
async def cancel_task(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    success = await task_service.cancel_task(db, task_id, user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "cancelled"}


@router.get("/tasks")
async def list_tasks(
    workspace_id: uuid.UUID,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    tasks = await task_service.list_tasks(db, workspace_id, user.id, status)
    return [
        {
            "id": str(t.id),
            "title": t.title,
            "status": t.status.value,
            "current_step": t.current_step,
            "created_at": t.created_at.isoformat(),
        }
        for t in tasks
    ]


@router.get("/tasks/{task_id}")
async def get_task(
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    task = await task_service.get_task(db, task_id, user.id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "id": str(task.id),
        "title": task.title,
        "status": task.status.value,
        "current_step": task.current_step,
        "plan": task.plan_json,
        "result": task.result_json,
        "error": task.error_message,
        "created_at": task.created_at.isoformat(),
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


@router.get("/tools")
async def list_tools():
    tools = tool_registry.list_tools()
    return [
        {
            "name": t.name,
            "description": t.description,
            "category": t.category.value,
            "permission": t.permission_level.value,
            "parameters": [
                {"name": p.name, "type": p.type, "required": p.required}
                for p in t.parameters
            ],
        }
        for t in tools
    ]
