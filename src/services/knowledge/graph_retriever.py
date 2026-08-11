import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.knowledge import Entity, Relationship
from src.services.embeddings import embedding_service
from src.services.retrieval.hybrid import retriever as hybrid_retriever

logger = structlog.get_logger(__name__)


@dataclass
class EntityMatch:
    entity_id: uuid.UUID
    name: str
    entity_type: str
    score: float
    connected_entities: list[dict]
    connected_documents: list[uuid.UUID]


class GraphRetriever:
    async def search_by_entity(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        entity_name: str,
        max_hops: int = 2,
    ) -> EntityMatch | None:
        result = await db.execute(
            select(Entity).where(
                Entity.workspace_id == workspace_id,
                Entity.name.ilike(f"%{entity_name}%"),
            ).order_by(Entity.importance.desc())
        )
        entity = result.scalars().first()

        if not entity:
            return None

        connected = self._get_connected(entity, max_hops)
        connected_doc_ids = await self._get_connected_documents(db, entity)

        return EntityMatch(
            entity_id=entity.id,
            name=entity.name,
            entity_type=entity.entity_type.value,
            score=entity.importance,
            connected_entities=connected,
            connected_documents=connected_doc_ids,
        )

    async def hybrid_entity_retrieval(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str,
        top_k: int = 10,
    ) -> list[dict]:
        base_results = await hybrid_retriever.retrieve(
            db, workspace_id, query, top_k
        )

        entity_results = await self._entity_based_retrieval(
            db, workspace_id, query, top_k
        )

        seen_doc_ids = {r.document_id for r in base_results}
        for er in entity_results:
            if er["document_id"] not in seen_doc_ids:
                base_results.append(er)

        return base_results[:top_k]

    async def _entity_based_retrieval(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str,
        top_k: int,
    ) -> list[dict]:
        result = await db.execute(
            select(Entity).where(
                Entity.workspace_id == workspace_id,
                Entity.name.ilike(f"%{query}%"),
            ).order_by(Entity.importance.desc()).limit(5)
        )
        entities = result.scalars().all()

        if not entities:
            return []

        doc_ids = set()
        for entity in entities:
            for mention in await db.execute(
                select(__import__('src.models.knowledge', fromlist=['EntityMention']).EntityMention)
                .where(__import__('src.models.knowledge', fromlist=['EntityMention']).EntityMention.entity_id == entity.id)
            ):
                doc_ids.add(mention.document_id)

        results = []
        for doc_id in list(doc_ids)[:top_k]:
            from src.models.document import Document
            doc_result = await db.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_result.scalar_one_or_none()
            if doc:
                results.append(type('Result', (), {
                    'chunk_id': None,
                    'document_id': doc.id,
                    'document_title': doc.title,
                    'content': f"Document: {doc.title} (linked via entity)",
                    'score': 0.5,
                    'metadata': {"source": "knowledge_graph"},
                })())

        return results

    def _get_connected(self, entity: Entity, max_hops: int) -> list[dict]:
        connected = []
        seen = {entity.id}

        for rel in entity.outgoing_relationships:
            if rel.target_id not in seen and max_hops > 0:
                seen.add(rel.target_id)
                connected.append({
                    "entity_id": str(rel.target_id),
                    "name": rel.target.name if rel.target else "Unknown",
                    "relationship": rel.relationship_type.value,
                    "direction": "outgoing",
                })

        for rel in entity.incoming_relationships:
            if rel.source_id not in seen and max_hops > 0:
                seen.add(rel.source_id)
                connected.append({
                    "entity_id": str(rel.source_id),
                    "name": rel.source.name if rel.source else "Unknown",
                    "relationship": rel.relationship_type.value,
                    "direction": "incoming",
                })

        return connected

    async def _get_connected_documents(
        self, db: AsyncSession, entity: Entity
    ) -> list[uuid.UUID]:
        from src.models.knowledge import EntityMention
        result = await db.execute(
            select(EntityMention.document_id).where(
                EntityMention.entity_id == entity.id
            ).distinct()
        )
        return [row[0] for row in result.all()]


graph_retriever = GraphRetriever()
