"""Typed Pydantic schemas for order preview, confirmation, placement, tracking, and cancellation."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class OrderPreviewRequest(BaseModel):
    address_id: uuid.UUID | None = None
    request_budget: int | None = Field(default=None, gt=0)


class OrderPreviewItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int


class OrderPreviewOut(BaseModel):
    confirmation_id: str
    cart_id: uuid.UUID
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    items: list[OrderPreviewItemOut]
    total_amount: int
    delivery_address: str
    estimated_delivery_minutes: int
    eta_note: str
    effective_budget: int | None
    remaining_budget: int | None
    requires_high_value_confirm: bool
    high_value_confirmed: bool
    validation_status: str
    is_simulated: bool = True
    expires_at: datetime
    created_at: datetime


class HighValueAuthorizeRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=256)


class HighValueAuthorizeOut(BaseModel):
    confirmation_id: str
    total_amount: int
    high_value_confirmed: bool
    authorized_at: datetime


class PlaceOrderRequest(BaseModel):
    confirmation_id: str | None = None


class OrderItemOut(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name_snapshot: str
    unit_price: int
    quantity: int
    line_total: int


class OrderStatusEventOut(BaseModel):
    id: uuid.UUID
    status: str
    note: str | None
    created_at: datetime


class OrderOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    confirmation_id: uuid.UUID
    status: str
    total_amount: int
    eta_minutes: int
    delivery_address: str
    can_cancel: bool
    is_simulated: bool = True
    cancelled_at: datetime | None
    cancellation_reason: str | None
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemOut]
    status_events: list[OrderStatusEventOut]


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)
