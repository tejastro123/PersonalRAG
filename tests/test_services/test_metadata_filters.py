import pytest

from src.services.retrieval.hybrid import HybridRetriever


def test_apply_filters_empty():
    retriever = HybridRetriever()
    clauses = ["base_clause"]
    params = {}
    retriever._apply_filters(clauses, params, None)
    assert len(clauses) == 1
    assert params == {}


def test_apply_filters_content_type():
    retriever = HybridRetriever()
    clauses = ["base_clause"]
    params = {}
    retriever._apply_filters(clauses, params, {"content_type": "pdf"})
    assert "d.content_type = :content_type" in clauses
    assert params["content_type"] == "pdf"


def test_apply_filters_date_range():
    retriever = HybridRetriever()
    clauses = ["base_clause"]
    params = {}
    retriever._apply_filters(clauses, params, {
        "created_after": "2024-01-01",
        "created_before": "2024-12-31",
    })
    assert any("created_after" in c for c in clauses)
    assert any("created_before" in c for c in clauses)
    assert params["created_after"] == "2024-01-01"


def test_apply_filters_document_ids():
    retriever = HybridRetriever()
    clauses = ["base_clause"]
    params = {}
    retriever._apply_filters(clauses, params, {
        "document_ids": ["id1", "id2", "id3"],
    })
    assert any("IN" in c for c in clauses)
    assert params["doc_id_0"] == "id1"
    assert params["doc_id_1"] == "id2"
    assert params["doc_id_2"] == "id3"


def test_apply_filters_metadata():
    retriever = HybridRetriever()
    clauses = ["base_clause"]
    params = {}
    retriever._apply_filters(clauses, params, {
        "metadata": {"author": "john", "category": "finance"},
    })
    assert any("meta_author_key" in c for c in clauses)
    assert params["meta_author_key"] == "author"
    assert params["meta_author_value"] == "john"
