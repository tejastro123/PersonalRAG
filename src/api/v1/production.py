import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import CurrentUser
from src.db.session import get_db
from src.core.observability import metrics_collector
from src.core.rate_limit import rate_limiter, RateLimitResult
from src.core.security import injection_detector
from src.core.cost_tracking import cost_tracker
from src.services.evaluation import dataset_manager, evaluation_runner
from src.services.gdpr import data_export, data_deletion

router = APIRouter()


@router.get("/health")
async def health_check():
    stats = metrics_collector.get_stats()
    return {
        "status": "healthy",
        "version": "0.1.0",
        "uptime": "running",
        "metrics": stats,
    }


@router.get("/health/ready")
async def readiness_check():
    return {"ready": True}


@router.get("/metrics")
async def get_metrics(user=CurrentUser):
    return metrics_collector.get_stats()


@router.get("/traces")
async def get_traces(limit: int = 50, user=CurrentUser):
    return metrics_collector.get_recent_traces(limit)


@router.post("/rate-limit/check")
async def check_rate_limit(user=CurrentUser):
    result = await rate_limiter.check(str(user.id))
    return {
        "allowed": result.allowed,
        "remaining": result.remaining,
        "reset_at": result.reset_at,
        "retry_after": result.retry_after,
    }


@router.post("/security/check-injection")
async def check_injection(data: dict, user=CurrentUser):
    content = data.get("content", "")
    result = injection_detector.check(content)
    return {
        "is_injection": result.is_injection,
        "confidence": result.confidence,
        "matched_patterns": result.matched_patterns,
    }


@router.get("/costs")
async def get_costs(
    workspace_id: uuid.UUID,
    period: str = "month",
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    breakdown = await cost_tracker.get_workspace_cost(db, workspace_id, period)
    return {
        "period": period,
        "tokens_input": breakdown.tokens_input,
        "tokens_output": breakdown.tokens_output,
        "estimated_cost_usd": breakdown.estimated_cost_usd,
        "llm_calls": breakdown.llm_calls,
    }


@router.get("/evaluation/datasets")
async def list_eval_datasets(user=CurrentUser):
    return dataset_manager.list_datasets()


@router.post("/evaluation/run")
async def run_evaluation(
    workspace_id: uuid.UUID,
    dataset_name: str,
    eval_type: str = "retrieval",
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    if eval_type == "retrieval":
        result = await evaluation_runner.run_retrieval_eval(db, str(workspace_id), dataset_name)
    elif eval_type == "generation":
        result = await evaluation_runner.run_generation_eval(db, str(workspace_id), str(user.id), dataset_name)
    elif eval_type == "full":
        result = await evaluation_runner.run_full_eval(db, str(workspace_id), str(user.id), dataset_name)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown eval type: {eval_type}")

    return result.to_dict() if hasattr(result, "to_dict") else result


gdpr_router = APIRouter()


@gdpr_router.get("/export")
async def export_data(db: AsyncSession = Depends(get_db), user=CurrentUser):
    export = await data_export.export_user_data(db, user.id)
    return export


@gdpr_router.delete("/delete")
async def delete_data(
    hard: bool = False,
    db: AsyncSession = Depends(get_db),
    user=CurrentUser,
):
    result = await data_deletion.delete_user_data(db, user.id, hard_delete=hard)
    return result


router.include_router(gdpr_router, prefix="/gdpr")
