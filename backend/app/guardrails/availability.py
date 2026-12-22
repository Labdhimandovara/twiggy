"""Deterministic restaurant availability guardrail using authoritative is_open flag."""

from __future__ import annotations

from app.commerce.errors import CommerceError


def validate_restaurant_open(restaurant_id: str, restaurant_name: str, is_open: bool) -> None:
    """Reject mutations or orderable recommendations for closed restaurants."""
    if not is_open:
        raise CommerceError(
            code="RESTAURANT_CLOSED",
            message=f"Restaurant '{restaurant_name}' ({restaurant_id}) is currently closed.",
            status_code=422,
            details={"restaurant_id": restaurant_id, "restaurant_name": restaurant_name, "is_open": False},
        )
