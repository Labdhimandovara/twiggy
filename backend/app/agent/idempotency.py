"""PostgreSQL-backed idempotency service for critical mutations and chat turns."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.database.models import OperationRecord


def compute_request_hash(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hash of request payload for conflict detection."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def claim_operation(
    db: Session,
    *,
    user_id: uuid.UUID,
    operation_type: str,
    operation_key: str,
    request_payload: dict[str, Any],
) -> tuple[str, Any | None]:
    """Atomically claim or inspect an idempotent operation in PostgreSQL.

    Returns:
        ("CLAIMED", None) if caller owns execution.
        ("COMPLETED", response_json) if already completed with matching request hash.
        ("IN_PROGRESS", None) if another request is currently executing this key.
        ("CONFLICT", None) if key was reused with a different request payload.
    """
    req_hash = compute_request_hash(request_payload)
    now = datetime.now(timezone.utc)

    stmt = (
        pg_insert(OperationRecord)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            operation_type=operation_type,
            operation_key=operation_key,
            request_hash=req_hash,
            status="IN_PROGRESS",
            response_json=None,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(
            index_elements=["user_id", "operation_type", "operation_key"]
        )
        .returning(OperationRecord.id)
    )
    inserted_id = db.execute(stmt).scalar_one_or_none()
    if inserted_id is not None:
        db.commit()
        return "CLAIMED", None

    existing = db.scalar(
        select(OperationRecord)
        .where(
            OperationRecord.user_id == user_id,
            OperationRecord.operation_type == operation_type,
            OperationRecord.operation_key == operation_key,
        )
        .with_for_update()
    )
    if existing is None:
        db.rollback()
        return "IN_PROGRESS", None

    if existing.request_hash != req_hash:
        db.rollback()
        return "CONFLICT", None

    if existing.status == "COMPLETED":
        res = existing.response_json
        db.rollback()
        return "COMPLETED", res

    if existing.status == "FAILED":
        existing.status = "IN_PROGRESS"
        existing.updated_at = now
        db.commit()
        return "CLAIMED", None

    db.rollback()
    return "IN_PROGRESS", None


def complete_operation(
    db: Session,
    *,
    user_id: uuid.UUID,
    operation_type: str,
    operation_key: str,
    response_json: Any,
) -> None:
    """Persist completed operation output in PostgreSQL."""
    row = db.scalar(
        select(OperationRecord).where(
            OperationRecord.user_id == user_id,
            OperationRecord.operation_type == operation_type,
            OperationRecord.operation_key == operation_key,
        )
    )
    if row is not None:
        row.status = "COMPLETED"
        row.response_json = response_json
        row.updated_at = datetime.now(timezone.utc)
        db.commit()


def fail_operation(
    db: Session,
    *,
    user_id: uuid.UUID,
    operation_type: str,
    operation_key: str,
) -> None:
    """Mark an operation FAILED so subsequent retries can re-claim it."""
    row = db.scalar(
        select(OperationRecord).where(
            OperationRecord.user_id == user_id,
            OperationRecord.operation_type == operation_type,
            OperationRecord.operation_key == operation_key,
        )
    )
    if row is not None and row.status != "COMPLETED":
        row.status = "FAILED"
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
