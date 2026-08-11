import asyncio
from datetime import datetime

import structlog
from sqlalchemy import select

from src.core.events import event_bus
from src.core.logging import configure_logging
from src.db.session import async_session_factory
from src.models.integration import Integration, IntegrationStatus
from src.services.integrations import integration_registry
from src.services.integrations.register import register_all_integrations

logger = structlog.get_logger(__name__)


async def run_integration_worker():
    configure_logging()
    logger.info("integration_worker_started")

    register_all_integrations()
    await event_bus.connect()

    try:
        while True:
            try:
                await _run_sync_cycle()
                await asyncio.sleep(300)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error("integration_worker_cycle_error", error=str(e))
                await asyncio.sleep(60)

    except asyncio.CancelledError:
        logger.info("integration_worker_shutdown")
    finally:
        await event_bus.disconnect()


async def _run_sync_cycle():
    async with async_session_factory() as db:
        try:
            result = await db.execute(
                select(Integration).where(
                    Integration.status == IntegrationStatus.ACTIVE
                )
            )
            integrations = result.scalars().all()

            for integration in integrations:
                if not integration.last_sync_at:
                    continue

                elapsed = (datetime.utcnow() - integration.last_sync_at.replace(tzinfo=None)).total_seconds() / 60
                if elapsed < integration.sync_interval_minutes:
                    continue

                try:
                    connector = integration_registry.create(
                        integration.integration_type,
                        integration.config,
                        integration.credentials,
                    )

                    sync_result = await connector.sync(db, str(integration.id))

                    integration.last_sync_at = sync_result.last_sync
                    if sync_result.errors:
                        integration.status = IntegrationStatus.ERROR
                        integration.last_error = "; ".join(sync_result.errors[:3])
                    else:
                        integration.status = IntegrationStatus.ACTIVE
                        integration.last_error = None

                    logger.info(
                        "integration_synced",
                        integration_id=str(integration.id),
                        type=integration.integration_type.value,
                        items=sync_result.items_synced,
                    )

                except Exception as e:
                    integration.status = IntegrationStatus.ERROR
                    integration.last_error = str(e)
                    logger.error("integration_sync_error", integration_id=str(integration.id), error=str(e))

            await db.commit()

        except Exception as e:
            await db.rollback()
            logger.error("sync_cycle_error", error=str(e))


if __name__ == "__main__":
    asyncio.run(run_integration_worker())
