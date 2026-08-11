import pytest

from src.services.ingestion.chunker import SemanticChunker, chunker


def test_chunk_small_text():
    text = "This is a short text. It should be a single chunk."
    chunks = chunker.chunk_text(text)
    assert len(chunks) >= 1
    assert all(len(c.content) > 0 for c in chunks)


def test_chunk_large_text():
    paragraphs = [f"This is paragraph {i}. " * 20 for i in range(50)]
    text = "\n\n".join(paragraphs)
    chunks = chunker.chunk_text(text)
    assert len(chunks) > 1


def test_chunk_preserves_content():
    text = "Unique word xyzabc123 appears here. " * 100
    chunks = chunker.chunk_text(text)
    combined = " ".join(c.content for c in chunks)
    assert "xyzabc123" in combined


def test_chunk_sections():
    sections = [
        {"heading": "Intro", "text": "Introduction text here. " * 50},
        {"heading": "Body", "text": "Body content here. " * 50},
    ]
    chunks = chunker.chunk_sections(sections)
    assert len(chunks) >= 2
    headings = [c.metadata.get("section_heading") for c in chunks]
    assert "Intro" in headings
    assert "Body" in headings
