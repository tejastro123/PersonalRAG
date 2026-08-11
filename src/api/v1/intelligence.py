import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.models.user import WorkspaceMember
from src.services.intelligence import (
    proactive_engine,
    planning_service,
    long_term_reasoner,
    autonomous_runner,
    workflow_learner,
    cross_source_reasoner,
)

router = APIRouter()


class PlanRequest(BaseModel):
    workspace_id: uuid.UUID
    goal: str
    constraints: dict | None = None


class CrossSourceRequest(BaseModel):
    workspace_id: uuid.UUID
    query: str


def _verify_workspace(db: AsyncSession, user_id: uuid.UUID, workspace_id: uuid.UUID):
    result = db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")


@router.get("/suggestions")
async def get_suggestions(
    workspace_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    member = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if not member.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    suggestions = await proactive_engine.generate_suggestions(db, workspace_id, user.id)
    return {
        "suggestions": [
            {
                "text": s.suggestion,
                "reasoning": s.reasoning,
                "priority": s.priority,
                "action_type": s.action_type,
            }
            for s in suggestions
        ]
    }


@router.post("/plan")
async def create_plan(
    data: PlanRequest,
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

    plan = await planning_service.create_plan(
        db, data.workspace_id, user.id, data.goal, data.constraints
    )
    return plan.to_dict()


@router.get("/context")
async def get_long_term_context(
    workspace_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    member = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if not member.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    context = await long_term_reasoner.build_long_term_context(db, workspace_id, user.id)
    return {
        "persistent_themes": context.persistent_themes,
        "user_goals": context.user_goals,
        "open_questions": context.open_questions,
        "recent_summaries": [
            {
                "title": s.title,
                "summary": s.summary,
                "key_topics": s.key_topics,
                "action_items": s.action_items,
            }
            for s in context.recent_summaries
        ],
        "context_text": context.context_text,
    }


@router.post("/cross-source")
async def cross_source_reasoning(
    data: CrossSourceRequest,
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

    result = await cross_source_reasoner.reason(db, data.workspace_id, user.id, data.query)
    return {
        "answer": result.synthesized_answer,
        "source_contributions": result.source_contributions,
        "conflicts": result.conflicts,
        "confidence": result.confidence,
        "gaps": result.gaps,
    }


@router.get("/workflows")
async def detect_workflows(
    workspace_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    member = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if not member.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    patterns = await workflow_learner.detect_patterns(db, workspace_id, user.id)
    return {
        "patterns": [
            {
                "type": p.pattern_type,
                "description": p.description,
                "frequency": p.frequency,
                "confidence": p.confidence,
                "suggested_automation": p.suggested_automation,
            }
            for p in patterns
        ]
    }


@router.post("/autonomous/run")
async def run_autonomous_tasks(
    workspace_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    member = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if not member.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    results = await autonomous_runner.run_autonomous_tasks(db, workspace_id, user.id)
    return {"results": results}
