import hashlib
from dataclasses import dataclass, field
from typing import Sequence

import structlog

from config.settings import get_settings
from src.services.ingestion.chunker import Chunk

logger = structlog.get_logger(__name__)


@dataclass
class ParentChunk:
    id: int
    content: str
    content_hash: str
    token_count: int
    metadata: dict
    children: list["ChildChunk"] = field(default_factory=list)


@dataclass
class ChildChunk:
    id: int
    content: str
    content_hash: str
    token_count: int
    metadata: dict
    parent_id: int
    chunk_index: int = 0


class HierarchicalChunker:
    def __init__(self):
        settings = get_settings()
        self.parent_chunk_size = settings.chunk_size * 4
        self.child_chunk_size = settings.chunk_size
        self.overlap = settings.chunk_overlap

    def chunk_hierarchical(
        self,
        text: str,
        metadata: dict | None = None,
    ) -> list[ParentChunk]:
        base_metadata = metadata or {}

        parent_texts = self._split_into_parents(text)
        parents = []

        global_child_index = 0
        for parent_idx, parent_text in enumerate(parent_texts):
            parent_hash = hashlib.sha256(parent_text.encode()).hexdigest()

            children = self._create_children(
                parent_text=parent_text,
                parent_id=parent_idx,
                base_metadata=base_metadata,
                global_index=global_child_index,
            )
            global_child_index += len(children)

            parent = ParentChunk(
                id=parent_idx,
                content=parent_text,
                content_hash=parent_hash,
                token_count=self._estimate_tokens(parent_text),
                metadata={
                    **base_metadata,
                    "parent_index": parent_idx,
                    "char_count": len(parent_text),
                    "child_count": len(children),
                },
                children=children,
            )
            parents.append(parent)

        logger.info(
            "hierarchical_chunking_complete",
            parents=len(parents),
            total_children=sum(len(p.children) for p in parents),
        )
        return parents

    def chunk_sections_hierarchical(
        self,
        sections: list[dict],
        metadata: dict | None = None,
    ) -> list[ParentChunk]:
        all_parents = []
        global_parent_idx = 0

        for section in sections:
            section_text = section.get("text", "")
            section_meta = {
                **(metadata or {}),
                "section_heading": section.get("heading", ""),
            }

            section_parents = self.chunk_hierarchical(section_text, section_meta)
            for parent in section_parents:
                parent.id = global_parent_idx
                parent.metadata["parent_index"] = global_parent_idx
                for child in parent.children:
                    child.parent_id = global_parent_idx
                global_parent_idx += 1

            all_parents.extend(section_parents)

        return all_parents

    def _split_into_parents(self, text: str) -> list[str]:
        paragraphs = text.split("\n\n")
        parents = []
        current_parent = []
        current_size = 0

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue

            para_size = len(para)

            if current_size + para_size > self.parent_chunk_size and current_parent:
                parents.append("\n\n".join(current_parent))
                overlap_text = "\n\n".join(current_parent)[-self.overlap * 2:] if self.overlap > 0 else ""
                current_parent = [overlap_text] if overlap_text else []
                current_size = len(current_parent[0]) if current_parent else 0

            current_parent.append(para)
            current_size += para_size

        if current_parent:
            parents.append("\n\n".join(current_parent))

        return parents

    def _create_children(
        self,
        parent_text: str,
        parent_id: int,
        base_metadata: dict,
        global_index: int,
    ) -> list[ChildChunk]:
        sentences = self._split_sentences(parent_text)
        children = []
        current_chunk = []
        current_size = 0
        child_idx = 0

        for sentence in sentences:
            sentence_size = len(sentence)

            if current_size + sentence_size > self.child_chunk_size and current_chunk:
                content = " ".join(current_chunk)
                children.append(ChildChunk(
                    id=global_index + child_idx,
                    content=content,
                    content_hash=hashlib.sha256(content.encode()).hexdigest(),
                    token_count=self._estimate_tokens(content),
                    metadata={
                        **base_metadata,
                        "parent_id": parent_id,
                        "child_index": child_idx,
                        "char_count": len(content),
                    },
                    parent_id=parent_id,
                    chunk_index=child_idx,
                ))
                child_idx += 1

                if self.overlap > 0 and current_chunk:
                    overlap_text = " ".join(current_chunk)[-self.overlap:]
                    current_chunk = [overlap_text]
                    current_size = len(overlap_text)
                else:
                    current_chunk = []
                    current_size = 0

            current_chunk.append(sentence)
            current_size += sentence_size

        if current_chunk:
            content = " ".join(current_chunk)
            children.append(ChildChunk(
                id=global_index + child_idx,
                content=content,
                content_hash=hashlib.sha256(content.encode()).hexdigest(),
                token_count=self._estimate_tokens(content),
                metadata={
                    **base_metadata,
                    "parent_id": parent_id,
                    "child_index": child_idx,
                    "char_count": len(content),
                },
                parent_id=parent_id,
                chunk_index=child_idx,
            ))

        return children

    def _split_sentences(self, text: str) -> list[str]:
        import re
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    def _estimate_tokens(self, text: str) -> int:
        return int(len(text.split()) * 1.3)


hierarchical_chunker = HierarchicalChunker()
