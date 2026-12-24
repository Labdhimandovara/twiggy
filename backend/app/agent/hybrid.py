"""Hybrid deterministic action router bypassing unnecessary Gemini calls via /mcp."""

from __future__ import annotations

import re
import time
from typing import Any, Awaitable, Callable

from sqlalchemy.orm import Session

from app.agent.confirmation import is_unambiguous_approval, validate_placement_authorization
from app.agent.policies import check_tool_authorization
from app.agent.telemetry import TurnMetrics
from app.database.models import AgentConversation, User
from app.mcp.client import TwiggyMcpClient

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

_VIEW_CART_RE = re.compile(
    r"^\s*(what\s+is\s+(my|in\s+my)\s+cart(\s+total)?|view\s+(my\s+)?cart|show\s+(my\s+)?cart|check\s+cart|mera\s+cart\s+dikhao|cart\s+mein\s+kya\s+hai|मेरा\s+कार्ट\s+दिखाओ)\s*[?!.]*\s*$",
    re.I,
)
_PREVIEW_RE = re.compile(
    r"^\s*(preview\s+(my\s+)?(order|checkout)|checkout(\s+preview)?|proceed\s+to\s+checkout|show\s+order\s+preview|order\s+preview\s+dikhao|ऑर्डर\s+प्रिव्यू\s+दिखाओ)\s*[?!.]*\s*$",
    re.I,
)
_TRACK_RE = re.compile(
    r"^\s*(where\s+is\s+my\s+order|track\s+(my\s+)?order|mera\s+order\s+(kahan\s+hai|track\s+karo)|मेरा\s+ऑर्डर\s+ट्रैक\s+करो)\s*[?!.]*\s*$",
    re.I,
)
_CANCEL_RE = re.compile(
    r"^\s*(cancel\s+(my\s+)?order|mera\s+order\s+cancel\s+karo|मेरा\s+ऑर्डर\s+कैंसल\s+करो)\s*[?!.]*\s*$",
    re.I,
)
_CLEAR_CART_RE = re.compile(
    r"^\s*(clear\s+(my\s+)?cart|empty\s+(my\s+)?cart|cart\s+khali\s+karo|कार्ट\s+खाली\s+करो)\s*[?!.]*\s*$",
    re.I,
)
_GROUP_PLAN_RE = re.compile(
    r"\b(group\s+(meal|order|plan)|(\d+|two|three|four|five|six)\s+(people|log|friends|guests)|for\s+(\d+|three|four|five|six)\s+people)\b",
    re.I,
)
_COMBO_RE = re.compile(
    r"\b(combo|complete\s+.{0,25}\b(meal|dinner|lunch|breakfast)|main\s+course.{0,30}\b(bread|dessert)|breakfast\s+for\s+two|fastest\s+suitable\s+meal|meal\s+under\s+₹?\d+)\b",
    re.I,
)


def detect_intelligence_intent(message: str) -> str | None:
    """Return 'group_plan' or 'combo' when message clearly requests Phase 7 optimization."""
    text = (message or "").strip()
    if not text:
        return None
    if _GROUP_PLAN_RE.search(text):
        return "group_plan"
    if _COMBO_RE.search(text):
        return "combo"
    return None
_ORDINAL_ADD_RE = re.compile(
    r"^\s*add\s+(one|1|two|2|three|3)?\s*(?:of\s+)?(?:the\s+)?(first|1st|second|2nd|third|3rd|last)\s+(?:dish|item|one|option)(?:\s+to\s+(?:my\s+)?cart)?\s*[!.]*\s*$",
    re.I,
)
_WORD_NUM = {"one": 1, "1": 1, "two": 2, "2": 2, "three": 3, "3": 3}


def resolve_deterministic_action(
    *,
    message: str,
    structured_action: dict[str, Any] | None,
    approved_confirmation_id: str | None,
    conv: AgentConversation,
) -> tuple[str, dict[str, Any]] | None:
    """Return (mcp_tool_name, args) for unambiguous actions, or None to use Gemini."""
    constraints = dict(conv.constraints_json or {})
    req_budget = constraints.get("total_order_budget")

    if structured_action and isinstance(structured_action, dict):
        atype = str(structured_action.get("type") or "")
        if atype == "view_cart":
            return "view_cart", {}
        if atype == "clear_cart":
            return "add_to_cart", {"action": "clear"}
        if atype == "remove_item" and structured_action.get("dish_id"):
            return "add_to_cart", {"action": "remove", "dish_id": str(structured_action["dish_id"])}
        if atype == "set_quantity" and structured_action.get("dish_id"):
            args: dict[str, Any] = {
                "action": "set",
                "dish_id": str(structured_action["dish_id"]),
                "quantity": int(structured_action.get("quantity", 1)),
            }
            if req_budget:
                args["request_budget"] = int(req_budget)
            return "add_to_cart", args
        if atype == "add_to_cart" and structured_action.get("dish_id"):
            args = {
                "action": "add",
                "dish_id": str(structured_action["dish_id"]),
                "quantity": int(structured_action.get("quantity", 1)),
            }
            if req_budget:
                args["request_budget"] = int(req_budget)
            return "add_to_cart", args
        if atype == "preview_order":
            args = {"request_budget": int(req_budget)} if req_budget else {}
            return "preview_order", args
        if atype == "place_order" and (
            approved_confirmation_id or structured_action.get("confirmation_id")
        ):
            return "place_order", {
                "confirmation_id": str(
                    approved_confirmation_id or structured_action.get("confirmation_id")
                )
            }
        if atype == "track_order" and (structured_action.get("order_id") or conv.latest_order_id):
            return "track_order", {
                "order_id": str(structured_action.get("order_id") or conv.latest_order_id)
            }
        if atype == "cancel_order" and (structured_action.get("order_id") or conv.latest_order_id):
            return "cancel_order", {
                "order_id": str(structured_action.get("order_id") or conv.latest_order_id)
            }

    # Explicit frontend Confirm & Place Order button with approved_confirmation_id
    if approved_confirmation_id and conv.confirmation_state in (
        "AWAITING_CONFIRMATION",
        "AUTHORIZED",
    ):
        return "place_order", {"confirmation_id": approved_confirmation_id}

    # Unambiguous natural-language commands
    if _VIEW_CART_RE.match(message):
        return "view_cart", {}
    if _PREVIEW_RE.match(message):
        args = {"request_budget": int(req_budget)} if req_budget else {}
        return "preview_order", args
    if _CLEAR_CART_RE.match(message):
        return "add_to_cart", {"action": "clear"}
    if _TRACK_RE.match(message) and conv.latest_order_id:
        return "track_order", {"order_id": str(conv.latest_order_id)}
    if _CANCEL_RE.match(message) and conv.latest_order_id:
        return "cancel_order", {"order_id": str(conv.latest_order_id)}

    if is_unambiguous_approval(message) and conv.confirmation_state in (
        "AWAITING_CONFIRMATION",
        "AUTHORIZED",
    ):
        token = constraints.get("active_confirmation_token")
        if token:
            return "place_order", {"confirmation_id": str(token)}

    m_ord = _ORDINAL_ADD_RE.match(message)
    if m_ord:
        last_results = list(constraints.get("last_results") or [])
        if last_results:
            qty = _WORD_NUM.get((m_ord.group(1) or "1").lower(), 1)
            ord_tok = m_ord.group(2).lower()
            idx_map = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": len(last_results) - 1}
            idx = idx_map.get(ord_tok)
            if idx is not None and 0 <= idx < len(last_results):
                dish_id = last_results[idx].get("dish_id")
                if dish_id:
                    args = {"action": "add", "dish_id": str(dish_id), "quantity": qty}
                    if req_budget:
                        args["request_budget"] = int(req_budget)
                    return "add_to_cart", args

    return None


def render_deterministic_reply(tool_name: str, data: dict[str, Any]) -> str:
    """Format a concise, grounded user reply from structured MCP tool output."""
    if tool_name == "view_cart":
        items = data.get("items") or []
        if not items:
            return "Your cart is currently empty."
        lines = [f"Your cart ({data.get('restaurant_name', 'Restaurant')}):"]
        for it in items:
            lines.append(f"- {it.get('quantity')} × {it.get('dish_name')} = ₹{it.get('line_total')}")
        lines.append(f"Total: ₹{data.get('total_amount')} · Remaining budget: ₹{data.get('remaining_budget')}")
        return "\n".join(lines)

    if tool_name == "add_to_cart":
        items = data.get("items") or []
        if not items:
            return "Your cart has been cleared."
        return (
            f"Updated your cart ({data.get('restaurant_name')}): "
            f"{data.get('total_items')} item(s), total ₹{data.get('total_amount')} "
            f"(remaining budget: ₹{data.get('remaining_budget')})."
        )

    if tool_name == "preview_order":
        lines = [
            f"Order Preview (Simulated) — {data.get('restaurant_name')}",
            f"Total: ₹{data.get('total_amount')} · Delivery to: {data.get('delivery_address')} · ETA: {data.get('estimated_delivery_minutes')} mins",
        ]
        if data.get("requires_high_value_confirm") and not data.get("high_value_confirmed"):
            lines.append("High-value order (> ₹2,000): please complete browser high-value authorization before confirming.")
        else:
            lines.append("Please click Confirm & Place Order or reply 'Yes, place the order' to confirm.")
        return "\n".join(lines)

    if tool_name == "place_order":
        return (
            f"Your simulated order has been placed! Order ID: `{data.get('id') or data.get('order_id')}`, "
            f"Status: {data.get('status')}, Total: ₹{data.get('total_amount')}."
        )

    if tool_name == "track_order":
        return (
            f"Order `{data.get('id')}` status: **{data.get('status')}** "
            f"(ETA: {data.get('eta_minutes')} mins, can_cancel={data.get('can_cancel')})."
        )

    if tool_name == "cancel_order":
        return f"Simulated order `{data.get('id')}` has been cancelled (Status: {data.get('status')})."

    return "Done."
