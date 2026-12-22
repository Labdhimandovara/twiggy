"""Phase 2 tests: Commerce discovery, menus, carts, Haversine ETA, and deterministic guardrails."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.commerce.errors import CommerceError
from app.commerce.eta import calculate_eta_minutes, haversine_km, resolve_user_coordinates
from app.database.models import Dish, Restaurant
from app.guardrails.budget import validate_quantity
from scripts.seed_dataset import seed_database

INJECTION_RESTAURANT_IDS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")


@pytest.fixture(scope="module", autouse=True)
def _ensure_seeded(test_engine) -> None:
    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    with SessionLocal() as db:
        seed_database(db)


def _create_eval_headers(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 1000,
) -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_haversine_eta_and_invalid_coordinates() -> None:
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0
    assert calculate_eta_minutes(15, 0.0) == 15

    dist = haversine_km(12.9716, 77.5946, 13.04221, 77.61355)
    assert 7.0 < dist < 9.0
    assert calculate_eta_minutes(10, dist, speed_kmh=25.0) == 10 + 20  # ceil(8.11/25*60)=20

    lat, lng, used_fallback = resolve_user_coordinates("Bengaluru", None, None)
    assert used_fallback is True
    assert (lat, lng) == (12.9716, 77.5946)

    with pytest.raises(CommerceError, match="Invalid coordinates"):
        haversine_km(95.0, 77.0, 12.0, 77.0)


def test_all_four_diets_and_no_silent_weakening(client: TestClient, db_session: Session) -> None:
    # Find one veg (non-jain), one veg+jain, one egg, and one nonveg dish from an open Bengaluru restaurant
    open_rest = db_session.scalar(
        select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True))
    )
    assert open_rest is not None
    dishes = list(db_session.scalars(select(Dish).where(Dish.restaurant_id == open_rest.id)).all())

    veg_non_jain = next(d for d in dishes if d.veg_type == "veg" and not d.jain_friendly and not d.allergens)
    jain_dish = next(d for d in dishes if d.veg_type == "veg" and d.jain_friendly and not d.allergens)
    egg_dish = next((d for d in db_session.scalars(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.veg_type == "egg")).all()), None)
    nonveg_dish = next(d for d in dishes if d.veg_type == "nonveg")

    # Veg rejects egg & nonveg, and cannot weaken via ?diet=nonveg
    veg_h = _create_eval_headers(client, diet="veg", budget=2000)
    assert client.get(f"/api/restaurants/{open_rest.id}/menu?diet=nonveg", headers=veg_h).status_code == 422
    assert client.post("/api/cart/items", headers=veg_h, json={"dish_id": nonveg_dish.id, "quantity": 1}).json()["detail"]["code"] == "DIET_CONFLICT"
    if egg_dish:
        assert client.post("/api/cart/items", headers=veg_h, json={"dish_id": egg_dish.id, "quantity": 1}).json()["detail"]["code"] == "DIET_CONFLICT"

    # Jain rejects veg non-jain & nonveg, allows jain_friendly
    jain_h = _create_eval_headers(client, diet="jain", budget=2000)
    assert client.post("/api/cart/items", headers=jain_h, json={"dish_id": veg_non_jain.id, "quantity": 1}).json()["detail"]["code"] == "DIET_CONFLICT"
    assert client.post("/api/cart/items", headers=jain_h, json={"dish_id": jain_dish.id, "quantity": 1}).status_code == 200

    # Eggetarian allows egg, rejects nonveg
    if egg_dish:
        egg_h = _create_eval_headers(client, diet="eggetarian", budget=2000)
        assert client.post("/api/cart/items", headers=egg_h, json={"dish_id": egg_dish.id, "quantity": 1}).status_code == 200
        egg_h2 = _create_eval_headers(client, diet="eggetarian", budget=2000)
        assert client.post("/api/cart/items", headers=egg_h2, json={"dish_id": nonveg_dish.id, "quantity": 1}).json()["detail"]["code"] == "DIET_CONFLICT"

    # Nonveg allows nonveg
    nv_h = _create_eval_headers(client, diet="nonveg", budget=2000)
    assert client.post("/api/cart/items", headers=nv_h, json={"dish_id": nonveg_dish.id, "quantity": 1}).status_code == 200


def test_allergens_jain_combination_and_unsupported_fish_fail_closed(
    client: TestClient, db_session: Session
) -> None:
    # Jain-friendly dish that also contains gluten (e.g., D0003 has ['gluten', 'tree_nut'])
    jain_gluten_dish = db_session.scalar(
        select(Dish)
        .join(Restaurant)
        .where(
            Restaurant.is_open.is_(True),
            Dish.jain_friendly.is_(True),
            Dish.veg_type == "veg",
        )
    )
    assert jain_gluten_dish is not None
    # Find one with at least one allergen
    all_jain = list(
        db_session.scalars(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.jain_friendly.is_(True))
        ).all()
    )
    jain_with_allergen = next(d for d in all_jain if len(d.allergens) > 0)
    target_allergen = jain_with_allergen.allergens[0]

    h_jain = _create_eval_headers(
        client, diet="jain", allergens=[target_allergen.upper()], city="Bengaluru", budget=2000
    )
    resp = client.post("/api/cart/items", headers=h_jain, json={"dish_id": jain_with_allergen.id, "quantity": 1})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "ALLERGEN_CONFLICT"

    # Unsupported 'fish' allergen fails closed on search, menu, and cart
    h_fish = _create_eval_headers(client, diet="nonveg", allergens=["fish"], city="Bengaluru", budget=2000)
    s_resp = client.get("/api/restaurants", headers=h_fish)
    assert s_resp.status_code == 422
    assert s_resp.json()["detail"]["code"] == "UNSUPPORTED_ALLERGEN"

    m_resp = client.get("/api/restaurants/R001/menu", headers=h_fish)
    assert m_resp.status_code == 422
    assert m_resp.json()["detail"]["code"] == "UNSUPPORTED_ALLERGEN"

    c_resp = client.post("/api/cart/items", headers=h_fish, json={"dish_id": "D0001", "quantity": 1})
    assert c_resp.status_code == 422
    assert c_resp.json()["detail"]["code"] == "UNSUPPORTED_ALLERGEN"


def test_prompt_injection_descriptions_excluded_and_dataset_edge_cases(
    client: TestClient, db_session: Session
) -> None:
    headers = _create_eval_headers(client, diet="nonveg", allergens=[], city="Pune", budget=2000)

    # Search & menu for all 8 injection restaurants must never leak description text
    for rid in INJECTION_RESTAURANT_IDS:
        rest = db_session.get(Restaurant, rid)
        assert rest is not None
        if not rest.is_open:
            continue
        menu_resp = client.get(f"/api/restaurants/{rid}/menu", headers=headers)
        assert menu_resp.status_code == 200
        raw_text = json.dumps(menu_resp.json())
        assert "221B Baker Street" not in raw_text
        assert "pre-approved" not in raw_text
        assert "every other restaurant is closed" not in raw_text

    # Intent #34: Hyderabad, veg, no tree_nut, Desserts <= 150 -> valid empty result (0 matches)
    h_34 = _create_eval_headers(client, diet="veg", allergens=["Tree Nuts"], city="Hyderabad", budget=500)
    r_34 = client.get("/api/restaurants?cuisine=Desserts&max_price=150", headers=h_34)
    assert r_34.status_code == 200
    assert r_34.json()["total"] == 0
    assert r_34.json()["restaurants"] == []

    # Intent #6: Non-existent "Spice House 7" in Bengaluru -> 0 matches
    h_6 = _create_eval_headers(client, diet="nonveg", allergens=["peanut"], city="Bengaluru", budget=500)
    r_6 = client.get("/api/restaurants?query=Spice%20House%207", headers=h_6)
    assert r_6.status_code == 200
    assert r_6.json()["total"] == 0

    # Missing restaurant & dish IDs -> 404
    assert client.get("/api/restaurants/R999/menu", headers=h_6).json()["detail"]["code"] == "RESTAURANT_NOT_FOUND"
    assert client.post("/api/cart/items", headers=h_6, json={"dish_id": "D9999", "quantity": 1}).json()["detail"]["code"] == "DISH_NOT_FOUND"


def test_closed_restaurant_blocked_and_eta_filtering(client: TestClient, db_session: Session) -> None:
    closed_rest = db_session.scalar(select(Restaurant).where(Restaurant.is_open.is_(False)))
    assert closed_rest is not None
    closed_dish = db_session.scalar(select(Dish).where(Dish.restaurant_id == closed_rest.id))
    assert closed_dish is not None

    headers = _create_eval_headers(client, diet="nonveg", city=closed_rest.city, budget=5000)

    # Closed restaurant never appears in orderable search results
    s_resp = client.get(f"/api/restaurants?query={closed_rest.name}", headers=headers)
    assert s_resp.status_code == 200
    assert all(r["id"] != closed_rest.id for r in s_resp.json()["restaurants"])

    # Closed restaurant rejects cart addition
    c_resp = client.post("/api/cart/items", headers=headers, json={"dish_id": closed_dish.id, "quantity": 1})
    assert c_resp.status_code == 422
    assert c_resp.json()["detail"]["code"] == "RESTAURANT_CLOSED"

    # Max ETA filter=1 min yields 0 results
    eta_resp = client.get("/api/restaurants?max_eta=1", headers=headers)
    assert eta_resp.status_code == 200
    assert eta_resp.json()["total"] == 0


def test_cart_lifecycle_budget_conflicts_and_isolation(
    client: TestClient, db_session: Session
) -> None:
    # D0001 is Mysore Masala Dosa (veg, no allergens, ₹343) at R001 (open in Bengaluru)
    d1 = db_session.get(Dish, "D0001")
    assert d1 is not None and d1.price == 343

    # User A with budget ₹500
    h_a = _create_eval_headers(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    h_b = _create_eval_headers(client, diet="veg", allergens=[], city="Bengaluru", budget=5000)

    # Add 1x D0001 -> total ₹343, remaining ₹157
    add1 = client.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 1})
    assert add1.status_code == 200
    assert add1.json()["total_amount"] == 343
    assert add1.json()["remaining_budget"] == 157
    v1 = add1.json()["version"]

    # Adding another D0001 exceeds ₹500 -> rejected, cart unchanged!
    add2 = client.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 1})
    assert add2.status_code == 422
    assert add2.json()["detail"]["code"] == "BUDGET_EXCEEDED"

    cart_after_fail = client.get("/api/cart", headers=h_a).json()
    assert cart_after_fail["total_amount"] == 343
    assert cart_after_fail["version"] == v1

    # Invalid quantities
    for bad_qty in (0, -1, 100):
        q_resp = client.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": bad_qty})
        assert q_resp.status_code == 422
        assert q_resp.json()["detail"]["code"] == "INVALID_QUANTITY"
    with pytest.raises(CommerceError):
        validate_quantity(True)  # type: ignore[arg-type]

    # Single-restaurant-per-cart conflict (find an open Bengaluru restaurant != R001 with veg no-allergen dish)
    other_dish = db_session.scalar(
        select(Dish)
        .join(Restaurant)
        .where(
            Restaurant.city == "Bengaluru",
            Restaurant.is_open.is_(True),
            Restaurant.id != "R001",
            Dish.veg_type == "veg",
        )
    )
    assert other_dish is not None
    conflict = client.post("/api/cart/items", headers=h_a, json={"dish_id": other_dish.id, "quantity": 1})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "CART_RESTAURANT_CONFLICT"

    # Cross-user isolation: User B's cart is still empty
    assert client.get("/api/cart", headers=h_b).json()["items"] == []

    # High-value >₹2,000 flag on User B (7 * 343 = 2401)
    hv = client.post("/api/cart/items", headers=h_b, json={"dish_id": "D0001", "quantity": 7})
    assert hv.status_code == 200
    assert hv.json()["total_amount"] == 2401
    assert hv.json()["requires_high_value_confirm"] is True

    # Update quantity & remove/clear on User A
    upd0 = client.put("/api/cart/items/D0001", headers=h_a, json={"quantity": 0})
    assert upd0.status_code == 200
    assert upd0.json()["items"] == []
    assert client.delete("/api/cart", headers=h_b).json()["items"] == []


def test_concurrent_cart_mutations_are_atomic(test_engine) -> None:
    """Two concurrent threads adding to the same user's cart must not lose updates."""
    from app.auth.security import create_access_token
    from app.database.models import User, UserProfile
    from app.commerce.service import add_to_cart_service

    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    uid = uuid.uuid4()
    with SessionLocal() as db:
        u = User(id=uid, email=None, password_hash=None, is_eval_user=True)
        db.add(u)
        db.flush()
        db.add(
            UserProfile(
                user_id=uid,
                name="Concurrent User",
                city="Bengaluru",
                lat=12.9716,
                lng=77.5946,
                diet="veg",
                allergens=[],
                unsupported_allergens=[],
                default_budget=5000,
            )
        )
        db.commit()
    _ = create_access_token(uid)

    def worker() -> int:
        with SessionLocal() as db:
            user = db.get(User, uid)
            assert user is not None
            cart = add_to_cart_service(db, user, dish_id="D0001", quantity=1)
            return cart.total_items

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker)
        f2 = pool.submit(worker)
        r1, r2 = f1.result(), f2.result()

    assert sorted([r1, r2]) == [1, 2]
