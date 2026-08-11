import json
import uuid
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


class DataExportService:
    async def export_user_data(
        self, db: AsyncSession, user_id: uuid.UUID
    ) -> dict:
        from src.models.user import User, Workspace, WorkspaceMember

        user_result = await db.execute(
            select(User).where(User.id == user_id)
        )
        user = user_result.scalar_one_or_none()

        if not user:
            raise ValueError("User not found")

        workspaces_result = await db.execute(
            select(Workspace).where(Workspace.owner_id == user_id)
        )
        workspaces = workspaces_result.scalars().all()

        members_result = await db.execute(
            select(WorkspaceMember).where(WorkspaceMember.user_id == user_id)
        )
        memberships = members_result.scalars().all()

        from src.models.document import Document
        documents_result = await db.execute(
            select(Document).where(
                Document.workspace_id.in_([w.id for w in workspaces])
            )
        )
        documents = documents_result.scalars().all()

        from src.models.conversation import Conversation
        conversations_result = await db.execute(
            select(Conversation).where(Conversation.user_id == user_id)
        )
        conversations = conversations_result.scalars().all()

        from src.models.memory import Memory
        memories_result = await db.execute(
            select(Memory).where(Memory.user_id == user_id)
        )
        memories = memories_result.scalars().all()

        export = {
            "export_metadata": {
                "user_id": str(user_id),
                "exported_at": datetime.utcnow().isoformat(),
                "format_version": "1.0",
            },
            "user_profile": {
                "email": user.email,
                "full_name": user.full_name,
                "created_at": user.created_at.isoformat() if user.created_at else None,
            },
            "workspaces": [
                {
                    "id": str(w.id),
                    "name": w.name,
                    "slug": w.slug,
                    "created_at": w.created_at.isoformat() if w.created_at else None,
                }
                for w in workspaces
            ],
            "documents": [
                {
                    "id": str(d.id),
                    "title": d.title,
                    "content_type": d.content_type,
                    "created_at": d.created_at.isoformat() if d.created_at else None,
                }
                for d in documents
            ],
            "conversations": [
                {
                    "id": str(c.id),
                    "title": c.title,
                    "message_count": len(c.messages) if hasattr(c, 'messages') else 0,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
                for c in conversations
            ],
            "memories": [
                {
                    "id": str(m.id),
                    "type": m.memory_type.value,
                    "content": m.content,
                    "importance": m.importance,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in memories
            ],
        }

        logger.info("data_exported", user_id=str(user_id))
        return export


data_export = DataExportService()
