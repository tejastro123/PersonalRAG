import asyncio

import structlog

from src.core.events import event_bus
from src.core.logging import configure_logging

logger = structlog.get_logger(__name__)


async def run_ingestion_worker():
    configure_logging()
    logger.info("ingestion_worker_started")

    await event_bus.connect()

    if event_bus.is_redis_available():
        redis = event_bus.get_redis()
        pubsub = redis.pubsub()
        await pubsub.subscribe("ingestion:tasks")

        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    logger.info("received_task", data=message["data"])
        except asyncio.CancelledError:
            logger.info("worker_shutdown")
        finally:
            await pubsub.unsubscribe("ingestion:tasks")
    else:
        logger.info("worker_running_in_memory_mode")
        try:
            while True:
                await asyncio.sleep(60)
        except asyncio.CancelledError:
            logger.info("worker_shutdown")

    await event_bus.disconnect()


if __name__ == "__main__":
    asyncio.run(run_ingestion_worker())
