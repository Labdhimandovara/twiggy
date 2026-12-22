"""Phase 4 tests: Official MCP Streamable HTTP protocol, Bearer auth, 8 tools, and isolation."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database.models import Dish, Restaurant
from app.database.session import get_db
from app.main import app, create_app
from app.mcp.client import TwiggyMcpClient
from app.mcp.context import set_mcp_session_factory
from scripts.seed_dataset import seed_database

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module", autouse=True)
def _wire_mcp_test_db(test_engine):
    TestingSessionLocal = sessionmaker(
        bind=test_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    with TestingSessionLocal() as db:
        seed_database(db)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    set_mcp_session_factory(TestingSessionLocal)
    yield TestingSessionLocal
    app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def live_mcp_url(live_test_server) -> str:
    """Return the shared session-scoped Streamable HTTP /mcp URL."""
    _live_app, base_url, _SessionLocal = live_test_server
    return f"{base_url}/mcp"


def _create_eval_token(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 5000,
) -> str:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    return resp.json()["token"]


def test_mcp_auth_rejects_missing_invalid_expired_and_alg_none(
    live_mcp_url: str, client: TestClient
) -> None:
    # Verify exact JSON-RPC 401 body in-process and live TCP 401 status via stream
    tc_missing = client.post("/mcp", json={"jsonrpc": "2.0", "method": "initialize", "id": 1})
    assert tc_missing.status_code == 401
    assert tc_missing.json()["error"]["code"] == -32001

    with httpx.stream(
        "POST", live_mcp_url, json={"jsonrpc": "2.0", "method": "initialize", "id": 1}
    ) as r_missing:
        assert r_missing.status_code == 401

    with httpx.stream(
        "POST",
        live_mcp_url,
        headers={"Authorization": "Bearer invalid.jwt.token"},
        json={"jsonrpc": "2.0", "method": "initialize", "id": 1},
    ) as r_bad:
        assert r_bad.status_code == 401

    now = datetime.now(timezone.utc)
    expired = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with httpx.stream(
        "POST",
        live_mcp_url,
        headers={"Authorization": f"Bearer {expired}"},
        json={"jsonrpc": "2.0", "method": "initialize", "id": 1},
    ) as r_exp:
        assert r_exp.status_code == 401

    alg_none = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        "",
        algorithm="none",
    )
    with httpx.stream(
        "POST",
        live_mcp_url,
        headers={"Authorization": f"Bearer {alg_none}"},
        json={"jsonrpc": "2.0", "method": "initialize", "id": 1},
    ) as r_none:
        assert r_none.status_code == 401


def test_mcp_protocol_discovery_schemas_and_unknown_tool(
    client: TestClient, live_mcp_url: str
) -> None:
    token = _create_eval_token(client)

    async def _run():
        async with TwiggyMcpClient(live_mcp_url, token) as mcp_client:
            tools = await mcp_client.list_tools()
            assert {t.name for t in tools} == EXPECTED_TOOLS
            by_name = {t.name: t for t in tools}
            assert by_name["search_restaurants"].annotations.readOnlyHint is True
            assert by_name["place_order"].annotations.destructiveHint is True
            assert by_name["track_order"].annotations.readOnlyHint is False

            unknown = await mcp_client.call_tool("nonexistent_tool", {})
            assert unknown.is_error is True

            bad_arg = await mcp_client.call_tool("search_restaurants", {"max_price": -10})
            assert bad_arg.is_error is True

    asyncio.run(_run())


def test_mcp_full_ordering_guardrails_and_confirmation_rules(
    client: TestClient, _wire_mcp_test_db, live_mcp_url: str
) -> None:
    tok_veg = _create_eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    tok_jain = _create_eval_token(client, diet="jain", allergens=[], city="Mumbai", budget=2000)
    tok_fish = _create_eval_token(client, diet="nonveg", allergens=["fish"], city="Bengaluru", budget=2000)
    tok_hv = _create_eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=5000)

    with _wire_mcp_test_db() as db:
        closed_rest = db.scalar(select(Restaurant).where(Restaurant.is_open.is_(False)))
        assert closed_rest is not None
        closed_dish = db.scalar(select(Dish).where(Dish.restaurant_id == closed_rest.id))
        assert closed_dish is not None
        closed_dish_id = closed_dish.id

    async def _run():
        async with TwiggyMcpClient(live_mcp_url, tok_veg) as c_veg, TwiggyMcpClient(
            live_mcp_url, tok_jain
        ) as c_jain, TwiggyMcpClient(live_mcp_url, tok_fish) as c_fish, TwiggyMcpClient(
            live_mcp_url, tok_hv
        ) as c_hv:
            # 1. Veg flow: search -> get_menu -> add_to_cart -> preview -> place -> track -> cancel
            s = await c_veg.call_tool("search_restaurants", {"city": "Bengaluru"})
            assert not s.is_error and s.data["total"] == 18

            m = await c_veg.call_tool("get_menu", {"restaurant_id": "R001"})
            assert not m.is_error and "221B Baker Street" not in m.raw_text

            a = await c_veg.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            assert not a.is_error and a.data["total_amount"] == 343

            a_over = await c_veg.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            assert a_over.is_error and a_over.data["code"] == "BUDGET_EXCEEDED"

            p = await c_veg.call_tool("preview_order", {})
            assert not p.is_error
            conf_id = p.data["confirmation_id"]

            # Cross-user confirmation rejected
            p_cross = await c_jain.call_tool("place_order", {"confirmation_id": conf_id})
            assert p_cross.is_error and p_cross.data["code"] == "CONFIRMATION_INVALID"

            pl = await c_veg.call_tool("place_order", {"confirmation_id": conf_id})
            assert not pl.is_error and pl.data["status"] == "PLACED"
            order_id = pl.data["id"]

            pl_replay = await c_veg.call_tool("place_order", {"confirmation_id": conf_id})
            assert pl_replay.is_error and pl_replay.data["code"] == "CONFIRMATION_ALREADY_USED"

            tr = await c_veg.call_tool("track_order", {"order_id": order_id})
            assert not tr.is_error and tr.data["status"] == "PLACED"
            ca = await c_veg.call_tool("cancel_order", {"order_id": order_id, "reason": "Test"})
            assert not ca.is_error and ca.data["status"] == "CANCELLED"

            # 2. Unsupported fish allergen fails closed
            f_res = await c_fish.call_tool("search_restaurants", {"city": "Bengaluru"})
            assert f_res.is_error and f_res.data["code"] == "UNSUPPORTED_ALLERGEN"

            # 3. Closed restaurant & invalid dish ID
            cl_res = await c_hv.call_tool("add_to_cart", {"dish_id": closed_dish_id, "quantity": 1})
            assert cl_res.is_error and cl_res.data["code"] == "RESTAURANT_CLOSED"

            inv_res = await c_hv.call_tool("add_to_cart", {"dish_id": "D9999", "quantity": 1})
            assert inv_res.is_error and inv_res.data["code"] == "DISH_NOT_FOUND"

            # 4. High-value >₹2,000 blocked via MCP without interactive browser authorization
            hv_add = await c_hv.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 7})
            assert not hv_add.is_error and hv_add.data["requires_high_value_confirm"] is True
            hv_prev = await c_hv.call_tool("preview_order", {})
            assert not hv_prev.is_error
            hv_place = await c_hv.call_tool(
                "place_order", {"confirmation_id": hv_prev.data["confirmation_id"]}
            )
            assert hv_place.is_error and hv_place.data["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

            # 5. Changed cart after preview invalidates confirmation
            await c_hv.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1, "action": "set"})
            p2 = await c_hv.call_tool("preview_order", {})
            c2 = p2.data["confirmation_id"]
            await c_hv.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2, "action": "set"})
            pl2 = await c_hv.call_tool("place_order", {"confirmation_id": c2})
            assert pl2.is_error and pl2.data["code"] == "CONFIRMATION_INVALIDATED"

    asyncio.run(_run())


def test_mcp_concurrent_users_isolated(client: TestClient, live_mcp_url: str) -> None:
    tok_a = _create_eval_token(client, diet="veg", city="Bengaluru", budget=5000)
    tok_b = _create_eval_token(client, diet="veg", city="Bengaluru", budget=5000)

    async def _run():
        async with TwiggyMcpClient(live_mcp_url, tok_a) as ca, TwiggyMcpClient(
            live_mcp_url, tok_b
        ) as cb:
            await asyncio.gather(
                ca.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2}),
                cb.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
            )
            va, vb = await asyncio.gather(
                ca.call_tool("view_cart", {}),
                cb.call_tool("view_cart", {}),
            )
            assert va.data["total_items"] == 2
            assert vb.data["total_items"] == 1

    asyncio.run(_run())
