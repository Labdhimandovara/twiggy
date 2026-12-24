"""Safe Intelligent Alternatives engine (Phase 7E)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.auth.constants import normalize_city
from app.commerce.eta import calculate_eta_minutes, haversine_km, resolve_user_coordinates
from app.commerce.repository import (
    get_cart_with_items,
    get_dish_with_restaurant,
    get_dishes_for_restaurants,
    get_profile_for_user,
    get_restaurant_by_id,
    get_restaurants_by_city,
)
from app.database.models import Dish, Restaurant, User
from app.guardrails.allergens import is_dish_allergen_safe
from app.guardrails.dietary import is_dish_diet_compatible
from app.intelligence.schemas import (
    AlternativeItemOut,
    AlternativeRequest,
    AlternativeResponse,
)


def find_safe_alternatives(
    db: Session,
    user: User,
    req: AlternativeRequest,
) -> AlternativeResponse:
    """Rank strictly compatible alternatives without weakening safety, budget, or cart lock."""
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise ValueError("User profile not found")

    city = normalize_city(profile.city)
    user_lat, user_lng, _ = resolve_user_coordinates(city, profile.lat, profile.lng)

    cart = get_cart_with_items(db, user.id)
    cart_rest_id = cart.restaurant_id if (cart and cart.items and cart.restaurant_id) else None
    respects_cart_restaurant = False

    # Determine budget ceiling without silently increasing it
    budget_cap = req.max_budget if req.max_budget is not None else profile.default_budget
    if cart and cart.items and budget_cap is not None:
        cart_total = 0
        for ci in cart.items:
            d_obj = db.get(Dish, ci.dish_id)
            if d_obj:
                cart_total += d_obj.price * ci.quantity
        budget_cap = max(0, budget_cap - cart_total)

    target_cuisine: str | None = None
    if req.dish_id:
        pair = get_dish_with_restaurant(db, req.dish_id)
        if pair:
            target_cuisine = pair[1].cuisine
    elif req.restaurant_id:
        r_obj = get_restaurant_by_id(db, req.restaurant_id)
        if r_obj:
            target_cuisine = r_obj.cuisine

    # If cart is locked to an open restaurant and reason isn't restaurant_closed, stay in that restaurant
    candidate_restaurants: list[Restaurant] = []
    if cart_rest_id and req.reason != "restaurant_closed":
        r_cart = get_restaurant_by_id(db, cart_rest_id)
        if r_cart and r_cart.is_open:
            candidate_restaurants = [r_cart]
            respects_cart_restaurant = True

    if not candidate_restaurants:
        candidate_restaurants = [
            r
            for r in get_restaurants_by_city(db, city, only_open=True)
            if r.id != req.restaurant_id
        ]

    # Sort restaurants by cuisine match + rating + distance
    rest_dist: dict[str, tuple[Restaurant, float]] = {}
    scored_rests: list[tuple[float, Restaurant, float]] = []
    for r in candidate_restaurants:
        dist = haversine_km(user_lat, user_lng, r.lat, r.lng)
        c_bonus = 1.5 if target_cuisine and target_cuisine.lower() == r.cuisine.lower() else 0.0
        scored_rests.append((r.rating + c_bonus - 0.04 * dist, r, dist))
    scored_rests.sort(key=lambda x: (-x[0], x[1].id))
    top_rests = scored_rests[:20]
    for _, r, dist in top_rests:
        rest_dist[r.id] = (r, dist)

    dishes = get_dishes_for_restaurants(db, [r.id for _, r, _ in top_rests])
    q_low = (req.query or "").strip().lower()

    ranked: list[tuple[float, AlternativeItemOut]] = []
    for d in dishes:
        if req.dish_id and d.id == req.dish_id:
            continue
        rest, dist = rest_dist[d.restaurant_id]
        if not is_dish_diet_compatible(profile.diet, d.veg_type, d.jain_friendly):
            continue
        if not is_dish_allergen_safe(
            list(profile.allergens or []),
            list(profile.unsupported_allergens or []),
            list(d.allergens or []),
        ):
            continue
        if budget_cap is not None and d.price > budget_cap:
            continue
        eta = calculate_eta_minutes(d.prep_minutes, dist)
        if req.max_eta is not None and eta > req.max_eta:
            continue

        q_bonus = 2.0 if q_low and q_low in d.name.lower() else 0.0
        score = d.rating * 2.0 + rest.rating + q_bonus - (d.price * 0.005) - (eta * 0.03)

        if req.reason == "restaurant_closed":
            why = f"Open {rest.cuisine} alternative (~{eta} mins, ₹{d.price})."
        elif req.reason == "budget_exceeded":
            why = f"Fits remaining budget at ₹{d.price} (rated {d.rating:.1f}★)."
        elif req.reason == "eta_exceeded":
            why = f"Faster simulated delivery in {eta} mins at ₹{d.price}."
        elif req.reason in {"diet_conflict", "allergen_conflict"}:
            why = f"Verified {profile.diet} & allergen-safe option at ₹{d.price}."
        else:
            why = f"Available compatible dish from {rest.name} at ₹{d.price}."

        ranked.append(
            (
                score,
                AlternativeItemOut(
                    dish_id=d.id,
                    dish_name=d.name,
                    restaurant_id=rest.id,
                    restaurant_name=rest.name,
                    cuisine=rest.cuisine,
                    price=d.price,
                    veg_type=d.veg_type,
                    jain_friendly=d.jain_friendly,
                    spice_level=d.spice_level,
                    allergens=list(d.allergens or []),
                    rating=d.rating,
                    eta_minutes=eta,
                    suitability_reason=why,
                ),
            )
        )

    ranked.sort(key=lambda x: (-x[0], x[1].price, x[1].dish_id))
    items = [item for _, item in ranked[: req.limit]]

    if not items:
        msg = (
            "No compatible alternatives were found without relaxing your dietary, allergen, "
            "budget, or cart-restaurant constraints."
        )
    elif respects_cart_restaurant:
        msg = f"Found {len(items)} compatible alternative(s) from your current cart restaurant."
    else:
        msg = f"Found {len(items)} compatible alternative(s) from open restaurants in {city}."

    return AlternativeResponse(
        reason=req.reason,
        respects_cart_restaurant=respects_cart_restaurant,
        cart_restaurant_id=cart_rest_id,
        alternatives=items,
        message=msg,
    )
