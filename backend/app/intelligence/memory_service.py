"""Personalized Food Memory service (Phase 7D) with strict per-user isolation."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.auth.constants import normalize_city
from app.commerce.eta import calculate_eta_minutes, haversine_km, resolve_user_coordinates
from app.commerce.errors import CommerceError
from app.commerce.repository import (
    get_dish_with_restaurant,
    get_dishes_for_restaurants,
    get_profile_for_user,
    get_restaurant_by_id,
    get_restaurants_by_city,
)
from app.database.models import (
    Dish,
    Order,
    Restaurant,
    User,
    UserFavorite,
    UserFoodPreference,
)
from app.guardrails.allergens import is_dish_allergen_safe
from app.guardrails.dietary import is_dish_diet_compatible
from app.intelligence.schemas import (
    AlternativeItemOut,
    FavoriteItemOut,
    FavoriteToggleRequest,
    FoodMemoryResponse,
    FoodPreferenceOut,
    ReorderPreviewResponse,
    ReorderValidationItem,
)


def get_food_preferences(db: Session, user_id: uuid.UUID) -> FoodPreferenceOut:
    pref = db.get(UserFoodPreference, user_id)
    if pref is None:
        return FoodPreferenceOut()
    return FoodPreferenceOut(
        favorite_cuisines=list(pref.favorite_cuisines or []),
        preferred_spice_level=pref.preferred_spice_level,
        recent_preferences=list(pref.recent_preferences or []),
        notes=pref.notes,
    )


def update_food_preferences(
    db: Session,
    user_id: uuid.UUID,
    payload: FoodPreferenceOut,
) -> FoodPreferenceOut:
    cuisines = [c.strip() for c in payload.favorite_cuisines if c.strip()][:10]
    recent = [r.strip() for r in payload.recent_preferences if r.strip()][:10]
    notes = payload.notes.strip() if payload.notes else None

    stmt = (
        pg_insert(UserFoodPreference)
        .values(
            user_id=user_id,
            favorite_cuisines=cuisines,
            preferred_spice_level=payload.preferred_spice_level,
            recent_preferences=recent,
            notes=notes,
        )
        .on_conflict_do_update(
            index_elements=["user_id"],
            set_={
                "favorite_cuisines": cuisines,
                "preferred_spice_level": payload.preferred_spice_level,
                "recent_preferences": recent,
                "notes": notes,
            },
        )
    )
    db.execute(stmt)
    db.commit()
    return get_food_preferences(db, user_id)


def list_favorites(db: Session, user_id: uuid.UUID) -> list[FavoriteItemOut]:
    rows = list(
        db.scalars(
            select(UserFavorite)
            .where(UserFavorite.user_id == user_id)
            .order_by(UserFavorite.created_at.desc())
        ).all()
    )
    out: list[FavoriteItemOut] = []
    for fav in rows:
        if fav.item_type == "dish":
            pair = get_dish_with_restaurant(db, fav.item_id)
            if not pair:
                continue
            dish, rest = pair
            out.append(
                FavoriteItemOut(
                    id=fav.id,
                    item_type="dish",
                    item_id=dish.id,
                    name=dish.name,
                    subtitle=f"{rest.name} ({rest.cuisine})",
                    price=dish.price,
                    veg_type=dish.veg_type,
                    jain_friendly=dish.jain_friendly,
                    rating=dish.rating,
                    is_open=rest.is_open,
                    created_at=fav.created_at,
                )
            )
        else:
            rest = get_restaurant_by_id(db, fav.item_id)
            if not rest:
                continue
            out.append(
                FavoriteItemOut(
                    id=fav.id,
                    item_type="restaurant",
                    item_id=rest.id,
                    name=rest.name,
                    subtitle=f"{rest.cuisine} • {rest.city}",
                    rating=rest.rating,
                    is_open=rest.is_open,
                    created_at=fav.created_at,
                )
            )
    return out


def add_favorite(db: Session, user_id: uuid.UUID, req: FavoriteToggleRequest) -> list[FavoriteItemOut]:
    if req.item_type == "dish":
        if get_dish_with_restaurant(db, req.item_id) is None:
            raise CommerceError("DISH_NOT_FOUND", f"Dish '{req.item_id}' not found.", status_code=404)
    else:
        if get_restaurant_by_id(db, req.item_id) is None:
            raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{req.item_id}' not found.", status_code=404)

    db.execute(
        pg_insert(UserFavorite)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            item_type=req.item_type,
            item_id=req.item_id,
        )
        .on_conflict_do_nothing(constraint="uq_user_favorites_user_type_item")
    )
    db.commit()
    return list_favorites(db, user_id)


def remove_favorite(db: Session, user_id: uuid.UUID, item_type: str, item_id: str) -> list[FavoriteItemOut]:
    db.execute(
        delete(UserFavorite).where(
            UserFavorite.user_id == user_id,
            UserFavorite.item_type == item_type,
            UserFavorite.item_id == item_id,
        )
    )
    db.commit()
    return list_favorites(db, user_id)


def get_food_memory_summary(db: Session, user: User) -> FoodMemoryResponse:
    """Return user-scoped favourites, preferences, order history, and safe personalized picks."""
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise CommerceError("PROFILE_NOT_FOUND", "User profile not found.", status_code=404)

    prefs = get_food_preferences(db, user.id)
    favs = list_favorites(db, user.id)

    orders = list(
        db.scalars(
            select(Order)
            .options(joinedload(Order.items))
            .where(Order.user_id == user.id)
            .order_by(Order.created_at.desc())
            .limit(8)
        ).unique().all()
    )
    recent_orders: list[dict[str, Any]] = []
    for o in orders:
        rest = get_restaurant_by_id(db, o.restaurant_id)
        recent_orders.append(
            {
                "order_id": str(o.id),
                "restaurant_id": o.restaurant_id,
                "restaurant_name": rest.name if rest else o.restaurant_id,
                "status": o.status,
                "total_amount": o.total_amount,
                "created_at": o.created_at.isoformat(),
                "items": [
                    {
                        "dish_id": it.dish_id,
                        "dish_name": it.dish_name_snapshot,
                        "quantity": it.quantity,
                        "unit_price": it.unit_price,
                    }
                    for it in o.items
                ],
            }
        )

    # Personalized safe recommendations (respecting diet, allergens, city, open status, budget)
    city = normalize_city(profile.city)
    user_lat, user_lng, _ = resolve_user_coordinates(city, profile.lat, profile.lng)
    fav_cuisines = {c.lower() for c in prefs.favorite_cuisines}
    fav_rest_ids = {f.item_id for f in favs if f.item_type == "restaurant"}
    fav_dish_ids = {f.item_id for f in favs if f.item_type == "dish"}

    open_rests = get_restaurants_by_city(db, city, only_open=True)
    rest_map: dict[str, tuple[Restaurant, float]] = {}
    for r in open_rests:
        rest_map[r.id] = (r, haversine_km(user_lat, user_lng, r.lat, r.lng))

    dishes = get_dishes_for_restaurants(db, [r.id for r in open_rests[:25]])
    scored: list[tuple[float, AlternativeItemOut]] = []
    for d in dishes:
        rest, dist = rest_map[d.restaurant_id]
        if not is_dish_diet_compatible(profile.diet, d.veg_type, d.jain_friendly):
            continue
        if not is_dish_allergen_safe(
            list(profile.allergens or []),
            list(profile.unsupported_allergens or []),
            list(d.allergens or []),
        ):
            continue
        if profile.default_budget is not None and d.price > profile.default_budget:
            continue

        eta = calculate_eta_minutes(d.prep_minutes, dist)
        bonus = 0.0
        reasons: list[str] = []
        if d.id in fav_dish_ids:
            bonus += 3.0
            reasons.append("Saved favourite dish")
        if rest.id in fav_rest_ids:
            bonus += 2.0
            reasons.append("From a favourite restaurant")
        if rest.cuisine.lower() in fav_cuisines:
            bonus += 1.5
            reasons.append(f"Matches saved {rest.cuisine} cuisine")
        if prefs.preferred_spice_level is not None and abs(d.spice_level - prefs.preferred_spice_level) <= 1:
            bonus += 0.8
            reasons.append("Matches spice preference")
        if not reasons:
            reasons.append(f"Top-rated {profile.diet} pick in {city}")

        score = d.rating * 2.0 + rest.rating + bonus - (eta * 0.02)
        scored.append(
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
                    suitability_reason="; ".join(reasons),
                ),
            )
        )

    scored.sort(key=lambda x: (-x[0], x[1].price, x[1].dish_id))
    return FoodMemoryResponse(
        preferences=prefs,
        favorites=favs,
        recent_orders=recent_orders,
        personalized_dishes=[item for _, item in scored[:6]],
    )


def preview_reorder(db: Session, user: User, order_id: uuid.UUID) -> ReorderPreviewResponse:
    """Revalidate a previous order against current availability, prices, diet, allergens, and budget."""
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise CommerceError("PROFILE_NOT_FOUND", "User profile not found.", status_code=404)

    order = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.id == order_id, Order.user_id == user.id)
    ).unique().first()
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.", status_code=404)

    rest = get_restaurant_by_id(db, order.restaurant_id)
    rest_name = rest.name if rest else order.restaurant_id
    rest_open = bool(rest and rest.is_open)

    blocking: list[str] = []
    if not rest_open:
        blocking.append(f"Restaurant '{rest_name}' is currently closed.")

    items_out: list[ReorderValidationItem] = []
    current_total = 0
    price_changed = False
    all_compatible = rest_open

    for oi in order.items:
        dish = db.get(Dish, oi.dish_id)
        if dish is None:
            all_compatible = False
            blocking.append(f"Dish '{oi.dish_name_snapshot}' is no longer available.")
            items_out.append(
                ReorderValidationItem(
                    dish_id=oi.dish_id,
                    dish_name=oi.dish_name_snapshot,
                    quantity=oi.quantity,
                    old_unit_price=oi.unit_price,
                    current_unit_price=None,
                    compatible=False,
                    issue="Dish is no longer on the menu.",
                )
            )
            continue

        if dish.price != oi.unit_price:
            price_changed = True
        current_total += dish.price * oi.quantity

        issue: str | None = None
        if not is_dish_diet_compatible(profile.diet, dish.veg_type, dish.jain_friendly):
            issue = f"Conflicts with your current '{profile.diet}' diet."
        elif not is_dish_allergen_safe(
            list(profile.allergens or []),
            list(profile.unsupported_allergens or []),
            list(dish.allergens or []),
        ):
            issue = "Conflicts with your declared allergen exclusions."

        if issue:
            all_compatible = False
            blocking.append(f"{dish.name}: {issue}")

        items_out.append(
            ReorderValidationItem(
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=oi.quantity,
                old_unit_price=oi.unit_price,
                current_unit_price=dish.price,
                compatible=issue is None and rest_open,
                issue=issue,
            )
        )

    if profile.default_budget is not None and current_total > profile.default_budget:
        all_compatible = False
        blocking.append(
            f"Current reorder total ₹{current_total} exceeds your default budget of ₹{profile.default_budget}."
        )

    return ReorderPreviewResponse(
        order_id=str(order.id),
        restaurant_id=order.restaurant_id,
        restaurant_name=rest_name,
        restaurant_open=rest_open,
        can_add_all=all_compatible and len(items_out) > 0,
        old_total=order.total_amount,
        current_total=current_total,
        price_changed=price_changed,
        items=items_out,
        blocking_reasons=blocking,
    )
