"""Registration of the eight exact Twiggy Genie MCP tools."""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from app.commerce.errors import CommerceError
from app.commerce.schemas import SortByDish, SortByRestaurant
from app.commerce.service import (
    add_to_cart_service,
    clear_cart_service,
    get_menu_service,
    remove_cart_item_service,
    search_restaurants_service,
    update_cart_item_service,
    view_cart_service,
)
from app.mcp.context import mcp_db_context
from app.mcp.errors import format_commerce_error, format_unexpected_error
from app.orders.service import (
    cancel_order_service,
    place_order_service,
    preview_order_service,
    track_order_service,
)


def _ok_result(payload: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload, default=str))],
        structuredContent=payload,
        isError=False,
    )


def register_twiggy_tools(mcp: FastMCP) -> None:
    """Register the exact 8 competition MCP tools on the FastMCP server."""

    @mcp.tool(
        name="search_restaurants",
        description=(
            "Search open restaurants in the user's city (or specified city) that have at least one "
            "eligible dish matching the user's authoritative dietary, allergen, price, spice, and ETA constraints."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def search_restaurants(
        city: str | None = Field(default=None, description="City name (defaults to user profile city)."),
        query: str | None = Field(default=None, max_length=100, description="Search query for restaurant, cuisine, or dish name."),
        cuisine: str | None = Field(default=None, max_length=64, description="Filter by cuisine."),
        category: str | None = Field(default=None, max_length=64, description="Filter by category (e.g. dessert, starter, beverage, bread, rice_biryani)."),
        diet: str | None = Field(default=None, description="Optional narrowing dietary filter (veg, jain, eggetarian, nonveg). Cannot weaken profile diet."),
        allergens: list[str] | None = Field(default=None, description="Additional allergens to exclude alongside profile allergens."),
        max_price: int | None = Field(default=None, gt=0, description="Maximum dish price in INR."),
        min_rating: float | None = Field(default=None, ge=0.0, le=5.0, description="Minimum restaurant rating."),
        min_spice: int | None = Field(default=None, ge=0, le=5, description="Minimum dish spice level (0-5)."),
        max_spice: int | None = Field(default=None, ge=0, le=5, description="Maximum dish spice level (0-5)."),
        max_eta: int | None = Field(default=None, gt=0, description="Maximum simulated delivery ETA in minutes."),
        sort_by: SortByRestaurant = Field(default="relevance", description="Sort order: relevance, rating, eta, or price_low."),
        limit: int = Field(default=20, ge=1, le=50, description="Page size (1-50)."),
        offset: int = Field(default=0, ge=0, description="Pagination offset."),
    ) -> CallToolResult:
        try:
            with mcp_db_context() as (db, user):
                res = search_restaurants_service(
                    db,
                    user,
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
                return _ok_result(res.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="get_menu",
        description="Retrieve a restaurant's menu filtered deterministically by the user's dietary and allergen rules.",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def get_menu(
        restaurant_id: str = Field(min_length=1, max_length=16, description="Restaurant ID (e.g. R001)."),
        category: str | None = Field(default=None, max_length=64, description="Optional category filter (e.g. dessert, starter, beverage)."),
        query: str | None = Field(default=None, max_length=100, description="Search dish names."),
        diet: str | None = Field(default=None, description="Optional narrowing dietary filter."),
        allergens: list[str] | None = Field(default=None, description="Additional allergens to exclude."),
        min_price: int | None = Field(default=None, gt=0, description="Minimum dish price in INR."),
        max_price: int | None = Field(default=None, gt=0, description="Maximum dish price in INR."),
        min_spice: int | None = Field(default=None, ge=0, le=5, description="Minimum spice level (0-5)."),
        max_spice: int | None = Field(default=None, ge=0, le=5, description="Maximum spice level (0-5)."),
        min_rating: float | None = Field(default=None, ge=0.0, le=5.0, description="Minimum dish rating."),
        sort_by: SortByDish = Field(default="relevance", description="Sort order: relevance, rating, price_low, price_high, prep_time."),
        limit: int = Field(default=50, ge=1, le=100, description="Page size (1-100)."),
        offset: int = Field(default=0, ge=0, description="Pagination offset."),
    ) -> CallToolResult:
        try:
            with mcp_db_context() as (db, user):
                res = get_menu_service(
                    db,
                    user,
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
                return _ok_result(res.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="add_to_cart",
        description=(
            "Validate and add a dish to the authenticated user's cart (or update/remove/clear via action). "
            "Enforces restaurant availability, diet, allergens, single-restaurant cart, and budget."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def add_to_cart(
        dish_id: str = Field(default="", max_length=16, description="Dish ID (e.g. D0001)."),
        quantity: int = Field(default=1, description="Positive integer quantity (1-50)."),
        request_budget: int | None = Field(default=None, gt=0, description="Optional stricter request budget in INR."),
        action: Literal["add", "set", "remove", "clear"] = Field(
            default="add",
            description="Cart mutation action: 'add' (default), 'set' (exact quantity), 'remove' (dish), or 'clear' (empty cart).",
        ),
    ) -> CallToolResult:
        try:
            with mcp_db_context() as (db, user):
                if action == "clear":
                    cart = clear_cart_service(db, user)
                elif action == "remove":
                    cart = remove_cart_item_service(db, user, dish_id=dish_id)
                elif action == "set":
                    cart = update_cart_item_service(
                        db, user, dish_id=dish_id, quantity=quantity, request_budget=request_budget
                    )
                else:
                    cart = add_to_cart_service(
                        db, user, dish_id=dish_id, quantity=quantity, request_budget=request_budget
                    )
                return _ok_result(cart.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="view_cart",
        description="Return the authenticated user's cart with exact totals, remaining budget, ETA, and compatibility warnings.",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def view_cart() -> CallToolResult:
        try:
            with mcp_db_context() as (db, user):
                cart = view_cart_service(db, user)
                return _ok_result(cart.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="preview_order",
        description=(
            "Validate the cart and generate a single-use, expiring confirmation_id and order summary. "
            "IMPORTANT: Never place an order during preview. Always display the summary (items, total, "
            "delivery address, ETA) to the user and wait for explicit approval before calling place_order."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def preview_order(
        address_id: str | None = Field(default=None, description="Optional saved address UUID."),
        request_budget: int | None = Field(default=None, gt=0, description="Optional stricter request budget in INR."),
    ) -> CallToolResult:
        try:
            parsed_addr = uuid.UUID(address_id) if address_id else None
        except ValueError:
            return format_commerce_error(
                CommerceError(code="ADDRESS_REQUIRED", message="Invalid address_id UUID format.", status_code=422)
            )
        try:
            with mcp_db_context() as (db, user):
                preview = preview_order_service(
                    db, user, address_id=parsed_addr, request_budget=request_budget
                )
                return _ok_result(preview.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="place_order",
        description=(
            "Atomically place a simulated order using a valid confirmation_id obtained from preview_order "
            "after explicit customer approval. Orders exceeding ₹2,000 require prior interactive browser "
            "high-value authorization."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def place_order(
        confirmation_id: str = Field(min_length=1, max_length=256, description="Opaque confirmation_id from preview_order."),
    ) -> CallToolResult:
        try:
            with mcp_db_context() as (db, user):
                order = place_order_service(db, user, confirmation_id=confirmation_id)
                return _ok_result(order.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="track_order",
        description="Track an order's current simulated status, milestone timeline, ETA, and cancellation eligibility.",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def track_order(
        order_id: str = Field(min_length=1, max_length=64, description="Order UUID."),
    ) -> CallToolResult:
        try:
            parsed_id = uuid.UUID(order_id)
        except ValueError:
            return format_commerce_error(
                CommerceError(code="ORDER_NOT_FOUND", message="Invalid order_id UUID format.", status_code=422)
            )
        try:
            with mcp_db_context() as (db, user):
                order = track_order_service(db, user, order_id=parsed_id)
                return _ok_result(order.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()

    @mcp.tool(
        name="cancel_order",
        description="Cancel a simulated order if it is still in PLACED or ACCEPTED status.",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def cancel_order(
        order_id: str = Field(min_length=1, max_length=64, description="Order UUID."),
        reason: str | None = Field(default=None, max_length=300, description="Optional cancellation reason."),
    ) -> CallToolResult:
        try:
            parsed_id = uuid.UUID(order_id)
        except ValueError:
            return format_commerce_error(
                CommerceError(code="ORDER_NOT_FOUND", message="Invalid order_id UUID format.", status_code=422)
            )
        try:
            with mcp_db_context() as (db, user):
                order = cancel_order_service(db, user, order_id=parsed_id, reason=reason)
                return _ok_result(order.model_dump(mode="json"))
        except CommerceError as exc:
            return format_commerce_error(exc)
        except Exception:
            return format_unexpected_error()
