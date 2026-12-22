"""Typed LangGraph state definition for Twiggy Genie."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class GenieAgentState(TypedDict, total=False):
    """Explicit state passed between LangGraph nodes.

    Never stores raw Bearer tokens, passwords, or Gemini API keys.
    """

    conversation_id: str
    user_id: str
    user_profile: dict[str, Any]
    user_message: str
    approved_confirmation_id: str | None

    messages: Annotated[list[BaseMessage], add_messages]

    # Extracted & persisted multi-turn constraints
    current_intent: str
    requested_cuisine: str | None
    dish_preferences: str | None
    dietary_restrictions: list[str]
    allergen_exclusions: list[str]
    total_order_budget: int | None
    per_item_price_limit: int | None
    max_eta_minutes: int | None
    spice_preference: int | None

    # Multi-turn selection context
    selected_restaurant_id: str | None
    selected_dishes: list[dict[str, Any]]
    last_results: list[dict[str, Any]]
    pending_clarification: str | None

    # Trusted commerce & confirmation state (never LLM-assigned)
    latest_cart: dict[str, Any] | None
    pending_preview: dict[str, Any] | None
    confirmation_state: str
    pending_confirmation_id: str | None
    high_value_authorized: bool
    latest_order_id: str | None

    # Loop & safety controls
    tool_execution_count: int
    search_calls_in_turn: int
    iteration_count: int
    recent_tool_signatures: list[str]
    block_further_tools: bool
    final_response: str
    error: dict[str, Any] | None
