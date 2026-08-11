import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.knowledge import (
    Entity,
    EntityMention,
    EntityType,
    Fact,
    Relationship,
    RelationshipType,
)
from src.services.knowledge.extractor import (
    ExtractedEntity,
    ExtractedRelationship,
    entity_extractor,
)

logger = structlog.get_logger(__name__)


class KnowledgeGraphService:
    async def ingest_extraction(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        document_id: uuid.UUID,
        chunk_id: uuid.UUID | None,
        text: str,
    ) -> dict:
        extraction = await entity_extractor.extract(text)

        entity_id_map: dict[str, uuid.UUID] = {}

        for ext_entity in extraction.entities:
            entity_id = await self._upsert_entity(
                db, workspace_id, ext_entity
            )
            entity_id_map[ext_entity.name.lower()] = entity_id

            await self._record_mention(
                db, entity_id, document_id, chunk_id, ext_entity.name
            )

        relationships_created = 0
        for ext_rel in extraction.relationship:
            source_id = entity_id_map.get(ext_rel.source_name.lower())
            target_id = entity_id_map.get(ext_rel.target_name.lower())

            if source_id and target_id:
                await self._upsert_relationship(
                    db, workspace_id, source_id, target_id,
                    ext_rel.relationship_type, ext_rel.confidence,
                    document_id,
                )
                relationships_created += 1

        return {
            "entities_extracted": len(extraction.entities),
            "relationships_extracted": relationships_created,
        }

    async def _upsert_entity(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        extracted: ExtractedEntity,
    ) -> uuid.UUID:
        result = await db.execute(
            select(Entity).where(
                Entity.workspace_id == workspace_id,
                Entity.name == extracted.name,
                Entity.entity_type == extracted.entity_type,
            )
        )
        entity = result.scalar_one_or_none()

        if entity:
            entity.mention_count += 1
            entity.importance = min(1.0, entity.importance + 0.05)
            if extracted.description and not entity.description:
                entity.description = extracted.description
            await db.flush()
            return entity.id

        entity = Entity(
            workspace_id=workspace_id,
            name=extracted.name,
            entity_type=extracted.entity_type,
            description=extracted.description,
            properties=extracted.properties,
            importance=0.5,
            mention_count=1,
        )
        db.add(entity)
        await db.flush()
        return entity.id

    async def _upsert_relationship(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        source_id: uuid.UUID,
        target_id: uuid.UUID,
        rel_type: RelationshipType,
        confidence: float,
        document_id: uuid.UUID | None,
    ):
        result = await db.execute(
            select(Relationship).where(
                Relationship.source_id == source_id,
                Relationship.target_id == target_id,
                Relationship.relationship_type == rel_type,
            )
        )
        rel = result.scalar_one_or_none()

        if rel:
            rel.confidence = max(rel.confidence, confidence)
            await db.flush()
            return

        rel = Relationship(
            workspace_id=workspace_id,
            source_id=source_id,
            target_id=target_id,
            relationship_type=rel_type,
            confidence=confidence,
            source_document_id=document_id,
        )
        db.add(rel)
        await db.flush()

    async def _record_mention(
        self,
        db: AsyncSession,
        entity_id: uuid.UUID,
        document_id: uuid.UUID,
        chunk_id: uuid.UUID | None,
        mention_text: str,
    ):
        mention = EntityMention(
            entity_id=entity_id,
            document_id=document_id,
            chunk_id=chunk_id,
            mention_text=mention_text[:500],
        )
        db.add(mention)
        await db.flush()

    async def get_entity(
        self, db: AsyncSession, workspace_id: uuid.UUID, entity_id: uuid.UUID
    ) -> Entity | None:
        result = await db.execute(
            select(Entity).where(
                Entity.id == entity_id,
                Entity.workspace_id == workspace_id,
            )
        )
        return result.scalar_one_or_none()

    async def search_entities(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        query: str | None = None,
        entity_type: EntityType | None = None,
        limit: int = 20,
    ) -> list[Entity]:
        stmt = select(Entity).where(Entity.workspace_id == workspace_id)

        if query:
            stmt = stmt.where(Entity.name.ilike(f"%{query}%"))
        if entity_type:
            stmt = stmt.where(Entity.entity_type == entity_type)

        stmt = stmt.order_by(Entity.importance.desc()).limit(limit)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def get_entity_network(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        entity_id: uuid.UUID,
        depth: int = 2,
    ) -> dict:
        visited: set[uuid.UUID] = set()
        nodes: list[dict] = []
        edges: list[dict] = []

        async def traverse(e_id: uuid.UUID, current_depth: int):
            if current_depth > depth or e_id in visited:
                return
            visited.add(e_id)

            entity = await db.get(Entity, e_id)
            if not entity or entity.workspace_id != workspace_id:
                return

            nodes.append({
                "id": str(entity.id),
                "name": entity.name,
                "type": entity.entity_type.value,
                "importance": entity.importance,
            })

            for rel in entity.outgoing_relationships:
                edges.append({
                    "source": str(rel.source_id),
                    "target": str(rel.target_id),
                    "type": rel.relationship_type.value,
                    "confidence": rel.confidence,
                })
                await traverse(rel.target_id, current_depth + 1)

            for rel in entity.incoming_relationships:
                edges.append({
                    "source": str(rel.source_id),
                    "target": str(rel.target_id),
                    "type": rel.relationship_type.value,
                    "confidence": rel.confidence,
                })
                await traverse(rel.source_id, current_depth + 1)

        await traverse(entity_id, 0)

        return {"nodes": nodes, "edges": edges}

    async def get_all_relationships(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        limit: int = 100,
    ) -> list[Relationship]:
        result = await db.execute(
            select(Relationship)
            .where(Relationship.workspace_id == workspace_id)
            .order_by(Relationship.confidence.desc())
            .limit(limit)
        )
        return list(result.scalars().all())


knowledge_graph = KnowledgeGraphService()
