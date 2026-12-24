"""Shared deterministic commerce service layer for REST and future MCP tools."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.auth.constants import normalize_city
from app.commerce.categories import dish_matches_category, infer_dish_category
from app.commerce.errors import CommerceError
from app.commerce.eta import (
    ETA_METHOD_NOTE,
    calculate_eta_minutes,
    calculate_travel_minutes,
    haversine_km,
    resolve_user_coordinates,
)
from app.commerce.ranking import score_dish, score_restaurant
from app.commerce.repository import (
    get_cart_items,
    get_cart_with_items,
    get_dish_with_restaurant,
    get_dishes_for_restaurant,
    get_dishes_for_restaurants,
    get_or_create_cart_for_update,
    get_profile_for_user,
    get_restaurant_by_id,
    get_restaurants_by_city,
    invalidate_unconsumed_confirmations,
)
from app.commerce.schemas import (
    CartItemOut,
    CartOut,
    DishOut,
    DishPreviewOut,
    MenuResponse,
    RestaurantSearchItemOut,
    RestaurantSearchResponse,
    SortByDish,
    SortByRestaurant,
)
from app.database.models import Cart, CartItem, Dish, Restaurant, User, UserProfile
from app.guardrails.allergens import (
    ALLERGEN_SAFETY_DISCLAIMER,
    ensure_no_unsupported_allergens,
    is_dish_allergen_safe,
    merge_allergen_exclusions,
    validate_dish_allergens,
)
from app.guardrails.availability import validate_restaurant_open
from app.guardrails.budget import (
    calculate_line_total,
    evaluate_budget,
    resolve_effective_budget,
    validate_quantity,
)
from app.guardrails.dietary import is_dish_diet_compatible, resolve_effective_diet, validate_dish_diet
from app.guardrails.validator import validate_dish_for_user


def _require_profile(db: Session, user: User) -> UserProfile:
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise CommerceError(
            code="PROFILE_NOT_FOUND",
            message="User profile not found. Complete profile onboarding first.",
            status_code=404,
        )
    return profile


def search_restaurants_service(
    db: Session,
    user: User,
    *,
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    category: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_spice: int | None = None,
    min_spice: int | None = None,
    max_eta: int | None = None,
    sort_by: SortByRestaurant = "relevance",
    limit: int = 20,
    offset: int = 0,
) -> RestaurantSearchResponse:
    """Search open restaurants with at least one eligible dish matching all safety constraints."""
    profile = _require_profile(db, user)
    target_city = normalize_city(city) if city else profile.city
    effective_diet = resolve_effective_diet(profile.diet, diet)
    canonical_excl, unsupported_excl = merge_allergen_exclusions(
        list(profile.allergens or []),
        list(profile.unsupported_allergens or []),
        allergens,
    )
    ensure_no_unsupported_allergens(unsupported_excl)

    u_lat, u_lng, used_fallback = resolve_user_coordinates(
        target_city,
        profile.lat if target_city == profile.city else None,
        profile.lng if target_city == profile.city else None,
    )

    restaurants = get_restaurants_by_city(db, target_city, only_open=True)
    if cuisine:
        c_low = cuisine.strip().lower()
        restaurants = [r for r in restaurants if r.cuisine.lower() == c_low]
    if min_rating is not None:
        restaurants = [r for r in restaurants if r.rating >= min_rating]

    all_dishes = get_dishes_for_restaurants(db, [r.id for r in restaurants])
    dishes_by_rest: dict[str, list[Dish]] = defaultdict(list)
    for d in all_dishes:
        dishes_by_rest[d.restaurant_id].append(d)

    q_low = query.strip().lower() if query and query.strip() else None
    cat_low = category.strip().lower() if category and category.strip() else None
    results: list[RestaurantSearchItemOut] = []

    for rest in restaurants:
        dist_km = haversine_km(rest.lat, rest.lng, u_lat, u_lng)
        rest_name_or_cuisine_match = (
            q_low is not None and (q_low in rest.name.lower() or q_low in rest.cuisine.lower())
        )

        eligible: list[tuple[Dish, int]] = []
        for dish in dishes_by_rest.get(rest.id, []):
            if not is_dish_diet_compatible(effective_diet, dish.veg_type, dish.jain_friendly):
                continue
            if not is_dish_allergen_safe(canonical_excl, unsupported_excl, list(dish.allergens or [])):
                continue
            if cat_low and not dish_matches_category(
                dish.name, rest.cuisine, dish.veg_type, dish.jain_friendly, cat_low
            ):
                continue
            if max_price is not None and dish.price > max_price:
                continue
            if max_spice is not None and dish.spice_level > max_spice:
                continue
            if min_spice is not None and dish.spice_level < min_spice:
                continue

            dish_eta = calculate_eta_minutes(dish.prep_minutes, dist_km)
            if max_eta is not None and dish_eta > max_eta:
                continue

            if q_low is not None and not rest_name_or_cuisine_match and q_low not in dish.name.lower():
                continue

            eligible.append((dish, dish_eta))

        if not eligible:
            continue

        # Representative ETA = fastest eligible dish ETA
        rep_eta = min(eta for _, eta in eligible)
        prices = [d.price for d, _ in eligible]
        ranked_dishes = sorted(
            eligible,
            key=lambda pair: (
                -score_dish(
                    rating=pair[0].rating,
                    name=pair[0].name,
                    price=pair[0].price,
                    spice_level=pair[0].spice_level,
                    eta_minutes=pair[1],
                    query=query,
                ),
                pair[0].price,
                pair[0].id,
            ),
        )
        sample = [
            DishPreviewOut(
                id=d.id,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                eta_minutes=d_eta,
            )
            for d, d_eta in ranked_dishes[:3]
        ]

        r_score = score_restaurant(
            rating=rest.rating,
            cuisine=rest.cuisine,
            name=rest.name,
            matching_dish_count=len(eligible),
            representative_eta=rep_eta,
            query=query,
            preferred_cuisine=cuisine,
        )

        results.append(
            RestaurantSearchItemOut(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                rating=rest.rating,
                is_open=rest.is_open,
                price_band=rest.price_band,
                distance_km=dist_km,
                estimated_delivery_minutes=rep_eta,
                min_dish_price=min(prices),
                max_dish_price=max(prices),
                matching_dish_count=len(eligible),
                score=r_score,
                sample_dishes=sample,
            )
        )

    if sort_by == "rating":
        results.sort(key=lambda r: (-r.rating, -r.score, r.id))
    elif sort_by == "eta":
        results.sort(key=lambda r: (r.estimated_delivery_minutes, -r.rating, r.id))
    elif sort_by == "price_low":
        results.sort(key=lambda r: (r.min_dish_price, -r.rating, r.id))
    else:
        results.sort(key=lambda r: (-r.score, -r.rating, r.estimated_delivery_minutes, r.id))

    total = len(results)
    paged = results[offset : offset + limit]
    return RestaurantSearchResponse(
        city=target_city,
        effective_diet=effective_diet,
        excluded_allergens=canonical_excl,
        used_city_centre_fallback=used_fallback,
        eta_note=ETA_METHOD_NOTE,
        allergen_disclaimer=ALLERGEN_SAFETY_DISCLAIMER,
        total=total,
        limit=limit,
        offset=offset,
        restaurants=paged,
    )


def get_menu_service(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    category: str | None = None,
    query: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    sort_by: SortByDish = "relevance",
    limit: int = 50,
    offset: int = 0,
) -> MenuResponse:
    """Retrieve a restaurant's menu filtered by deterministic dietary and allergen rules."""
    profile = _require_profile(db, user)
    restaurant = get_restaurant_by_id(db, restaurant_id)
    if restaurant is None:
        raise CommerceError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' does not exist.",
            status_code=404,
            details={"restaurant_id": restaurant_id},
        )

    effective_diet = resolve_effective_diet(profile.diet, diet)
    canonical_excl, unsupported_excl = merge_allergen_exclusions(
        list(profile.allergens or []),
        list(profile.unsupported_allergens or []),
        allergens,
    )
    ensure_no_unsupported_allergens(unsupported_excl)

    u_lat, u_lng, _ = resolve_user_coordinates(
        restaurant.city,
        profile.lat if restaurant.city == profile.city else None,
        profile.lng if restaurant.city == profile.city else None,
    )
    dist_km = haversine_km(restaurant.lat, restaurant.lng, u_lat, u_lng)

    dishes = get_dishes_for_restaurant(db, restaurant.id)
    q_low = query.strip().lower() if query and query.strip() else None
    cat_low = category.strip().lower() if category and category.strip() else None

    filtered: list[tuple[Dish, float, int]] = []
    for d in dishes:
        if not is_dish_diet_compatible(effective_diet, d.veg_type, d.jain_friendly):
            continue
        if not is_dish_allergen_safe(canonical_excl, unsupported_excl, list(d.allergens or [])):
            continue
        if cat_low and not dish_matches_category(
            d.name, restaurant.cuisine, d.veg_type, d.jain_friendly, cat_low
        ):
            continue
        if q_low and q_low not in d.name.lower():
            continue
        if min_price is not None and d.price < min_price:
            continue
        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        if min_rating is not None and d.rating < min_rating:
            continue

        eta = calculate_eta_minutes(d.prep_minutes, dist_km)
        d_score = score_dish(
            rating=d.rating,
            name=d.name,
            price=d.price,
            spice_level=d.spice_level,
            eta_minutes=eta,
            query=query,
        )
        filtered.append((d, d_score, eta))

    if sort_by == "rating":
        filtered.sort(key=lambda x: (-x[0].rating, x[0].price, x[0].id))
    elif sort_by == "price_low":
        filtered.sort(key=lambda x: (x[0].price, -x[0].rating, x[0].id))
    elif sort_by == "price_high":
        filtered.sort(key=lambda x: (-x[0].price, -x[0].rating, x[0].id))
    elif sort_by == "prep_time":
        filtered.sort(key=lambda x: (x[0].prep_minutes, -x[0].rating, x[0].id))
    else:
        filtered.sort(key=lambda x: (-x[1], -x[0].rating, x[0].price, x[0].id))

    total = len(filtered)
    paged = filtered[offset : offset + limit]
    items = []
    for d, _, eta in paged:
        cat, cat_src = infer_dish_category(d.name, restaurant.cuisine)
        items.append(
            DishOut(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                category=cat,
                category_source=cat_src,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                is_available=restaurant.is_open,
                eta_minutes=eta,
            )
        )

    return MenuResponse(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        is_open=restaurant.is_open,
        distance_km=dist_km,
        eta_note=ETA_METHOD_NOTE,
        allergen_disclaimer=ALLERGEN_SAFETY_DISCLAIMER,
        effective_diet=effective_diet,
        excluded_allergens=canonical_excl,
        total=total,
        limit=limit,
        offset=offset,
        dishes=items,
    )


def _serialize_cart(db: Session, cart: Cart, profile: UserProfile) -> CartOut:
    cart_items = get_cart_items(db, cart.id)
    restaurant: Restaurant | None = (
        get_restaurant_by_id(db, cart.restaurant_id) if cart.restaurant_id else None
    )

    items_out: list[CartItemOut] = []
    compatibility_errors: list[dict[str, object]] = []
    total_amount = 0
    total_items = 0
    max_prep = 0

    for ci in cart_items:
        dish = db.get(Dish, ci.dish_id)
        if dish is None:
            continue
        line_total = calculate_line_total(dish.price, ci.quantity)
        total_amount += line_total
        total_items += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)

        # Revalidate existing item against current profile preferences without silently deleting
        try:
            validate_dish_diet(
                profile.diet,
                dish.veg_type,
                dish.jain_friendly,
                dish_id=dish.id,
                dish_name=dish.name,
            )
            validate_dish_allergens(
                list(profile.allergens or []),
                list(profile.unsupported_allergens or []),
                list(dish.allergens or []),
                dish_id=dish.id,
                dish_name=dish.name,
            )
        except CommerceError as exc:
            compatibility_errors.append(exc.to_dict())

        items_out.append(
            CartItemOut(
                id=ci.id,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens or []),
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
                prep_minutes=dish.prep_minutes,
            )
        )

    budget_eval = evaluate_budget(
        total_amount,
        profile.default_budget,
        request_budget=cart.request_budget,
        enforce=False,
    )
    if budget_eval.budget_limit is not None and total_amount > budget_eval.budget_limit:
        compatibility_errors.append(
            {
                "code": "BUDGET_EXCEEDED",
                "message": (
                    f"Cart total ₹{total_amount} exceeds your current budget limit of "
                    f"₹{budget_eval.budget_limit}."
                ),
                "details": {
                    "total_amount": total_amount,
                    "budget_limit": budget_eval.budget_limit,
                    "overage": total_amount - budget_eval.budget_limit,
                },
            }
        )

    est_eta: int | None = None
    avail_warning: str | None = None
    if restaurant is not None and items_out:
        if restaurant.city != profile.city:
            compatibility_errors.append(
                {
                    "code": "CITY_MISMATCH",
                    "message": (
                        f"Cart restaurant '{restaurant.name}' is in {restaurant.city}, "
                        f"which does not match your profile city {profile.city}."
                    ),
                    "details": {
                        "restaurant_city": restaurant.city,
                        "profile_city": profile.city,
                    },
                }
            )
        u_lat, u_lng, _ = resolve_user_coordinates(
            restaurant.city,
            profile.lat if restaurant.city == profile.city else None,
            profile.lng if restaurant.city == profile.city else None,
        )
        dist_km = haversine_km(restaurant.lat, restaurant.lng, u_lat, u_lng)
        est_eta = max_prep + calculate_travel_minutes(dist_km)
        if not restaurant.is_open:
            avail_warning = (
                f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed. "
                "Clear your cart or wait until it reopens before ordering."
            )
            compatibility_errors.append(
                {
                    "code": "RESTAURANT_CLOSED",
                    "message": avail_warning,
                    "details": {"restaurant_id": restaurant.id},
                }
            )

    return CartOut(
        id=cart.id,
        user_id=cart.user_id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        availability_warning=avail_warning,
        compatibility_errors=compatibility_errors,
        version=cart.version,
        items=items_out,
        total_items=total_items,
        total_amount=total_amount,
        budget_limit=budget_eval.budget_limit,
        request_budget=cart.request_budget,
        remaining_budget=budget_eval.remaining_budget,
        requires_high_value_confirm=budget_eval.requires_high_value_confirm,
        estimated_delivery_minutes=est_eta,
        eta_note=ETA_METHOD_NOTE,
        updated_at=cart.updated_at,
    )


def view_cart_service(db: Session, user: User) -> CartOut:
    """Return the authenticated user's cart with exact totals and availability status."""
    profile = _require_profile(db, user)
    cart = get_cart_with_items(db, user.id)
    if cart is None:
        cart = Cart(user_id=user.id, restaurant_id=None, version=1, updated_at=datetime.now(timezone.utc))
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return _serialize_cart(db, cart, profile)


def add_to_cart_service(
    db: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    request_budget: int | None = None,
) -> CartOut:
    """Atomically validate and add a dish to the authenticated user's cart."""
    profile = _require_profile(db, user)
    validate_quantity(quantity)

    pair = get_dish_with_restaurant(db, dish_id)
    if pair is None:
        raise CommerceError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' does not exist.",
            status_code=404,
            details={"dish_id": dish_id},
        )
    dish, restaurant = pair

    try:
        cart = get_or_create_cart_for_update(db, user.id)
        existing_items = get_cart_items(db, cart.id)

        if cart.restaurant_id is not None and existing_items and cart.restaurant_id != restaurant.id:
            raise CommerceError(
                code="CART_RESTAURANT_CONFLICT",
                message=(
                    f"Your cart contains items from '{cart.restaurant_id}'. "
                    "Clear your cart before adding dishes from a different restaurant."
                ),
                status_code=409,
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": restaurant.id,
                },
            )

        existing_item = next((i for i in existing_items if i.dish_id == dish.id), None)
        new_qty = (existing_item.quantity if existing_item else 0) + quantity
        validate_quantity(new_qty)

        # Compute exact projected total using DB prices
        projected_total = 0
        for ci in existing_items:
            if ci.dish_id == dish.id:
                continue
            other_dish = db.get(Dish, ci.dish_id)
            if other_dish:
                projected_total += calculate_line_total(other_dish.price, ci.quantity)
        projected_total += calculate_line_total(dish.price, new_qty)

        effective_req_budget = resolve_effective_budget(
            cart.request_budget, request_budget
        )
        validate_dish_for_user(
            profile,
            restaurant,
            dish,
            quantity=new_qty,
            projected_cart_total=projected_total,
            request_budget=effective_req_budget,
        )

        if existing_item:
            existing_item.quantity = new_qty
        else:
            db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=new_qty))

        cart.restaurant_id = restaurant.id
        if effective_req_budget is not None:
            cart.request_budget = effective_req_budget
        cart.version += 1
        cart.updated_at = datetime.now(timezone.utc)
        invalidate_unconsumed_confirmations(db, user.id, reason="cart_modified")
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(cart)
    return _serialize_cart(db, cart, profile)


def update_cart_item_service(
    db: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int,
    request_budget: int | None = None,
) -> CartOut:
    """Atomically update item quantity (or remove if quantity == 0) in user's cart."""
    profile = _require_profile(db, user)
    if quantity == 0:
        return remove_cart_item_service(db, user, dish_id=dish_id)
    validate_quantity(quantity)

    pair = get_dish_with_restaurant(db, dish_id)
    if pair is None:
        raise CommerceError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' does not exist.",
            status_code=404,
            details={"dish_id": dish_id},
        )
    dish, restaurant = pair

    try:
        cart = get_or_create_cart_for_update(db, user.id)
        existing_items = get_cart_items(db, cart.id)
        existing_item = next((i for i in existing_items if i.dish_id == dish_id), None)
        if existing_item is None:
            raise CommerceError(
                code="DISH_NOT_FOUND",
                message=f"Dish '{dish_id}' is not in your cart.",
                status_code=404,
                details={"dish_id": dish_id},
            )

        projected_total = 0
        for ci in existing_items:
            if ci.dish_id == dish.id:
                continue
            other_dish = db.get(Dish, ci.dish_id)
            if other_dish:
                projected_total += calculate_line_total(other_dish.price, ci.quantity)
        projected_total += calculate_line_total(dish.price, quantity)

        effective_req_budget = resolve_effective_budget(
            cart.request_budget, request_budget
        )
        validate_dish_for_user(
            profile,
            restaurant,
            dish,
            quantity=quantity,
            projected_cart_total=projected_total,
            request_budget=effective_req_budget,
        )

        existing_item.quantity = quantity
        if effective_req_budget is not None:
            cart.request_budget = effective_req_budget
        cart.version += 1
        cart.updated_at = datetime.now(timezone.utc)
        invalidate_unconsumed_confirmations(db, user.id, reason="cart_modified")
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(cart)
    return _serialize_cart(db, cart, profile)


def remove_cart_item_service(db: Session, user: User, *, dish_id: str) -> CartOut:
    """Remove a dish from the authenticated user's cart."""
    profile = _require_profile(db, user)
    try:
        cart = get_or_create_cart_for_update(db, user.id)
        existing_items = get_cart_items(db, cart.id)
        target = next((i for i in existing_items if i.dish_id == dish_id), None)
        if target is None:
            raise CommerceError(
                code="DISH_NOT_FOUND",
                message=f"Dish '{dish_id}' is not in your cart.",
                status_code=404,
                details={"dish_id": dish_id},
            )
        db.delete(target)
        db.flush()
        remaining = get_cart_items(db, cart.id)
        if not remaining:
            cart.restaurant_id = None
            cart.request_budget = None
        cart.version += 1
        cart.updated_at = datetime.now(timezone.utc)
        invalidate_unconsumed_confirmations(db, user.id, reason="cart_modified")
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(cart)
    return _serialize_cart(db, cart, profile)


def clear_cart_service(db: Session, user: User) -> CartOut:
    """Clear all items from the authenticated user's cart."""
    profile = _require_profile(db, user)
    try:
        cart = get_or_create_cart_for_update(db, user.id)
        for item in get_cart_items(db, cart.id):
            db.delete(item)
        cart.restaurant_id = None
        cart.request_budget = None
        cart.version += 1
        cart.updated_at = datetime.now(timezone.utc)
        invalidate_unconsumed_confirmations(db, user.id, reason="cart_cleared")
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(cart)
    return _serialize_cart(db, cart, profile)


def add_combo_to_cart_service(
    db: Session,
    user: User,
    *,
    items: list[tuple[str, int]],
    replace_cart: bool = False,
    request_budget: int | None = None,
) -> CartOut:
    """Atomically validate and add a multi-dish combo/group/reorder selection to cart."""
    profile = _require_profile(db, user)
    if not items:
        raise CommerceError("EMPTY_COMBO", "At least one dish is required.", status_code=422)

    aggregated: dict[str, int] = {}
    for d_id, qty in items:
        validate_quantity(qty)
        aggregated[d_id] = aggregated.get(d_id, 0) + qty

    resolved: list[tuple[Dish, Restaurant, int]] = []
    target_rest_id: str | None = None
    for d_id, qty in aggregated.items():
        pair = get_dish_with_restaurant(db, d_id)
        if pair is None:
            raise CommerceError(
                code="DISH_NOT_FOUND",
                message=f"Dish '{d_id}' was not found.",
                status_code=404,
                details={"dish_id": d_id},
            )
        dish, rest = pair
        if target_rest_id is None:
            target_rest_id = rest.id
        elif rest.id != target_rest_id:
            raise CommerceError(
                code="MULTI_RESTAURANT_COMBO",
                message="All items in a combo must belong to a single restaurant.",
                status_code=409,
                details={"expected_restaurant_id": target_rest_id, "dish_id": d_id},
            )
        resolved.append((dish, rest, qty))

    try:
        cart = get_or_create_cart_for_update(db, user.id)
        existing_items = [] if replace_cart else get_cart_items(db, cart.id)

        if not replace_cart and cart.restaurant_id and existing_items and cart.restaurant_id != target_rest_id:
            cur_rest = get_restaurant_by_id(db, cart.restaurant_id)
            raise CommerceError(
                code="CART_RESTAURANT_CONFLICT",
                message=(
                    f"Your cart currently has items from '{cur_rest.name if cur_rest else cart.restaurant_id}'. "
                    "Confirm replacing your cart or clear it first."
                ),
                status_code=409,
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": target_rest_id,
                },
            )

        existing_map = {ci.dish_id: ci for ci in existing_items}
        projected_total = 0
        for ci in existing_items:
            d_obj = db.get(Dish, ci.dish_id)
            if d_obj:
                projected_total += calculate_line_total(d_obj.price, ci.quantity)
        for dish, _rest, qty in resolved:
            projected_total += calculate_line_total(dish.price, qty)

        for dish, rest, qty in resolved:
            new_qty = (existing_map[dish.id].quantity if dish.id in existing_map else 0) + qty
            validate_dish_for_user(
                profile,
                rest,
                dish,
                quantity=new_qty,
                projected_cart_total=projected_total,
                request_budget=request_budget,
            )

        if replace_cart:
            for old_ci in get_cart_items(db, cart.id):
                db.delete(old_ci)
            db.flush()
            existing_map = {}

        cart.restaurant_id = target_rest_id
        if request_budget is not None:
            cart.request_budget = request_budget

        for dish, _rest, qty in resolved:
            if dish.id in existing_map:
                existing_map[dish.id].quantity += qty
            else:
                db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=qty))

        cart.version += 1
        cart.updated_at = datetime.now(timezone.utc)
        invalidate_unconsumed_confirmations(db, user.id, reason="cart_modified")
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(cart)
    return _serialize_cart(db, cart, profile)
