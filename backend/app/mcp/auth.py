"""Request-scoped Bearer JWT authentication for the /mcp Streamable HTTP endpoint."""

from __future__ import annotations

import contextvars
import uuid

from fastapi import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.security import decode_access_token
from app.database.models import User

_mcp_user_id_var: contextvars.ContextVar[uuid.UUID | None] = contextvars.ContextVar(
    "mcp_current_user_id", default=None
)


def get_mcp_user_id() -> uuid.UUID:
    """Return the verified user UUID for the current MCP request."""
    uid = _mcp_user_id_var.get()
    if uid is None:
        raise RuntimeError("MCP request is missing verified user context.")
    return uid


async def _send_json_rpc_unauthorized(
    scope: Scope, receive: Receive, send: Send, message: str
) -> None:
    response = JSONResponse(
        status_code=401,
        content={
            "jsonrpc": "2.0",
            "error": {"code": -32001, "message": message},
            "id": None,
        },
        headers={"WWW-Authenticate": "Bearer"},
    )
    await response(scope, receive, send)


class McpBearerAuthMiddleware:
    """ASGI middleware enforcing Bearer JWT auth on every /mcp request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path not in ("/mcp", "/mcp/"):
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth_bytes = headers.get(b"authorization")
        if not auth_bytes:
            await _send_json_rpc_unauthorized(
                scope, receive, send, "Authorization: Bearer <token> header required."
            )
            return

        auth_str = auth_bytes.decode("latin-1").strip()
        if not auth_str.lower().startswith("bearer "):
            await _send_json_rpc_unauthorized(
                scope, receive, send, "Invalid Authorization scheme; expected Bearer."
            )
            return

        token = auth_str[7:].strip()
        if not token:
            await _send_json_rpc_unauthorized(scope, receive, send, "Empty Bearer token.")
            return

        try:
            payload = decode_access_token(token)
            user_uuid = uuid.UUID(str(payload["sub"]))
        except (HTTPException, ValueError):
            await _send_json_rpc_unauthorized(
                scope, receive, send, "Invalid or expired Bearer token."
            )
            return

        from app.mcp.context import get_mcp_session_factory

        # Verify user exists in database without logging token
        session_factory = get_mcp_session_factory()
        with session_factory() as db:
            user = db.get(User, user_uuid)
            if user is None:
                await _send_json_rpc_unauthorized(
                    scope, receive, send, "Authenticated user not found."
                )
                return

        ctx_token = _mcp_user_id_var.set(user_uuid)
        try:
            await self.app(scope, receive, send)
        finally:
            _mcp_user_id_var.reset(ctx_token)
