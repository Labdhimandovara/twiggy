"""FastAPI application entrypoint for Twiggy Genie."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent.router import agent_router
from app.auth.router import auth_router, eval_router, profile_router
from app.commerce.errors import CommerceError
from app.commerce.router import commerce_router
from app.config import settings
from app.intelligence.router import intelligence_router
from app.mcp.server import create_mcp_asgi_bundle
from app.orders.router import orders_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    mcp_srv, mcp_asgi = create_mcp_asgi_bundle()

    @asynccontextmanager
    async def app_lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """Manage FastAPI and MCP StreamableHTTPSessionManager lifespans."""
        async with mcp_srv.session_manager.run():
            yield

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Twiggy Genie AI-powered food ordering platform.",
        lifespan=app_lifespan,
    )
    application.state.mcp_server = mcp_srv

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )

    @application.exception_handler(CommerceError)
    async def commerce_error_handler(_request: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.to_dict()},
        )

    application.include_router(auth_router)
    application.include_router(profile_router)
    application.include_router(eval_router)
    application.include_router(commerce_router)
    application.include_router(orders_router)
    application.include_router(agent_router)
    application.include_router(intelligence_router)

    @application.get("/health", tags=["system"])
    async def health_check() -> dict[str, str]:
        """Return service health status for liveness and frontend connectivity checks."""
        return {
            "status": "ok",
            "service": settings.app_name,
            "version": settings.app_version,
            "environment": settings.app_env,
        }

    # Mount official Streamable HTTP MCP server at /mcp (must be mounted last)
    application.mount("/", mcp_asgi)

    return application


app = create_app()
