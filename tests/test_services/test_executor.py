import pytest

from src.services.agent.executor import AgentExecutor
from src.services.agent.planner import Plan, PlanStep


def test_resolve_params_no_refs():
    executor = AgentExecutor()
    params = {"query": "test", "top_k": 5}
    resolved = executor._resolve_params(params, {})
    assert resolved == params


def test_resolve_params_with_context_ref():
    executor = AgentExecutor()
    params = {"query": "$step_1_result"}
    context = {"step_1_result": "resolved value"}
    resolved = executor._resolve_params(params, context)
    assert resolved["query"] == "resolved value"


def test_synthesize_output_empty():
    executor = AgentExecutor()
    output = executor._synthesize_output([])
    assert output == "Task completed with no output."


def test_synthesize_output_with_results():
    executor = AgentExecutor()
    from src.services.agent.executor import StepResult
    results = [
        StepResult(step_number=1, tool="search", params={}, result="Found items", success=True),
        StepResult(step_number=2, tool="read", params={}, result="Read content", success=True),
    ]
    output = executor._synthesize_output(results)
    assert "Found items" in output
    assert "Read content" in output
