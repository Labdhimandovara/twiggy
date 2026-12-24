"""Phase 5.2 regression tests: hybrid MCP routing, idempotency, temporary constraints, and concurrency."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
from sqlalchemy import select

from app.agent.constraints import (
    extract_temporary_constraints,
    validate_temporary_constraints_for_dish,
)
from app.database.models import Dish, Restaurant


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for frame in raw.replace("\r\n", "\n").split("\n\n"):
        if not frame.strip():
            continue
        ev_type = "message"
        data_lines: list[str] = []
        for line in frame.split("\n"):
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                ev_type = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_type, json.loads("\n".join(data_lines))))
    return events


def test_hybrid_deterministic_routing_skips_gemini_and_uses_mcp(live_test_server):
    """Unambiguous cart/order actions execute through /mcp with zero Gemini invocations."""
    live_app, base_url, TestSessionLocal = live_test_server
    llm_calls = 0

    def _fail_if_called():
        nonlocal llm_calls
        llm_calls += 1
        raise AssertionError("Gemini LLM must not be called for deterministic hybrid actions")

    prev_factory = getattr(live_app.state, "llm_factory", None)
    live_app.state.llm_factory = _fail_if_called
    try:
        with TestSessionLocal() as db:
            dish = db.scalar(
                select(Dish)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(
                    Restaurant.city == "Bengaluru",
                    Restaurant.is_open.is_(True),
                    Dish.veg_type == "veg",
                    Dish.price <= 300,
                )
                .limit(1)
            )
            assert dish is not None

        with httpx.Client(base_url=base_url, timeout=30.0) as client:
            tok = client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            ).json()["token"]
            headers = {"Authorization": f"Bearer {tok}"}

            # 1. Structured add_to_cart via hybrid router -> MCP
            r1 = client.post(
                "/api/chat/stream",
                headers=headers,
                json={
                    "message": f"Add {dish.name} to cart",
                    "action": {"type": "add_to_cart", "dish_id": dish.id, "quantity": 1},
                },
            )
            assert r1.status_code == 200
            ev1 = _parse_sse(r1.text)
            assert any(t == "tool_completed" and d.get("tool") == "add_to_cart" for t, d in ev1)
            assert any(t == "cart_updated" for t, _ in ev1)
            conv_id = next(d["conversation_id"] for t, d in ev1 if t == "conversation_started")

            # 2. Natural-language unambiguous "what is my cart total" -> MCP view_cart
            r2 = client.post(
                "/api/chat/stream",
                headers=headers,
                json={"message": "What is my cart total?", "conversation_id": conv_id},
            )
            assert r2.status_code == 200
            ev2 = _parse_sse(r2.text)
            assert any(t == "tool_completed" and d.get("tool") == "view_cart" for t, d in ev2)

            # 3. Clear cart -> MCP add_to_cart(action="clear")
            r3 = client.post(
                "/api/chat/stream",
                headers=headers,
                json={"message": "clear my cart", "conversation_id": conv_id},
            )
            assert r3.status_code == 200
            ev3 = _parse_sse(r3.text)
            assert any(t == "tool_completed" and d.get("tool") == "add_to_cart" for t, d in ev3)
            assert llm_calls == 0
    finally:
        live_app.state.llm_factory = prev_factory


def test_client_request_id_prevents_duplicate_mutations(live_test_server):
    """Retrying the exact client_request_id replays cached SSE events without adding twice."""
    _, base_url, TestSessionLocal = live_test_server
    with TestSessionLocal() as db:
        dish = db.scalar(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.price <= 250,
            )
            .limit(1)
        )
        assert dish is not None

    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}
        req_id = str(uuid.uuid4())
        payload = {
            "message": f"Add {dish.name}",
            "client_request_id": req_id,
            "action": {"type": "add_to_cart", "dish_id": dish.id, "quantity": 1},
        }
        r1 = client.post("/api/chat/stream", headers=headers, json=payload)
        assert r1.status_code == 200
        r2 = client.post("/api/chat/stream", headers=headers, json=payload)
        assert r2.status_code == 200

        cart_resp = client.get("/api/cart", headers=headers)
        assert cart_resp.status_code == 200
        items = cart_resp.json()["items"]
        assert len(items) == 1
        assert items[0]["quantity"] == 1


def test_temporary_jain_and_peanut_constraints_block_non_matching_dish(live_test_server):
    """Temporary session constraints extracted from chat block incompatible add_to_cart calls."""
    _, _, TestSessionLocal = live_test_server
    with TestSessionLocal() as db:
        non_jain_veg = db.scalar(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.jain_friendly.is_(False),
            )
            .limit(1)
        )
        assert non_jain_veg is not None

        extracted = extract_temporary_constraints(
            "Find jain food without peanuts under 300 within 25 minutes",
            {},
            profile_diet="nonveg",
        )
        assert extracted["temp_diet"] == "jain"
        assert "peanut" in extracted["temp_allergens"]
        assert extracted["total_order_budget"] == 300
        assert extracted["max_eta_minutes"] == 25

        ok, code, _ = validate_temporary_constraints_for_dish(db, non_jain_veg.id, extracted)
        assert not ok
        assert code == "DIET_CONFLICT"


def test_concurrent_chat_requests_same_conversation_serialize_safely(live_test_server):
    """Two simultaneous requests on the same conversation serialize without 500 errors."""
    _, base_url, TestSessionLocal = live_test_server
    with TestSessionLocal() as db:
        dish = db.scalar(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.price <= 200,
            )
            .limit(1)
        )
        assert dish is not None

    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        r_init = client.post(
            "/api/chat/stream",
            headers=headers,
            json={"message": "What is in my cart?"},
        )
        assert r_init.status_code == 200
        conv_id = next(
            d["conversation_id"]
            for t, d in _parse_sse(r_init.text)
            if t == "conversation_started"
        )

        def _fire(idx: int):
            return client.post(
                "/api/chat/stream",
                headers=headers,
                json={
                    "message": f"Add item {idx}",
                    "conversation_id": conv_id,
                    "action": {"type": "add_to_cart", "dish_id": dish.id, "quantity": 1},
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            res1, res2 = list(pool.map(_fire, [1, 2]))

        assert res1.status_code == 200
        assert res2.status_code == 200
        cart_resp = client.get("/api/cart", headers=headers)
        assert cart_resp.status_code == 200
        assert cart_resp.json()["items"][0]["quantity"] == 2
