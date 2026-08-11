import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.models.knowledge import Entity, EntityType
from src.models.user import WorkspaceMember
from src.services.knowledge import knowledge_graph, contradiction_detector

router = APIRouter()


class EntityResponse(BaseModel):
    id: uuid.UUID
    name: str
    entity_type: str
    description: str | None
    importance: float
    mention_count: int

    model_config = {"from_attributes": True}


class EntityNetworkResponse(BaseModel):
    nodes: list[dict]
    edges: list[dict]


@router.get("/entities", response_model=list[EntityResponse])
async def list_entities(
    workspace_id: uuid.UUID,
    query: str | None = None,
    entity_type: str | None = None,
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
    if entity_type:
        try:
            resolved_type = EntityType(entity_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid entity type: {entity_type}")

    entities = await knowledge_graph.search_entities(
        db, workspace_id, query, resolved_type, limit
    )
    return entities


@router.get("/entities/{entity_id}", response_model=EntityResponse)
async def get_entity(
    workspace_id: uuid.UUID,
    entity_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    entity = await knowledge_graph.get_entity(db, workspace_id, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    return entity


@router.get("/entities/{entity_id}/network", response_model=EntityNetworkResponse)
async def get_entity_network(
    workspace_id: uuid.UUID,
    entity_id: uuid.UUID,
    depth: int = Query(default=2, ge=1, le=4),
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    network = await knowledge_graph.get_entity_network(db, workspace_id, entity_id, depth)
    return EntityNetworkResponse(**network)


@router.get("/entities/{entity_id}/contradictions")
async def check_contradictions(
    workspace_id: uuid.UUID,
    entity_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    contradictions = await contradiction_detector.check_facts(db, workspace_id, entity_id)
    return {"contradictions": contradictions, "count": len(contradictions)}


@router.get("/relationships")
async def list_relationships(
    workspace_id: uuid.UUID,
    limit: int = Query(default=50, le=200),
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

    relationships = await knowledge_graph.get_all_relationships(db, workspace_id, limit)
    return [
        {
            "id": str(r.id),
            "source_id": str(r.source_id),
            "target_id": str(r.target_id),
            "type": r.relationship_type.value,
            "confidence": r.confidence,
        }
        for r in relationships
    ]
