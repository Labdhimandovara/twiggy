"""Authenticated SSE streaming chat endpoint and conversation CRUD router."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.confirmation import sync_confirmation_state
from app.agent.constraints import extract_temporary_constraints
from app.agent.errors import AgentError
from app.agent.graph import build_genie_graph
from app.agent.hybrid import detect_intelligence_intent, render_deterministic_reply, resolve_deterministic_action
from app.agent.idempotency import claim_operation, complete_operation, fail_operation
from app.agent.memory import (
    append_message,
    create_or_load_conversation,
    delete_user_conversation,
    get_conversation_lock,
    get_user_conversation_detail,
    list_user_conversations,
    load_langchain_history,
)
from app.agent.model import build_gemini_model
from app.agent.policies import check_tool_authorization
from app.agent.schemas import (
    ChatStreamRequest,
    ConversationDetail,
    ConversationSummary,
    MessageOut,
)
from app.agent.streaming import format_sse_event
from app.agent.telemetry import TurnMetrics
from app.agent.tools import get_or_discover_tool_schemas
from app.auth.rate_limit import enforce_chat_rate_limit
from app.auth.router import get_current_user
from app.auth.security import create_access_token
from app.config import settings
from app.database.models import AgentConversation, OrderConfirmation, User
from app.database.session import get_db
from app.mcp.client import TwiggyMcpClient
from app.mcp.context import get_mcp_session_factory
from app.orders.confirmation import hash_confirmation_token

agent_router = APIRouter(prefix="/api/chat", tags=["genie-agent"])
logger = logging.getLogger(__name__)


@agent_router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    """List conversations belonging strictly to the authenticated user."""
    rows = list_user_conversations(db, user)
    return [
        ConversationSummary(
            id=r.id,
            title=r.title,
            confirmation_state=r.confirmation_state,
            latest_order_id=r.latest_order_id,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@agent_router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetail:
    """Recover persisted messages and trusted confirmation state for a conversation."""
    conv, msgs = get_user_conversation_detail(db, user, conversation_id)
    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        confirmation_state=conv.confirmation_state,
        pending_confirmation_id=conv.pending_confirmation_id,
        constraints=dict(conv.constraints_json or {}),
        latest_order_id=conv.latest_order_id,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                tool_calls=m.tool_calls_json,
                metrics=m.metrics_json,
                created_at=m.created_at,
            )
            for m in msgs
        ],
    )


@agent_router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a conversation owned by the authenticated user."""
    delete_user_conversation(db, user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@agent_router.post("/stream", dependencies=[Depends(enforce_chat_rate_limit)])
async def chat_stream(
    body: ChatStreamRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream Genie reasoning, actual MCP tool calls, and domain events via SSE."""
    # Validate existing conversation ownership before starting SSE stream
    if body.conversation_id is not None:
        get_user_conversation_detail(db, user, body.conversation_id)

    user_id = user.id
    is_eval_user = user.is_eval_user
    profile = user.profile
    user_profile_summary = {
        "city": profile.city if profile else None,
        "diet": profile.diet if profile else None,
        "allergens": list(profile.allergens or []) if profile else [],
        "unsupported_allergens": list(profile.unsupported_allergens or []) if profile else [],
        "default_budget": profile.default_budget if profile else None,
    }

    # Server-side short-lived Bearer token for MCP client (never exposed to Gemini or browser JS)
    mcp_token = create_access_token(
        user_id,
        is_eval_user=is_eval_user,
        expires_minutes=5,
    )
    mcp_url = getattr(request.app.state, "mcp_url_override", None) or settings.resolved_mcp_server_url
    mcp_factory = getattr(request.app.state, "mcp_client_factory", None) or TwiggyMcpClient
    llm_factory = getattr(request.app.state, "llm_factory", None) or build_gemini_model

    cached_events: list[list[Any]] | None = None
    if body.client_request_id:
        op_status, op_res = claim_operation(
            db,
            user_id=user_id,
            operation_type="chat_stream",
            operation_key=body.client_request_id,
            request_payload={
                "message": body.message,
                "conversation_id": str(body.conversation_id or ""),
                "approved_confirmation_id": body.approved_confirmation_id,
                "action": body.action,
            },
        )
        if op_status == "CONFLICT":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "IDEMPOTENCY_CONFLICT",
                    "message": "client_request_id was already used with a different request payload.",
                },
            )
        if op_status == "IN_PROGRESS":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "OPERATION_IN_PROGRESS",
                    "message": "Duplicate request is already in progress.",
                },
            )
        if op_status == "COMPLETED" and isinstance(op_res, list):
            cached_events = op_res

    async def event_generator() -> AsyncIterator[str]:
        if cached_events is not None:
            for item in cached_events:
                if isinstance(item, list) and len(item) == 2:
                    yield format_sse_event(str(item[0]), dict(item[1] or {}))
            return

        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        recorded_events: list[list[Any]] = []
        metrics = TurnMetrics(conversation_id=str(body.conversation_id or ""), model_name=settings.gemini_model)
        tool_trace: list[dict[str, Any]] = []

        async def emit(event_type: str, data: dict[str, Any]) -> None:
            if body.client_request_id:
                recorded_events.append([event_type, data])
            await queue.put((event_type, data))

        async def run_turn() -> None:
            session_factory = get_mcp_session_factory()
            with session_factory() as stream_db:
                stream_user = stream_db.get(User, user_id)
                if stream_user is None:
                    await emit("error", {"code": "UNAUTHORIZED", "message": "User not found."})
                    await queue.put(None)
                    return

                conv = create_or_load_conversation(
                    stream_db,
                    stream_user,
                    body.conversation_id,
                    initial_title=body.message,
                )
                conv_id_str = str(conv.id)
                metrics.conversation_id = conv_id_str

                lock = get_conversation_lock(conv_id_str)
                async with lock:
                    try:
                        await emit(
                            "conversation_started",
                            {
                                "conversation_id": conv_id_str,
                                "confirmation_state": conv.confirmation_state,
                            },
                        )
                        history = load_langchain_history(stream_db, stream_user, conv.id)
                        append_message(
                            stream_db,
                            conversation_id=conv.id,
                            user_id=stream_user.id,
                            role="user",
                            content=body.message,
                        )

                        # Deterministic hybrid routing for unambiguous actions & UI controls (0 Gemini calls)
                        det_action = resolve_deterministic_action(
                            message=body.message,
                            structured_action=body.action,
                            approved_confirmation_id=body.approved_confirmation_id,
                            conv=conv,
                        )
                        if det_action is not None:
                            det_tool, det_args = det_action
                            cjson_active = extract_temporary_constraints(
                                body.message,
                                dict(conv.constraints_json or {}),
                                profile_diet=user_profile_summary.get("diet"),
                            )
                            conv.constraints_json = cjson_active
                            stream_db.commit()
                            if det_tool in ("add_to_cart", "preview_order") and cjson_active.get("total_order_budget") and det_args.get("order_budget") is None:
                                det_args["order_budget"] = cjson_active["total_order_budget"]

                            allowed, err_code, err_msg = check_tool_authorization(
                                tool_name=det_tool,
                                args=det_args,
                                state={
                                    "user_message": body.message,
                                    "approved_confirmation_id": body.approved_confirmation_id,
                                    "tool_execution_count": 0,
                                    "search_calls_in_turn": 0,
                                    "recent_tool_signatures": [],
                                    "block_further_tools": False,
                                },
                                db=stream_db,
                                user=stream_user,
                                conv=conv,
                            )
                            if not allowed:
                                await emit("tool_failed", {"tool": det_tool, "code": err_code, "message": err_msg})
                                if err_code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                                    await emit("high_value_confirmation_required", {"confirmation_id": str(conv.pending_confirmation_id) if conv.pending_confirmation_id else None, "message": err_msg})
                                elif err_code in ("EXPLICIT_APPROVAL_REQUIRED", "CONFIRMATION_REQUIRED"):
                                    await emit("confirmation_required", {"confirmation_id": str(conv.pending_confirmation_id) if conv.pending_confirmation_id else None, "message": err_msg})
                                final_text = err_msg or "Action blocked by safety guardrails."
                                metrics.mark_first_text()
                                await emit("assistant_text_delta", {"delta": final_text})
                            else:
                                async with mcp_factory(mcp_url, mcp_token) as mcp_client:
                                    await emit("tool_started", {"tool": det_tool, "args": det_args})
                                    t0 = time.perf_counter()
                                    res = await mcp_client.call_tool(det_tool, det_args)
                                    dur_ms = (time.perf_counter() - t0) * 1000
                                if res.is_error:
                                    err_obj = res.data.get("error") if isinstance(res.data, dict) and isinstance(res.data.get("error"), dict) else (res.data if isinstance(res.data, dict) else {})
                                    code = str(err_obj.get("code", "MCP_TOOL_ERROR"))
                                    msg = str(err_obj.get("message", res.raw_text))
                                    metrics.record_tool(det_tool, dur_ms, error_code=code)
                                    await emit("tool_failed", {"tool": det_tool, "code": code, "message": msg})
                                    if code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                                        await emit("high_value_confirmation_required", {"confirmation_id": str(conv.pending_confirmation_id) if conv.pending_confirmation_id else None, "message": msg})
                                    tool_trace.append({"tool": det_tool, "status": "error", "code": code, "duration_ms": round(dur_ms, 2)})
                                    final_text = msg
                                else:
                                    data = res.data or {}
                                    metrics.record_tool(det_tool, dur_ms)
                                    await emit("tool_completed", {"tool": det_tool, "duration_ms": round(dur_ms, 2)})
                                    tool_trace.append({"tool": det_tool, "status": "ok", "duration_ms": round(dur_ms, 2)})
                                    if det_tool == "add_to_cart":
                                        conv.confirmation_state = "CART_READY" if data.get("items") else "BROWSING"
                                        conv.pending_confirmation_id = None
                                        cj = dict(conv.constraints_json or {})
                                        cj.pop("active_confirmation_token", None)
                                        conv.constraints_json = cj
                                        stream_db.commit()
                                        await emit("cart_updated", data)
                                    elif det_tool == "view_cart":
                                        await emit("cart_updated", data)
                                    elif det_tool == "preview_order":
                                        conf_id_str = data.get("confirmation_id")
                                        if conf_id_str:
                                            token_hash = hash_confirmation_token(str(conf_id_str))
                                            conf_row = stream_db.scalar(select(OrderConfirmation).where(OrderConfirmation.token_hash == token_hash, OrderConfirmation.user_id == stream_user.id))
                                            if conf_row is not None:
                                                conv.pending_confirmation_id = conf_row.id
                                            cj = dict(conv.constraints_json or {})
                                            cj["active_confirmation_token"] = str(conf_id_str)
                                            conv.constraints_json = cj
                                            conv.confirmation_state = "AWAITING_HIGH_VALUE_CONFIRMATION" if data.get("requires_high_value_confirm") else "AWAITING_CONFIRMATION"
                                            stream_db.commit()
                                        await emit("order_preview", data)
                                        if data.get("requires_high_value_confirm"):
                                            await emit("high_value_confirmation_required", data)
                                        else:
                                            await emit("confirmation_required", data)
                                    elif det_tool == "place_order":
                                        latest_order_id = str(data.get("order_id") or "")
                                        conv.confirmation_state = "ORDER_PLACED"
                                        cj = dict(conv.constraints_json or {})
                                        cj.pop("active_confirmation_token", None)
                                        conv.constraints_json = cj
                                        if latest_order_id:
                                            conv.latest_order_id = uuid.UUID(latest_order_id)
                                        stream_db.commit()
                                        await emit("order_placed", data)
                                        await emit("cart_updated", {"items": [], "total_amount": 0})
                                    elif det_tool in ("track_order", "cancel_order"):
                                        await emit("order_status_updated", data)
                                    final_text = render_deterministic_reply(det_tool, data)
                                metrics.mark_first_text()
                                await emit("assistant_text_delta", {"delta": final_text})

                            final_metrics = metrics.finalize()
                            append_message(
                                stream_db,
                                conversation_id=conv.id,
                                user_id=stream_user.id,
                                role="assistant",
                                content=final_text,
                                tool_calls=tool_trace or None,
                                metrics=final_metrics,
                            )
                            await emit(
                                "done",
                                {
                                    "conversation_id": conv_id_str,
                                    "confirmation_state": sync_confirmation_state(stream_db, conv),
                                    "final_text": final_text,
                                    "metrics": final_metrics,
                                },
                            )
                            if body.client_request_id:
                                complete_operation(
                                    stream_db,
                                    user_id=stream_user.id,
                                    operation_type="chat_stream",
                                    operation_key=body.client_request_id,
                                    response_json=recorded_events,
                                )
                            return

                        intel_intent = detect_intelligence_intent(body.message)
                        if intel_intent == "group_plan":
                            from app.intelligence.group_planner import plan_group_meal
                            from app.intelligence.schemas import GroupPlanRequest

                            gp = plan_group_meal(
                                stream_db,
                                stream_user,
                                GroupPlanRequest(natural_query=body.message),
                            )
                            gp_data = gp.model_dump(mode="json")
                            await emit("group_plan", gp_data)
                            if gp.feasible and gp.plans:
                                p0 = gp.plans[0]
                                final_text = (
                                    f"Planned a group meal for {gp.people_count} from **{p0.restaurant_name}** "
                                    f"({p0.cuisine}) — Total **₹{p0.total_price}** · ETA ~{p0.eta_minutes} mins."
                                )
                            else:
                                final_text = gp.impossible_reason or "Could not find a compatible group meal plan."
                            metrics.mark_first_text()
                            await emit("assistant_text_delta", {"delta": final_text})
                            final_metrics = metrics.finalize()
                            append_message(
                                stream_db,
                                conversation_id=conv.id,
                                user_id=stream_user.id,
                                role="assistant",
                                content=final_text,
                                metrics=final_metrics,
                            )
                            await emit(
                                "done",
                                {
                                    "conversation_id": conv_id_str,
                                    "confirmation_state": sync_confirmation_state(stream_db, conv),
                                    "final_text": final_text,
                                    "metrics": final_metrics,
                                },
                            )
                            if body.client_request_id:
                                complete_operation(
                                    stream_db,
                                    user_id=stream_user.id,
                                    operation_type="chat_stream",
                                    operation_key=body.client_request_id,
                                    response_json=recorded_events,
                                )
                            return

                        if intel_intent == "combo":
                            from app.intelligence.combo_optimizer import optimize_meal_combos
                            from app.intelligence.schemas import ComboRequest

                            combo_res = optimize_meal_combos(
                                stream_db,
                                stream_user,
                                ComboRequest(query=body.message),
                            )
                            combo_data = combo_res.model_dump(mode="json")
                            await emit("combo_options", combo_data)
                            if combo_res.feasible and combo_res.options:
                                lines = [f"Found {len(combo_res.options)} smart combo option(s) in {combo_res.city}:"]
                                for opt in combo_res.options:
                                    lines.append(
                                        f"- **{opt.label}**: {opt.restaurant_name} — ₹{opt.total_price} (~{opt.eta_minutes} mins)"
                                    )
                                final_text = "\n".join(lines)
                            else:
                                final_text = combo_res.impossible_reason or "No matching combo found."
                            metrics.mark_first_text()
                            await emit("assistant_text_delta", {"delta": final_text})
                            final_metrics = metrics.finalize()
                            append_message(
                                stream_db,
                                conversation_id=conv.id,
                                user_id=stream_user.id,
                                role="assistant",
                                content=final_text,
                                metrics=final_metrics,
                            )
                            await emit(
                                "done",
                                {
                                    "conversation_id": conv_id_str,
                                    "confirmation_state": sync_confirmation_state(stream_db, conv),
                                    "final_text": final_text,
                                    "metrics": final_metrics,
                                },
                            )
                            if body.client_request_id:
                                complete_operation(
                                    stream_db,
                                    user_id=stream_user.id,
                                    operation_type="chat_stream",
                                    operation_key=body.client_request_id,
                                    response_json=recorded_events,
                                )
                            return

                        llm = llm_factory()
                        async with mcp_factory(mcp_url, mcp_token) as mcp_client:
                            mcp_tool_schemas = await get_or_discover_tool_schemas(mcp_client)
                            graph = build_genie_graph(
                                llm=llm,
                                mcp_client=mcp_client,
                                mcp_tools_raw=mcp_tool_schemas,
                                db=stream_db,
                                user=stream_user,
                                conv=conv,
                                metrics=metrics,
                                emit=emit,
                                tool_trace_out=tool_trace,
                            )
                            initial_state = {
                                "conversation_id": conv_id_str,
                                "user_id": str(stream_user.id),
                                "user_profile": user_profile_summary,
                                "user_message": body.message,
                                "approved_confirmation_id": body.approved_confirmation_id,
                                "messages": [*history, HumanMessage(content=body.message)],
                                "confirmation_state": conv.confirmation_state,
                                "pending_confirmation_id": (
                                    str(conv.pending_confirmation_id)
                                    if conv.pending_confirmation_id
                                    else None
                                ),
                            }
                            result_state = await asyncio.wait_for(
                                graph.ainvoke(initial_state),
                                timeout=settings.agent_timeout_seconds,
                            )

                        final_text = str(result_state.get("final_response") or "").strip()
                        if not final_text:
                            final_text = "I checked your request. Please let me know how you'd like to proceed."

                        final_metrics = metrics.finalize()
                        append_message(
                            stream_db,
                            conversation_id=conv.id,
                            user_id=stream_user.id,
                            role="assistant",
                            content=final_text,
                            tool_calls=tool_trace or None,
                            metrics=final_metrics,
                        )
                        await emit(
                            "done",
                            {
                                "conversation_id": conv_id_str,
                                "confirmation_state": conv.confirmation_state,
                                "final_text": final_text,
                                "metrics": final_metrics,
                            },
                        )
                        if body.client_request_id:
                            complete_operation(
                                stream_db,
                                user_id=stream_user.id,
                                operation_type="chat_stream",
                                operation_key=body.client_request_id,
                                response_json=recorded_events,
                            )
                    except asyncio.TimeoutError:
                        if body.client_request_id:
                            fail_operation(
                                stream_db,
                                user_id=stream_user.id,
                                operation_type="chat_stream",
                                operation_key=body.client_request_id,
                            )
                        metrics.error_codes.append("AGENT_TIMEOUT")
                        await emit(
                            "error",
                            {
                                "code": "AGENT_TIMEOUT",
                                "message": "Genie took too long to respond. Please try again.",
                            },
                        )
                    except AgentError as exc:
                        if body.client_request_id:
                            fail_operation(
                                stream_db,
                                user_id=stream_user.id,
                                operation_type="chat_stream",
                                operation_key=body.client_request_id,
                            )
                        metrics.error_codes.append(exc.code)
                        await emit("error", {"code": exc.code, "message": exc.message})
                    except Exception:
                        logger.exception("Unhandled error in chat_stream run_turn")
                        if body.client_request_id:
                            fail_operation(
                                stream_db,
                                user_id=stream_user.id,
                                operation_type="chat_stream",
                                operation_key=body.client_request_id,
                            )
                        metrics.error_codes.append("AGENT_INTERNAL_ERROR")
                        await emit(
                            "error",
                            {
                                "code": "AGENT_INTERNAL_ERROR",
                                "message": "Genie encountered an unexpected error. Please retry.",
                            },
                        )
                    finally:
                        await queue.put(None)

        task = asyncio.create_task(run_turn())
        try:
            while True:
                if await request.is_disconnected():
                    task.cancel()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if item is None:
                    break
                evt_type, evt_data = item
                yield format_sse_event(evt_type, evt_data)
        except asyncio.CancelledError:
            task.cancel()
            raise

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
