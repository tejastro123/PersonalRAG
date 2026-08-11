import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.user import WorkspaceMember
from src.services.agent.tools import tool_registry
from src.services.retrieval import advanced_retriever

logger = structlog.get_logger(__name__)


async def bind_all_tools(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID):
    tool_registry.bind_handler("search_knowledge", lambda query, top_k=5: handle_search_knowledge(db, workspace_id, query, top_k))
    tool_registry.bind_handler("search_memory", lambda query, memory_type=None: handle_search_memory(db, workspace_id, user_id, query, memory_type))
    tool_registry.bind_handler("search_web", handle_search_web)
    tool_registry.bind_handler("read_document", lambda document_id: handle_read_document(db, workspace_id, document_id))
    tool_registry.bind_handler("query_entities", lambda entity_name, depth=2: handle_query_entities(db, workspace_id, entity_name, depth))
    tool_registry.bind_handler("create_memory", lambda content, memory_type="semantic": handle_create_memory(db, workspace_id, user_id, content, memory_type))
    tool_registry.bind_handler("create_task", lambda title, description="", due_date=None: handle_create_task(db, workspace_id, user_id, title, description, due_date))
    tool_registry.bind_handler("send_email", handle_send_email)
    tool_registry.bind_handler("modify_document", lambda document_id, content: handle_modify_document(db, workspace_id, document_id, content))
    tool_registry.bind_handler("run_code", handle_run_code)


async def handle_search_knowledge(db: AsyncSession, workspace_id: uuid.UUID, query: str, top_k: int = 5) -> dict:
    ctx = await advanced_retriever.retrieve(db, workspace_id, query, top_k=top_k)
    return {
        "results": [
            {
                "document_id": str(r.document_id),
                "document_title": r.document_title,
                "content": r.compressed_content or r.content,
                "score": r.score,
            }
            for r in ctx.results
        ],
        "trace": [{"step": s.name, "query": s.query} for s in ctx.trace],
    }


async def handle_search_memory(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, query: str, memory_type: str | None = None) -> dict:
    from src.services.memory import memory_service
    from src.models.memory import MemoryType

    resolved_type = None
    if memory_type:
        try:
            resolved_type = MemoryType(memory_type)
        except ValueError:
            pass

    memories = await memory_service.retrieve(db, workspace_id, user_id, resolved_type, limit=10)
    return {
        "memories": [
            {"type": m.memory_type.value, "content": m.content, "importance": m.importance}
            for m in memories
        ]
    }


async def handle_search_web(query: str) -> dict:
    return {
        "results": [],
        "message": f"Web search for '{query}' is not yet configured. Provide SERP_API_KEY or similar to enable.",
    }


async def handle_read_document(db: AsyncSession, workspace_id: uuid.UUID, document_id: str) -> dict:
    from src.models.document import Document, DocumentStatus

    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.workspace_id == workspace_id,
            Document.status == DocumentStatus.INDEXED,
        )
    )
    doc = result.scalar_one_or_none()

    if not doc:
        return {"error": "Document not found"}

    return {
        "id": str(doc.id),
        "title": doc.title,
        "content_type": doc.content_type,
        "metadata": doc.metadata_,
    }


async def handle_query_entities(db: AsyncSession, workspace_id: uuid.UUID, entity_name: str, depth: int = 2) -> dict:
    from src.services.knowledge import knowledge_graph

    result = await db.execute(
        __import__('src.models.knowledge', fromlist=['Entity']).Entity.__table__.select().where(
            __import__('src.models.knowledge', fromlist=['Entity']).Entity.workspace_id == workspace_id,
            __import__('src.models.knowledge', fromlist=['Entity']).Entity.name.ilike(f"%{entity_name}%"),
        )
    )
    entities = result.fetchall()

    if not entities:
        return {"entities": [], "message": f"No entities matching '{entity_name}' found"}

    networks = []
    for entity in entities[:3]:
        network = await knowledge_graph.get_entity_network(db, workspace_id, entity.id, depth)
        networks.append(network)

    return {"networks": networks}


async def handle_create_memory(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, content: str, memory_type: str = "semantic") -> dict:
    from src.services.memory import memory_service
    from src.models.memory import MemoryType

    try:
        mtype = MemoryType(memory_type)
    except ValueError:
        mtype = MemoryType.SEMANTIC

    memory, conflicts = await memory_service.store(db, workspace_id, user_id, mtype, content)
    return {
        "memory_id": str(memory.id),
        "type": mtype.value,
        "conflicts": len(conflicts),
    }


async def handle_create_task(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, title: str, description: str = "", due_date: str | None = None) -> dict:
    from src.services.agent.task import task_service
    from src.services.agent.planner import Plan

    task_id = await task_service.create_task(
        db, workspace_id, user_id,
        title=title,
        plan=Plan(reasoning=description, steps=[]),
    )
    return {"task_id": str(task_id), "title": title}


async def handle_send_email(to: str, subject: str, body: str) -> dict:
    return {
        "status": "pending_approval",
        "to": to,
        "subject": subject,
        "message": "Email sending requires approval before execution",
    }


async def handle_modify_document(db: AsyncSession, workspace_id: uuid.UUID, document_id: str, content: str) -> dict:
    return {
        "status": "pending_approval",
        "document_id": document_id,
        "message": "Document modification requires approval before execution",
    }


async def handle_run_code(code: str, language: str = "python") -> dict:
    return {
        "status": "pending_approval",
        "language": language,
        "message": "Code execution requires approval before running",
    }
