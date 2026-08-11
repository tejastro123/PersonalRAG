import pytest

from src.services.knowledge.graph_retriever import GraphRetriever


def test_get_connected_empty():
    retriever = GraphRetriever()

    class FakeEntity:
        id = "entity-1"
        outgoing_relationships = []
        incoming_relationships = []

    connected = retriever._get_connected(FakeEntity(), max_hops=2)
    assert connected == []


def test_get_connected_with_relationships():
    retriever = GraphRetriever()

    class FakeTarget:
        id = "entity-2"
        name = "Target Entity"

    class FakeRel:
        target_id = "entity-2"
        source_id = "entity-1"
        relationship_type = type('T', (), {'value': 'works_on'})()
        target = FakeTarget()
        source = None

    class FakeEntity:
        id = "entity-1"
        outgoing_relationships = [FakeRel()]
        incoming_relationships = []

    connected = retriever._get_connected(FakeEntity(), max_hops=2)
    assert len(connected) == 1
    assert connected[0]["name"] == "Target Entity"
    assert connected[0]["direction"] == "outgoing"
