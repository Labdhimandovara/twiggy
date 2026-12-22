"""Phase 3 tests: Order preview, confirmation security, atomic placement, >₹2,000 protection, and simulator."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.commerce.errors import CommerceError
from app.commerce.service import add_to_cart_service, clear_cart_service, view_cart_service
from app.database.models import Dish, Order, OrderConfirmation, Restaurant, User, UserProfile
from app.guardrails.budget import evaluate_budget
from app.orders.service import (
    authorize_high_value_service,
    cancel_order_service,
    place_order_service,
    preview_order_service,
    track_order_service,
)
from app.simulator.clock import ManualClock
from app.simulator.transitions import validate_transition
from scripts.seed_dataset import seed_database


@pytest.fixture(scope="module", autouse=True)
def _ensure_seeded(test_engine) -> None:
    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    with SessionLocal() as db:
        seed_database(db)


def _eval_headers(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 5000,
) -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.mark.parametrize(
    ("total_amount", "expected_high_value"),
    [
        (1999, False),
        (2000, False),
        (2001, True),
    ],
)
def test_high_value_exact_boundaries(total_amount: int, expected_high_value: bool) -> None:
    res = evaluate_budget(total_amount, None, enforce=False)
    assert res.requires_high_value_confirm is expected_high_value


def test_budget_cannot_be_silently_increased_and_cart_compatibility_revalidates(
    client: TestClient,
) -> None:
    # User with ₹400 budget cannot bypass via request_budget=1000
    h = _eval_headers(client, diet="veg", city="Bengaluru", budget=400)
    assert (
        client.post(
            "/api/cart/items",
            headers=h,
            json={"dish_id": "D0001", "quantity": 2, "request_budget": 1000},
        ).json()["detail"]["code"]
        == "BUDGET_EXCEEDED"
    )

    # Add 1x D0001 (₹343 <= ₹400)
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200

    # Update profile to jain + peanut -> D0001 (jain_friendly=False) becomes incompatible,
    # NOT silently deleted, and user can still clear cart!
    assert client.put("/api/profile", headers=h, json={"diet": "jain"}).status_code == 200
    cart = client.get("/api/cart", headers=h).json()
    assert len(cart["items"]) == 1
    assert any(e["code"] == "DIET_CONFLICT" for e in cart["compatibility_errors"])
    assert client.post("/api/orders/preview", headers=h).json()["detail"]["code"] == "DIET_CONFLICT"
    assert client.delete("/api/cart", headers=h).json()["items"] == []


def test_confirmation_security_and_invalidation_matrix(
    client: TestClient, db_session: Session, test_engine
) -> None:
    h1 = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    h2 = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)

    # Empty cart preview -> EMPTY_CART
    assert client.post("/api/orders/preview", headers=h1).json()["detail"]["code"] == "EMPTY_CART"

    # Missing / invalid confirmation_id
    assert client.post("/api/orders/place", headers=h1, json={}).json()["detail"]["code"] == "CONFIRMATION_REQUIRED"
    assert client.post("/api/orders/place", headers=h1, json={"confirmation_id": "tg_conf_fake"}).json()["detail"]["code"] == "CONFIRMATION_INVALID"

    # Add D0001 and preview
    assert client.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    prev = client.post("/api/orders/preview", headers=h1).json()
    conf_id = prev["confirmation_id"]
    assert prev["total_amount"] == 343
    assert prev["validation_status"] == "VALID"
    assert client.get("/api/orders", headers=h1).json() == []  # Preview never creates an order

    # Cross-user confirmation -> CONFIRMATION_INVALID
    assert client.post("/api/orders/place", headers=h2, json={"confirmation_id": conf_id}).json()["detail"]["code"] == "CONFIRMATION_INVALID"

    # Cart quantity changed after preview -> CONFIRMATION_INVALIDATED (and record preserved!)
    assert client.put("/api/cart/items/D0001", headers=h1, json={"quantity": 2}).status_code == 200
    assert client.post("/api/orders/place", headers=h1, json={"confirmation_id": conf_id}).json()["detail"]["code"] == "CONFIRMATION_INVALIDATED"
    assert len(client.get("/api/cart", headers=h1).json()["items"]) == 1  # Cart preserved

    # Profile changed after preview -> CONFIRMATION_INVALIDATED
    prev2 = client.post("/api/orders/preview", headers=h1).json()
    assert client.put("/api/profile", headers=h1, json={"allergens": ["dairy"]}).status_code == 200
    assert client.post("/api/orders/place", headers=h1, json={"confirmation_id": prev2["confirmation_id"]}).json()["detail"]["code"] == "CONFIRMATION_INVALIDATED"

    # Expired confirmation using ManualClock
    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    clock = ManualClock(datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc))
    with SessionLocal() as db:
        u = db.get(User, uuid.UUID(client.get("/api/auth/me", headers=h1).json()["user_id"]))
        assert u is not None
        p_exp = preview_order_service(db, u, clock=clock)
        clock.advance(seconds=301)
        with pytest.raises(CommerceError) as exc_info:
            place_order_service(db, u, confirmation_id=p_exp.confirmation_id, clock=clock)
        assert exc_info.value.code == "CONFIRMATION_EXPIRED"


def test_price_change_and_restaurant_closed_after_preview(
    client: TestClient, db_session: Session
) -> None:
    h = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    prev = client.post("/api/orders/preview", headers=h).json()

    dish = db_session.get(Dish, "D0001")
    rest = db_session.get(Restaurant, "R001")
    assert dish is not None and rest is not None
    orig_price = dish.price

    try:
        # Price changed after preview -> PRICE_CHANGED
        dish.price = orig_price + 25
        db_session.commit()
        assert client.post("/api/orders/place", headers=h, json={"confirmation_id": prev["confirmation_id"]}).json()["detail"]["code"] == "PRICE_CHANGED"

        # Restaurant closed after preview -> RESTAURANT_CLOSED
        dish.price = orig_price
        rest.is_open = False
        db_session.commit()
        assert client.post("/api/orders/place", headers=h, json={"confirmation_id": prev["confirmation_id"]}).json()["detail"]["code"] == "RESTAURANT_CLOSED"
    finally:
        dish.price = orig_price
        rest.is_open = True
        db_session.commit()


def test_high_value_authorization_and_invalidation(client: TestClient) -> None:
    # 1. Verify an AI/Bearer caller CANNOT forge human high-value authorization
    h_bearer = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    assert client.post("/api/cart/items", headers=h_bearer, json={"dish_id": "D0001", "quantity": 7}).status_code == 200
    prev_b = client.post("/api/orders/preview", headers=h_bearer).json()
    forged = client.post(
        "/api/orders/authorize-high-value",
        headers=h_bearer,
        json={"confirmation_id": prev_b["confirmation_id"]},
    )
    assert forged.status_code == 403
    assert forged.json()["detail"]["code"] == "HUMAN_INTERACTION_REQUIRED"

    # 2. Interactive human browser session (HttpOnly cookie + CSRF) can authorize >₹2,000
    email = f"hv_human_{uuid.uuid4().hex[:8]}@example.com"
    signup_resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Human Buyer",
            "city": "Bengaluru",
            "diet": "veg",
            "default_budget": 5000,
            "address_line": "Indiranagar 100ft Road",
        },
    )
    assert signup_resp.status_code == 201
    csrf = signup_resp.cookies.get("twiggy_csrf_token")
    assert csrf is not None
    csrf_h = {"X-CSRF-Token": csrf}

    # 7 * 343 = ₹2,401 (> ₹2,000)
    assert client.post("/api/cart/items", headers=csrf_h, json={"dish_id": "D0001", "quantity": 7}).status_code == 200
    prev = client.post("/api/orders/preview", headers=csrf_h).json()
    assert prev["requires_high_value_confirm"] is True
    assert prev["high_value_confirmed"] is False

    # Placement without separate high-value authorization fails
    r_no_auth = client.post("/api/orders/place", headers=csrf_h, json={"confirmation_id": prev["confirmation_id"]})
    assert r_no_auth.status_code == 422
    assert r_no_auth.json()["detail"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Explicit human authorization succeeds
    auth_resp = client.post("/api/orders/authorize-high-value", headers=csrf_h, json={"confirmation_id": prev["confirmation_id"]})
    assert auth_resp.status_code == 200
    assert auth_resp.json()["high_value_confirmed"] is True

    # Modifying cart after authorization invalidates it
    assert client.put("/api/cart/items/D0001", headers=csrf_h, json={"quantity": 6}).status_code == 200
    assert client.post("/api/orders/place", headers=csrf_h, json={"confirmation_id": prev["confirmation_id"]}).json()["detail"]["code"] == "CONFIRMATION_INVALIDATED"

    # Fresh preview + authorize + place succeeds
    prev2 = client.post("/api/orders/preview", headers=csrf_h).json()
    assert client.post("/api/orders/authorize-high-value", headers=csrf_h, json={"confirmation_id": prev2["confirmation_id"]}).status_code == 200
    placed = client.post("/api/orders/place", headers=csrf_h, json={"confirmation_id": prev2["confirmation_id"]})
    assert placed.status_code == 201
    assert placed.json()["total_amount"] == 2058
    assert placed.json()["status"] == "PLACED"


def test_dish_category_matching_desserts_and_starters(client: TestClient) -> None:
    h = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)

    # Search by inferred dessert category
    s_des = client.get("/api/restaurants?category=dessert", headers=h)
    assert s_des.status_code == 200
    assert s_des.json()["total"] > 0

    # Search by inferred starter category
    s_str = client.get("/api/restaurants?category=starter", headers=h)
    assert s_str.status_code == 200
    assert s_str.json()["total"] > 0
    first_rest_id = s_str.json()["restaurants"][0]["id"]

    m_str = client.get(f"/api/restaurants/{first_rest_id}/menu?category=starter", headers=h)
    assert m_str.status_code == 200
    assert m_str.json()["total"] > 0
    assert m_str.json()["dishes"][0]["category"] == "starter"
    assert m_str.json()["dishes"][0]["category_source"] == "inferred_from_name"


def test_eval_token_user_completes_full_order_without_signup_or_address(client: TestClient) -> None:
    h = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)

    # 1. Search -> Menu -> Add to cart
    s = client.get("/api/restaurants?city=Bengaluru", headers=h)
    assert s.status_code == 200 and s.json()["total"] > 0
    m = client.get("/api/restaurants/R001/menu", headers=h)
    assert m.status_code == 200
    add = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    assert add.status_code == 200

    # 2. Preview -> Place -> Track -> Cancel (no manual signup or saved address needed)
    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 200
    assert "City Centre, Bengaluru" in prev.json()["delivery_address"]

    placed = client.post("/api/orders/place", headers=h, json={"confirmation_id": prev.json()["confirmation_id"]})
    assert placed.status_code == 201
    order_id = placed.json()["id"]
    assert placed.json()["status"] == "PLACED"

    tracked = client.get(f"/api/orders/{order_id}", headers=h)
    assert tracked.status_code == 200

    cancelled = client.post(f"/api/orders/{order_id}/cancel", headers=h, json={"reason": "Eval cleanup"})
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"


def test_atomic_placement_concurrency_rollback_and_immutable_snapshots(
    client: TestClient, db_session: Session, test_engine, monkeypatch
) -> None:
    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)

    # 1. Concurrent placement with same confirmation_id -> exactly 1 order created
    h = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    me = client.get("/api/auth/me", headers=h).json()
    uid = uuid.UUID(me["user_id"])
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conf_id = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]

    def place_worker() -> str:
        with SessionLocal() as db:
            u = db.get(User, uid)
            assert u is not None
            try:
                ord_out = place_order_service(db, u, confirmation_id=conf_id)
                return f"OK:{ord_out.id}"
            except CommerceError as exc:
                return f"ERR:{exc.code}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [f.result() for f in (pool.submit(place_worker), pool.submit(place_worker))]

    ok_res = [r for r in results if r.startswith("OK:")]
    err_res = [r for r in results if r.startswith("ERR:")]
    assert len(ok_res) == 1
    assert len(err_res) == 1
    assert err_res[0] in ("ERR:CONFIRMATION_ALREADY_USED", "ERR:EMPTY_CART")
    assert db_session.scalar(select(func.count()).select_from(Order).where(Order.user_id == uid)) == 1

    # Replay after completion -> CONFIRMATION_ALREADY_USED
    assert client.post("/api/orders/place", headers=h, json={"confirmation_id": conf_id}).json()["detail"]["code"] == "CONFIRMATION_ALREADY_USED"

    # 2. Historical snapshot immutability if dish price/name changes later
    order_id = uuid.UUID(ok_res[0].split(":", 1)[1])
    dish = db_session.get(Dish, "D0001")
    assert dish is not None
    orig_name, orig_price = dish.name, dish.price
    try:
        dish.name = "Renamed Dosa"
        dish.price = 999
        db_session.commit()
        tracked = client.get(f"/api/orders/{order_id}", headers=h).json()
        assert tracked["total_amount"] == 343
        assert tracked["items"][0]["dish_name_snapshot"] == orig_name
        assert tracked["items"][0]["unit_price"] == orig_price
    finally:
        dish.name = orig_name
        dish.price = orig_price
        db_session.commit()

    # 3. Transaction rollback on simulated failure
    h_rb = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    uid_rb = uuid.UUID(client.get("/api/auth/me", headers=h_rb).json()["user_id"])
    assert client.post("/api/cart/items", headers=h_rb, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conf_rb = client.post("/api/orders/preview", headers=h_rb).json()["confirmation_id"]

    with SessionLocal() as db:
        u_rb = db.get(User, uid_rb)
        assert u_rb is not None
        monkeypatch.setattr("app.orders.service.OrderStatusEvent", lambda **kw: (_ for _ in ()).throw(RuntimeError("Simulated DB crash")))
        with pytest.raises(RuntimeError, match="Simulated DB crash"):
            place_order_service(db, u_rb, confirmation_id=conf_rb)

    assert db_session.scalar(select(func.count()).select_from(Order).where(Order.user_id == uid_rb)) == 0
    assert len(client.get("/api/cart", headers=h_rb).json()["items"]) == 1


def test_simulator_lifecycle_tracking_cancellation_and_cross_user_isolation(
    client: TestClient, test_engine
) -> None:
    SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    h1 = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    h2 = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    uid1 = uuid.UUID(client.get("/api/auth/me", headers=h1).json()["user_id"])

    clock = ManualClock(datetime(2026, 12, 21, 11, 0, 0, tzinfo=timezone.utc))
    with SessionLocal() as db:
        u1 = db.get(User, uid1)
        assert u1 is not None
        add_to_cart_service(db, u1, dish_id="D0001", quantity=1)
        prev = preview_order_service(db, u1, clock=clock)
        ord1 = place_order_service(db, u1, confirmation_id=prev.confirmation_id, clock=clock)
        assert ord1.status == "PLACED"

        # Advance 35s -> ACCEPTED, repeated track creates no duplicate events
        clock.advance(seconds=35)
        t1 = track_order_service(db, u1, order_id=ord1.id, clock=clock)
        t1_repeat = track_order_service(db, u1, order_id=ord1.id, clock=clock)
        assert t1.status == "ACCEPTED"
        assert [e.status for e in t1_repeat.status_events] == ["PLACED", "ACCEPTED"]

        # Advance to 650s -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED (all intermediate events recorded!)
        clock.advance(seconds=615)
        t_deliv = track_order_service(db, u1, order_id=ord1.id, clock=clock)
        assert t_deliv.status == "DELIVERED"
        assert [e.status for e in t_deliv.status_events] == [
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
            "DELIVERED",
        ]

        # Cannot cancel DELIVERED order
        with pytest.raises(CommerceError) as exc_c:
            cancel_order_service(db, u1, order_id=ord1.id, clock=clock)
        assert exc_c.value.code == "CANCELLATION_NOT_ALLOWED"

        # Invalid transition rejected
        with pytest.raises(CommerceError):
            validate_transition("DELIVERED", "PLACED")

        # Second order cancelled while PLACED; repeated cancellation is safe
        add_to_cart_service(db, u1, dish_id="D0001", quantity=1)
        prev2 = preview_order_service(db, u1, clock=clock)
        ord2 = place_order_service(db, u1, confirmation_id=prev2.confirmation_id, clock=clock)
        c1 = cancel_order_service(db, u1, order_id=ord2.id, reason="Changed mind", clock=clock)
        c2 = cancel_order_service(db, u1, order_id=ord2.id, reason="Changed mind", clock=clock)
        assert c1.status == "CANCELLED"
        assert c2.status == "CANCELLED"
        assert [e.status for e in c2.status_events] == ["PLACED", "CANCELLED"]

    # Cross-user tracking & cancellation denied (404 ORDER_NOT_FOUND)
    assert client.get(f"/api/orders/{ord1.id}", headers=h2).status_code == 404
    assert client.post(f"/api/orders/{ord2.id}/cancel", headers=h2, json={}).status_code == 404
