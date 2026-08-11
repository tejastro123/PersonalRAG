import pytest

from src.services.integrations.base import IntegrationRegistry, BaseIntegration, SyncResult
from src.services.integrations.email import EmailIntegration
from src.services.integrations.calendar import CalendarIntegration
from src.services.integrations.github import GitHubIntegration
from src.services.integrations.cloud_storage import CloudStorageIntegration
from src.services.integrations.register import register_all_integrations
from src.models.integration import IntegrationType


def test_register_all_integrations():
    register_all_integrations()
    from src.services.integrations.base import integration_registry
    types = integration_registry.list_types()
    assert IntegrationType.EMAIL in types
    assert IntegrationType.CALENDAR in types
    assert IntegrationType.GITHUB in types
    assert IntegrationType.CLOUD_STORAGE in types


def test_email_to_document_with_body():
    integration = EmailIntegration({}, {})
    doc = integration.to_document({
        "subject": "Test Email",
        "from": "sender@example.com",
        "to": "receiver@example.com",
        "date": "2024-01-01",
        "body": "This is the email body",
    })
    assert doc is not None
    assert doc["title"] == "Test Email"
    assert "sender@example.com" in doc["content"]


def test_email_to_document_without_body():
    integration = EmailIntegration({}, {})
    doc = integration.to_document({"subject": "No Body"})
    assert doc is None


def test_calendar_to_document():
    integration = CalendarIntegration({}, {})
    doc = integration.to_document({
        "title": "Team Meeting",
        "start": "2024-01-01T10:00:00Z",
        "end": "2024-01-01T11:00:00Z",
        "location": "Office",
        "description": "Weekly sync",
    })
    assert doc is not None
    assert doc["title"] == "Team Meeting"
    assert "Office" in doc["content"]


def test_github_to_document_issue():
    integration = GitHubIntegration({}, {})
    doc = integration.to_document({
        "type": "issue",
        "title": "Bug fix needed",
        "repo": "user/repo",
        "number": 42,
        "state": "open",
        "body": "There is a bug",
    })
    assert doc is not None
    assert "[Issue]" in doc["title"]
    assert "Bug fix needed" in doc["content"]


def test_github_to_document_pr():
    integration = GitHubIntegration({}, {})
    doc = integration.to_document({
        "type": "pr",
        "title": "Add new feature",
        "repo": "user/repo",
        "number": 99,
        "state": "open",
        "body": "This PR adds a feature",
    })
    assert doc is not None
    assert "[PR]" in doc["title"]


def test_cloud_storage_to_document():
    integration = CloudStorageIntegration({}, {})
    doc = integration.to_document({
        "name": "report.pdf",
        "mime_type": "application/pdf",
        "size": 1024000,
    })
    assert doc is not None
    assert doc["title"] == "report.pdf"


def test_sync_result_dataclass():
    result = SyncResult(items_synced=5, errors=["error1"], last_sync=None)
    assert result.items_synced == 5
    assert len(result.errors) == 1
