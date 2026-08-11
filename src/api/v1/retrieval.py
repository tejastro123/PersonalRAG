import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.models.user import WorkspaceMember
from src.services.retrieval import advanced_retriever

router = APIRouter()


class RetrievalDebugRequest(BaseModel):
    workspace_id: uuid.UUID
    query: str
    enable_rewrite: bool = True
    enable_decomposition: bool = True
    enable_compression: bool = True


class RetrievalTraceResponse(BaseModel):
    query: str
    results: list[dict]
    trace: list[dict]
    total_latency_ms: float


@router.post("/debug", response_model=RetrievalTraceResponse)
async def debug_retrieval(
    data: RetrievalDebugRequest,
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
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    ctx = await advanced_retriever.retrieve(
        db=db,
        workspace_id=data.workspace_id,
        query=data.query,
        enable_rewrite=data.enable_rewrite,
        enable_decomposition=data.enable_decomposition,
        enable_compression=data.enable_compression,
    )

    return RetrievalTraceResponse(
        query=data.query,
        results=[
            {
                "chunk_id": str(r.chunk_id),
                "document_id": str(r.document_id),
                "document_title": r.document_title,
                "score": r.score,
                "content_preview": r.content[:200],
                "compressed": r.compressed_content is not None,
                "metadata": r.metadata,
            }
            for r in ctx.results
        ],
        trace=[
            {
                "step": step.name,
                "query": step.query,
                "results_count": step.results_count,
                "latency_ms": step.latency_ms,
            }
            for step in ctx.trace
        ],
        total_latency_ms=ctx.total_latency_ms,
    )
