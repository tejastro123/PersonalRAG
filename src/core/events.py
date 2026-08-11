from typing import Any

import structlog

logger = structlog.get_logger(__name__)


class EventBus:
    def __init__(self):
        self._redis = None
        self._subscribers: dict[str, list[callable]] = {}

    async def connect(self):
        try:
            import redis.asyncio as redis
            from config.settings import get_settings
            settings = get_settings()
            if settings.redis_url:
                self._redis = redis.from_url(settings.redis_url, decode_responses=True)
                logger.info("EventBus connected to Redis")
            else:
                logger.info("EventBus running in-memory mode (no Redis)")
        except ImportError:
            logger.info("Redis not available, using in-memory EventBus")
        except Exception as e:
            logger.warning("Redis connection failed, using in-memory mode", error=str(e))
            self._redis = None

    async def disconnect(self):
        if self._redis:
            await self._redis.close()

    async def publish(self, channel: str, message: dict[str, Any]):
        if self._redis:
            await self._redis.publish(channel, str(message))
        if channel in self._subscribers:
            for handler in self._subscribers[channel]:
                try:
                    await handler(message)
                except Exception as e:
                    logger.error("subscriber_error", error=str(e))

    def subscribe(self, channel: str, handler: callable):
        if channel not in self._subscribers:
            self._subscribers[channel] = []
        self._subscribers[channel].append(handler)

    def get_redis(self):
        if not self._redis:
            raise RuntimeError("Redis not configured")
        return self._redis

    def is_redis_available(self) -> bool:
        return self._redis is not None


event_bus = EventBus()
