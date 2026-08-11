import json
import uuid
from dataclasses import dataclass, field
from typing import Any

import structlog

from src.models.knowledge import EntityType, RelationshipType
from src.services.llm import llm_service

logger = structlog.get_logger(__name__)

EXTRACTION_SYSTEM_PROMPT = """You are a knowledge extraction assistant. Given a text, extract entities and their relationships.

## Entity Types
- person: People, users, contacts
- organization: Companies, teams, institutions
- project: Projects, initiatives
- product: Products, services
- location: Places, cities, countries
- event: Meetings, deadlines, milestones
- concept: Ideas, topics, domains
- technology: Tools, frameworks, languages
- transaction: Financial transactions, purchases

## Relationship Types
- works_on: Person → Project
- works_for: Person → Organization
- owns: Person/Org → Product/Project
- located_in: Entity → Location
- part_of: Entity → Entity (hierarchy)
- created_by: Entity → Person/Org
- mentions: Entity → Entity (reference)
- depends_on: Entity → Entity
- related_to: Entity → Entity (generic)
- participated_in: Person → Event

## Output Format (JSON)
Return ONLY a JSON object with this structure:
{
  "entities": [
    {"name": "Entity Name", "type": "entity_type", "description": "brief description"}
  ],
  "relationships": [
    {"source": "Entity Name", "target": "Entity Name", "type": "relationship_type", "confidence": 0.9}
  ]
}

If no entities found, return {"entities": [], "relationships": []}"""


@dataclass
class ExtractedEntity:
    name: str
    entity_type: EntityType
    description: str | None = None
    properties: dict = field(default_factory=dict)


@dataclass
class ExtractedRelationship:
    source_name: str
    target_name: str
    relationship_type: RelationshipType
    confidence: float = 0.8
    properties: dict = field(default_factory=dict)


@dataclass
class ExtractionResult:
    entities: list[ExtractedEntity]
    relationships: list[ExtractedRelationship]
    raw_text_length: int


class EntityExtractor:
    async def extract(self, text: str) -> ExtractionResult:
        if not text.strip():
            return ExtractionResult(entities=[], relationships=[], raw_text_length=0)

        try:
            response = await llm_service.generate(
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": text[:8000]}],
                temperature=0.1,
            )

            parsed = self._parse_response(response)

            entities = [
                ExtractedEntity(
                    name=e["name"],
                    entity_type=self._resolve_entity_type(e.get("type", "concept")),
                    description=e.get("description"),
                    properties={k: v for k, v in e.items() if k not in ("name", "type", "description")},
                )
                for e in parsed.get("entities", [])
            ]

            relationships = [
                ExtractedRelationship(
                    source_name=r["source"],
                    target_name=r["target"],
                    relationship_type=self._resolve_relationship_type(r.get("type", "related_to")),
                    confidence=r.get("confidence", 0.8),
                    properties={k: v for k, v in r.items()
                               if k not in ("source", "target", "type", "confidence")},
                )
                for r in parsed.get("relationships", [])
            ]

            logger.info(
                "extraction_complete",
                entities_count=len(entities),
                relationships_count=len(relationships),
            )

            return ExtractionResult(
                entities=entities,
                relationships=relationships,
                raw_text_length=len(text),
            )

        except Exception as e:
            logger.error("extraction_failed", error=str(e))
            return ExtractionResult(entities=[], relationships=[], raw_text_length=len(text))

    def _parse_response(self, response: str) -> dict:
        import re

        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        logger.warning("failed_to_parse_extraction_response")
        return {"entities": [], "relationships": []}

    def _resolve_entity_type(self, type_str: str) -> EntityType:
        type_map = {t.value: t for t in EntityType}
        return type_map.get(type_str.lower(), EntityType.CONCEPT)

    def _resolve_relationship_type(self, type_str: str) -> RelationshipType:
        type_map = {t.value: t for t in RelationshipType}
        return type_map.get(type_str.lower(), RelationshipType.RELATED_TO)


entity_extractor = EntityExtractor()
