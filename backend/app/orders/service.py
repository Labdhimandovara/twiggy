"""Shared order preview, confirmation, atomic placement, tracking, and cancellation services."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.commerce.eta import ETA_METHOD_NOTE, calculate_travel_minutes, haversine_km, resolve_user_coordinates
from app.commerce.repository import (
    get_cart_items,
    get_cart_with_items,
    get_or_create_cart_for_update,
    get_profile_for_user,
    get_restaurant_by_id,
    invalidate_unconsumed_confirmations,
)
from app.config import settings
from app.database.models import (
    Address,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    Restaurant,
    User,
    UserProfile,
)
from app.guardrails.allergens import validate_dish_allergens
from app.guardrails.availability import validate_restaurant_open
from app.guardrails.budget import calculate_line_total, evaluate_budget, resolve_effective_budget
from app.guardrails.dietary import validate_dish_diet
from app.orders.confirmation import (
    compute_cart_snapshot_hash,
    generate_confirmation_token,
    hash_confirmation_token,
)
from app.orders.errors import CommerceError
from app.orders.repository import (
    get_confirmation_by_token_hash_for_update,
    get_order_by_confirmation_id,
    get_order_for_user,
    get_order_status_events,
    get_user_addresses,
    list_orders_for_user,
)
from app.orders.schemas import (
    HighValueAuthorizeOut,
    OrderItemOut,
    OrderOut,
    OrderPreviewItemOut,
    OrderPreviewOut,
    OrderStatusEventOut,
)
from app.simulator.clock import Clock, SystemClock
from app.simulator.service import sync_order_progress
from app.simulator.transitions import CANCELLABLE_STATUSES, SimulatorDurations, validate_transition


def _resolve_delivery_location(
    db: Session,
    user: User,
    profile: UserProfile,
    address_id: uuid.UUID | None = None,
) -> tuple[str, str, float, float]:
    """Resolve (delivery_address, city, lat, lng) or raise ADDRESS_REQUIRED."""
    addresses = get_user_addresses(db, user.id)
    chosen: Address | None = None
    if address_id is not None:
        chosen = next((a for a in addresses if a.id == address_id), None)
        if chosen is None:
            raise CommerceError(
                code="ADDRESS_REQUIRED",
                message="Specified delivery address does not belong to your account.",
                status_code=404,
            )
    elif addresses:
        chosen = next((a for a in addresses if a.is_default), addresses[0])

    if chosen is not None:
        lat, lng, _ = resolve_user_coordinates(chosen.city, chosen.lat, chosen.lng)
        return f"{chosen.label}: {chosen.address_line}, {chosen.city}", chosen.city, lat, lng

    if user.is_eval_user:
        lat, lng, _ = resolve_user_coordinates(profile.city, profile.lat, profile.lng)
        return f"City Centre, {profile.city} (Simulated Eval Location)", profile.city, lat, lng

    raise CommerceError(
        code="ADDRESS_REQUIRED",
        message="Please add a delivery address to your profile before previewing an order.",
        status_code=422,
    )


def _validate_cart_snapshot(
    db: Session,
    user: User,
    profile: UserProfile,
    restaurant: Restaurant,
    cart_items: list,
    delivery_city: str,
    delivery_lat: float,
    delivery_lng: float,
    effective_request_budget: int | None,
) -> tuple[list[tuple[Dish, int, int]], int, int, int | None]:
    """Validate restaurant, dishes, diet, allergens, budget, and compute exact totals & ETA."""
    validate_restaurant_open(restaurant.id, restaurant.name, restaurant.is_open)

    if restaurant.city != profile.city or restaurant.city != delivery_city:
        raise CommerceError(
            code="CITY_MISMATCH",
            message=(
                f"Restaurant '{restaurant.name}' is in {restaurant.city}, which does not match "
                f"your delivery city '{delivery_city}'."
            ),
            status_code=422,
            details={"restaurant_city": restaurant.city, "delivery_city": delivery_city},
        )

    validated_items: list[tuple[Dish, int, int]] = []
    total_amount = 0
    max_prep = 0

    for ci in cart_items:
        dish = db.get(Dish, ci.dish_id)
        if dish is None:
            raise CommerceError(
                code="DISH_NOT_FOUND",
                message=f"Dish '{ci.dish_id}' no longer exists.",
                status_code=404,
            )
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
        line_total = calculate_line_total(dish.price, ci.quantity)
        total_amount += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        validated_items.append((dish, ci.quantity, line_total))

    budget_eval = evaluate_budget(
        total_amount,
        profile.default_budget,
        request_budget=effective_request_budget,
        enforce=True,
    )

    dist_km = haversine_km(restaurant.lat, restaurant.lng, delivery_lat, delivery_lng)
    eta_minutes = max_prep + calculate_travel_minutes(dist_km)
    return validated_items, total_amount, eta_minutes, budget_eval.budget_limit


def _serialize_order(db: Session, order: Order) -> OrderOut:
    restaurant = get_restaurant_by_id(db, order.restaurant_id)
    events = get_order_status_events(db, order.id)
    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else order.restaurant_id,
        confirmation_id=order.confirmation_id,
        status=order.status,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        can_cancel=order.status in CANCELLABLE_STATUSES,
        is_simulated=True,
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[
            OrderItemOut(
                id=oi.id,
                dish_id=oi.dish_id,
                dish_name_snapshot=oi.dish_name_snapshot,
                unit_price=oi.unit_price,
                quantity=oi.quantity,
                line_total=oi.unit_price * oi.quantity,
            )
            for oi in order.items
        ],
        status_events=[
            OrderStatusEventOut(
                id=ev.id,
                status=ev.status,
                note=ev.note,
                created_at=ev.created_at,
            )
            for ev in events
        ],
    )


def preview_order_service(
    db: Session,
    user: User,
    *,
    address_id: uuid.UUID | None = None,
    request_budget: int | None = None,
    clock: Clock | None = None,
) -> OrderPreviewOut:
    """Validate cart & profile and issue a single-use, expiring opaque confirmation ID."""
    active_clock = clock or SystemClock()
    now = active_clock.now()

    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise CommerceError(code="PROFILE_NOT_FOUND", message="User profile not found.", status_code=404)

    # Canonical lock order: Cart -> OrderConfirmation -> Restaurant
    cart = get_or_create_cart_for_update(db, user.id)
    cart_items = get_cart_items(db, cart.id)
    if not cart_items or not cart.restaurant_id:
        raise CommerceError(
            code="EMPTY_CART",
            message="Your cart is empty. Add eligible dishes before previewing an order.",
            status_code=422,
        )

    restaurant = get_restaurant_by_id(db, cart.restaurant_id)
    if restaurant is None:
        raise CommerceError(code="RESTAURANT_NOT_FOUND", message="Restaurant not found.", status_code=404)

    delivery_address, delivery_city, d_lat, d_lng = _resolve_delivery_location(
        db, user, profile, address_id=address_id
    )
    eff_req_budget = resolve_effective_budget(cart.request_budget, request_budget)

    validated_items, total_amount, eta_minutes, effective_budget = _validate_cart_snapshot(
        db,
        user,
        profile,
        restaurant,
        cart_items,
        delivery_city,
        d_lat,
        d_lng,
        eff_req_budget,
    )

    budget_eval = evaluate_budget(total_amount, effective_budget, enforce=False)
    snapshot_hash = compute_cart_snapshot_hash(
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        items=[(d.id, d.price, qty) for d, qty, _ in validated_items],
        total_amount=total_amount,
        delivery_address=delivery_address,
        city=delivery_city,
        lat=d_lat,
        lng=d_lng,
        diet=profile.diet,
        allergens=list(profile.allergens or []),
        unsupported_allergens=list(profile.unsupported_allergens or []),
        effective_budget=effective_budget,
    )

    # Mark any previous unconsumed confirmations as superseded rather than deleting
    invalidate_unconsumed_confirmations(db, user.id, reason="superseded_by_new_preview")

    opaque_token, token_hash = generate_confirmation_token()
    expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)

    conf = OrderConfirmation(
        id=uuid.uuid4(),
        token_hash=token_hash,
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        cart_snapshot_hash=snapshot_hash,
        total_amount=total_amount,
        effective_budget=effective_budget,
        eta_minutes=eta_minutes,
        delivery_address=delivery_address,
        requires_high_value_confirm=budget_eval.requires_high_value_confirm,
        high_value_confirmed=False,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(conf)
    db.commit()

    return OrderPreviewOut(
        confirmation_id=opaque_token,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_city=restaurant.city,
        items=[
            OrderPreviewItemOut(
                dish_id=d.id,
                dish_name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                allergens=list(d.allergens or []),
                unit_price=d.price,
                quantity=qty,
                line_total=line_total,
            )
            for d, qty, line_total in validated_items
        ],
        total_amount=total_amount,
        delivery_address=delivery_address,
        estimated_delivery_minutes=eta_minutes,
        eta_note=ETA_METHOD_NOTE,
        effective_budget=effective_budget,
        remaining_budget=budget_eval.remaining_budget,
        requires_high_value_confirm=budget_eval.requires_high_value_confirm,
        high_value_confirmed=False,
        validation_status="VALID",
        is_simulated=True,
        expires_at=expires_at,
        created_at=now,
    )


def authorize_high_value_service(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
    clock: Clock | None = None,
) -> HighValueAuthorizeOut:
    """Explicitly authorize a >₹2,000 preview confirmation as a separate step."""
    active_clock = clock or SystemClock()
    now = active_clock.now()
    token_hash = hash_confirmation_token(confirmation_id.strip())

    # Canonical lock order: Cart -> OrderConfirmation
    _ = get_or_create_cart_for_update(db, user.id)
    conf = get_confirmation_by_token_hash_for_update(db, token_hash)
    if conf is None or conf.user_id != user.id:
        raise CommerceError(
            code="CONFIRMATION_INVALID",
            message="Confirmation ID is invalid.",
            status_code=404,
        )
    if conf.consumed_at is not None:
        raise CommerceError(
            code="CONFIRMATION_ALREADY_USED",
            message="This confirmation has already been used.",
            status_code=409,
        )
    if conf.invalidated_at is not None:
        raise CommerceError(
            code="CONFIRMATION_INVALIDATED",
            message=f"Confirmation was invalidated ({conf.invalidation_reason}). Please preview again.",
            status_code=409,
        )
    if now > conf.expires_at:
        raise CommerceError(
            code="CONFIRMATION_EXPIRED",
            message="Confirmation has expired. Please preview your order again.",
            status_code=422,
        )

    conf.high_value_confirmed = True
    conf.high_value_authorized_at = now
    db.commit()

    return HighValueAuthorizeOut(
        confirmation_id=confirmation_id,
        total_amount=conf.total_amount,
        high_value_confirmed=True,
        authorized_at=now,
    )


def place_order_service(
    db: Session,
    user: User,
    *,
    confirmation_id: str | None,
    clock: Clock | None = None,
) -> OrderOut:
    """Atomically validate confirmation, cart, and guardrails, then place order."""
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            code="CONFIRMATION_REQUIRED",
            message="A valid confirmation_id from preview_order is required before placing an order.",
            status_code=422,
        )

    active_clock = clock or SystemClock()
    now = active_clock.now()
    token_hash = hash_confirmation_token(confirmation_id.strip())

    try:
        # Canonical lock order across all services: Cart -> OrderConfirmation -> Restaurant
        cart = get_or_create_cart_for_update(db, user.id)
        cart_items = get_cart_items(db, cart.id)

        conf = get_confirmation_by_token_hash_for_update(db, token_hash)
        if conf is None or conf.user_id != user.id:
            raise CommerceError(
                code="CONFIRMATION_INVALID",
                message="Confirmation ID is invalid or does not belong to your account.",
                status_code=404,
            )

        if conf.consumed_at is not None:
            existing_order = get_order_by_confirmation_id(db, conf.id)
            raise CommerceError(
                code="CONFIRMATION_ALREADY_USED",
                message="This confirmation ID has already been used to place an order.",
                status_code=409,
                details={"existing_order_id": str(existing_order.id) if existing_order else None},
            )

        if conf.invalidated_at is not None:
            raise CommerceError(
                code="CONFIRMATION_INVALIDATED",
                message=f"Confirmation was invalidated ({conf.invalidation_reason}). Please preview again.",
                status_code=409,
            )

        if now > conf.expires_at:
            raise CommerceError(
                code="CONFIRMATION_EXPIRED",
                message="Confirmation has expired. Please generate a new order preview.",
                status_code=422,
            )

        profile = get_profile_for_user(db, user.id)
        if profile is None:
            raise CommerceError(code="PROFILE_NOT_FOUND", message="User profile not found.", status_code=404)

        if not cart_items or not cart.restaurant_id:
            raise CommerceError(
                code="EMPTY_CART",
                message="Your cart is empty.",
                status_code=422,
            )

        if cart.version != conf.cart_version or cart.id != conf.cart_id:
            raise CommerceError(
                code="CART_CHANGED",
                message="Your cart changed after preview. Please preview your order again.",
                status_code=409,
            )

        restaurant = db.scalar(
            select(Restaurant).where(Restaurant.id == cart.restaurant_id).with_for_update()
        )
        if restaurant is None or restaurant.id != conf.restaurant_id:
            raise CommerceError(
                code="CART_CHANGED",
                message="Cart restaurant changed after preview.",
                status_code=409,
            )

        delivery_address, delivery_city, d_lat, d_lng = _resolve_delivery_location(db, user, profile)

        # 3. Revalidate all safety constraints & current DB prices
        validated_items, current_total, eta_minutes, effective_budget = _validate_cart_snapshot(
            db,
            user,
            profile,
            restaurant,
            cart_items,
            delivery_city,
            d_lat,
            d_lng,
            conf.effective_budget,
        )

        if current_total != conf.total_amount:
            raise CommerceError(
                code="PRICE_CHANGED",
                message=(
                    f"Order total changed from ₹{conf.total_amount} to ₹{current_total} since preview. "
                    "Please preview your order again."
                ),
                status_code=409,
                details={"preview_total": conf.total_amount, "current_total": current_total},
            )

        current_snapshot_hash = compute_cart_snapshot_hash(
            user_id=user.id,
            cart_id=cart.id,
            cart_version=cart.version,
            restaurant_id=restaurant.id,
            items=[(d.id, d.price, qty) for d, qty, _ in validated_items],
            total_amount=current_total,
            delivery_address=delivery_address,
            city=delivery_city,
            lat=d_lat,
            lng=d_lng,
            diet=profile.diet,
            allergens=list(profile.allergens or []),
            unsupported_allergens=list(profile.unsupported_allergens or []),
            effective_budget=conf.effective_budget,
        )
        if current_snapshot_hash != conf.cart_snapshot_hash:
            raise CommerceError(
                code="PROFILE_CHANGED",
                message="Your profile, address, or cart details changed after preview. Please preview again.",
                status_code=409,
            )

        # 4. Enforce high-value >₹2,000 explicit authorization
        if conf.requires_high_value_confirm and not conf.high_value_confirmed:
            raise CommerceError(
                code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                message=(
                    f"Order total ₹{current_total} exceeds ₹2,000 and requires explicit "
                    "additional high-value confirmation."
                ),
                status_code=422,
                details={"total_amount": current_total, "threshold": 2000},
            )

        # 5. Create Order + immutable OrderItem snapshots + initial PLACED event
        order = Order(
            id=uuid.uuid4(),
            user_id=user.id,
            restaurant_id=restaurant.id,
            confirmation_id=conf.id,
            status="PLACED",
            total_amount=current_total,
            eta_minutes=eta_minutes,
            delivery_address=delivery_address,
            created_at=now,
            updated_at=now,
        )
        db.add(order)
        db.flush()

        for dish, qty, _ in validated_items:
            db.add(
                OrderItem(
                    id=uuid.uuid4(),
                    order_id=order.id,
                    dish_id=dish.id,
                    dish_name_snapshot=dish.name,
                    unit_price=dish.price,
                    quantity=qty,
                )
            )

        db.add(
            OrderStatusEvent(
                id=uuid.uuid4(),
                order_id=order.id,
                status="PLACED",
                note="Simulated order placed after explicit confirmation.",
                created_at=now,
            )
        )

        # 6. Consume confirmation & finalize/clear cart
        conf.consumed_at = now
        for ci in cart_items:
            db.delete(ci)
        cart.restaurant_id = None
        cart.request_budget = None
        cart.version += 1
        cart.updated_at = now

        db.commit()
    except Exception:
        db.rollback()
        raise

    loaded = get_order_for_user(db, order.id, user.id)
    assert loaded is not None
    return _serialize_order(db, loaded)


def list_orders_service(
    db: Session,
    user: User,
    *,
    clock: Clock | None = None,
    durations: SimulatorDurations | None = None,
) -> list[OrderOut]:
    """List all orders belonging to the authenticated user with synced simulated statuses."""
    orders = list_orders_for_user(db, user.id)
    result: list[OrderOut] = []
    for o in orders:
        synced = sync_order_progress(db, o.id, clock=clock, durations=durations)
        if synced is not None:
            loaded = get_order_for_user(db, synced.id, user.id)
            if loaded is not None:
                result.append(_serialize_order(db, loaded))
    return result


def track_order_service(
    db: Session,
    user: User,
    *,
    order_id: uuid.UUID,
    clock: Clock | None = None,
    durations: SimulatorDurations | None = None,
) -> OrderOut:
    """Track an authenticated user's order and sync simulated milestones idempotently."""
    order = get_order_for_user(db, order_id, user.id)
    if order is None:
        raise CommerceError(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found.",
            status_code=404,
        )
    sync_order_progress(db, order.id, clock=clock, durations=durations)
    refreshed = get_order_for_user(db, order.id, user.id)
    assert refreshed is not None
    return _serialize_order(db, refreshed)


def cancel_order_service(
    db: Session,
    user: User,
    *,
    order_id: uuid.UUID,
    reason: str | None = None,
    clock: Clock | None = None,
    durations: SimulatorDurations | None = None,
) -> OrderOut:
    """Atomically cancel a user's order if it has not yet reached PREPARING."""
    active_clock = clock or SystemClock()

    try:
        order = db.scalar(
            select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update()
        )
        if order is None:
            raise CommerceError(
                code="ORDER_NOT_FOUND",
                message=f"Order '{order_id}' not found.",
                status_code=404,
            )

        if order.status == "CANCELLED":
            loaded = get_order_for_user(db, order.id, user.id)
            assert loaded is not None
            return _serialize_order(db, loaded)

        # Sync any due transitions first, then capture cancel timestamp strictly after
        sync_order_progress(db, order.id, clock=active_clock, durations=durations)
        db.refresh(order)
        now = active_clock.now()
        if order.updated_at and now < order.updated_at:
            now = order.updated_at

        if order.status not in CANCELLABLE_STATUSES:
            raise CommerceError(
                code="CANCELLATION_NOT_ALLOWED",
                message=(
                    f"Order cannot be cancelled once it is '{order.status}'. "
                    "Cancellation is only permitted during PLACED or ACCEPTED."
                ),
                status_code=409,
                details={"status": order.status, "cancellable_statuses": sorted(CANCELLABLE_STATUSES)},
            )

        validate_transition(order.status, "CANCELLED")
        order.status = "CANCELLED"
        order.cancelled_at = now
        order.cancellation_reason = reason.strip() if reason and reason.strip() else "Cancelled by customer"
        order.updated_at = now

        db.execute(
            pg_insert(OrderStatusEvent)
            .values(
                id=uuid.uuid4(),
                order_id=order.id,
                status="CANCELLED",
                note=order.cancellation_reason,
                created_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_order_status_events_order_status")
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    loaded = get_order_for_user(db, order.id, user.id)
    assert loaded is not None
    return _serialize_order(db, loaded)
