"""Temporary conversation-level dietary, allergen, budget, and ETA constraints."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth.constants import normalize_allergens
from app.commerce.eta import calculate_eta_minutes, haversine_km, resolve_user_coordinates
from app.commerce.repository import get_profile_for_user
from app.database.models import Cart, CartItem, Dish, Restaurant, User
from app.guardrails.allergens import is_dish_allergen_safe
from app.guardrails.dietary import _DIET_STRICTNESS_ORDER, is_dish_diet_compatible

_BUDGET_RE = re.compile(r"(?:under|below|within|max|budget|₹|rs\.?)\s*(\d{2,5})", re.IGNORECASE)
_ETA_RE = re.compile(r"(?:within|under|in)\s*(\d{1,3})\s*(?:min|mins|minutes)", re.IGNORECASE)
_NO_ALLERGEN_RE = re.compile(
    r"(?:no|without|avoid|allergic\s+to|free\s+of)\s+(peanuts?|dairy|milk|gluten|wheat|soy|soya|egg|eggs|tree\s*nuts?|cashews?|almonds?|walnuts?|shellfish|shrimp|prawns?|fish)",
    re.IGNORECASE,
)


def extract_temporary_constraints(
    text: str,
    existing: dict[str, Any],
    *,
    profile_diet: str | None = None,
) -> dict[str, Any]:
    """Extract request-specific diet, allergens, budget, ETA, and spice without weakening profile."""
    updated = dict(existing or {})
    low = (text or "").lower()

    # Temporary diet (can only narrow or stay equal to profile diet, unless explicit Jain/veg/egg)
    detected_diet: str | None = None
    if re.search(r"\bjain\b", low):
        detected_diet = "jain"
    elif re.search(r"\b(vegetarian|veg\s+only|pure\s+veg|veg\s+meal)\b", low):
        detected_diet = "veg"
    elif re.search(r"\beggetarian\b", low):
        detected_diet = "eggetarian"

    if detected_diet:
        prof_rank = _DIET_STRICTNESS_ORDER.get((profile_diet or "nonveg").lower(), 3)
        det_rank = _DIET_STRICTNESS_ORDER.get(detected_diet, 3)
        if det_rank <= prof_rank:
            updated["temp_diet"] = detected_diet

    # Temporary allergens (additive to profile allergens)
    found_raw: list[str] = []
    for m in _NO_ALLERGEN_RE.finditer(low):
        found_raw.append(m.group(1))
    if found_raw:
        canonical, unsupported = normalize_allergens(found_raw)
        existing_canon = list(updated.get("temp_allergens") or [])
        existing_unsup = list(updated.get("temp_unsupported_allergens") or [])
        updated["temp_allergens"] = sorted(set(existing_canon) | set(canonical))
        if unsupported:
            updated["temp_unsupported_allergens"] = sorted(set(existing_unsup) | set(unsupported))

    m_budget = _BUDGET_RE.search(text or "")
    if m_budget:
        val = int(m_budget.group(1))
        if 50 <= val <= 50000:
            updated["total_order_budget"] = val

    m_eta = _ETA_RE.search(text or "")
    if m_eta:
        eta = int(m_eta.group(1))
        if 5 <= eta <= 180:
            updated["max_eta_minutes"] = eta

    if "less spicy" in low or "mild" in low or "kam teekha" in low:
        updated["spice_preference"] = 1
    elif "spicy" in low or "teekha" in low:
        updated["spice_preference"] = 4

    return updated


def validate_temporary_constraints_for_dish(
    db: Session,
    dish_id: str,
    constraints: dict[str, Any],
) -> tuple[bool, str | None, str | None]:
    """Deterministically enforce temporary conversation diet/allergen rules on add_to_cart."""
    dish = db.get(Dish, dish_id)
    if dish is None:
        return True, None, None  # Let MCP service return DISH_NOT_FOUND

    temp_diet = constraints.get("temp_diet")
    if temp_diet:
        if not is_dish_diet_compatible(str(temp_diet), dish.veg_type, dish.jain_friendly):
            return (
                False,
                "DIET_CONFLICT",
                f"Dish '{dish.name}' does not satisfy temporary '{temp_diet}' dietary constraint.",
            )

    temp_allergens = list(constraints.get("temp_allergens") or [])
    temp_unsup = list(constraints.get("temp_unsupported_allergens") or [])
    if temp_allergens or temp_unsup:
        if not is_dish_allergen_safe(temp_allergens, temp_unsup, list(dish.allergens or [])):
            code = "UNSUPPORTED_ALLERGEN" if temp_unsup else "ALLERGEN_CONFLICT"
            return (
                False,
                code,
                f"Dish '{dish.name}' violates temporary allergen exclusion.",
            )

    # Also enforce ETA constraint if restaurant exists
    max_eta = constraints.get("max_eta_minutes")
    if max_eta is not None:
        rest = db.get(Restaurant, dish.restaurant_id)
        if rest is not None and dish.prep_minutes > int(max_eta):
            return (
                False,
                "ETA_EXCEEDED",
                f"Dish preparation time ({dish.prep_minutes}m) exceeds conversation ETA limit ({max_eta}m).",
            )

    return True, None, None


def validate_temporary_constraints_for_cart(
    db: Session,
    user: User,
    constraints: dict[str, Any],
) -> tuple[bool, str | None, str | None]:
    """Enforce temporary conversation diet, allergen, budget, and ETA rules at preview/checkout."""
    if not constraints:
        return True, None, None

    cart = (
        db.scalars(
            select(Cart)
            .options(joinedload(Cart.items))
            .where(Cart.user_id == user.id)
        )
        .unique()
        .first()
    )
    if cart is None or not cart.items:
        return True, None, None

    dish_ids = [item.dish_id for item in cart.items]
    dishes_by_id = {
        d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
    }

    total_amount = 0
    max_prep = 0
    for item in cart.items:
        dish = dishes_by_id.get(item.dish_id)
        if dish is None:
            continue
        ok, code, msg = validate_temporary_constraints_for_dish(db, dish.id, constraints)
        if not ok:
            return False, code, msg
        total_amount += int(dish.price) * int(item.quantity)
        if int(dish.prep_minutes) > max_prep:
            max_prep = int(dish.prep_minutes)

    budget = constraints.get("total_order_budget")
    if budget is not None and total_amount > int(budget):
        return (
            False,
            "BUDGET_EXCEEDED",
            f"Cart total (₹{total_amount}) exceeds temporary conversation budget (₹{budget}).",
        )

    max_eta = constraints.get("max_eta_minutes")
    if max_eta is not None and cart.restaurant_id:
        rest = db.get(Restaurant, cart.restaurant_id)
        profile = get_profile_for_user(db, user.id)
        if rest is not None:
            if profile is not None:
                c_lat, c_lng, _ = resolve_user_coordinates(
                    profile.city, profile.latitude, profile.longitude
                )
            else:
                c_lat, c_lng = rest.lat, rest.lng
            dist_km = haversine_km(rest.lat, rest.lng, c_lat, c_lng)
            eta_minutes = calculate_eta_minutes(max_prep, dist_km)
            if eta_minutes > int(max_eta):
                return (
                    False,
                    "ETA_EXCEEDED",
                    f"Estimated delivery time ({eta_minutes}m) exceeds conversation ETA limit ({max_eta}m).",
                )

    return True, None, None
