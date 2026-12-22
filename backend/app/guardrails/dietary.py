"""Deterministic dietary validation guardrails."""

from __future__ import annotations

from app.auth.constants import normalize_diet
from app.commerce.errors import CommerceError

# Strictness rank: higher number = more permissive
_DIET_ALLOWED_VEG_TYPES: dict[str, frozenset[str]] = {
    "jain": frozenset({"veg"}),
    "veg": frozenset({"veg"}),
    "eggetarian": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
}

_DIET_STRICTNESS_ORDER: dict[str, int] = {
    "jain": 0,
    "veg": 1,
    "eggetarian": 2,
    "nonveg": 3,
}


def resolve_effective_diet(user_diet: str, request_diet: str | None = None) -> str:
    """Resolve the effective dietary constraint without silently weakening user_diet.

    Request-specific filters may narrow the user's authoritative profile diet
    (e.g. a nonveg user requesting 'veg' or 'jain'), but attempting to weaken it
    raises DIET_CONFLICT.
    """
    auth_diet = normalize_diet(user_diet)
    if request_diet is None:
        return auth_diet

    req_diet = normalize_diet(request_diet)
    if _DIET_STRICTNESS_ORDER[req_diet] > _DIET_STRICTNESS_ORDER[auth_diet]:
        raise CommerceError(
            code="DIET_CONFLICT",
            message=(
                f"Requested diet '{req_diet}' conflicts with your profile diet '{auth_diet}'. "
                "Update your profile explicitly if you wish to change your dietary preference."
            ),
            status_code=422,
            details={"profile_diet": auth_diet, "requested_diet": req_diet},
        )
    return req_diet


def is_dish_diet_compatible(effective_diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Return True iff a dish satisfies the effective dietary rule."""
    diet = normalize_diet(effective_diet)
    allowed = _DIET_ALLOWED_VEG_TYPES[diet]
    if veg_type not in allowed:
        return False
    if diet == "jain" and not jain_friendly:
        return False
    return True


def validate_dish_diet(
    user_diet: str,
    veg_type: str,
    jain_friendly: bool,
    *,
    dish_id: str | None = None,
    dish_name: str | None = None,
    request_diet: str | None = None,
) -> str:
    """Validate that a dish complies with the user's dietary constraint."""
    effective_diet = resolve_effective_diet(user_diet, request_diet)
    if not is_dish_diet_compatible(effective_diet, veg_type, jain_friendly):
        reason = (
            f"Dish is not marked Jain-friendly (veg_type={veg_type}, jain_friendly={jain_friendly})."
            if effective_diet == "jain"
            else f"Dish type '{veg_type}' is not allowed for '{effective_diet}' diet."
        )
        raise CommerceError(
            code="DIET_CONFLICT",
            message=reason,
            status_code=422,
            details={
                "effective_diet": effective_diet,
                "dish_id": dish_id,
                "dish_name": dish_name,
                "dish_veg_type": veg_type,
                "jain_friendly": jain_friendly,
            },
        )
    return effective_diet
