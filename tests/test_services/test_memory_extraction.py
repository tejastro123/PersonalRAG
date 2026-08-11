import pytest

from src.services.memory.extraction import MemoryExtractionService
from src.models.memory import MemoryType


def test_parse_empty_response():
    service = MemoryExtractionService()
    result = service._parse_response("No memories found.")
    assert result == []


def test_parse_valid_response():
    service = MemoryExtractionService()
    response = '[{"type": "preference", "content": "User prefers Python", "importance": 0.8}]'
    result = service._parse_response(response)
    assert len(result) == 1
    assert result[0].memory_type == MemoryType.PREFERENCE
    assert result[0].content == "User prefers Python"


def test_parse_multiple_memories():
    service = MemoryExtractionService()
    response = '''[
        {"type": "semantic", "content": "User knows FastAPI", "importance": 0.7},
        {"type": "task", "content": "User needs to finish report", "importance": 0.9}
    ]'''
    result = service._parse_response(response)
    assert len(result) == 2


def test_parse_invalid_json():
    service = MemoryExtractionService()
    result = service._parse_response("This is not JSON")
    assert result == []


def test_parse_importance_clamping():
    service = MemoryExtractionService()
    response = '[{"type": "semantic", "content": "test", "importance": 1.5}]'
    result = service._parse_response(response)
    assert len(result) == 1
    assert result[0].importance == 1.0


def test_resolve_type():
    service = MemoryExtractionService()
    assert service._resolve_type("preference") == MemoryType.PREFERENCE
    assert service._resolve_type("episodic") == MemoryType.EPISODIC
    assert service._resolve_type("unknown") == MemoryType.SEMANTIC
