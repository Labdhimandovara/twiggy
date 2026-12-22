"""Persistent timestamp-based order status simulator."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.database.models import Order, OrderStatusEvent
from app.simulator.clock import Clock, SystemClock
from app.simulator.transitions import (
    TERMINAL_STATUSES,
    SimulatorDurations,
    compute_pending_transitions,
    validate_transition,
)


def sync_order_progress(
    db: Session,
    order_id: uuid.UUID,
    *,
    clock: Clock | None = None,
    durations: SimulatorDurations | None = None,
) -> Order | None:
    """Lock the order row and deterministically advance any due simulated transitions."""
    active_clock = clock or SystemClock()
    now = active_clock.now()

    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        return None
    if order.status in TERMINAL_STATUSES:
        return order

    pending = compute_pending_transitions(
        order.created_at,
        order.status,
        now,
        durations=durations,
    )
    if not pending:
        return order

    for next_status, event_time in pending:
        validate_transition(order.status, next_status)
        db.execute(
            pg_insert(OrderStatusEvent)
            .values(
                id=uuid.uuid4(),
                order_id=order.id,
                status=next_status,
                note=f"Simulated transition to {next_status}.",
                created_at=event_time,
            )
            .on_conflict_do_nothing(constraint="uq_order_status_events_order_status")
        )
        order.status = next_status
        order.updated_at = event_time

    db.commit()
    db.refresh(order)
    return order
