"""Reusable async MCP Streamable HTTP client abstraction for Phase 5 LangGraph agent."""

from __future__ import annotations

import json
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Tool


@dataclass(frozen=True)
class McpToolResult:
    """Parsed MCP tool invocation result."""

    tool_name: str
    is_error: bool
    data: dict[str, Any]
    raw_text: str


class TwiggyMcpClient:
    """Per-user authenticated MCP client using Streamable HTTP transport."""

    def __init__(
        self,
        mcp_url: str,
        bearer_token: str,
        *,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.mcp_url = mcp_url
        self._bearer_token = bearer_token
        self.timeout_seconds = timeout_seconds
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> TwiggyMcpClient:
        self._stack = AsyncExitStack()
        http_client = await self._stack.enter_async_context(
            httpx.AsyncClient(
                headers={"Authorization": f"Bearer {self._bearer_token}"},
                timeout=httpx.Timeout(self.timeout_seconds),
            )
        )
        read_stream, write_stream, _ = await self._stack.enter_async_context(
            streamable_http_client(self.mcp_url, http_client=http_client)
        )
        self._session = await self._stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self._session.initialize()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._session = None

    def _require_session(self) -> ClientSession:
        if self._session is None:
            raise RuntimeError("TwiggyMcpClient must be used inside 'async with'.")
        return self._session

    async def list_tools(self) -> list[Tool]:
        """Discover available MCP tools via tools/list."""
        session = self._require_session()
        result = await session.list_tools()
        return list(result.tools)

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> McpToolResult:
        """Invoke an MCP tool via tools/call and parse its structured/JSON payload."""
        session = self._require_session()
        res = await session.call_tool(name, arguments or {})
        raw_text = ""
        for item in res.content:
            text = getattr(item, "text", None)
            if text:
                raw_text = text
                break

        parsed: dict[str, Any] = {}
        if res.structuredContent:
            parsed = dict(res.structuredContent)
        elif raw_text:
            try:
                loaded = json.loads(raw_text)
                if isinstance(loaded, dict):
                    parsed = loaded
            except json.JSONDecodeError:
                parsed = {"raw": raw_text}

        return McpToolResult(
            tool_name=name,
            is_error=bool(res.isError),
            data=parsed,
            raw_text=raw_text,
        )
