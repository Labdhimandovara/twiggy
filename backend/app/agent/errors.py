"""Structured errors for the Genie agent and streaming chat API."""

from __future__ import annotations

from app.commerce.errors import CommerceError


class AgentError(CommerceError):
    """Domain error raised by agent orchestration or conversation endpoints."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict | None = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=status_code, details=details)
