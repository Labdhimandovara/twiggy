"""Authenticated REST endpoints for restaurant discovery, menus, and carts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.security import get_current_user
from app.commerce.schemas import (
    CartAddRequest,
    CartItemUpdateRequest,
    CartOut,
    MenuResponse,
    RestaurantSearchResponse,
    SortByDish,
    SortByRestaurant,
)
from app.commerce.service import (
    add_to_cart_service,
    clear_cart_service,
    get_menu_service,
    remove_cart_item_service,
    search_restaurants_service,
    update_cart_item_service,
    view_cart_service,
)
from app.database.models import User
from app.database.session import get_db

commerce_router = APIRouter(prefix="/api", tags=["commerce"])


@commerce_router.get("/restaurants", response_model=RestaurantSearchResponse)
def search_restaurants(
    city: str | None = Query(default=None),
    query: str | None = Query(default=None, max_length=100),
    cuisine: str | None = Query(default=None, max_length=64),
    category: str | None = Query(default=None, max_length=64),
    diet: str | None = Query(default=None),
    allergens: list[str] | None = Query(default=None),
    max_price: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    sort_by: SortByRestaurant = Query(default="relevance"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantSearchResponse:
    """Discover open restaurants with eligible dishes matching user constraints."""
    return search_restaurants_service(
        db,
        current_user,
        city=city,
        query=query,
        cuisine=cuisine,
        category=category,
        diet=diet,
        allergens=allergens,
        max_price=max_price,
        min_rating=min_rating,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )


@commerce_router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
def get_restaurant_menu(
    restaurant_id: str,
    category: str | None = Query(default=None, max_length=64),
    query: str | None = Query(default=None, max_length=100),
    diet: str | None = Query(default=None),
    allergens: list[str] | None = Query(default=None),
    min_price: int | None = Query(default=None, gt=0),
    max_price: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    sort_by: SortByDish = Query(default="relevance"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MenuResponse:
    """Retrieve a restaurant's menu filtered by deterministic dietary and allergen rules."""
    return get_menu_service(
        db,
        current_user,
        restaurant_id,
        category=category,
        query=query,
        diet=diet,
        allergens=allergens,
        min_price=min_price,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        min_rating=min_rating,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )


@commerce_router.get("/cart", response_model=CartOut)
def view_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Return the authenticated user's cart."""
    return view_cart_service(db, current_user)


@commerce_router.post("/cart/items", response_model=CartOut)
def add_to_cart(
    payload: CartAddRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Add a dish to the authenticated user's cart after guardrail validation."""
    return add_to_cart_service(
        db,
        current_user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        request_budget=payload.request_budget,
    )


@commerce_router.put("/cart/items/{dish_id}", response_model=CartOut)
def update_cart_item(
    dish_id: str,
    payload: CartItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Update quantity for a dish in the authenticated user's cart."""
    return update_cart_item_service(
        db,
        current_user,
        dish_id=dish_id,
        quantity=payload.quantity,
        request_budget=payload.request_budget,
    )


@commerce_router.delete("/cart/items/{dish_id}", response_model=CartOut)
def remove_cart_item(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Remove a dish from the authenticated user's cart."""
    return remove_cart_item_service(db, current_user, dish_id=dish_id)


@commerce_router.delete("/cart", response_model=CartOut)
def clear_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Clear all items from the authenticated user's cart."""
    return clear_cart_service(db, current_user)
