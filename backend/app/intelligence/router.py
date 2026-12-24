"""FastAPI router for Phase 7 intelligence endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.agent.idempotency import claim_operation, complete_operation, fail_operation
from app.auth.security import get_current_user
from app.commerce.schemas import CartOut
from app.commerce.service import add_combo_to_cart_service
from app.database.models import User
from app.database.session import get_db
from app.intelligence.alternatives import find_safe_alternatives
from app.intelligence.combo_optimizer import optimize_meal_combos
from app.intelligence.context_service import get_contextual_recommendations
from app.intelligence.group_planner import plan_group_meal
from app.intelligence.memory_service import (
    add_favorite,
    get_food_memory_summary,
    preview_reorder,
    remove_favorite,
    update_food_preferences,
)
from app.intelligence.schemas import (
    AddComboToCartRequest,
    AlternativeRequest,
    AlternativeResponse,
    ComboRequest,
    ComboResponse,
    ContextRecommendationResponse,
    FavoriteItemOut,
    FavoriteToggleRequest,
    FoodMemoryResponse,
    FoodPreferenceOut,
    GroupPlanRequest,
    GroupPlanResponse,
    ReorderPreviewResponse,
)

intelligence_router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


@intelligence_router.post("/combos", response_model=ComboResponse)
def optimize_combos_endpoint(
    payload: ComboRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComboResponse:
    return optimize_meal_combos(db, current_user, payload)


@intelligence_router.post("/combos/add", response_model=CartOut)
def add_combo_endpoint(
    payload: AddComboToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    op_key = (payload.client_request_id or "").strip()
    if op_key:
        claim_state, cached_resp = claim_operation(
            db,
            user_id=current_user.id,
            operation_type="add_combo",
            operation_key=op_key,
            request_payload=payload.model_dump(mode="json"),
        )
        if claim_state == "COMPLETED" and isinstance(cached_resp, dict):
            return CartOut.model_validate(cached_resp)
        if claim_state == "IN_PROGRESS":
            raise HTTPException(
                status_code=409,
                detail={"code": "OPERATION_IN_PROGRESS", "message": "Combo addition is already in progress."},
            )
        if claim_state == "CONFLICT":
            raise HTTPException(
                status_code=409,
                detail={"code": "IDEMPOTENCY_CONFLICT", "message": "Duplicate request key with different items."},
            )

    try:
        cart = add_combo_to_cart_service(
            db,
            current_user,
            items=[(it.dish_id, it.quantity) for it in payload.items],
            replace_cart=payload.replace_cart,
            request_budget=payload.request_budget,
        )
        if op_key:
            complete_operation(
                db,
                user_id=current_user.id,
                operation_type="add_combo",
                operation_key=op_key,
                response_json=cart.model_dump(mode="json"),
            )
        return cart
    except Exception:
        if op_key:
            fail_operation(
                db,
                user_id=current_user.id,
                operation_type="add_combo",
                operation_key=op_key,
            )
        raise


@intelligence_router.post("/group-plan", response_model=GroupPlanResponse)
def group_plan_endpoint(
    payload: GroupPlanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupPlanResponse:
    return plan_group_meal(db, current_user, payload)


@intelligence_router.post("/alternatives", response_model=AlternativeResponse)
def alternatives_endpoint(
    payload: AlternativeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlternativeResponse:
    return find_safe_alternatives(db, current_user, payload)


@intelligence_router.get("/memory", response_model=FoodMemoryResponse)
def get_memory_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FoodMemoryResponse:
    return get_food_memory_summary(db, current_user)


@intelligence_router.put("/memory/preferences", response_model=FoodPreferenceOut)
def update_preferences_endpoint(
    payload: FoodPreferenceOut,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FoodPreferenceOut:
    return update_food_preferences(db, current_user.id, payload)


@intelligence_router.post("/memory/favorites", response_model=list[FavoriteItemOut])
def add_favorite_endpoint(
    payload: FavoriteToggleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FavoriteItemOut]:
    return add_favorite(db, current_user.id, payload)


@intelligence_router.delete("/memory/favorites/{item_type}/{item_id}", response_model=list[FavoriteItemOut])
def remove_favorite_endpoint(
    item_type: str,
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FavoriteItemOut]:
    if item_type not in {"dish", "restaurant"}:
        raise HTTPException(status_code=422, detail="item_type must be 'dish' or 'restaurant'")
    return remove_favorite(db, current_user.id, item_type, item_id)


@intelligence_router.post("/memory/reorder/{order_id}/preview", response_model=ReorderPreviewResponse)
def preview_reorder_endpoint(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReorderPreviewResponse:
    return preview_reorder(db, current_user, order_id)


@intelligence_router.get("/context", response_model=ContextRecommendationResponse)
def context_recommendations_endpoint(
    city: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ContextRecommendationResponse:
    return get_contextual_recommendations(db, current_user, city_override=city)
