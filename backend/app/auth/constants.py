"""Canonical domain constants and normalization helpers for Twiggy Genie."""

from __future__ import annotations

SUPPORTED_CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
)

CITY_CENTRE_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

_CITY_LOOKUP: dict[str, str] = {c.lower(): c for c in SUPPORTED_CITIES}

SUPPORTED_DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")

CANONICAL_ALLERGENS: tuple[str, ...] = (
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
)

ALLERGEN_ALIASES: dict[str, str] = {
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "casein": "dairy",
    "whey": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "tree-nut": "tree_nut",
    "tree-nuts": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
}


def normalize_city(city: str) -> str:
    """Validate and return canonical city name, or raise ValueError."""
    cleaned = city.strip().lower()
    if cleaned not in _CITY_LOOKUP:
        raise ValueError(f"Unsupported city '{city}'. Supported cities: {', '.join(SUPPORTED_CITIES)}.")
    return _CITY_LOOKUP[cleaned]


def normalize_diet(diet: str) -> str:
    """Validate and return canonical diet category, or raise ValueError."""
    cleaned = diet.strip().lower()
    if cleaned not in SUPPORTED_DIETS:
        raise ValueError(f"Unsupported diet '{diet}'. Supported diets: {', '.join(SUPPORTED_DIETS)}.")
    return cleaned


def normalize_allergens(raw_allergens: list[str]) -> tuple[list[str], list[str]]:
    """Normalize allergen strings into (canonical_allergens, unsupported_allergens).

    Known aliases map to the 7 canonical dataset allergens. Unknown non-empty
    values (e.g. 'fish') are preserved in unsupported_allergens rather than
    silently discarded so downstream guardrails can fail closed.
    """
    canonical: list[str] = []
    unsupported: list[str] = []
    seen_canonical: set[str] = set()
    seen_unsupported: set[str] = set()

    for item in raw_allergens:
        cleaned = " ".join(item.strip().lower().split())
        if not cleaned:
            continue
        mapped = ALLERGEN_ALIASES.get(cleaned) or ALLERGEN_ALIASES.get(cleaned.replace("-", "_"))
        if mapped:
            if mapped not in seen_canonical:
                seen_canonical.add(mapped)
                canonical.append(mapped)
        else:
            if cleaned not in seen_unsupported:
                seen_unsupported.add(cleaned)
                unsupported.append(cleaned)

    return canonical, unsupported
