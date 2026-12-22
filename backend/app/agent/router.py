"""Authenticated SSE streaming chat endpoint and conversation CRUD router."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from sqlalchemy.orm import Session

from app.agent.errors import AgentError
from app.agent.graph import build_genie_graph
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
from app.database.models import User
from app.database.session import get_db
from app.mcp.client import TwiggyMcpClient
from app.mcp.context import get_mcp_session_factory

agent_router = APIRouter(prefix="/api/chat", tags=["genie-agent"])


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
    mcp_url = getattr(request.app.state, "mcp_url_override", None) or settings.mcp_server_url
    mcp_factory = getattr(request.app.state, "mcp_client_factory", None) or TwiggyMcpClient
    llm_factory = getattr(request.app.state, "llm_factory", None) or build_gemini_model

    async def event_generator() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        metrics = TurnMetrics(conversation_id=str(body.conversation_id or ""), model_name=settings.gemini_model)
        tool_trace: list[dict[str, Any]] = []

        async def emit(event_type: str, data: dict[str, Any]) -> None:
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
                    except asyncio.TimeoutError:
                        metrics.error_codes.append("AGENT_TIMEOUT")
                        await emit(
                            "error",
                            {
                                "code": "AGENT_TIMEOUT",
                                "message": "Genie took too long to respond. Please try again.",
                            },
                        )
                    except AgentError as exc:
                        metrics.error_codes.append(exc.code)
                        await emit("error", {"code": exc.code, "message": exc.message})
                    except Exception:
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
                item = await queue.get()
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
