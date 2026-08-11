import pytest

from src.services.retrieval.query_rewriter import QueryRewriter


@pytest.mark.asyncio
async def test_rewrite_short_query():
    rewriter = QueryRewriter()
    result = await rewriter.rewrite("hi")
    assert result.original == "hi"
    assert result.variations == ["hi"]
    assert result.expanded_terms == []


@pytest.mark.asyncio
async def test_rewrite_complex_query():
    rewriter = QueryRewriter()
    result = await rewriter.rewrite("How do I deploy my application to kubernetes?")
    assert result.original.startswith("How do I deploy")
    assert len(result.variations) >= 1


def test_parse_response_valid_json():
    rewriter = QueryRewriter()
    response = '["kubernetes deployment guide", "deploying apps on k8s"]'
    variations = rewriter._parse_response(response, "fallback")
    assert "fallback" in variations


def test_parse_response_plain_text():
    rewriter = QueryRewriter()
    response = "- kubernetes guide\n- deployment steps"
    variations = rewriter._parse_response(response, "fallback")
    assert "fallback" in variations
    assert len(variations) >= 2


def test_extract_expanded_terms():
    rewriter = QueryRewriter()
    original = "deploy kubernetes"
    variations = ["kubernetes deployment guide", "k8s orchestration"]
    expanded = rewriter._extract_expanded_terms(original, variations)
    assert "deployment" in expanded or "guide" in expanded
