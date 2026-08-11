import pytest
from datetime import datetime, timedelta

from src.services.memory.expiration import MemoryExpirationService, ExpirationPolicy, DEFAULT_POLICIES
from src.models.memory import MemoryType


def test_default_policies_exist():
    assert MemoryType.EPISODIC in DEFAULT_POLICIES
    assert MemoryType.SEMANTIC in DEFAULT_POLICIES
    assert MemoryType.PREFERENCE in DEFAULT_POLICIES
    assert MemoryType.PROCEDURAL in DEFAULT_POLICIES
    assert MemoryType.TASK in DEFAULT_POLICIES


def test_episodic_has_ttl():
    policy = DEFAULT_POLICIES[MemoryType.EPISODIC]
    assert policy.ttl_days is not None
    assert policy.auto_deactivate is True


def test_semantic_no_ttl():
    policy = DEFAULT_POLICIES[MemoryType.SEMANTIC]
    assert policy.ttl_days is None


def test_task_short_ttl():
    policy = DEFAULT_POLICIES[MemoryType.TASK]
    assert policy.ttl_days == 30


def test_cleanup_result_dataclass():
    from src.services.memory.expiration import CleanupResult
    result = CleanupResult(expired_count=5, deactivated_count=3, archived_ids=[])
    assert result.expired_count == 5
    assert result.deactivated_count == 3
