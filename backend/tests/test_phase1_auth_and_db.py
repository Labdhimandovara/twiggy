"""Phase 1 tests: PostgreSQL migrations, dataset seeding, Argon2/JWT auth, profiles, and /api/eval/token."""

from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.auth.constants import CITY_CENTRE_COORDS  # noqa: E402
from app.config import settings  # noqa: E402
from app.database.models import Dish, Restaurant, User  # noqa: E402
from scripts.seed_dataset import seed_database  # noqa: E402


def test_alembic_migrations_created_all_tables(test_engine) -> None:
    inspector = inspect(test_engine)
    tables = set(inspector.get_table_names())
    expected = {
        "users",
        "user_profiles",
        "addresses",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "order_confirmations",
        "orders",
        "order_items",
        "order_status_events",
        "alembic_version",
    }
    assert expected.issubset(tables)


def test_seed_dataset_exact_counts_and_idempotency(db_session: Session) -> None:
    first = seed_database(db_session)
    assert first["total_restaurants"] == 120
    assert first["total_dishes"] == 3000

    # Second run must not duplicate records
    second = seed_database(db_session)
    assert second["restaurants_inserted"] == 0
    assert second["dishes_inserted"] == 0
    assert second["total_restaurants"] == 120
    assert second["total_dishes"] == 3000

    # Original IDs preserved
    assert db_session.get(Restaurant, "R001") is not None
    assert db_session.get(Restaurant, "R120") is not None
    assert db_session.get(Dish, "D0001") is not None
    assert db_session.get(Dish, "D3000") is not None


def test_foreign_key_integrity_on_dishes(db_session: Session) -> None:
    bad_dish = Dish(
        id="D9999",
        restaurant_id="R999",
        name="Orphan Dish",
        veg_type="veg",
        jain_friendly=False,
        spice_level=1,
        allergens=[],
        price=100,
        prep_minutes=10,
        rating=4.0,
    )
    db_session.add(bad_dish)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_signup_login_and_no_password_leak(client: TestClient, db_session: Session) -> None:
    email = f"alice_{uuid.uuid4().hex[:8]}@example.com"
    signup_resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Alice",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["Peanuts", "Tree Nuts", "fish"],
            "default_budget": 500,
            "address_line": "Indiranagar 100ft Road",
        },
    )
    assert signup_resp.status_code == 201
    data = signup_resp.json()
    assert "access_token" in data
    assert "password_hash" not in data["user"]
    assert data["user"]["email"] == email
    assert data["user"]["allergens"] == ["peanut", "tree_nut"]
    assert data["user"]["unsupported_allergens"] == ["fish"]
    assert data["user"]["has_unsupported_allergens"] is True

    # Verify Argon2 hash stored in DB (never plaintext)
    db_user = db_session.scalar(select(User).where(User.email == email))
    assert db_user is not None
    assert db_user.password_hash is not None
    assert db_user.password_hash.startswith("$argon2")
    assert "StrongPassword123!" not in db_user.password_hash

    # Login succeeds
    login_resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["email"] == email


def test_invalid_password_and_duplicate_email(client: TestClient) -> None:
    email = f"bob_{uuid.uuid4().hex[:8]}@example.com"
    r1 = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "ValidPassword123!",
            "name": "Bob",
            "city": "Mumbai",
            "diet": "nonveg",
        },
    )
    assert r1.status_code == 201

    # Duplicate email -> 409
    r_dup = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "ValidPassword123!",
            "name": "Bob Clone",
            "city": "Mumbai",
            "diet": "veg",
        },
    )
    assert r_dup.status_code == 409

    # Invalid password -> 401
    r_bad_pw = client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert r_bad_pw.status_code == 401


def test_missing_invalid_and_expired_tokens(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.valid.jwt"}).status_code
        == 401
    )

    expired_payload = {
        "sub": str(uuid.uuid4()),
        "is_eval_user": False,
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(
        expired_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert resp.status_code == 401


def test_invalid_diet_and_invalid_city(client: TestClient) -> None:
    r_diet = client.post(
        "/api/eval/token",
        json={"diet": "keto", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert r_diet.status_code == 422

    r_city = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Kolkata", "budget": 500},
    )
    assert r_city.status_code == 422


def test_profile_update_and_cross_user_isolation(client: TestClient) -> None:
    email_a = f"usera_{uuid.uuid4().hex[:8]}@example.com"
    email_b = f"userb_{uuid.uuid4().hex[:8]}@example.com"

    tok_a = client.post(
        "/api/auth/signup",
        json={"email": email_a, "password": "Password123!", "name": "User A", "city": "Delhi", "diet": "veg"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/auth/signup",
        json={"email": email_b, "password": "Password123!", "name": "User B", "city": "Pune", "diet": "jain"},
    ).json()["access_token"]

    # Update User A profile (even if extra user_id is sent, server ignores it and updates A only)
    upd = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"diet": "eggetarian", "allergens": ["Soya", "Groundnuts"], "default_budget": 750},
    )
    assert upd.status_code == 200
    assert upd.json()["diet"] == "eggetarian"
    assert upd.json()["allergens"] == ["soy", "peanut"]
    assert upd.json()["default_budget"] == 750

    # User B remains completely isolated
    prof_b = client.get("/api/profile", headers={"Authorization": f"Bearer {tok_b}"}).json()
    assert prof_b["email"] == email_b
    assert prof_b["diet"] == "jain"
    assert prof_b["allergens"] == []


def test_eval_token_creates_isolated_users_with_city_centre_coords(client: TestClient) -> None:
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    )
    r2 = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["gluten"], "city": "Mumbai", "budget": 350},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200

    tok1 = r1.json()["token"]
    tok2 = r2.json()["token"]
    assert tok1 != tok2

    me1 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok1}"}).json()
    me2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"}).json()

    assert me1["user_id"] != me2["user_id"]
    assert me1["is_eval_user"] is True
    assert me2["is_eval_user"] is True
    assert me1["city"] == "Bengaluru"
    assert (me1["lat"], me1["lng"]) == CITY_CENTRE_COORDS["Bengaluru"]
    assert me2["city"] == "Mumbai"
    assert (me2["lat"], me2["lng"]) == CITY_CENTRE_COORDS["Mumbai"]
