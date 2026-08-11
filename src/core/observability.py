import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


@dataclass
class RequestTrace:
    request_id: str
    user_id: str | None
    method: str
    path: str
    start_time: float
    end_time: float = 0.0
    status_code: int = 0
    error: str | None = None
    retrieval_queries: list[str] = field(default_factory=list)
    retrieval_results_count: int = 0
    tools_called: list[str] = field(default_factory=list)
    tokens_used: int = 0
    model: str = ""
    prompt_version: str = "v1"

    @property
    def latency_ms(self) -> float:
        return (self.end_time - self.start_time) * 1000

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "user_id": self.user_id,
            "method": self.method,
            "path": self.path,
            "latency_ms": self.latency_ms,
            "status_code": self.status_code,
            "error": self.error,
            "retrieval_queries": self.retrieval_queries,
            "retrieval_results_count": self.retrieval_results_count,
            "tools_called": self.tools_called,
            "tokens_used": self.tokens_used,
            "model": self.model,
        }


class MetricsCollector:
    def __init__(self):
        self._request_count = 0
        self._error_count = 0
        self._latencies: list[float] = []
        self._tokens_per_minute: dict[str, int] = defaultdict(int)
        self._retrieval_latencies: list[float] = []
        self._generation_latencies: list[float] = []
        self._traces: list[RequestTrace] = []
        self._max_traces = 1000

    def record_request(self, latency_ms: float, is_error: bool = False):
        self._request_count += 1
        self._latencies.append(latency_ms)
        if is_error:
            self._error_count += 1

    def record_tokens(self, count: int):
        minute_key = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
        self._tokens_per_minute[minute_key] += count

    def record_retrieval_latency(self, latency_ms: float):
        self._retrieval_latencies.append(latency_ms)

    def record_generation_latency(self, latency_ms: float):
        self._generation_latencies.append(latency_ms)

    def add_trace(self, trace: RequestTrace):
        self._traces.append(trace)
        if len(self._traces) > self._max_traces:
            self._traces = self._traces[-self._max_traces:]

    def get_stats(self) -> dict:
        latencies = sorted(self._latencies[-1000:]) if self._latencies else [0]

        return {
            "total_requests": self._request_count,
            "total_errors": self._error_count,
            "error_rate": self._error_count / max(self._request_count, 1),
            "latency_p50_ms": latencies[len(latencies) // 2] if latencies else 0,
            "latency_p95_ms": latencies[int(len(latencies) * 0.95)] if latencies else 0,
            "latency_p99_ms": latencies[int(len(latencies) * 0.99)] if latencies else 0,
            "retrieval_latency_avg_ms": (
                sum(self._retrieval_latencies[-100:]) / len(self._retrieval_latencies[-100:])
                if self._retrieval_latencies else 0
            ),
            "generation_latency_avg_ms": (
                sum(self._generation_latencies[-100:]) / len(self._generation_latencies[-100:])
                if self._generation_latencies else 0
            ),
            "recent_traces_count": len(self._traces),
        }

    def get_recent_traces(self, limit: int = 50) -> list[dict]:
        return [t.to_dict() for t in self._traces[-limit:]]


metrics_collector = MetricsCollector()
