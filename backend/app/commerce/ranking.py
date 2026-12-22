"""Transparent deterministic ranking for restaurant and dish recommendations."""

from __future__ import annotations


def score_restaurant(
    *,
    rating: float,
    cuisine: str,
    name: str,
    matching_dish_count: int,
    representative_eta: int,
    query: str | None = None,
    preferred_cuisine: str | None = None,
) -> float:
    """Compute deterministic restaurant score in [0, 100] after hard filters.

    Weights:
    - Rating (0.40): (rating / 5.0) * 40
    - Relevance (0.30): cuisine / name match against query & preferred_cuisine
    - Delivery speed (0.20): faster representative ETA scores higher (capped at 60 min)
    - Menu breadth (0.10): more eligible dishes matching constraints (capped at 25)
    """
    rating_score = (min(max(rating, 0.0), 5.0) / 5.0) * 40.0

    relevance = 0.0
    if preferred_cuisine and cuisine.lower() == preferred_cuisine.strip().lower():
        relevance += 18.0
    if query:
        q = query.strip().lower()
        if q in name.lower():
            relevance += 12.0
        elif q in cuisine.lower():
            relevance += 10.0
        else:
            relevance += 6.0  # matched via eligible dish name
    else:
        relevance += 12.0
    relevance_score = min(relevance, 30.0)

    eta_clamped = min(max(representative_eta, 0), 60)
    eta_score = ((60.0 - eta_clamped) / 60.0) * 20.0

    breadth_score = (min(matching_dish_count, 25) / 25.0) * 10.0
    return round(rating_score + relevance_score + eta_score + breadth_score, 4)


def score_dish(
    *,
    rating: float,
    name: str,
    price: int,
    spice_level: int,
    eta_minutes: int,
    query: str | None = None,
    preferred_spice: int | None = None,
) -> float:
    """Compute deterministic dish score in [0, 100] after hard filters."""
    rating_score = (min(max(rating, 0.0), 5.0) / 5.0) * 35.0

    if query:
        q = query.strip().lower()
        if name.lower() == q:
            rel_score = 30.0
        elif q in name.lower():
            rel_score = 24.0
        else:
            rel_score = 0.0
    else:
        rel_score = 15.0

    if preferred_spice is not None:
        diff = abs(spice_level - preferred_spice)
        spice_score = max(0.0, (5 - diff) / 5.0) * 20.0
    else:
        spice_score = 10.0

    eta_clamped = min(max(eta_minutes, 0), 60)
    eta_score = ((60.0 - eta_clamped) / 60.0) * 10.0
    price_score = max(0.0, (800 - min(price, 800)) / 800.0) * 5.0

    return round(rating_score + rel_score + spice_score + eta_score + price_score, 4)
