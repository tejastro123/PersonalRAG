import pytest

from src.services.knowledge.extractor import EntityExtractor
from src.models.knowledge import EntityType, RelationshipType


@pytest.mark.asyncio
async def test_extract_empty_text():
    extractor = EntityExtractor()
    result = await extractor.extract("")
    assert result.entities == []
    assert result.relationships == []


@pytest.mark.asyncio
async def test_extract_simple_text():
    extractor = EntityExtractor()
    text = "John works on Project Alpha at Google. Project Alpha uses Python and FastAPI."
    result = await extractor.extract(text)
    assert result.raw_text_length == len(text)


def test_parse_valid_json():
    extractor = EntityExtractor()
    response = '''
    {
        "entities": [
            {"name": "John", "type": "person"},
            {"name": "Project Alpha", "type": "project"}
        ],
        "relationships": [
            {"source": "John", "target": "Project Alpha", "type": "works_on", "confidence": 0.9}
        ]
    }
    '''
    parsed = extractor._parse_response(response)
    assert len(parsed["entities"]) == 2
    assert len(parsed["relationships"]) == 1


def test_parse_invalid_json():
    extractor = EntityExtractor()
    response = "No entities found in this text."
    parsed = extractor._parse_response(response)
    assert parsed == {"entities": [], "relationships": []}


def test_resolve_entity_type():
    extractor = EntityExtractor()
    assert extractor._resolve_entity_type("person") == EntityType.PERSON
    assert extractor._resolve_entity_type("organization") == EntityType.ORGANIZATION
    assert extractor._resolve_entity_type("unknown_type") == EntityType.CONCEPT


def test_resolve_relationship_type():
    extractor = EntityExtractor()
    assert extractor._resolve_relationship_type("works_on") == RelationshipType.WORKS_ON
    assert extractor._resolve_relationship_type("owns") == RelationshipType.OWNS
    assert extractor._resolve_relationship_type("unknown") == RelationshipType.RELATED_TO
