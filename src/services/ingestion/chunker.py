import hashlib
import re
from dataclasses import dataclass

import structlog

from config.settings import get_settings

logger = structlog.get_logger(__name__)


@dataclass
class Chunk:
    content: str
    index: int
    token_count: int
    content_hash: str
    metadata: dict
    parent_index: int | None = None


class SemanticChunker:
    def __init__(self):
        self.settings = get_settings()
        self.chunk_size = self.settings.chunk_size
        self.chunk_overlap = self.settings.chunk_overlap

    def chunk_text(self, text: str, metadata: dict | None = None) -> list[Chunk]:
        base_metadata = metadata or {}

        paragraphs = self._split_paragraphs(text)
        chunks = self._merge_paragraphs_into_chunks(paragraphs)

        result = []
        for idx, chunk_text in enumerate(chunks):
            result.append(Chunk(
                content=chunk_text.strip(),
                index=idx,
                token_count=self._estimate_tokens(chunk_text),
                content_hash=hashlib.sha256(chunk_text.encode()).hexdigest(),
                metadata={
                    **base_metadata,
                    "chunk_index": idx,
                    "char_count": len(chunk_text),
                },
            ))

        logger.info(
            "chunked_document",
            total_chunks=len(result),
            avg_chunk_size=sum(len(c.content) for c in result) / max(len(result), 1),
        )
        return result

    def chunk_sections(self, sections: list[dict], metadata: dict | None = None) -> list[Chunk]:
        chunks = []
        global_index = 0

        for section in sections:
            section_text = section.get("text", "")
            section_meta = {
                **(metadata or {}),
                "section_heading": section.get("heading", ""),
            }

            section_chunks = self.chunk_text(section_text, section_meta)
            for chunk in section_chunks:
                chunk.index = global_index
                chunk.metadata["chunk_index"] = global_index
                global_index += 1

            chunks.extend(section_chunks)

        return chunks

    def _split_paragraphs(self, text: str) -> list[str]:
        paragraphs = re.split(r'\n\s*\n', text)
        return [p.strip() for p in paragraphs if p.strip()]

    def _merge_paragraphs_into_chunks(self, paragraphs: list[str]) -> list[str]:
        chunks = []
        current_chunk: list[str] = []
        current_size = 0

        for para in paragraphs:
            para_size = len(para)

            if current_size + para_size > self.chunk_size and current_chunk:
                chunks.append("\n\n".join(current_chunk))

                if self.chunk_overlap > 0 and current_chunk:
                    overlap_text = "\n\n".join(current_chunk)[-self.chunk_overlap:]
                    current_chunk = [overlap_text] if overlap_text else []
                    current_size = len(current_chunk[0]) if current_chunk else 0
                else:
                    current_chunk = []
                    current_size = 0

            current_chunk.append(para)
            current_size += para_size

        if current_chunk:
            chunks.append("\n\n".join(current_chunk))

        return chunks

    def _estimate_tokens(self, text: str) -> int:
        return len(text.split()) * 1.3


chunker = SemanticChunker()
