import uuid
from dataclasses import dataclass
from datetime import datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from src.models.document import Document, DocumentChunk, DocumentStatus
from src.services.embeddings import embedding_service
from src.services.ingestion.chunker import chunker
from src.services.ingestion.hierarchical_chunker import hierarchical_chunker
from src.services.ingestion.parsers import parser
from src.services.storage import storage_service

logger = structlog.get_logger(__name__)


@dataclass
class IngestionResult:
    document_id: uuid.UUID
    status: DocumentStatus
    chunks_created: int
    parent_chunks_created: int
    error: str | None = None


class IngestionPipeline:
    async def ingest(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        filename: str,
        content: bytes,
        content_type: str,
        title: str | None = None,
        use_hierarchical: bool = True,
    ) -> IngestionResult:
        doc_id = uuid.uuid4()
        source_key = f"{workspace_id}/{doc_id}/{filename}"

        document = Document(
            id=doc_id,
            workspace_id=workspace_id,
            title=title or filename,
            source_key=source_key,
            content_type=content_type,
            file_size=len(content),
            status=DocumentStatus.PROCESSING,
        )
        db.add(document)
        await db.flush()

        try:
            await storage_service.upload(source_key, content, content_type)

            parsed = await parser.parse(content, content_type, filename)

            if use_hierarchical:
                total_chunks = await self._index_hierarchical(db, doc_id, parsed)
                parent_count = total_chunks["parent_count"]
                child_count = total_chunks["child_count"]
            else:
                child_count = await self._index_flat(db, doc_id, parsed)
                parent_count = 0

            extraction_result = await self._extract_knowledge(
                db, workspace_id, doc_id, parsed
            )

            document.status = DocumentStatus.INDEXED
            document.chunk_count = child_count
            document.metadata_ = {
                **parsed.metadata,
                "chunking_strategy": "hierarchical" if use_hierarchical else "flat",
                "parent_chunks": parent_count,
                "entities_extracted": extraction_result.get("entities_extracted", 0),
                "relationships_extracted": extraction_result.get("relationships_extracted", 0),
            }

            logger.info(
                "ingestion_complete",
                document_id=str(doc_id),
                chunks_created=child_count,
                parent_chunks=parent_count,
                entities=extraction_result.get("entities_extracted", 0),
            )

            return IngestionResult(
                document_id=doc_id,
                status=DocumentStatus.INDEXED,
                chunks_created=child_count,
                parent_chunks_created=parent_count,
            )

        except Exception as e:
            document.status = DocumentStatus.FAILED
            document.error_message = str(e)
            logger.error("ingestion_failed", document_id=str(doc_id), error=str(e))

            return IngestionResult(
                document_id=doc_id,
                status=DocumentStatus.FAILED,
                chunks_created=0,
                parent_chunks_created=0,
                error=str(e),
            )

    async def _index_hierarchical(self, db: AsyncSession, doc_id: uuid.UUID, parsed) -> dict:
        if parsed.sections:
            parents = hierarchical_chunker.chunk_sections_hierarchical(
                parsed.sections, parsed.metadata
            )
        else:
            parents = hierarchical_chunker.chunk_hierarchical(parsed.text, parsed.metadata)

        total_children = 0
        for parent in parents:
            parent_chunk = DocumentChunk(
                document_id=doc_id,
                chunk_index=parent.id,
                content=parent.content,
                content_hash=parent.content_hash,
                token_count=parent.token_count,
                metadata_={
                    **parent.metadata,
                    "is_parent": True,
                    "child_count": len(parent.children),
                },
            )
            db.add(parent_chunk)
            await db.flush()

            parent_embedding = await embedding_service.embed(parent.content)
            parent_chunk.embedding = parent_embedding

            for child in parent.children:
                child_embedding = await embedding_service.embed(child.content)
                db.add(DocumentChunk(
                    document_id=doc_id,
                    chunk_index=child.id,
                    content=child.content,
                    content_hash=child.content_hash,
                    token_count=child.token_count,
                    embedding=child_embedding,
                    metadata_=child.metadata,
                    parent_chunk_id=parent_chunk.id,
                ))
                total_children += 1

        return {"parent_count": len(parents), "child_count": total_children}

    async def _index_flat(self, db: AsyncSession, doc_id: uuid.UUID, parsed) -> int:
        if parsed.sections:
            chunks = chunker.chunk_sections(parsed.sections, parsed.metadata)
        else:
            chunks = chunker.chunk_text(parsed.text, parsed.metadata)

        texts = [c.content for c in chunks]
        embeddings = await embedding_service.embed_batch(texts)

        for chunk, embedding in zip(chunks, embeddings):
            db.add(DocumentChunk(
                document_id=doc_id,
                chunk_index=chunk.index,
                content=chunk.content,
                content_hash=chunk.content_hash,
                token_count=int(chunk.token_count),
                embedding=embedding,
                metadata_=chunk.metadata,
            ))

        return len(chunks)

    async def _extract_knowledge(
        self, db: AsyncSession, workspace_id: uuid.UUID, doc_id: uuid.UUID, parsed
    ) -> dict:
        from src.services.knowledge import knowledge_graph

        sections = parsed.sections or [{"heading": "Document", "text": parsed.text}]

        total_entities = 0
        total_relationships = 0

        for section in sections[:10]:
            result = await knowledge_graph.ingest_extraction(
                db=db,
                workspace_id=workspace_id,
                document_id=doc_id,
                chunk_id=None,
                text=section.get("text", "")[:4000],
            )
            total_entities += result.get("entities_extracted", 0)
            total_relationships += result.get("relationships_extracted", 0)

        return {
            "entities_extracted": total_entities,
            "relationships_extracted": total_relationships,
        }


ingestion_pipeline = IngestionPipeline()
