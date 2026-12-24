"""Pydantic schemas for Genie conversations, chat streaming, and state."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ConfirmationState = Literal[
    "BROWSING",
    "CART_READY",
    "AWAITING_CONFIRMATION",
    "AWAITING_HIGH_VALUE_CONFIRMATION",
    "AUTHORIZED",
    "ORDER_PLACED",
    "PREVIEW_EXPIRED",
]


class ChatStreamRequest(BaseModel):
    """Request body for POST /api/chat/stream."""

    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    approved_confirmation_id: str | None = Field(default=None, max_length=256)
    client_request_id: str | None = Field(default=None, max_length=128)
    action: dict[str, Any] | None = None


class ConversationSummary(BaseModel):
    """Summary item for listing a user's conversations."""

    id: uuid.UUID
    title: str | None
    confirmation_state: str
    latest_order_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    """Persisted message turn returned to the frontend."""

    id: uuid.UUID
    role: str
    content: str
    tool_calls: list[dict[str, Any]] | None = None
    metrics: dict[str, Any] | None = None
    created_at: datetime


class ConversationDetail(BaseModel):
    """Full conversation history and trusted state for recovery after refresh."""

    id: uuid.UUID
    title: str | None
    confirmation_state: str
    pending_confirmation_id: uuid.UUID | None
    constraints: dict[str, Any]
    latest_order_id: uuid.UUID | None
    messages: list[MessageOut]
