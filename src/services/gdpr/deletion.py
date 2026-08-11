import uuid
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


class DataDeletionService:
    async def delete_user_data(
        self, db: AsyncSession, user_id: uuid.UUID, hard_delete: bool = False
    ) -> dict:
        from src.models.user import User, Workspace, WorkspaceMember

        workspaces_result = await db.execute(
            select(Workspace).where(Workspace.owner_id == user_id)
        )
        workspaces = workspaces_result.scalars().all()

        deleted_counts = {
            "documents": 0,
            "conversations": 0,
            "memories": 0,
            "knowledge_entities": 0,
            "agent_tasks": 0,
            "integrations": 0,
        }

        for workspace in workspaces:
            from src.models.document import Document, DocumentChunk
            docs_result = await db.execute(
                select(Document).where(Document.workspace_id == workspace.id)
            )
            docs = docs_result.scalars().all()
            deleted_counts["documents"] += len(docs)

            for doc in docs:
                await db.execute(
                    delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
                )
                await db.delete(doc)

            from src.models.conversation import Conversation, Message
            convs_result = await db.execute(
                select(Conversation).where(Conversation.workspace_id == workspace.id)
            )
            convs = convs_result.scalars().all()
            deleted_counts["conversations"] += len(convs)

            for conv in convs:
                await db.execute(
                    delete(Message).where(Message.conversation_id == conv.id)
                )
                await db.delete(conv)

            from src.models.memory import Memory
            await db.execute(
                delete(Memory).where(Memory.workspace_id == workspace.id)
            )

            from src.models.knowledge import Entity, Relationship, Fact, EntityMention
            await db.execute(
                delete(EntityMention).where(
                    EntityMention.document_id.in_(
                        select(Document.id).where(Document.workspace_id == workspace.id)
                    )
                )
            )
            await db.execute(
                delete(Fact).where(Fact.workspace_id == workspace.id)
            )
            await db.execute(
                delete(Relationship).where(Relationship.workspace_id == workspace.id)
            )
            await db.execute(
                delete(Entity).where(Entity.workspace_id == workspace.id)
            )

            from src.models.agent import AgentTask
            await db.execute(
                delete(AgentTask).where(AgentTask.workspace_id == workspace.id)
            )

            from src.models.integration import Integration, SyncedItem
            integrations_result = await db.execute(
                select(Integration).where(Integration.workspace_id == workspace.id)
            )
            integrations = integrations_result.scalars().all()

            for integration in integrations:
                await db.execute(
                    delete(SyncedItem).where(SyncedItem.integration_id == integration.id)
                )
                await db.delete(integration)

        if hard_delete:
            await db.execute(
                delete(WorkspaceMember).where(WorkspaceMember.user_id == user_id)
            )
            for workspace in workspaces:
                await db.delete(workspace)

            user_result = await db.execute(
                select(User).where(User.id == user_id)
            )
            user = user_result.scalar_one_or_none()
            if user:
                await db.delete(user)

        await db.flush()

        logger.info(
            "data_deleted",
            user_id=str(user_id),
            hard_delete=hard_delete,
            **deleted_counts,
        )

        return {
            "user_id": str(user_id),
            "hard_delete": hard_delete,
            "deleted_at": datetime.utcnow().isoformat(),
            "counts": deleted_counts,
        }


data_deletion = DataDeletionService()
