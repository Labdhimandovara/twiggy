"""Phase 5.3 reliability tests: persistent PG idempotency, checkout constraint revalidation, and SSE interruption recovery."""

from __future__ import annotations

import json
import uuid

import httpx
from sqlalchemy import select

from app.agent.idempotency import claim_operation, complete_operation, fail_operation
from app.database.models import Dish, Restaurant, User


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in raw.replace("\r\n", "\n").split("\n\n"):
        if not frame.strip():
            continue
        ev_type = "message"
        data_lines: list[str] = []
        for line in frame.split("\n"):
            if line.startswith(":") or not line.strip():
                continue
            if line.startswith("event:"):
                ev_type = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_type, json.loads("\n".join(data_lines))))
    return events


def test_persistent_pg_idempotency_survives_restart_and_detects_conflict(live_test_server):
    """OperationRecord persists completed responses in PostgreSQL and rejects mismatched payloads."""
    _, base_url, TestSessionLocal = live_test_server
    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}
        me = client.get("/api/auth/me", headers=headers).json()
        user_id = uuid.UUID(me["user_id"])

    req_key = f"op-{uuid.uuid4()}"
    with TestSessionLocal() as db1:
        st1, res1 = claim_operation(
            db1,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
            request_payload={"message": "hello"},
        )
        assert st1 == "CLAIMED"
        assert res1 is None
        complete_operation(
            db1,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
            response_json=[["done", {"final_text": "persisted"}]],
        )

    # New DB session (simulates server restart) replays COMPLETED record
    with TestSessionLocal() as db2:
        st2, res2 = claim_operation(
            db2,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
            request_payload={"message": "hello"},
        )
        assert st2 == "COMPLETED"
        assert res2 == [["done", {"final_text": "persisted"}]]

        # Reusing same key with different payload returns CONFLICT
        st3, _ = claim_operation(
            db2,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
            request_payload={"message": "different"},
        )
        assert st3 == "CONFLICT"


def test_failed_operation_allows_safe_retry_after_interruption(live_test_server):
    """If an interrupted operation is marked FAILED, a retry with same client_request_id can re-claim."""
    _, base_url, TestSessionLocal = live_test_server
    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
        user_id = uuid.UUID(me["user_id"])

    req_key = f"fail-{uuid.uuid4()}"
    with TestSessionLocal() as db:
        st1, _ = claim_operation(
            db,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
            request_payload={"message": "add item"},
        )
        assert st1 == "CLAIMED"
        fail_operation(
            db,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
        )
        st2, _ = claim_operation(
            db,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=req_key,
            request_payload={"message": "add item"},
        )
        assert st2 == "CLAIMED"


def test_temporary_constraints_enforced_at_final_checkout_after_conversation_change(live_test_server):
    """Changing conversation constraints to Jain/budget blocks preview_order on an existing incompatible cart."""
    _, base_url, TestSessionLocal = live_test_server
    with TestSessionLocal() as db:
        non_jain_veg = db.scalar(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.jain_friendly.is_(False),
                Dish.price <= 400,
            )
            .limit(1)
        )
        assert non_jain_veg is not None

    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # Turn 1: Add non-Jain veg dish
        r1 = client.post(
            "/api/chat/stream",
            headers=headers,
            json={
                "message": f"Add {non_jain_veg.name}",
                "action": {"type": "add_to_cart", "dish_id": non_jain_veg.id, "quantity": 1},
            },
        )
        assert r1.status_code == 200
        ev1 = _parse_sse(r1.text)
        conv_id = next(d["conversation_id"] for t, d in ev1 if t == "conversation_started")

        # Turn 2: User switches conversation constraint to Jain and triggers preview_order via UI action
        r2 = client.post(
            "/api/chat/stream",
            headers=headers,
            json={
                "conversation_id": conv_id,
                "message": "Actually I only want jain food, preview my order",
                "action": {"type": "preview_order"},
            },
        )
        assert r2.status_code == 200
        ev2 = _parse_sse(r2.text)
        assert any(t == "tool_failed" and d.get("code") == "DIET_CONFLICT" for t, d in ev2), f"ev1={ev1} ev2={ev2}"
        assert not any(t == "order_preview" for t, _ in ev2)


def test_deliberate_sse_interruption_and_cart_reconciliation(live_test_server):
    """Closing an SSE stream early still allows clean cart reconciliation via /api/cart."""
    _, base_url, TestSessionLocal = live_test_server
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
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}
        req_id = str(uuid.uuid4())

        # Deliberately abort reading SSE stream after first line
        with client.stream(
            "POST",
            "/api/chat/stream",
            headers=headers,
            json={
                "message": f"Add {dish.name}",
                "client_request_id": req_id,
                "action": {"type": "add_to_cart", "dish_id": dish.id, "quantity": 1},
            },
        ) as stream_resp:
            assert stream_resp.status_code == 200
            for _ in stream_resp.iter_lines():
                break  # abrupt client disconnect

        # Cart reconciliation endpoint remains consistent and functional
        cart_resp = client.get("/api/cart", headers=headers)
        assert cart_resp.status_code == 200
        assert cart_resp.json()["total_items"] in (0, 1)
