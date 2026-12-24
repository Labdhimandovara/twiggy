"""Request-scoped database session and authenticated user lookup for MCP tools."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.commerce.errors import CommerceError
from app.database.models import User
from app.database.session import SessionLocal
from app.mcp.auth import get_mcp_user_id

_session_factory = SessionLocal


def set_mcp_session_factory(factory) -> None:
    """Override the session factory (used by isolated test fixtures)."""
    global _session_factory
    _session_factory = factory


def get_mcp_session_factory():
    """Return the active SQLAlchemy session factory for MCP requests."""
    return _session_factory


@contextmanager
def mcp_db_context() -> Generator[tuple[Session, User], None, None]:
    """Yield a request-scoped (db, authenticated_user) pair."""
    user_id = get_mcp_user_id()
    db = _session_factory()
    try:
        user = db.scalar(
            select(User).options(joinedload(User.profile)).where(User.id == user_id)
        )
        if user is None:
            raise CommerceError(
                code="USER_NOT_FOUND",
                message="Authenticated user no longer exists.",
                status_code=401,
            )
        yield db, user
    finally:
        db.close()
