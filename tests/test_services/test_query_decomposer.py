import pytest

from src.services.retrieval.query_decomposer import QueryDecomposer


def test_should_not_decompose_simple_query():
    decomposer = QueryDecomposer()
    assert decomposer._should_decompose("What is Python?") is False


def test_should_decompose_complex_query():
    decomposer = QueryDecomposer()
    query = "Compare the performance of Python and Rust for web servers and tell me which is faster"
    assert decomposer._should_decompose(query) is True


def test_should_decompose_multiple_questions():
    decomposer = QueryDecomposer()
    query = "What is Kubernetes? How does Docker work? What about Podman?"
    assert decomposer._should_decompose(query) is True


def test_should_decompose_with_enumeration():
    decomposer = QueryDecomposer()
    query = "First explain the benefits of using a vector database. Second, compare the costs and performance tradeoffs."
    assert decomposer._should_decompose(query) is True


@pytest.mark.asyncio
async def test_decompose_simple_returns_unchanged():
    decomposer = QueryDecomposer()
    result = await decomposer.decompose("What is Python?")
    assert result.is_composed is False
    assert result.sub_queries == ["What is Python?"]


def test_parse_response_valid_json():
    decomposer = QueryDecomposer()
    response = '["Python performance", "Rust performance"]'
    sub_queries = decomposer._parse_response(response, "fallback")
    assert len(sub_queries) == 2


def test_parse_response_plain_text():
    decomposer = QueryDecomposer()
    response = "- Python performance\n- Rust performance\n- Comparison"
    sub_queries = decomposer._parse_response(response, "fallback")
    assert len(sub_queries) >= 2
