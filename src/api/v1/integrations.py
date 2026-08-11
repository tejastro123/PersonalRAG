import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.models.integration import Integration, IntegrationType, IntegrationStatus, SyncedItem
from src.models.user import WorkspaceMember
from src.services.integrations import integration_registry

router = APIRouter()


class IntegrationCreate(BaseModel):
    integration_type: str
    config: dict = {}
    credentials: dict = {}


class IntegrationResponse(BaseModel):
    id: uuid.UUID
    type: str
    status: str
    last_sync: str | None
    config: dict

    model_config = {"from_attributes": True}


@router.get("/types")
async def list_integration_types():
    types = integration_registry.list_types()
    return [
        {
            "type": t.value,
            "name": t.name.replace("_", " ").title(),
        }
        for t in types
    ]


@router.post("", response_model=IntegrationResponse, status_code=201)
async def create_integration(
    workspace_id: uuid.UUID,
    data: IntegrationCreate,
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
        integration_type = IntegrationType(data.integration_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid integration type: {data.integration_type}")

    existing = await db.execute(
        select(Integration).where(
            Integration.workspace_id == workspace_id,
            Integration.integration_type == integration_type,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Integration already exists for this workspace")

    integration = Integration(
        workspace_id=workspace_id,
        user_id=user.id,
        integration_type=integration_type,
        config=data.config,
        credentials=data.credentials,
    )
    db.add(integration)
    await db.flush()
    await db.refresh(integration)

    return integration


@router.get("", response_model=list[IntegrationResponse])
async def list_integrations(
    workspace_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    result = await db.execute(
        select(Integration).where(
            Integration.workspace_id == workspace_id,
            Integration.user_id == user.id,
        )
    )
    return list(result.scalars().all())


@router.get("/{integration_id}")
async def get_integration(
    workspace_id: uuid.UUID,
    integration_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    result = await db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.workspace_id == workspace_id,
            Integration.user_id == user.id,
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")
    return integration


@router.post("/{integration_id}/sync")
async def sync_integration(
    workspace_id: uuid.UUID,
    integration_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    result = await db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.workspace_id == workspace_id,
            Integration.user_id == user.id,
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    try:
        connector = integration_registry.create(
            integration.integration_type,
            integration.config,
            integration.credentials,
        )

        sync_result = await connector.sync(db, integration_id)

        integration.last_sync_at = sync_result.last_sync
        if sync_result.errors:
            integration.status = IntegrationStatus.ERROR
            integration.last_error = "; ".join(sync_result.errors[:3])
        else:
            integration.status = IntegrationStatus.ACTIVE
            integration.last_error = None

        await db.flush()

        return {
            "items_synced": sync_result.items_synced,
            "errors": sync_result.errors,
            "status": integration.status.value,
        }

    except Exception as e:
        integration.status = IntegrationStatus.ERROR
        integration.last_error = str(e)
        await db.flush()
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{integration_id}", status_code=204)
async def delete_integration(
    workspace_id: uuid.UUID,
    integration_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    result = await db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.workspace_id == workspace_id,
            Integration.user_id == user.id,
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    await db.delete(integration)


@router.get("/{integration_id}/items")
async def list_synced_items(
    workspace_id: uuid.UUID,
    integration_id: uuid.UUID,
    item_type: str | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    result = await db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.workspace_id == workspace_id,
            Integration.user_id == user.id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Integration not found")

    query = (
        select(SyncedItem)
        .where(SyncedItem.integration_id == integration_id)
        .order_by(SyncedItem.synced_at.desc())
        .limit(limit)
    )

    if item_type:
        query = query.where(SyncedItem.item_type == item_type)

    items = await db.execute(query)
    return [
        {
            "id": str(item.id),
            "external_id": item.external_id,
            "type": item.item_type,
            "title": item.title,
            "synced_at": item.synced_at.isoformat() if item.synced_at else None,
            "metadata": item.metadata_,
        }
        for item in items.scalars().all()
    ]
