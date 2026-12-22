"""Exact integer-based budget and monetary calculation engine."""

from __future__ import annotations

from dataclasses import dataclass

from app.commerce.errors import CommerceError

HIGH_VALUE_ORDER_THRESHOLD_INR = 2000
MAX_ITEM_QUANTITY = 50


@dataclass(frozen=True)
class BudgetEvaluation:
    """Structured budget calculation result."""

    total_amount: int
    budget_limit: int | None
    remaining_budget: int | None
    requires_high_value_confirm: bool


def validate_quantity(quantity: int) -> int:
    """Validate bounded positive integer quantity."""
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0 or quantity > MAX_ITEM_QUANTITY:
        raise CommerceError(
            code="INVALID_QUANTITY",
            message=f"Quantity must be a positive integer between 1 and {MAX_ITEM_QUANTITY}.",
            status_code=422,
            details={"quantity": quantity, "min": 1, "max": MAX_ITEM_QUANTITY},
        )
    return quantity


def calculate_line_total(unit_price: int, quantity: int) -> int:
    """Compute exact integer line total (price * quantity)."""
    validate_quantity(quantity)
    return int(unit_price) * int(quantity)


def resolve_effective_budget(
    default_budget: int | None,
    request_budget: int | None = None,
) -> int | None:
    """Resolve effective order budget without allowing silent overruns.

    A request-specific budget may narrow the user's profile default_budget,
    but cannot silently raise it. Increasing the authoritative budget requires
    an explicit authorized profile update (PUT /api/profile).
    """
    if default_budget is None:
        return request_budget
    if request_budget is None:
        return default_budget
    return min(default_budget, request_budget)


def evaluate_budget(
    total_amount: int,
    default_budget: int | None,
    *,
    request_budget: int | None = None,
    enforce: bool = True,
) -> BudgetEvaluation:
    """Evaluate exact integer cart total against resolved budget and >₹2,000 threshold."""
    limit = resolve_effective_budget(default_budget, request_budget)
    remaining = (limit - total_amount) if limit is not None else None
    requires_high_value = total_amount > HIGH_VALUE_ORDER_THRESHOLD_INR

    if enforce and limit is not None and total_amount > limit:
        raise CommerceError(
            code="BUDGET_EXCEEDED",
            message=(
                f"Cart total ₹{total_amount} exceeds your budget limit of ₹{limit} "
                f"by ₹{total_amount - limit}."
            ),
            status_code=422,
            details={
                "total_amount": total_amount,
                "budget_limit": limit,
                "overage": total_amount - limit,
                "remaining_budget": remaining,
            },
        )

    return BudgetEvaluation(
        total_amount=total_amount,
        budget_limit=limit,
        remaining_budget=remaining,
        requires_high_value_confirm=requires_high_value,
    )
