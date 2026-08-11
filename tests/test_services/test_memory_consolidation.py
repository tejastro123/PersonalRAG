import pytest

from src.services.memory.consolidation import MemoryConsolidationService


def test_text_similarity_identical():
    service = MemoryConsolidationService()
    sim = service._text_similarity("hello world", "hello world")
    assert sim == 1.0


def test_text_similarity_different():
    service = MemoryConsolidationService()
    sim = service._text_similarity("hello world", "foo bar baz")
    assert sim == 0.0


def test_text_similarity_partial():
    service = MemoryConsolidationService()
    sim = service._text_similarity("hello world foo", "hello world bar")
    assert 0.0 < sim < 1.0


def test_text_similarity_empty():
    service = MemoryConsolidationService()
    sim = service._text_similarity("", "hello")
    assert sim == 0.0


def test_group_similarity_single():
    service = MemoryConsolidationService()
    sim = service._group_similarity(["only one"])
    assert sim == 1.0


def test_group_similarity_multiple():
    service = MemoryConsolidationService()
    contents = [
        "Python is a programming language",
        "Python programming language overview",
        "Learn Python coding",
    ]
    sim = service._group_similarity(contents)
    assert 0.0 < sim <= 1.0
