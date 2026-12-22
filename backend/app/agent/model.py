"""Gemini Flash model factory using langchain-google-genai."""

from __future__ import annotations

from typing import Any

from langchain_google_genai import ChatGoogleGenerativeAI

from app.agent.errors import AgentError
from app.config import settings


def build_gemini_model(model_name: str | None = None) -> Any:
    """Create the configured Gemini chat model for LangGraph tool calling."""
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise AgentError(
            code="MODEL_UNAVAILABLE",
            message="GEMINI_API_KEY is not configured on the backend server.",
            status_code=503,
        )
    chosen = (model_name or settings.gemini_model).strip() or "gemini-3.5-flash-lite"
    return ChatGoogleGenerativeAI(
        model=chosen,
        api_key=api_key,
        timeout=settings.agent_timeout_seconds,
        max_retries=3,
    )
