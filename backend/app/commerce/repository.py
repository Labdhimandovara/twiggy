"""SQLAlchemy repository helpers for restaurants, dishes, carts, and confirmations."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.database.models import Cart, CartItem, Dish, OrderConfirmation, Restaurant, UserProfile


def get_profile_for_user(db: Session, user_id: uuid.UUID) -> UserProfile | None:
    return db.get(UserProfile, user_id)


def get_restaurants_by_city(db: Session, city: str, *, only_open: bool = True) -> list[Restaurant]:
    stmt = select(Restaurant).where(Restaurant.city == city)
    if only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    return list(db.scalars(stmt.order_by(Restaurant.id.asc())).all())


def get_dishes_for_restaurants(db: Session, restaurant_ids: list[str]) -> list[Dish]:
    if not restaurant_ids:
        return []
    stmt = select(Dish).where(Dish.restaurant_id.in_(restaurant_ids)).order_by(Dish.id.asc())
    return list(db.scalars(stmt).all())


def get_restaurant_by_id(db: Session, restaurant_id: str) -> Restaurant | None:
    return db.get(Restaurant, restaurant_id)


def get_dishes_for_restaurant(db: Session, restaurant_id: str) -> list[Dish]:
    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id.asc())
    return list(db.scalars(stmt).all())


def get_dish_with_restaurant(db: Session, dish_id: str) -> tuple[Dish, Restaurant] | None:
    row = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Dish.id == dish_id)
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def get_or_create_cart_for_update(db: Session, user_id: uuid.UUID) -> Cart:
    """Fetch user's Cart with a row-level FOR UPDATE lock, creating race-freely if absent."""
    db.execute(
        pg_insert(Cart)
        .values(id=uuid.uuid4(), user_id=user_id, restaurant_id=None, version=1)
        .on_conflict_do_nothing(index_elements=["user_id"])
    )
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
    assert cart is not None
    return cart


def get_cart_with_items(db: Session, user_id: uuid.UUID) -> Cart | None:
    stmt = (
        select(Cart)
        .options(joinedload(Cart.items))
        .where(Cart.user_id == user_id)
    )
    return db.scalars(stmt).unique().first()


def get_cart_items(db: Session, cart_id: uuid.UUID) -> list[CartItem]:
    return list(
        db.scalars(select(CartItem).where(CartItem.cart_id == cart_id).order_by(CartItem.dish_id.asc())).all()
    )


def invalidate_unconsumed_confirmations(
    db: Session,
    user_id: uuid.UUID,
    *,
    reason: str = "cart_modified",
) -> None:
    """Preserve and mark unconsumed confirmations invalidated when cart or profile changes."""
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user_id,
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(
            invalidated_at=datetime.now(timezone.utc),
            invalidation_reason=reason,
        )
    )
