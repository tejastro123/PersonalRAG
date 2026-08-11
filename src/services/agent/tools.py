import enum
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

import structlog

logger = structlog.get_logger(__name__)


class ToolCategory(str, enum.Enum):
    READ = "read"
    WRITE = "write"
    SEARCH = "search"
    REASONING = "reasoning"
    EXTERNAL = "external"


class PermissionLevel(str, enum.Enum):
    ALLOWED = "allowed"
    APPROVAL_REQUIRED = "approval_required"
    DENIED = "denied"


@dataclass
class ToolParameter:
    name: str
    type: str
    description: str
    required: bool = True
    default: Any = None


@dataclass
class Tool:
    name: str
    description: str
    category: ToolCategory
    permission_level: PermissionLevel
    parameters: list[ToolParameter]
    handler: Callable[..., Awaitable[Any]] | None
    metadata: dict = field(default_factory=dict)


TOOL_DEFINITIONS: list[dict] = [
    {
        "name": "search_knowledge",
        "description": "Search the knowledge base for relevant documents and information",
        "category": ToolCategory.SEARCH,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("query", "string", "Search query", True),
            ToolParameter("top_k", "integer", "Number of results", False, 5),
        ],
    },
    {
        "name": "search_memory",
        "description": "Search user memories for relevant context",
        "category": ToolCategory.SEARCH,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("query", "string", "Search query", True),
            ToolParameter("memory_type", "string", "Type of memory", False, None),
        ],
    },
    {
        "name": "search_web",
        "description": "Search the web for current information",
        "category": ToolCategory.EXTERNAL,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("query", "string", "Search query", True),
        ],
    },
    {
        "name": "read_document",
        "description": "Read the full content of a specific document",
        "category": ToolCategory.READ,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("document_id", "string", "Document ID", True),
        ],
    },
    {
        "name": "query_entities",
        "description": "Query the knowledge graph for entities and relationships",
        "category": ToolCategory.SEARCH,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("entity_name", "string", "Entity name to search", True),
            ToolParameter("depth", "integer", "Relationship depth", False, 2),
        ],
    },
    {
        "name": "create_memory",
        "description": "Store a new memory for future reference",
        "category": ToolCategory.WRITE,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("content", "string", "Memory content", True),
            ToolParameter("memory_type", "string", "Type of memory", False, "semantic"),
        ],
    },
    {
        "name": "create_task",
        "description": "Create a new task or todo item",
        "category": ToolCategory.WRITE,
        "permission_level": PermissionLevel.ALLOWED,
        "parameters": [
            ToolParameter("title", "string", "Task title", True),
            ToolParameter("description", "string", "Task description", False, ""),
            ToolParameter("due_date", "string", "Due date (ISO format)", False, None),
        ],
    },
    {
        "name": "send_email",
        "description": "Send an email to a specified recipient",
        "category": ToolCategory.EXTERNAL,
        "permission_level": PermissionLevel.APPROVAL_REQUIRED,
        "parameters": [
            ToolParameter("to", "string", "Recipient email", True),
            ToolParameter("subject", "string", "Email subject", True),
            ToolParameter("body", "string", "Email body", True),
        ],
    },
    {
        "name": "modify_document",
        "description": "Modify or update an existing document",
        "category": ToolCategory.WRITE,
        "permission_level": PermissionLevel.APPROVAL_REQUIRED,
        "parameters": [
            ToolParameter("document_id", "string", "Document ID", True),
            ToolParameter("content", "string", "New content", True),
        ],
    },
    {
        "name": "run_code",
        "description": "Execute code in a sandboxed environment",
        "category": ToolCategory.EXTERNAL,
        "permission_level": PermissionLevel.APPROVAL_REQUIRED,
        "parameters": [
            ToolParameter("code", "string", "Code to execute", True),
            ToolParameter("language", "string", "Programming language", False, "python"),
        ],
    },
]


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}
        self._register_defaults()

    def _register_defaults(self):
        for tool_def in TOOL_DEFINITIONS:
            self.register(Tool(
                name=tool_def["name"],
                description=tool_def["description"],
                category=tool_def["category"],
                permission_level=tool_def["permission_level"],
                parameters=tool_def["parameters"],
                handler=None,
            ))

    def register(self, tool: Tool):
        self._tools[tool.name] = tool
        logger.debug("tool_registered", tool=tool.name)

    def bind_handler(self, tool_name: str, handler: Callable[..., Awaitable[Any]]):
        if tool_name in self._tools:
            self._tools[tool_name].handler = handler

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list_tools(
        self,
        category: ToolCategory | None = None,
        permission_level: PermissionLevel | None = None,
    ) -> list[Tool]:
        tools = list(self._tools.values())

        if category:
            tools = [t for t in tools if t.category == category]
        if permission_level:
            tools = [t for t in tools if t.permission_level == permission_level]

        return tools

    def get_openai_functions(self) -> list[dict]:
        functions = []
        for tool in self._tools.values():
            properties = {}
            required = []

            for param in tool.parameters:
                properties[param.name] = {
                    "type": param.type,
                    "description": param.description,
                }
                if param.required:
                    required.append(param.name)

            functions.append({
                "name": tool.name,
                "description": tool.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                },
            })

        return functions

    async def execute(self, tool_name: str, **kwargs) -> Any:
        tool = self._tools.get(tool_name)
        if not tool:
            raise ValueError(f"Unknown tool: {tool_name}")

        if tool.permission_level == PermissionLevel.DENIED:
            raise PermissionError(f"Tool '{tool_name}' is denied")

        if tool.handler is None:
            raise RuntimeError(f"No handler bound for tool: {tool_name}")

        logger.info("tool_executing", tool=tool_name, params=kwargs)
        result = await tool.handler(**kwargs)
        logger.info("tool_executed", tool=tool_name)
        return result


tool_registry = ToolRegistry()
