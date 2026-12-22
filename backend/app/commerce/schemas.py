"""Typed Pydantic schemas for commerce discovery, menus, and carts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DishPreviewOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class RestaurantSearchItemOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    price_band: int
    distance_km: float
    estimated_delivery_minutes: int
    min_dish_price: int
    max_dish_price: int
    matching_dish_count: int
    score: float
    sample_dishes: list[DishPreviewOut]


class RestaurantSearchResponse(BaseModel):
    city: str
    effective_diet: str
    excluded_allergens: list[str]
    used_city_centre_fallback: bool
    eta_note: str
    allergen_disclaimer: str
    total: int
    limit: int
    offset: int
    restaurants: list[RestaurantSearchItemOut]


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    category: str
    category_source: str = "restaurant_cuisine"
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    is_available: bool
    eta_minutes: int


class MenuResponse(BaseModel):
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    distance_km: float
    eta_note: str
    allergen_disclaimer: str
    effective_diet: str
    excluded_allergens: list[str]
    total: int
    limit: int
    offset: int
    dishes: list[DishOut]


class CartAddRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1)
    request_budget: int | None = Field(default=None, gt=0)


class CartItemUpdateRequest(BaseModel):
    quantity: int
    request_budget: int | None = Field(default=None, gt=0)


class CartItemOut(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int
    prep_minutes: int


class CartOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    availability_warning: str | None
    compatibility_errors: list[dict[str, object]] = Field(default_factory=list)
    version: int
    items: list[CartItemOut]
    total_items: int
    total_amount: int
    budget_limit: int | None
    request_budget: int | None = None
    remaining_budget: int | None
    requires_high_value_confirm: bool
    estimated_delivery_minutes: int | None
    eta_note: str
    updated_at: datetime


SortByRestaurant = Literal["relevance", "rating", "eta", "price_low"]
SortByDish = Literal["relevance", "rating", "price_low", "price_high", "prep_time"]
