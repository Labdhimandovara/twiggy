"""Tool authorization, loop limits, and deterministic argument validation."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.agent.confirmation import validate_placement_authorization
from app.agent.constraints import (
    validate_temporary_constraints_for_cart,
    validate_temporary_constraints_for_dish,
)
from app.config import settings
from app.database.models import AgentConversation, User

ALLOWED_MCP_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


def make_tool_signature(tool_name: str, args: dict[str, Any]) -> str:
    """Canonical signature for detecting repeated identical failing tool calls."""
    return f"{tool_name}:{json.dumps(args or {}, sort_keys=True, default=str)}"


def check_tool_authorization(
    *,
    tool_name: str,
    args: dict[str, Any],
    state: dict[str, Any],
    db: Session,
    user: User,
    conv: AgentConversation,
) -> tuple[bool, str | None, str | None]:
    """Enforce deterministic Python authorization before any MCP tool runs.

    Returns (allowed, error_code, error_message).
    """
    if tool_name not in ALLOWED_MCP_TOOLS:
        return False, "TOOL_NOT_ALLOWED", f"Tool '{tool_name}' is not an allowed MCP tool."

    if state.get("block_further_tools"):
        return (
            False,
            "TURN_TOOL_STOPPED",
            "Tool execution is paused for this turn (awaiting user review or limit reached).",
        )

    tool_count = int(state.get("tool_execution_count", 0))
    if tool_count >= settings.agent_max_tool_calls:
        return (
            False,
            "MAX_TOOL_CALLS_EXCEEDED",
            f"Maximum tool calls per turn ({settings.agent_max_tool_calls}) reached.",
        )

    sig = make_tool_signature(tool_name, args)
    if sig in (state.get("recent_tool_signatures") or []):
        return (
            False,
            "REPEATED_TOOL_CALL",
            f"Repeated identical failing call to '{tool_name}' blocked to prevent loops.",
        )

    if tool_name == "search_restaurants":
        search_calls = int(state.get("search_calls_in_turn", 0))
        if search_calls >= 2:
            return (
                False,
                "SEARCH_LIMIT_REACHED",
                "Already searched twice this turn. Stop searching and respond honestly with the results or safe alternatives.",
            )

    if tool_name == "add_to_cart":
        action_op = str(args.get("action") or "add").lower()
        dish_id = str(args.get("dish_id") or "")
        temp_constraints = dict(conv.constraints_json or {})
        if action_op in ("add", "set") and dish_id and temp_constraints:
            allowed, code, msg = validate_temporary_constraints_for_dish(db, dish_id, temp_constraints)
            if not allowed:
                return False, code, msg

    if tool_name in ("preview_order", "place_order"):
        temp_constraints = dict(conv.constraints_json or {})
        if temp_constraints:
            allowed_cart, code_cart, msg_cart = validate_temporary_constraints_for_cart(
                db, user, temp_constraints
            )
            if not allowed_cart:
                return False, code_cart, msg_cart

    if tool_name == "place_order":
        allowed, code, msg = validate_placement_authorization(
            db,
            user,
            conv,
            requested_confirmation_id=args.get("confirmation_id"),
            user_message=str(state.get("user_message") or ""),
            approved_confirmation_id=state.get("approved_confirmation_id"),
        )
        if not allowed:
            return False, code, msg

    return True, None, None
