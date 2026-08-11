import pytest

from src.services.agent.tools import ToolRegistry, Tool, ToolCategory, PermissionLevel, ToolParameter


def test_register_and_get_tool():
    registry = ToolRegistry()
    tool = registry.get("search_knowledge")
    assert tool is not None
    assert tool.name == "search_knowledge"


def test_list_all_tools():
    registry = ToolRegistry()
    tools = registry.list_tools()
    assert len(tools) > 0


def test_filter_by_category():
    registry = ToolRegistry()
    search_tools = registry.list_tools(category=ToolCategory.SEARCH)
    assert len(search_tools) > 0
    assert all(t.category == ToolCategory.SEARCH for t in search_tools)


def test_filter_by_permission():
    registry = ToolRegistry()
    allowed = registry.list_tools(permission_level=PermissionLevel.ALLOWED)
    assert len(allowed) > 0
    assert all(t.permission_level == PermissionLevel.ALLOWED for t in allowed)


def test_get_openai_functions():
    registry = ToolRegistry()
    functions = registry.get_openai_functions()
    assert len(functions) > 0
    assert all("name" in f for f in functions)
    assert all("description" in f for f in functions)
    assert all("parameters" in f for f in functions)


def test_bind_handler():
    registry = ToolRegistry()

    async def mock_handler(**kwargs):
        return {"result": "mock"}

    registry.bind_handler("search_knowledge", mock_handler)
    tool = registry.get("search_knowledge")
    assert tool.handler is not None


def test_execute_denied_tool():
    registry = ToolRegistry()

    denied_tool = Tool(
        name="denied_tool",
        description="Test denied tool",
        category=ToolCategory.READ,
        permission_level=PermissionLevel.DENIED,
        parameters=[],
        handler=None,
    )
    registry.register(denied_tool)

    import asyncio
    with pytest.raises(PermissionError):
        asyncio.run(registry.execute("denied_tool"))
