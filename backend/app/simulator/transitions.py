"""Order lifecycle state machine and deterministic transition rules."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.commerce.errors import CommerceError
from app.config import settings

ORDER_SEQUENCE: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})
CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})

VALID_NEXT_STATUSES: dict[str, frozenset[str]] = {
    "PLACED": frozenset({"ACCEPTED", "CANCELLED"}),
    "ACCEPTED": frozenset({"PREPARING", "CANCELLED"}),
    "PREPARING": frozenset({"OUT_FOR_DELIVERY"}),
    "OUT_FOR_DELIVERY": frozenset({"DELIVERED"}),
    "DELIVERED": frozenset(),
    "CANCELLED": frozenset(),
}


@dataclass(frozen=True)
class SimulatorDurations:
    """Elapsed seconds from order placement to each milestone."""

    accepted_seconds: int = settings.sim_accepted_seconds
    preparing_seconds: int = settings.sim_preparing_seconds
    out_for_delivery_seconds: int = settings.sim_out_for_delivery_seconds
    delivered_seconds: int = settings.sim_delivered_seconds


def validate_transition(current_status: str, target_status: str) -> None:
    """Ensure a status transition is strictly valid (no backward/skipping)."""
    if current_status in TERMINAL_STATUSES:
        raise CommerceError(
            code="INVALID_STATUS_TRANSITION",
            message=f"Order is in terminal state '{current_status}' and cannot transition to '{target_status}'.",
            status_code=409,
            details={"current_status": current_status, "target_status": target_status},
        )
    allowed = VALID_NEXT_STATUSES.get(current_status, frozenset())
    if target_status not in allowed:
        raise CommerceError(
            code="INVALID_STATUS_TRANSITION",
            message=f"Cannot transition order from '{current_status}' to '{target_status}'.",
            status_code=409,
            details={"current_status": current_status, "target_status": target_status},
        )


def compute_pending_transitions(
    created_at: datetime,
    current_status: str,
    now: datetime,
    durations: SimulatorDurations | None = None,
) -> list[tuple[str, datetime]]:
    """Return ordered intermediate (status, event_time) pairs due by `now`.

    Never skips intermediate statuses and never advances terminal orders.
    """
    if current_status in TERMINAL_STATUSES:
        return []

    cfg = durations or SimulatorDurations()
    thresholds: list[tuple[str, int]] = [
        ("ACCEPTED", cfg.accepted_seconds),
        ("PREPARING", cfg.preparing_seconds),
        ("OUT_FOR_DELIVERY", cfg.out_for_delivery_seconds),
        ("DELIVERED", cfg.delivered_seconds),
    ]

    try:
        current_idx = ORDER_SEQUENCE.index(current_status)
    except ValueError:
        return []

    elapsed = (now - created_at).total_seconds()
    pending: list[tuple[str, datetime]] = []

    for status_name, sec_offset in thresholds:
        target_idx = ORDER_SEQUENCE.index(status_name)
        if target_idx <= current_idx:
            continue
        if elapsed >= sec_offset:
            event_time = created_at + timedelta(seconds=sec_offset)
            pending.append((status_name, event_time))
        else:
            break

    return pending
