from src.services.integrations.base import BaseIntegration, IntegrationRegistry, integration_registry
from src.services.integrations.email import EmailIntegration
from src.services.integrations.calendar import CalendarIntegration
from src.services.integrations.github import GitHubIntegration
from src.services.integrations.cloud_storage import CloudStorageIntegration

__all__ = [
    "BaseIntegration",
    "IntegrationRegistry",
    "integration_registry",
    "EmailIntegration",
    "CalendarIntegration",
    "GitHubIntegration",
    "CloudStorageIntegration",
]
