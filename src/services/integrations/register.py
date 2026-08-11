from src.services.integrations.base import integration_registry
from src.services.integrations.email import EmailIntegration
from src.services.integrations.calendar import CalendarIntegration
from src.services.integrations.github import GitHubIntegration
from src.services.integrations.cloud_storage import CloudStorageIntegration
from src.models.integration import IntegrationType


def register_all_integrations():
    integration_registry.register(IntegrationType.EMAIL, EmailIntegration)
    integration_registry.register(IntegrationType.CALENDAR, CalendarIntegration)
    integration_registry.register(IntegrationType.GITHUB, GitHubIntegration)
    integration_registry.register(IntegrationType.CLOUD_STORAGE, CloudStorageIntegration)
