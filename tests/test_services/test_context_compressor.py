import pytest

from src.services.retrieval.context_compressor import ContextCompressor


@pytest.mark.asyncio
async def test_compress_short_text_returns_unchanged():
    compressor = ContextCompressor()
    text = "Short text that fits within limits."
    result = await compressor.compress("query", text, max_tokens=200)
    assert result.is_relevant is True
    assert result.compressed == text
    assert result.compression_ratio == 1.0


@pytest.mark.asyncio
async def test_compress_empty_text():
    compressor = ContextCompressor()
    result = await compressor.compress("query", "")
    assert result.is_relevant is False


def test_estimate_tokens():
    compressor = ContextCompressor()
    tokens = compressor._estimate_tokens("This is a test sentence with seven words.")
    assert tokens > 0
    assert tokens < 20


@pytest.mark.asyncio
async def test_compress_batch():
    compressor = ContextCompressor()
    contexts = [
        "First short context.",
        "Second short context.",
        "Third short context that is also brief.",
    ]
    results = await compressor.compress_batch("test query", contexts)
    assert len(results) == 3
    assert all(r.is_relevant for r in results)
