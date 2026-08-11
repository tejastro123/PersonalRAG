import pytest

from src.services.agent.planner import Planner


def test_parse_valid_plan_response():
    planner = Planner()
    response = '''
    {
        "reasoning": "Search the knowledge base for relevant information",
        "steps": [
            {
                "step_number": 1,
                "tool": "search_knowledge",
                "params": {"query": "user request", "top_k": 5},
                "description": "Search for relevant documents",
                "depends_on": []
            }
        ]
    }
    '''
    parsed = planner._parse_response(response)
    assert "steps" in parsed
    assert len(parsed["steps"]) == 1


def test_parse_invalid_response():
    planner = Planner()
    response = "I cannot create a plan for this."
    parsed = planner._parse_response(response)
    assert parsed == {"reasoning": "", "steps": []}


def test_format_tools_for_prompt():
    planner = Planner()
    formatted = planner._format_tools_for_prompt()
    assert "search_knowledge" in formatted
    assert "search_memory" in formatted


def test_step_requires_approval():
    planner = Planner()

    from src.services.agent.planner import PlanStep

    send_email_step = PlanStep(
        step_number=1,
        tool="send_email",
        params={},
        description="Send email",
    )
    assert planner._step_requires_approval(send_email_step) is True

    search_step = PlanStep(
        step_number=1,
        tool="search_knowledge",
        params={},
        description="Search",
    )
    assert planner._step_requires_approval(search_step) is False
