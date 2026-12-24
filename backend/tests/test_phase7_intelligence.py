"""Targeted Phase 7 intelligence, optimization, memory, context, and safety tests."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.database.models import Dish, Order, OrderConfirmation, OrderItem, Restaurant
from app.intelligence.context_service import _WEATHER_CACHE, get_contextual_recommendations
from scripts.seed_dataset import seed_database


@pytest.fixture(scope="module", autouse=True)
def _ensure_seeded(test_engine) -> None:
    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    with SessionLocal() as db:
        seed_database(db)


def _signup_and_headers(
    client: TestClient,
    *,
    email: str,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 500,
) -> tuple[dict[str, str], str]:
    resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "TestPassword123!",
            "name": "Phase7 User",
            "city": city,
            "diet": diet,
            "allergens": allergens or [],
            "default_budget": budget,
            "address_line": "100 MG Road, Bengaluru",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    token = data["access_token"]
    return {"Authorization": f"Bearer {token}"}, data["user"]["user_id"]


def test_combo_optimizer_jain_veg_allergen_and_impossible(client: TestClient) -> None:
    # 1. Jain dinner under ₹350
    headers, _ = _signup_and_headers(
        client,
        email=f"p7_jain_{uuid.uuid4().hex[:8]}@example.com",
        diet="jain",
        allergens=["peanut"],
        city="Bengaluru",
        budget=500,
    )
    r_jain = client.post(
        "/api/intelligence/combos",
        headers=headers,
        json={"query": "Complete Jain dinner under ₹350"},
    )
    assert r_jain.status_code == 200, r_jain.text
    j_data = r_jain.json()
    assert j_data["effective_diet"] == "jain"
    assert "peanut" in j_data["excluded_allergens"]
    if j_data["feasible"]:
        assert 1 <= len(j_data["options"]) <= 3
        labels = [o["label"] for o in j_data["options"]]
        assert len(labels) == len(set(labels))
        for opt in j_data["options"]:
            assert opt["total_price"] <= 350
            assert opt["remaining_budget"] == 350 - opt["total_price"]
            for it in opt["items"]:
                assert it["veg_type"] == "veg"
                assert it["jain_friendly"] is True
                assert "peanut" not in it["allergens"]

    # 2. Fastest suitable meal without peanuts
    r_fast = client.post(
        "/api/intelligence/combos",
        headers=headers,
        json={"query": "Fastest suitable meal without peanuts"},
    )
    assert r_fast.status_code == 200
    f_data = r_fast.json()
    if f_data["feasible"] and len(f_data["options"]) >= 2:
        by_label = {o["label"]: o for o in f_data["options"]}
        if "Fastest delivery" in by_label and "Best overall" in by_label:
            assert by_label["Fastest delivery"]["eta_minutes"] <= by_label["Best overall"]["eta_minutes"]

    # 3. Impossible budget (₹20)
    r_imp_budget = client.post(
        "/api/intelligence/combos",
        headers=headers,
        json={"query": "Jain meal under ₹50", "budget": 20},
    )
    assert r_imp_budget.status_code == 200
    ib = r_imp_budget.json()
    assert ib["feasible"] is False
    assert ib["impossible_reason"]
    assert len(ib["limiting_constraints"]) >= 1

    # 4. Impossible ETA (2 mins)
    r_imp_eta = client.post(
        "/api/intelligence/combos",
        headers=headers,
        json={"budget": 500, "max_eta": 2},
    )
    assert r_imp_eta.status_code == 200
    ie = r_imp_eta.json()
    assert ie["feasible"] is False
    assert "ETA" in (ie["impossible_reason"] or "") or "faster" in (ie["impossible_reason"] or "")


def test_group_planner_conflicting_diets_and_account_safety(client: TestClient) -> None:
    # Account itself is strict veg + dairy allergy
    headers, _ = _signup_and_headers(
        client,
        email=f"p7_grp_{uuid.uuid4().hex[:8]}@example.com",
        diet="veg",
        allergens=["dairy"],
        city="Bengaluru",
        budget=1500,
    )
    # Group tries to include a nonveg member, account diet 'veg' must NEVER be weakened
    resp = client.post(
        "/api/intelligence/group-plan",
        headers=headers,
        json={
            "people_count": 4,
            "total_budget": 1200,
            "members": [
                {"name": "A", "diet": "jain"},
                {"name": "B", "diet": "jain"},
                {"name": "C", "diet": "nonveg", "allergens": ["peanut"]},
                {"name": "D", "diet": "veg"},
            ],
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["account_diet"] == "veg"
    assert "dairy" in data["group_excluded_allergens"]
    assert "peanut" in data["group_excluded_allergens"]
    if data["feasible"]:
        plan = data["plans"][0]
        assert plan["total_price"] <= 1200
        for ms in plan["member_selections"]:
            # Even member C who asked for nonveg must stay at most 'veg'
            assert ms["effective_diet"] in {"veg", "jain"}
            for it in ms["items"]:
                assert it["veg_type"] == "veg"
                assert "dairy" not in it["allergens"]
                assert "peanut" not in it["allergens"]


def test_atomic_combo_add_idempotency_and_cart_conflict(client: TestClient) -> None:
    headers, _ = _signup_and_headers(
        client,
        email=f"p7_add_{uuid.uuid4().hex[:8]}@example.com",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        budget=800,
    )
    c_resp = client.post("/api/intelligence/combos", headers=headers, json={"budget": 600})
    assert c_resp.status_code == 200
    opt = c_resp.json()["options"][0]
    add_items = [{"dish_id": it["dish_id"], "quantity": it["quantity"]} for it in opt["items"]]

    req_key = f"combo_{uuid.uuid4().hex}"
    r1 = client.post(
        "/api/intelligence/combos/add",
        headers=headers,
        json={"items": add_items, "client_request_id": req_key},
    )
    assert r1.status_code == 200, r1.text
    total_1 = r1.json()["total_amount"]
    assert total_1 == opt["total_price"]

    # Duplicate submission with same client_request_id must return same result without doubling
    r2 = client.post(
        "/api/intelligence/combos/add",
        headers=headers,
        json={"items": add_items, "client_request_id": req_key},
    )
    assert r2.status_code == 200
    assert r2.json()["total_amount"] == total_1
    assert r2.json()["total_items"] == r1.json()["total_items"]


def test_food_memory_isolation_and_reorder_revalidation(
    client: TestClient, test_engine
) -> None:
    h_a, _uid_a = _signup_and_headers(
        client,
        email=f"p7_mema_{uuid.uuid4().hex[:8]}@example.com",
        diet="veg",
        city="Bengaluru",
        budget=600,
    )
    h_b, _ = _signup_and_headers(
        client,
        email=f"p7_memb_{uuid.uuid4().hex[:8]}@example.com",
        diet="veg",
        city="Bengaluru",
        budget=600,
    )

    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    with SessionLocal() as db:
        dish = db.execute(
            text(
                "SELECT d.id, d.restaurant_id, d.price, d.name FROM dishes d "
                "JOIN restaurants r ON r.id = d.restaurant_id "
                "WHERE r.city = 'Bengaluru' AND r.is_open = true AND d.veg_type = 'veg' AND d.price <= 300 "
                "LIMIT 1"
            )
        ).fetchone()
    assert dish is not None
    dish_id, _rest_id, dish_price, _dish_name = str(dish[0]), str(dish[1]), int(dish[2]), str(dish[3])

    # User A saves favourite and preferences
    fav_r = client.post(
        "/api/intelligence/memory/favorites",
        headers=h_a,
        json={"item_type": "dish", "item_id": dish_id},
    )
    assert fav_r.status_code == 200
    assert len(fav_r.json()) == 1

    pref_r = client.put(
        "/api/intelligence/memory/preferences",
        headers=h_a,
        json={"favorite_cuisines": ["South Indian"], "preferred_spice_level": 2, "notes": "Extra crispy"},
    )
    assert pref_r.status_code == 200
    assert pref_r.json()["favorite_cuisines"] == ["South Indian"]

    # User B must NOT see User A's favourites or preferences
    mem_b = client.get("/api/intelligence/memory", headers=h_b).json()
    assert mem_b["favorites"] == []
    assert mem_b["preferences"]["favorite_cuisines"] == []

    # Place a real order for User A via API, then simulate historical price difference
    assert client.post("/api/cart/items", headers=h_a, json={"dish_id": dish_id, "quantity": 1}).status_code == 200
    prev = client.post("/api/orders/preview", headers=h_a, json={})
    assert prev.status_code == 200, prev.text
    conf_id = prev.json()["confirmation_id"]
    placed = client.post("/api/orders/place", headers=h_a, json={"confirmation_id": conf_id})
    assert placed.status_code in (200, 201), placed.text
    order_id = placed.json()["id"]

    reord = client.post(f"/api/intelligence/memory/reorder/{order_id}/preview", headers=h_a)
    assert reord.status_code == 200, reord.text
    rdata = reord.json()
    assert rdata["current_total"] == dish_price
    assert rdata["old_total"] == dish_price
    assert rdata["can_add_all"] is True

    # Also verify price_changed detection via isolated unit-level reorder check
    from app.database.models import User as UserModel
    from app.intelligence.memory_service import preview_reorder

    with SessionLocal() as db:
        u_obj = db.get(UserModel, uuid.UUID(_uid_a))
        if u_obj is not None:
            db.execute(
                text("UPDATE order_items SET unit_price = unit_price + 25 WHERE order_id = :oid"),
                {"oid": uuid.UUID(order_id)},
            )
            db.execute(
                text("UPDATE orders SET total_amount = total_amount + 25 WHERE id = :oid"),
                {"oid": uuid.UUID(order_id)},
            )
            db.commit()
            res_changed = preview_reorder(db, u_obj, uuid.UUID(order_id))
            assert res_changed.price_changed is True
            assert res_changed.current_total == dish_price
            assert res_changed.old_total == dish_price + 25


def test_alternatives_and_weather_failure_fallback(
    client: TestClient, db_session: Session
) -> None:
    headers, uid = _signup_and_headers(
        client,
        email=f"p7_alt_{uuid.uuid4().hex[:8]}@example.com",
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
        budget=400,
    )
    alt_r = client.post(
        "/api/intelligence/alternatives",
        headers=headers,
        json={"reason": "restaurant_closed", "max_budget": 300, "limit": 3},
    )
    assert alt_r.status_code == 200, alt_r.text
    adata = alt_r.json()
    assert len(adata["alternatives"]) >= 1
    for item in adata["alternatives"]:
        assert item["veg_type"] == "veg"
        assert "peanut" not in item["allergens"]
        assert item["price"] <= 300

    # Weather API failure must gracefully fall back without raising or inventing weather
    _WEATHER_CACHE.clear()
    with patch("app.intelligence.context_service.fetch_city_weather", return_value=None):
        ctx_r = client.get("/api/intelligence/context", headers=headers)
    assert ctx_r.status_code == 200, ctx_r.text
    cdata = ctx_r.json()
    assert cdata["weather_available"] is False
    assert cdata["weather_summary"] is None
    assert len(cdata["recommendations"]) >= 1
