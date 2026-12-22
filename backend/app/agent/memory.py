"""PostgreSQL conversation persistence and per-user isolation."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.confirmation import sync_confirmation_state
from app.agent.errors import AgentError
from app.database.models import AgentConversation, AgentMessage, User

MAX_HISTORY_MESSAGES = 12

_CONVERSATION_LOCKS: dict[str, asyncio.Lock] = {}


def get_conversation_lock(conversation_id: str) -> asyncio.Lock:
    """Return an asyncio lock guarding concurrent turns on the same conversation."""
    lock = _CONVERSATION_LOCKS.get(conversation_id)
    if lock is None:
        lock = asyncio.Lock()
        _CONVERSATION_LOCKS[conversation_id] = lock
    return lock


def create_or_load_conversation(
    db: Session,
    user: User,
    conversation_id: uuid.UUID | None,
    *,
    initial_title: str | None = None,
) -> AgentConversation:
    """Load an existing conversation owned by user or create a new isolated one."""
    if conversation_id is not None:
        conv = db.get(AgentConversation, conversation_id)
        if conv is None or conv.user_id != user.id:
            raise AgentError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found.",
                status_code=404,
            )
        sync_confirmation_state(db, conv)
        db.commit()
        db.refresh(conv)
        return conv

    snippet = (initial_title or "").strip()[:120] or "New Genie Chat"
    conv = AgentConversation(
        user_id=user.id,
        title=snippet,
        confirmation_state="BROWSING",
        constraints_json={},
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_user_conversations(db: Session, user: User) -> list[AgentConversation]:
    """List conversations belonging strictly to the authenticated user."""
    stmt = (
        select(AgentConversation)
        .where(AgentConversation.user_id == user.id)
        .order_by(AgentConversation.updated_at.desc())
        .limit(50)
    )
    return list(db.scalars(stmt).all())


def get_user_conversation_detail(
    db: Session, user: User, conversation_id: uuid.UUID
) -> tuple[AgentConversation, list[AgentMessage]]:
    """Fetch a user's conversation and its persisted messages."""
    conv = db.get(AgentConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise AgentError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=404,
        )
    sync_confirmation_state(db, conv)
    db.commit()
    stmt = (
        select(AgentMessage)
        .where(
            AgentMessage.conversation_id == conv.id,
            AgentMessage.user_id == user.id,
        )
        .order_by(AgentMessage.created_at.asc())
    )
    msgs = list(db.scalars(stmt).all())
    return conv, msgs


def delete_user_conversation(db: Session, user: User, conversation_id: uuid.UUID) -> None:
    """Delete a conversation owned by the authenticated user."""
    conv = db.get(AgentConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise AgentError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=404,
        )
    db.delete(conv)
    db.commit()


def load_langchain_history(
    db: Session, user: User, conversation_id: uuid.UUID
) -> list[BaseMessage]:
    """Load bounded recent message history as LangChain Human/AI messages."""
    stmt = (
        select(AgentMessage)
        .where(
            AgentMessage.conversation_id == conversation_id,
            AgentMessage.user_id == user.id,
            AgentMessage.role.in_(("user", "assistant")),
        )
        .order_by(AgentMessage.created_at.desc())
        .limit(MAX_HISTORY_MESSAGES)
    )
    rows = list(reversed(db.scalars(stmt).all()))
    history: list[BaseMessage] = []
    for row in rows:
        if row.role == "user":
            history.append(HumanMessage(content=row.content))
        elif row.role == "assistant":
            history.append(AIMessage(content=row.content))
    return history


def append_message(
    db: Session,
    *,
    conversation_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    content: str,
    tool_calls: list[dict[str, Any]] | None = None,
    metrics: dict[str, Any] | None = None,
) -> AgentMessage:
    """Persist a single conversation message without secrets."""
    msg = AgentMessage(
        conversation_id=conversation_id,
        user_id=user_id,
        role=role,
        content=content,
        tool_calls_json=tool_calls,
        metrics_json=metrics,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg
