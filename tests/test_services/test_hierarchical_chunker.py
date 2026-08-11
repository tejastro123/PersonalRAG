import pytest

from src.services.ingestion.hierarchical_chunker import HierarchicalChunker, hierarchical_chunker


def test_chunk_hierarchical_small_text():
    text = "This is a short document with minimal content."
    parents = hierarchical_chunker.chunk_hierarchical(text)
    assert len(parents) >= 1
    for parent in parents:
        assert parent.content_hash
        assert parent.token_count > 0


def test_chunk_hierarchical_creates_parents_and_children():
    paragraphs = [f"This is paragraph number {i}. " * 30 for i in range(20)]
    text = "\n\n".join(paragraphs)

    parents = hierarchical_chunker.chunk_hierarchical(text)
    assert len(parents) >= 1

    for parent in parents:
        assert len(parent.children) >= 1
        assert parent.metadata.get("child_count") == len(parent.children)

        for child in parent.children:
            assert child.parent_id == parent.id
            assert len(child.content) > 0


def test_hierarchical_vs_flat_ratio():
    paragraphs = [f"Paragraph {i} with some content here. " * 50 for i in range(30)]
    text = "\n\n".join(paragraphs)

    parents = hierarchical_chunker.chunk_hierarchical(text)
    total_children = sum(len(p.children) for p in parents)

    assert total_children > len(parents)


def test_chunk_sections_hierarchical():
    sections = [
        {"heading": "Introduction", "text": "Intro content here. " * 100},
        {"heading": "Methods", "text": "Methods section content. " * 100},
        {"heading": "Results", "text": "Results and findings. " * 100},
    ]

    parents = hierarchical_chunker.chunk_sections_hierarchical(sections)
    assert len(parents) >= 3

    headings = set()
    for parent in parents:
        heading = parent.metadata.get("section_heading")
        if heading:
            headings.add(heading)

    assert "Introduction" in headings
    assert "Methods" in headings
    assert "Results" in headings


def test_child_chunks_are_smaller_than_parents():
    paragraphs = [f"This is paragraph {i} with meaningful content. " * 20 for i in range(10)]
    text = "\n\n".join(paragraphs)

    parents = hierarchical_chunker.chunk_hierarchical(text)
    for parent in parents:
        for child in parent.children:
            assert len(child.content) <= len(parent.content)
