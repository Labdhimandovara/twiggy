"""Discover MCP tools via tools/list and convert schemas for Gemini tool binding."""

from __future__ import annotations

from typing import Any

from mcp.types import Tool

_CACHED_TOOL_SCHEMAS: list[dict[str, Any]] | None = None


def clear_tool_schema_cache() -> None:
    """Reset cached MCP tool schemas (e.g., on server reload or tests)."""
    global _CACHED_TOOL_SCHEMAS
    _CACHED_TOOL_SCHEMAS = None


async def get_or_discover_tool_schemas(mcp_client: Any) -> list[dict[str, Any]]:
    """Discover MCP tool schemas via tools/list once and reuse across turns."""
    global _CACHED_TOOL_SCHEMAS
    if _CACHED_TOOL_SCHEMAS is not None:
        return _CACHED_TOOL_SCHEMAS
    tools = await mcp_client.list_tools()
    _CACHED_TOOL_SCHEMAS = mcp_tools_to_openai_dicts(tools)
    return _CACHED_TOOL_SCHEMAS


def mcp_tools_to_openai_dicts(tools: list[Tool]) -> list[dict[str, Any]]:
    """Convert official MCP Tool objects into JSON-schema function definitions for LangChain bind_tools."""
    formatted: list[dict[str, Any]] = []
    for tool in tools:
        schema = dict(tool.inputSchema or {"type": "object", "properties": {}})
        # Gemini / LangChain expects clean JSON schema without $defs if empty
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        formatted.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or f"MCP tool {tool.name}",
                    "parameters": schema,
                },
            }
        )
    return formatted
