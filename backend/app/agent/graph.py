"""LangGraph workflow orchestrating Twiggy Genie over official MCP tools."""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any, Awaitable, Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.confirmation import sync_confirmation_state
from app.agent.constraints import extract_temporary_constraints
from app.agent.hybrid import render_deterministic_reply
from app.agent.policies import check_tool_authorization, make_tool_signature
from app.agent.prompts import GENIE_SYSTEM_PROMPT, build_context_banner, extract_text_from_content
from app.agent.state import GenieAgentState
from app.agent.telemetry import TurnMetrics
from app.agent.tools import mcp_tools_to_openai_dicts
from app.config import settings
from app.database.models import AgentConversation, OrderConfirmation, User
from app.mcp.client import TwiggyMcpClient
from app.orders.confirmation import hash_confirmation_token

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

_BUDGET_RE = re.compile(r"(?:under|below|within|max|budget|₹|rs\.?)\s*(\d{2,5})", re.IGNORECASE)
_ETA_RE = re.compile(r"(?:within|under|in)\s*(\d{1,3})\s*(?:min|mins|minutes)", re.IGNORECASE)


def _extract_constraints_from_text(text: str, existing: dict[str, Any]) -> dict[str, Any]:
    """Conservatively extract explicit budget/ETA/spice hints without weakening profile rules."""
    updated = dict(existing or {})
    m_budget = _BUDGET_RE.search(text or "")
    if m_budget:
        val = int(m_budget.group(1))
        if 50 <= val <= 50000:
            updated["total_order_budget"] = val
    m_eta = _ETA_RE.search(text or "")
    if m_eta:
        eta = int(m_eta.group(1))
        if 5 <= eta <= 180:
            updated["max_eta_minutes"] = eta
    low = (text or "").lower()
    if "less spicy" in low or "mild" in low or "kam teekha" in low:
        updated["spice_preference"] = 1
    elif "spicy" in low or "teekha" in low:
        updated["spice_preference"] = 4
    return updated


def _compact_tool_result_for_llm(tool_name: str, data: dict[str, Any], raw_text: str) -> str:
    """Compact verbose search/menu payloads for Gemini context without altering MCP wire data."""
    if tool_name == "search_restaurants" and isinstance(data, dict):
        rests = []
        for r in (data.get("restaurants") or [])[:8]:
            dishes = [
                {
                    "dish_id": d.get("dish_id"),
                    "name": d.get("name"),
                    "price": d.get("price"),
                    "veg_type": d.get("veg_type"),
                    "jain_friendly": d.get("jain_friendly"),
                    "allergens": d.get("allergens"),
                    "spice_level": d.get("spice_level"),
                    "rating": d.get("rating"),
                }
                for d in (r.get("matching_dishes") or [])[:2]
            ]
            rests.append(
                {
                    "restaurant_id": r.get("restaurant_id"),
                    "name": r.get("name"),
                    "cuisine": r.get("cuisine"),
                    "rating": r.get("rating"),
                    "eta_min": r.get("estimated_delivery_minutes"),
                    "matching_dishes": dishes,
                }
            )
        return json.dumps({"total": data.get("total", len(rests)), "restaurants": rests})
    if tool_name == "get_menu" and isinstance(data, dict):
        dishes = [
            {
                "dish_id": d.get("dish_id"),
                "name": d.get("name"),
                "price": d.get("price"),
                "veg_type": d.get("veg_type"),
                "jain_friendly": d.get("jain_friendly"),
                "allergens": d.get("allergens"),
                "spice_level": d.get("spice_level"),
                "rating": d.get("rating"),
            }
            for d in (data.get("dishes") or [])[:12]
        ]
        rest = data.get("restaurant") or {}
        return json.dumps(
            {
                "restaurant": {
                    "restaurant_id": rest.get("restaurant_id"),
                    "name": rest.get("name"),
                    "eta_min": rest.get("estimated_delivery_minutes"),
                },
                "dishes": dishes,
            }
        )
    return raw_text


def build_genie_graph(
    *,
    llm: Any,
    mcp_client: TwiggyMcpClient,
    mcp_tools_raw: list[Any],
    db: Session,
    user: User,
    conv: AgentConversation,
    metrics: TurnMetrics,
    emit: EventCallback,
    tool_trace_out: list[dict[str, Any]],
):
    """Compile a request-scoped LangGraph StateGraph bound to verified MCP tools."""
    if mcp_tools_raw and isinstance(mcp_tools_raw[0], dict):
        tool_schemas = mcp_tools_raw
    else:
        tool_schemas = mcp_tools_to_openai_dicts(mcp_tools_raw)
    llm_with_tools = llm.bind_tools(tool_schemas)

    async def validate_input(state: GenieAgentState) -> dict[str, Any]:
        msg = (state.get("user_message") or "").strip()
        if not msg:
            return {
                "error": {"code": "INVALID_INPUT", "message": "Message cannot be empty."},
                "final_response": "Please enter a food request or question.",
            }
        return {"iteration_count": 0, "tool_execution_count": 0, "recent_tool_signatures": []}

    async def extract_constraints(state: GenieAgentState) -> dict[str, Any]:
        if state.get("error"):
            return {}
        profile_dict = state.get("user_profile") or {}
        constraints = extract_temporary_constraints(
            state.get("user_message", ""),
            dict(conv.constraints_json or {}),
            profile_diet=profile_dict.get("diet"),
        )
        conv.constraints_json = constraints
        db.commit()
        return {
            "total_order_budget": constraints.get("total_order_budget"),
            "max_eta_minutes": constraints.get("max_eta_minutes"),
            "spice_preference": constraints.get("spice_preference"),
            "last_results": list(constraints.get("last_results") or []),
            "confirmation_state": sync_confirmation_state(db, conv),
        }

    async def agent_reason(state: GenieAgentState) -> dict[str, Any]:
        if state.get("error"):
            return {}
        iteration = int(state.get("iteration_count", 0)) + 1
        if iteration > settings.agent_max_iterations:
            return {
                "iteration_count": iteration,
                "final_response": "I reached the maximum reasoning steps for this turn. Please clarify or try a simpler request.",
            }

        profile_dict = state.get("user_profile") or {}
        context_banner = build_context_banner(
            user_profile=profile_dict,
            confirmation_state=sync_confirmation_state(db, conv),
            constraints={
                k: v
                for k, v in (conv.constraints_json or {}).items()
                if k != "last_results"
            },
            last_results=state.get("last_results") or [],
        )
        prompt_messages = [
            SystemMessage(content=f"{GENIE_SYSTEM_PROMPT}\n\n{context_banner}"),
            *list(state.get("messages") or []),
        ]

        metrics.model_invocations += 1
        full_chunk: Any = None
        streamed_text_parts: list[str] = []

        if hasattr(llm_with_tools, "astream"):
            async for chunk in llm_with_tools.astream(prompt_messages):
                full_chunk = chunk if full_chunk is None else full_chunk + chunk
                delta = extract_text_from_content(getattr(chunk, "content", None))
                if delta:
                    metrics.mark_first_text()
                    streamed_text_parts.append(delta)
                    await emit("assistant_text_delta", {"delta": delta})
        else:
            full_chunk = await llm_with_tools.ainvoke(prompt_messages)
            delta = extract_text_from_content(getattr(full_chunk, "content", None))
            if delta:
                metrics.mark_first_text()
                streamed_text_parts.append(delta)
                await emit("assistant_text_delta", {"delta": delta})

        usage = getattr(full_chunk, "usage_metadata", None)
        if isinstance(usage, dict):
            metrics.add_usage(usage)

        tool_calls = list(getattr(full_chunk, "tool_calls", None) or [])
        text_out = "".join(streamed_text_parts) or extract_text_from_content(
            getattr(full_chunk, "content", None)
        )
        ai_msg = AIMessage(content=text_out, tool_calls=tool_calls)

        return {
            "messages": [ai_msg],
            "iteration_count": iteration,
            "final_response": text_out if not tool_calls else state.get("final_response", ""),
        }

    async def authorize_and_execute_tools(state: GenieAgentState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        last_ai = messages[-1] if messages else None
        tool_calls = list(getattr(last_ai, "tool_calls", None) or [])

        tool_messages: list[ToolMessage] = []
        tool_count = int(state.get("tool_execution_count", 0))
        search_calls = int(state.get("search_calls_in_turn", 0))
        recent_sigs = list(state.get("recent_tool_signatures") or [])
        last_results = list(state.get("last_results") or [])
        block_further = bool(state.get("block_further_tools", False))
        latest_cart = state.get("latest_cart")
        pending_preview = state.get("pending_preview")
        latest_order_id = state.get("latest_order_id")
        had_error = False
        short_circuit_text: str | None = None

        for tc in tool_calls:
            tc_name = str(tc.get("name") or "")
            tc_args = dict(tc.get("args") or {})
            tc_id = str(tc.get("id") or str(uuid.uuid4()))

            # Inject active temporary constraints so MCP tools never weaken session rules
            cjson_active = dict(conv.constraints_json or {})
            if tc_name in ("search_restaurants", "get_menu"):
                if cjson_active.get("temp_diet") and not tc_args.get("dietary"):
                    tc_args["dietary"] = cjson_active["temp_diet"]
                if cjson_active.get("temp_allergens"):
                    existing_all = list(tc_args.get("allergens") or [])
                    for a in cjson_active["temp_allergens"]:
                        if a not in existing_all:
                            existing_all.append(a)
                    tc_args["allergens"] = existing_all
                if tc_name == "search_restaurants":
                    if cjson_active.get("max_eta_minutes") and tc_args.get("max_eta_minutes") is None:
                        tc_args["max_eta_minutes"] = cjson_active["max_eta_minutes"]
                    if cjson_active.get("total_order_budget") and tc_args.get("max_price") is None:
                        tc_args["max_price"] = cjson_active["total_order_budget"]
            elif tc_name in ("add_to_cart", "preview_order"):
                if cjson_active.get("total_order_budget") and tc_args.get("order_budget") is None:
                    tc_args["order_budget"] = cjson_active["total_order_budget"]

            allowed, err_code, err_msg = check_tool_authorization(
                tool_name=tc_name,
                args=tc_args,
                state={
                    **state,
                    "tool_execution_count": tool_count,
                    "search_calls_in_turn": search_calls,
                    "recent_tool_signatures": recent_sigs,
                    "block_further_tools": block_further,
                },
                db=db,
                user=user,
                conv=conv,
            )

            if not allowed:
                had_error = True
                await emit(
                    "tool_failed",
                    {"tool": tc_name, "code": err_code, "message": err_msg},
                )
                if err_code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                    await emit(
                        "high_value_confirmation_required",
                        {
                            "confirmation_id": str(conv.pending_confirmation_id),
                            "message": err_msg,
                        },
                    )
                elif err_code in ("EXPLICIT_APPROVAL_REQUIRED", "CONFIRMATION_REQUIRED"):
                    await emit(
                        "confirmation_required",
                        {
                            "confirmation_id": str(conv.pending_confirmation_id)
                            if conv.pending_confirmation_id
                            else None,
                            "message": err_msg,
                        },
                    )
                tool_trace_out.append(
                    {"tool": tc_name, "status": "blocked", "code": err_code, "message": err_msg}
                )
                metrics.error_codes.append(str(err_code))
                tool_messages.append(
                    ToolMessage(
                        tool_call_id=tc_id,
                        name=tc_name,
                        content=json.dumps({"error": {"code": err_code, "message": err_msg}}),
                    )
                )
                continue

            await emit("tool_started", {"tool": tc_name, "args": tc_args})
            t0 = time.perf_counter()
            result = await mcp_client.call_tool(tc_name, tc_args)
            dur_ms = (time.perf_counter() - t0) * 1000
            tool_count += 1
            if tc_name == "search_restaurants":
                search_calls += 1

            if result.is_error:
                had_error = True
                if isinstance(result.data, dict) and isinstance(result.data.get("error"), dict):
                    err_obj = result.data["error"]
                elif isinstance(result.data, dict):
                    err_obj = result.data
                else:
                    err_obj = {}
                code = str(err_obj.get("code", "MCP_TOOL_ERROR"))
                msg = str(err_obj.get("message", result.raw_text))
                metrics.record_tool(tc_name, dur_ms, error_code=code)
                recent_sigs.append(make_tool_signature(tc_name, tc_args))
                await emit("tool_failed", {"tool": tc_name, "code": code, "message": msg})
                if code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                    await emit(
                        "high_value_confirmation_required",
                        {
                            "confirmation_id": str(conv.pending_confirmation_id)
                            if conv.pending_confirmation_id
                            else None,
                            "message": msg,
                        },
                    )
                tool_trace_out.append(
                    {"tool": tc_name, "status": "error", "code": code, "duration_ms": round(dur_ms, 2)}
                )
                tool_messages.append(
                    ToolMessage(tool_call_id=tc_id, name=tc_name, content=result.raw_text)
                )
                continue

            metrics.record_tool(tc_name, dur_ms)
            await emit(
                "tool_completed",
                {"tool": tc_name, "duration_ms": round(dur_ms, 2)},
            )
            tool_trace_out.append(
                {"tool": tc_name, "status": "ok", "duration_ms": round(dur_ms, 2)}
            )

            data = result.data or {}
            # Update trusted state & emit structured domain events
            if tc_name == "search_restaurants":
                restaurants = data.get("restaurants") or []
                new_opts: list[dict[str, Any]] = []
                for rest in restaurants:
                    for d in (rest.get("matching_dishes") or [])[:3]:
                        new_opts.append(
                            {
                                "restaurant_id": rest.get("restaurant_id"),
                                "restaurant_name": rest.get("name"),
                                "dish_id": d.get("dish_id"),
                                "dish_name": d.get("name"),
                                "price": d.get("price"),
                            }
                        )
                if new_opts:
                    last_results = new_opts
                    cjson = dict(conv.constraints_json or {})
                    cjson["last_results"] = last_results[:10]
                    conv.constraints_json = cjson
                    db.commit()
                await emit("recommendations", data)

            elif tc_name == "get_menu":
                dishes = data.get("dishes") or []
                rest_info = data.get("restaurant") or {}
                new_opts = [
                    {
                        "restaurant_id": rest_info.get("restaurant_id"),
                        "restaurant_name": rest_info.get("name"),
                        "dish_id": d.get("dish_id"),
                        "dish_name": d.get("name"),
                        "price": d.get("price"),
                    }
                    for d in dishes[:10]
                ]
                if new_opts:
                    last_results = new_opts
                    cjson = dict(conv.constraints_json or {})
                    cjson["last_results"] = last_results[:10]
                    conv.constraints_json = cjson
                    db.commit()
                await emit("recommendations", {"menu": data})

            elif tc_name in ("add_to_cart", "view_cart"):
                latest_cart = data
                if tc_name == "add_to_cart":
                    if data.get("items"):
                        conv.confirmation_state = "CART_READY"
                    else:
                        conv.confirmation_state = "BROWSING"
                    conv.pending_confirmation_id = None
                    cjson = dict(conv.constraints_json or {})
                    cjson.pop("active_confirmation_token", None)
                    conv.constraints_json = cjson
                    db.commit()
                    await emit("cart_updated", data)

            elif tc_name == "preview_order":
                pending_preview = data
                conf_id_str = data.get("confirmation_id")
                if conf_id_str:
                    token_hash = hash_confirmation_token(str(conf_id_str))
                    conf_row = db.scalar(
                        select(OrderConfirmation).where(
                            OrderConfirmation.token_hash == token_hash,
                            OrderConfirmation.user_id == user.id,
                        )
                    )
                    if conf_row is not None:
                        conv.pending_confirmation_id = conf_row.id
                    cjson = dict(conv.constraints_json or {})
                    cjson["active_confirmation_token"] = str(conf_id_str)
                    conv.constraints_json = cjson
                    if data.get("requires_high_value_confirm"):
                        conv.confirmation_state = "AWAITING_HIGH_VALUE_CONFIRMATION"
                    else:
                        conv.confirmation_state = "AWAITING_CONFIRMATION"
                    db.commit()
                # Mandatory safety rule: stop further tool calls in this turn so place_order cannot run immediately
                block_further = True
                await emit("order_preview", data)
                if data.get("requires_high_value_confirm"):
                    await emit("high_value_confirmation_required", data)
                else:
                    await emit("confirmation_required", data)

            elif tc_name == "place_order":
                latest_order_id = str(data.get("order_id") or "")
                conv.confirmation_state = "ORDER_PLACED"
                cjson = dict(conv.constraints_json or {})
                cjson.pop("active_confirmation_token", None)
                conv.constraints_json = cjson
                if latest_order_id:
                    conv.latest_order_id = uuid.UUID(latest_order_id)
                db.commit()
                block_further = True
                await emit("order_placed", data)
                await emit("cart_updated", {"items": [], "total_amount": 0})

            elif tc_name in ("track_order", "cancel_order"):
                await emit("order_status_updated", data)

            if (
                not had_error
                and len(tool_calls) == 1
                and tc_name
                in (
                    "view_cart",
                    "place_order",
                    "track_order",
                    "cancel_order",
                )
            ):
                short_circuit_text = render_deterministic_reply(tc_name, data)

            tool_messages.append(
                ToolMessage(
                    tool_call_id=tc_id,
                    name=tc_name,
                    content=_compact_tool_result_for_llm(tc_name, data, result.raw_text),
                )
            )

        out: dict[str, Any] = {
            "messages": tool_messages,
            "tool_execution_count": tool_count,
            "search_calls_in_turn": search_calls,
            "recent_tool_signatures": recent_sigs,
            "last_results": last_results,
            "latest_cart": latest_cart,
            "pending_preview": pending_preview,
            "latest_order_id": latest_order_id,
            "block_further_tools": block_further,
            "confirmation_state": sync_confirmation_state(db, conv),
        }
        if short_circuit_text:
            metrics.mark_first_text()
            await emit("assistant_text_delta", {"delta": short_circuit_text})
            out["final_response"] = short_circuit_text
            out["error"] = {"code": "DETERMINISTIC_DONE", "message": "done"}
        return out

    async def finalize_response(state: GenieAgentState) -> dict[str, Any]:
        return {"confirmation_state": sync_confirmation_state(db, conv)}

    def route_after_validate(state: GenieAgentState) -> str:
        return "finalize_response" if state.get("error") else "extract_constraints"

    def route_after_reason(state: GenieAgentState) -> str:
        messages = list(state.get("messages") or [])
        last_ai = messages[-1] if messages else None
        tool_calls = list(getattr(last_ai, "tool_calls", None) or [])
        if tool_calls and int(state.get("iteration_count", 0)) < settings.agent_max_iterations:
            return "authorize_and_execute_tools"
        return "finalize_response"

    def route_after_tools(state: GenieAgentState) -> str:
        if (state.get("error") or {}).get("code") == "DETERMINISTIC_DONE":
            return "finalize_response"
        if int(state.get("tool_execution_count", 0)) >= settings.agent_max_tool_calls:
            return "finalize_response"
        return "agent_reason"

    builder = StateGraph(GenieAgentState)
    builder.add_node("validate_input", validate_input)
    builder.add_node("extract_constraints", extract_constraints)
    builder.add_node("agent_reason", agent_reason)
    builder.add_node("authorize_and_execute_tools", authorize_and_execute_tools)
    builder.add_node("finalize_response", finalize_response)

    builder.add_edge(START, "validate_input")
    builder.add_conditional_edges("validate_input", route_after_validate)
    builder.add_edge("extract_constraints", "agent_reason")
    builder.add_conditional_edges("agent_reason", route_after_reason)
    builder.add_conditional_edges("authorize_and_execute_tools", route_after_tools)
    builder.add_edge("finalize_response", END)

    return builder.compile()
