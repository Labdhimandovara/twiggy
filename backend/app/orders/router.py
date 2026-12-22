"""Authenticated REST endpoints for order preview, confirmation, placement, tracking, and cancellation."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.security import get_current_human_user, get_current_user
from app.database.models import User
from app.database.session import get_db
from app.orders.schemas import (
    CancelOrderRequest,
    HighValueAuthorizeOut,
    HighValueAuthorizeRequest,
    OrderOut,
    OrderPreviewOut,
    OrderPreviewRequest,
    PlaceOrderRequest,
)
from app.orders.service import (
    authorize_high_value_service,
    cancel_order_service,
    list_orders_service,
    place_order_service,
    preview_order_service,
    track_order_service,
)

orders_router = APIRouter(prefix="/api/orders", tags=["orders"])


@orders_router.post("/preview", response_model=OrderPreviewOut)
def preview_order(
    payload: OrderPreviewRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewOut:
    """Validate cart and generate a single-use, expiring confirmation preview."""
    req = payload or OrderPreviewRequest()
    return preview_order_service(
        db,
        current_user,
        address_id=req.address_id,
        request_budget=req.request_budget,
    )


@orders_router.post("/authorize-high-value", response_model=HighValueAuthorizeOut)
def authorize_high_value(
    payload: HighValueAuthorizeRequest,
    current_user: User = Depends(get_current_human_user),
    db: Session = Depends(get_db),
) -> HighValueAuthorizeOut:
    """Explicitly authorize an order preview >₹2,000 (interactive human browser session only)."""
    return authorize_high_value_service(
        db,
        current_user,
        confirmation_id=payload.confirmation_id,
    )


@orders_router.post("/place", response_model=OrderOut, status_code=201)
def place_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Atomically place a simulated order using a valid confirmation_id."""
    return place_order_service(
        db,
        current_user,
        confirmation_id=payload.confirmation_id,
    )


@orders_router.get("", response_model=list[OrderOut])
def list_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    """List all orders belonging to the authenticated user."""
    return list_orders_service(db, current_user)


@orders_router.get("/{order_id}", response_model=OrderOut)
def track_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Track an order and advance simulated delivery milestones."""
    return track_order_service(db, current_user, order_id=order_id)


@orders_router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: uuid.UUID,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Cancel an order if it has not yet entered PREPARING."""
    req = payload or CancelOrderRequest()
    return cancel_order_service(db, current_user, order_id=order_id, reason=req.reason)
