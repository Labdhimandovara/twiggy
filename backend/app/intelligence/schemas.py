"""Pydantic schemas for Phase 7 intelligence features."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ComboItemOut(BaseModel):
    dish_id: str
    dish_name: str
    category: str
    category_source: str
    quantity: int = Field(ge=1)
    unit_price: int = Field(ge=0)
    line_total: int = Field(ge=0)
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int


class ComboOption(BaseModel):
    label: Literal["Best overall", "Best value", "Fastest delivery"]
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    restaurant_rating: float
    eta_minutes: int
    eta_note: str
    total_price: int
    budget_limit: int | None = None
    remaining_budget: int | None = None
    items: list[ComboItemOut]
    explanation: str
    variety_categories: list[str]
    diet_compatible: bool = True
    allergen_safe: bool = True


class SafeAlternativeSuggestion(BaseModel):
    reason: str
    restaurant_id: str
    restaurant_name: str
    dish_id: str | None = None
    dish_name: str | None = None
    price: int | None = None
    eta_minutes: int | None = None
    explanation: str


class ComboRequest(BaseModel):
    query: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=64)
    budget: int | None = Field(default=None, gt=0, le=50000)
    max_eta: int | None = Field(default=None, gt=0, le=180)
    diet: str | None = Field(default=None, max_length=32)
    allergens: list[str] = Field(default_factory=list)
    cuisine: str | None = Field(default=None, max_length=64)
    spice_level: int | None = Field(default=None, ge=0, le=5)
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    required_categories: list[str] = Field(default_factory=list)
    servings: int = Field(default=1, ge=1, le=12)
    restaurant_id: str | None = Field(default=None, max_length=16)


class ComboResponse(BaseModel):
    feasible: bool
    city: str
    effective_diet: str
    excluded_allergens: list[str]
    budget_limit: int | None = None
    max_eta: int | None = None
    options: list[ComboOption] = Field(default_factory=list)
    limiting_constraints: list[str] = Field(default_factory=list)
    impossible_reason: str | None = None
    safe_alternatives: list[SafeAlternativeSuggestion] = Field(default_factory=list)
    allergen_disclaimer: str


class ComboAddItemIn(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(ge=1, le=20)


class AddComboToCartRequest(BaseModel):
    items: list[ComboAddItemIn] = Field(min_length=1, max_length=25)
    replace_cart: bool = False
    request_budget: int | None = Field(default=None, gt=0, le=50000)
    client_request_id: str | None = Field(default=None, max_length=160)


class GroupMemberSpec(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    diet: str | None = Field(default=None, max_length=32)
    allergens: list[str] = Field(default_factory=list)
    spice_preference: int | None = Field(default=None, ge=0, le=5)
    per_person_budget: int | None = Field(default=None, gt=0, le=20000)
    preferred_category: str | None = Field(default=None, max_length=40)


class GroupPlanRequest(BaseModel):
    people_count: int = Field(default=2, ge=1, le=12)
    members: list[GroupMemberSpec] = Field(default_factory=list)
    total_budget: int | None = Field(default=None, gt=0, le=50000)
    city: str | None = Field(default=None, max_length=64)
    cuisine: str | None = Field(default=None, max_length=64)
    spice_preference: int | None = Field(default=None, ge=0, le=5)
    max_eta: int | None = Field(default=None, gt=0, le=180)
    include_shared_items: bool = True
    restaurant_id: str | None = Field(default=None, max_length=16)
    natural_query: str | None = Field(default=None, max_length=400)


class GroupMemberSelection(BaseModel):
    member_name: str
    effective_diet: str
    excluded_allergens: list[str]
    items: list[ComboItemOut]
    member_total: int


class GroupPlanOption(BaseModel):
    label: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    restaurant_rating: float
    eta_minutes: int
    eta_note: str
    member_selections: list[GroupMemberSelection]
    shared_items: list[ComboItemOut]
    all_items: list[ComboAddItemIn]
    total_price: int
    budget_limit: int | None = None
    remaining_budget: int | None = None
    group_excluded_allergens: list[str]
    compatibility_note: str
    cross_contamination_note: str


class GroupPlanResponse(BaseModel):
    feasible: bool
    city: str
    people_count: int
    account_diet: str
    group_excluded_allergens: list[str]
    budget_limit: int | None = None
    plans: list[GroupPlanOption] = Field(default_factory=list)
    limiting_constraints: list[str] = Field(default_factory=list)
    impossible_reason: str | None = None
    safe_alternatives: list[SafeAlternativeSuggestion] = Field(default_factory=list)


class AlternativeRequest(BaseModel):
    reason: Literal[
        "restaurant_closed",
        "dish_unavailable",
        "budget_exceeded",
        "diet_conflict",
        "allergen_conflict",
        "eta_exceeded",
    ]
    dish_id: str | None = Field(default=None, max_length=16)
    restaurant_id: str | None = Field(default=None, max_length=16)
    max_budget: int | None = Field(default=None, gt=0, le=50000)
    max_eta: int | None = Field(default=None, gt=0, le=180)
    query: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=5, ge=1, le=10)


class AlternativeItemOut(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int
    suitability_reason: str


class AlternativeResponse(BaseModel):
    reason: str
    respects_cart_restaurant: bool
    cart_restaurant_id: str | None = None
    alternatives: list[AlternativeItemOut]
    message: str


class FavoriteItemOut(BaseModel):
    id: UUID
    item_type: Literal["dish", "restaurant"]
    item_id: str
    name: str
    subtitle: str | None = None
    price: int | None = None
    veg_type: str | None = None
    jain_friendly: bool | None = None
    rating: float | None = None
    is_open: bool | None = None
    created_at: datetime


class FavoriteToggleRequest(BaseModel):
    item_type: Literal["dish", "restaurant"]
    item_id: str = Field(min_length=1, max_length=16)

    @field_validator("item_id")
    @classmethod
    def _strip_id(cls, v: str) -> str:
        return v.strip()


class FoodPreferenceOut(BaseModel):
    favorite_cuisines: list[str] = Field(default_factory=list)
    preferred_spice_level: int | None = Field(default=None, ge=0, le=5)
    recent_preferences: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=300)


class FoodMemoryResponse(BaseModel):
    preferences: FoodPreferenceOut
    favorites: list[FavoriteItemOut]
    recent_orders: list[dict[str, Any]]
    personalized_dishes: list[AlternativeItemOut]


class ReorderValidationItem(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    old_unit_price: int
    current_unit_price: int | None = None
    compatible: bool
    issue: str | None = None


class ReorderPreviewResponse(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_open: bool
    can_add_all: bool
    old_total: int
    current_total: int
    price_changed: bool
    items: list[ReorderValidationItem]
    blocking_reasons: list[str] = Field(default_factory=list)


class ContextRecommendationResponse(BaseModel):
    city: str
    local_time_iso: str
    meal_slot: Literal["breakfast", "lunch", "evening_snack", "dinner"]
    meal_slot_label: str
    weather_available: bool
    weather_summary: str | None = None
    temperature_c: float | None = None
    weather_source: str | None = None
    context_note: str
    suggested_prompts: list[str]
    recommendations: list[AlternativeItemOut]
