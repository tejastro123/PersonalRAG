import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.models.memory import Memory, MemoryType
from src.models.user import WorkspaceMember
from src.services.memory import memory_service

router = APIRouter()


class MemoryCreate(BaseModel):
    content: str = Field(..., min_length=1)
    memory_type: str = "semantic"
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    source: str | None = None


class MemoryUpdate(BaseModel):
    content: str | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    is_active: bool | None = None


class MemoryResponse(BaseModel):
    id: uuid.UUID
    memory_type: str
    content: str
    importance: float
    source: str | None
    is_active: bool
    created_at: str
    metadata: dict = {}

    model_config = {"from_attributes": True}


def _verify_membership(db: AsyncSession, user_id: uuid.UUID, workspace_id: uuid.UUID):
    import asyncio
    result = db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this workspace")


@router.post("", response_model=MemoryResponse, status_code=201)
async def create_memory(
    workspace_id: uuid.UUID,
    data: MemoryCreate,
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

    try:
        memory_type = MemoryType(data.memory_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid memory type: {data.memory_type}")

    memory, conflicts = await memory_service.store(
        db, workspace_id, user.id, memory_type,
        data.content, data.importance, data.source,
    )

    return memory


@router.get("", response_model=list[MemoryResponse])
async def list_memories(
    workspace_id: uuid.UUID,
    memory_type: str | None = None,
    limit: int = Query(default=20, le=100),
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

    resolved_type = None
    if memory_type:
        try:
            resolved_type = MemoryType(memory_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid memory type: {memory_type}")

    memories = await memory_service.retrieve(db, workspace_id, user.id, resolved_type, limit)
    return memories


@router.get("/{memory_id}", response_model=MemoryResponse)
async def get_memory(
    workspace_id: uuid.UUID,
    memory_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    memories = await memory_service.retrieve(db, workspace_id, user.id, limit=100)
    memory = next((m for m in memories if m.id == memory_id), None)
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    return memory


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory(
    workspace_id: uuid.UUID,
    memory_id: uuid.UUID,
    data: MemoryUpdate,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    memory = await memory_service.update_memory(
        db, memory_id, user.id,
        data.content, data.importance, data.is_active,
    )
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    return memory


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(
    workspace_id: uuid.UUID,
    memory_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    success = await memory_service.deactivate(db, memory_id, user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Memory not found")


@router.post("/consolidate")
async def consolidate_memories(
    workspace_id: uuid.UUID,
    memory_type: str | None = None,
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

    resolved_type = None
    if memory_type:
        try:
            resolved_type = MemoryType(memory_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid memory type: {memory_type}")

    result = await memory_service.consolidate_memories(db, workspace_id, user.id, resolved_type)
    return result


@router.get("/conflicts")
async def check_conflicts(
    workspace_id: uuid.UUID,
    memory_type: str | None = None,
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

    resolved_type = None
    if memory_type:
        try:
            resolved_type = MemoryType(memory_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid memory type: {memory_type}")

    conflicts = await memory_service.check_conflicts(db, workspace_id, user.id, resolved_type)
    return {"conflicts": conflicts, "count": len(conflicts)}


@router.post("/cleanup")
async def cleanup_expired(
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

    result = await memory_service.cleanup_expired(db, workspace_id, user.id)
    return result
