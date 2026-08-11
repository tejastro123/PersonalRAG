import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


TOKEN_COSTS = {
    "nomic-embed-text": {"input": 0.0, "output": 0.0},
    "llama3.2": {"input": 0.0, "output": 0.0},
    "gpt-4o": {"input": 0.0025, "output": 0.01},
    "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
    "text-embedding-3-small": {"input": 0.00002, "output": 0.0},
}


@dataclass
class CostBreakdown:
    tokens_input: int = 0
    tokens_output: int = 0
    embedding_tokens: int = 0
    llm_calls: int = 0
    embedding_calls: int = 0
    estimated_cost_usd: float = 0.0


@dataclass
class CostAlert:
    threshold_usd: float
    current_cost_usd: float
    period: str
    exceeded: bool


class CostTracker:
    async def record_usage(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID | None,
        model: str,
        tokens_input: int,
        tokens_output: int,
        operation: str,
    ):
        cost_per_1k = TOKEN_COSTS.get(model, {"input": 0, "output": 0})
        cost = (tokens_input * cost_per_1k["input"] / 1000 +
                tokens_output * cost_per_1k["output"] / 1000)

        from src.models.observability import UsageRecord
        record = UsageRecord(
            workspace_id=workspace_id,
            user_id=user_id,
            model=model,
            tokens_input=tokens_input,
            tokens_output=tokens_output,
            operation=operation,
            cost_usd=cost,
        )
        db.add(record)
        await db.flush()

    async def get_workspace_cost(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        period: str = "month",
    ) -> CostBreakdown:
        now = datetime.utcnow()

        if period == "day":
            start = now - timedelta(days=1)
        elif period == "week":
            start = now - timedelta(weeks=1)
        elif period == "month":
            start = now - timedelta(days=30)
        else:
            start = now - timedelta(days=30)

        from src.models.observability import UsageRecord

        result = await db.execute(
            select(
                func.sum(UsageRecord.tokens_input),
                func.sum(UsageRecord.tokens_output),
                func.sum(UsageRecord.cost_usd),
                func.count(UsageRecord.id),
            )
            .where(
                UsageRecord.workspace_id == workspace_id,
                UsageRecord.created_at >= start,
            )
        )
        row = result.fetchone()

        return CostBreakdown(
            tokens_input=row[0] or 0,
            tokens_output=row[1] or 0,
            estimated_cost_usd=row[2] or 0.0,
            llm_calls=row[3] or 0,
        )

    async def check_budget(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        budget_usd: float,
        period: str = "month",
    ) -> CostAlert:
        breakdown = await self.get_workspace_cost(db, workspace_id, period)

        return CostAlert(
            threshold_usd=budget_usd,
            current_cost_usd=breakdown.estimated_cost_usd,
            period=period,
            exceeded=breakdown.estimated_cost_usd >= budget_usd,
        )


cost_tracker = CostTracker()
