"""Centralized guardrail orchestrator for cart and order pre-validation."""

from __future__ import annotations

from app.database.models import Dish, Restaurant, UserProfile
from app.guardrails.allergens import validate_dish_allergens
from app.guardrails.availability import validate_restaurant_open
from app.guardrails.budget import BudgetEvaluation, evaluate_budget, validate_quantity
from app.guardrails.dietary import validate_dish_diet


def validate_dish_for_user(
    profile: UserProfile,
    restaurant: Restaurant,
    dish: Dish,
    *,
    quantity: int = 1,
    projected_cart_total: int | None = None,
    request_diet: str | None = None,
    request_allergens: list[str] | None = None,
    request_budget: int | None = None,
) -> BudgetEvaluation:
    """Run all deterministic safety checks before mutating a user's cart."""
    validate_quantity(quantity)
    validate_restaurant_open(restaurant.id, restaurant.name, restaurant.is_open)
    validate_dish_diet(
        profile.diet,
        dish.veg_type,
        dish.jain_friendly,
        dish_id=dish.id,
        dish_name=dish.name,
        request_diet=request_diet,
    )
    validate_dish_allergens(
        list(profile.allergens or []),
        list(profile.unsupported_allergens or []),
        list(dish.allergens or []),
        dish_id=dish.id,
        dish_name=dish.name,
        request_exclusions=request_allergens,
    )
    total_to_check = projected_cart_total if projected_cart_total is not None else dish.price * quantity
    return evaluate_budget(
        total_to_check,
        profile.default_budget,
        request_budget=request_budget,
        enforce=True,
    )
