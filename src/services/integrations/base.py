import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.integration import Integration, IntegrationStatus, IntegrationType, SyncedItem

logger = structlog.get_logger(__name__)


@dataclass
class SyncResult:
    items_synced: int
    errors: list[str] = field(default_factory=list)
    last_sync: datetime | None = None


class BaseIntegration(ABC):
    integration_type: IntegrationType

    def __init__(self, config: dict, credentials: dict):
        self.config = config
        self.credentials = credentials

    @abstractmethod
    async def test_connection(self) -> bool:
        pass

    @abstractmethod
    async def sync(self, db: AsyncSession, integration_id: uuid.UUID) -> SyncResult:
        pass

    @abstractmethod
    async def to_document(self, item: dict) -> dict | None:
        pass


class IntegrationRegistry:
    def __init__(self):
        self._integrations: dict[IntegrationType, type[BaseIntegration]] = {}

    def register(self, integration_type: IntegrationType, cls: type[BaseIntegration]):
        self._integrations[integration_type] = cls
        logger.info("integration_registered", type=integration_type.value)

    def create(self, integration_type: IntegrationType, config: dict, credentials: dict) -> BaseIntegration:
        cls = self._integrations.get(integration_type)
        if not cls:
            raise ValueError(f"No integration registered for type: {integration_type}")
        return cls(config, credentials)

    def list_types(self) -> list[IntegrationType]:
        return list(self._integrations.keys())


integration_registry = IntegrationRegistry()
