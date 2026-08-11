import asyncio
from datetime import datetime

import structlog

from src.core.events import event_bus
from src.core.logging import configure_logging
from src.db.session import async_session_factory
from src.services.memory import memory_service

logger = structlog.get_logger(__name__)


async def run_memory_worker():
    configure_logging()
    logger.info("memory_worker_started")

    await event_bus.connect()

    try:
        while True:
            try:
                await _run_cleanup_cycle()
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error("memory_worker_cycle_error", error=str(e))
                await asyncio.sleep(60)

    except asyncio.CancelledError:
        logger.info("memory_worker_shutdown")
    finally:
        await event_bus.disconnect()


async def _run_cleanup_cycle():
    async with async_session_factory() as db:
        try:
            from sqlalchemy import select
            from src.models.user import User

            result = await db.execute(select(User.id))
            user_ids = [row[0] for row in result.all()]

            for user_id in user_ids:
                cleanup_result = await memory_service.cleanup_expired(
                    db, workspace_id=None, user_id=user_id
                )
                if cleanup_result["expired"] > 0 or cleanup_result["deactivated"] > 0:
                    logger.info(
                        "cleanup_cycle",
                        user_id=str(user_id),
                        **cleanup_result,
                    )

            await db.commit()

        except Exception as e:
            await db.rollback()
            logger.error("cleanup_cycle_error", error=str(e))


if __name__ == "__main__":
    asyncio.run(run_memory_worker())
