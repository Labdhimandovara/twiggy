"""Structured, safe MCP tool error formatting without leaking internals."""

from __future__ import annotations

import json
from typing import Any

from mcp.types import CallToolResult, TextContent

from app.commerce.errors import CommerceError


def format_commerce_error(exc: CommerceError) -> CallToolResult:
    """Convert a domain CommerceError into a protocol-compatible MCP tool error."""
    payload: dict[str, Any] = {
        "error": True,
        "code": exc.code,
        "message": exc.message,
        "details": exc.details,
    }
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload))],
        isError=True,
    )


def format_unexpected_error() -> CallToolResult:
    """Return a generic safe error without exposing stack traces, SQL, or secrets."""
    payload = {
        "error": True,
        "code": "INTERNAL_ERROR",
        "message": "An unexpected server error occurred while processing the tool request.",
        "details": {},
    }
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload))],
        isError=True,
    )
