"""Security regression tests for test DB isolation, JWT validation, CSRF, and cookies."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.security import AUTH_COOKIE_NAME, CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.config import settings
from tests.conftest import assert_safe_test_database


def _mock_engine_with_identity(db_name: str, user_name: str) -> MagicMock:
    mock_conn = MagicMock()
    mock_conn.execute.return_value.fetchone.return_value = (db_name, user_name)
    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__.return_value = mock_conn
    return mock_engine


def test_abort_if_test_db_matches_dev_db() -> None:
    eng = _mock_engine_with_identity("twiggy_dev_test", "twiggy_test")
    with pytest.raises(RuntimeError, match="matches development DB"):
        assert_safe_test_database(eng, "postgresql+psycopg://u:p@localhost:5432/twiggy_dev_test")


def test_abort_if_test_db_is_postgres_or_undesignated() -> None:
    eng_pg = _mock_engine_with_identity("postgres", "twiggy_test")
    with pytest.raises(RuntimeError, match="system/dev DB"):
        assert_safe_test_database(eng_pg, "postgresql+psycopg://u:p@localhost:5432/other")

    eng_prod = _mock_engine_with_identity("twiggy_prod", "twiggy_test")
    with pytest.raises(RuntimeError, match="not an explicitly designated test database"):
        assert_safe_test_database(eng_prod, "postgresql+psycopg://u:p@localhost:5432/postgres")

    eng_root = _mock_engine_with_identity("twiggy_genie_test", "postgres")
    with pytest.raises(RuntimeError, match="primary 'postgres' role"):
        assert_safe_test_database(eng_root, "postgresql+psycopg://u:p@localhost:5432/postgres")


def test_jwt_rejects_alg_none_and_missing_jti(client: TestClient) -> None:
    now = datetime.now(timezone.utc)
    unsigned = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        "",
        algorithm="none",
    )
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401

    no_jti = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {no_jti}"}).status_code == 401


def test_cookie_auth_requires_csrf_on_state_change_and_logout_clears_cookies(
    client: TestClient,
) -> None:
    email = f"csrf_{uuid.uuid4().hex[:8]}@example.com"
    signup_resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "CSRF User",
            "city": "Bengaluru",
            "diet": "veg",
        },
    )
    assert signup_resp.status_code == 201
    assert AUTH_COOKIE_NAME in signup_resp.cookies
    csrf_token = signup_resp.cookies.get(CSRF_COOKIE_NAME)
    assert csrf_token

    # Cookie-authenticated PUT without X-CSRF-Token must fail with 403
    no_csrf = client.put("/api/profile", json={"diet": "jain"})
    assert no_csrf.status_code == 403

    # Cookie-authenticated PUT with mismatched X-CSRF-Token must fail with 403
    bad_csrf = client.put(
        "/api/profile",
        json={"diet": "jain"},
        headers={CSRF_HEADER_NAME: "wrong-token"},
    )
    assert bad_csrf.status_code == 403

    # Cookie-authenticated PUT with matching X-CSRF-Token succeeds
    good_csrf = client.put(
        "/api/profile",
        json={"diet": "jain"},
        headers={CSRF_HEADER_NAME: csrf_token},
    )
    assert good_csrf.status_code == 200
    assert good_csrf.json()["diet"] == "jain"

    # Logout clears session
    logout_resp = client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
