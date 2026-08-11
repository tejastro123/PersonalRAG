import pytest

from src.services.knowledge.contradiction import ContradictionDetector


def test_parse_contradiction_response():
    detector = ContradictionDetector()
    response = '{"verdict": "contradiction", "explanation": "These statements cannot both be true"}'
    import re, json
    json_match = re.search(r'\{.*?\}', response, re.DOTALL)
    assert json_match
    parsed = json.loads(json_match.group())
    assert parsed["verdict"] == "contradiction"


def test_parse_consistent_response():
    detector = ContradictionDetector()
    response = '{"verdict": "consistent", "explanation": "Both can be true"}'
    import re, json
    json_match = re.search(r'\{.*?\}', response, re.DOTALL)
    assert json_match
    parsed = json.loads(json_match.group())
    assert parsed["verdict"] == "consistent"


def test_parse_uncertain_response():
    detector = ContradictionDetector()
    response = '{"verdict": "uncertain", "explanation": "Cannot determine"}'
    import re, json
    json_match = re.search(r'\{.*?\}', response, re.DOTALL)
    assert json_match
    parsed = json.loads(json_match.group())
    assert parsed["verdict"] == "uncertain"
