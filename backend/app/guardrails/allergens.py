"""Deterministic allergen protection guardrails with fail-closed unsupported handling."""

from __future__ import annotations

from app.auth.constants import CANONICAL_ALLERGENS, normalize_allergens
from app.commerce.errors import CommerceError

ALLERGEN_SAFETY_DISCLAIMER = (
    "Allergen compatibility is based solely on dataset-declared allergen tags "
    f"({', '.join(CANONICAL_ALLERGENS)}) and does not guarantee absence of cross-contamination."
)


def merge_allergen_exclusions(
    profile_canonical: list[str],
    profile_unsupported: list[str],
    request_exclusions: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Combine authoritative profile allergens with optional request-level exclusions."""
    req_canonical, req_unsupported = normalize_allergens(request_exclusions or [])
    merged_canonical = list(dict.fromkeys([*profile_canonical, *req_canonical]))
    merged_unsupported = list(dict.fromkeys([*profile_unsupported, *req_unsupported]))
    return merged_canonical, merged_unsupported


def ensure_no_unsupported_allergens(unsupported_allergens: list[str]) -> None:
    """Fail closed when any declared allergen is outside the dataset's 7-allergen taxonomy."""
    if unsupported_allergens:
        raise CommerceError(
            code="UNSUPPORTED_ALLERGEN",
            message=(
                f"Cannot verify dish safety for unsupported allergen(s): "
                f"{', '.join(unsupported_allergens)}. "
                f"{ALLERGEN_SAFETY_DISCLAIMER}"
            ),
            status_code=422,
            details={
                "unsupported_allergens": unsupported_allergens,
                "supported_allergens": list(CANONICAL_ALLERGENS),
            },
        )


def is_dish_allergen_safe(
    canonical_exclusions: list[str],
    unsupported_exclusions: list[str],
    dish_allergens: list[str],
) -> bool:
    """Return True iff no unsupported allergens exist and dish has zero excluded allergens."""
    if unsupported_exclusions:
        return False
    dish_set = {a.strip().lower() for a in dish_allergens}
    return set(canonical_exclusions).isdisjoint(dish_set)


def validate_dish_allergens(
    profile_canonical: list[str],
    profile_unsupported: list[str],
    dish_allergens: list[str],
    *,
    dish_id: str | None = None,
    dish_name: str | None = None,
    request_exclusions: list[str] | None = None,
) -> None:
    """Validate dish allergen safety, failing closed on unsupported allergens."""
    canonical_excl, unsupported_excl = merge_allergen_exclusions(
        profile_canonical, profile_unsupported, request_exclusions
    )
    ensure_no_unsupported_allergens(unsupported_excl)

    dish_set = {a.strip().lower() for a in dish_allergens}
    conflicts = sorted(set(canonical_excl) & dish_set)
    if conflicts:
        raise CommerceError(
            code="ALLERGEN_CONFLICT",
            message=(
                f"Dish '{dish_name or dish_id}' contains excluded allergen(s): "
                f"{', '.join(conflicts)}."
            ),
            status_code=422,
            details={
                "dish_id": dish_id,
                "dish_name": dish_name,
                "conflicting_allergens": conflicts,
                "dish_allergens": list(dish_allergens),
            },
        )
