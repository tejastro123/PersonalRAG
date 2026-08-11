import time
from dataclasses import dataclass, field
from typing import Any

import structlog
from collections import defaultdict

logger = structlog.get_logger(__name__)


@dataclass
class RateLimitConfig:
    requests_per_minute: int = 60
    requests_per_hour: int = 500
    requests_per_day: int = 5000
    burst_size: int = 10


@dataclass
class RateLimitResult:
    allowed: bool
    remaining: int
    reset_at: float
    retry_after: float | None = None


class RateLimiter:
    def __init__(self, config: RateLimitConfig | None = None):
        self.config = config or RateLimitConfig()
        self._windows: dict[str, dict[str, list[float]]] = defaultdict(
            lambda: {"minute": [], "hour": [], "day": []}
        )

    async def check(self, key: str) -> RateLimitResult:
        now = time.time()
        windows = self._windows[key]

        windows["minute"] = [t for t in windows["minute"] if now - t < 60]
        windows["hour"] = [t for t in windows["hour"] if now - t < 3600]
        windows["day"] = [t for t in windows["day"] if now - t < 86400]

        if len(windows["minute"]) >= self.config.requests_per_minute:
            oldest = min(windows["minute"])
            retry_after = 60 - (now - oldest)
            return RateLimitResult(
                allowed=False,
                remaining=0,
                reset_at=oldest + 60,
                retry_after=max(0, retry_after),
            )

        if len(windows["hour"]) >= self.config.requests_per_hour:
            oldest = min(windows["hour"])
            retry_after = 3600 - (now - oldest)
            return RateLimitResult(
                allowed=False,
                remaining=0,
                reset_at=oldest + 3600,
                retry_after=max(0, retry_after),
            )

        if len(windows["day"]) >= self.config.requests_per_day:
            oldest = min(windows["day"])
            retry_after = 86400 - (now - oldest)
            return RateLimitResult(
                allowed=False,
                remaining=0,
                reset_at=oldest + 86400,
                retry_after=max(0, retry_after),
            )

        windows["minute"].append(now)
        windows["hour"].append(now)
        windows["day"].append(now)

        remaining = (
            self.config.requests_per_minute - len(windows["minute"])
        )

        return RateLimitResult(
            allowed=True,
            remaining=remaining,
            reset_at=now + 60,
        )


rate_limiter = RateLimiter()
