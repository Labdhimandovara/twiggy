"""SQLAlchemy repository helpers for orders and order confirmations."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.models import Address, Order, OrderConfirmation, OrderStatusEvent


def get_confirmation_by_token_hash_for_update(
    db: Session, token_hash: str
) -> OrderConfirmation | None:
    stmt = (
        select(OrderConfirmation)
        .where(OrderConfirmation.token_hash == token_hash)
        .with_for_update()
    )
    return db.scalar(stmt)


def get_order_by_confirmation_id(db: Session, confirmation_id: uuid.UUID) -> Order | None:
    return db.scalar(select(Order).where(Order.confirmation_id == confirmation_id))


def get_user_addresses(db: Session, user_id: uuid.UUID) -> list[Address]:
    return list(
        db.scalars(
            select(Address).where(Address.user_id == user_id).order_by(Address.created_at.asc())
        ).all()
    )


def get_order_for_user(
    db: Session, order_id: uuid.UUID, user_id: uuid.UUID
) -> Order | None:
    stmt = (
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.status_events))
        .where(Order.id == order_id, Order.user_id == user_id)
    )
    return db.scalars(stmt).unique().first()


def list_orders_for_user(db: Session, user_id: uuid.UUID) -> list[Order]:
    stmt = (
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.status_events))
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    )
    return list(db.scalars(stmt).unique().all())


def get_order_status_events(db: Session, order_id: uuid.UUID) -> list[OrderStatusEvent]:
    return list(
        db.scalars(
            select(OrderStatusEvent)
            .where(OrderStatusEvent.order_id == order_id)
            .order_by(OrderStatusEvent.created_at.asc())
        ).all()
    )
