"""Twiggy Genie backend configuration."""

from __future__ import annotations

import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "Twiggy Genie API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    cors_origins: str = "http://localhost:3000"
    default_delivery_speed_kmh: float = 25.0

    # Database (PostgreSQL)
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy_genie"
    test_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy_genie_test"

    # Authentication & JWT
    jwt_secret_key: str = "dev-only-insecure-secret-change-in-env"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    eval_token_expire_minutes: int = 1440

    # Rate limiting for public endpoints
    eval_rate_limit_per_minute: int = 60
    chat_rate_limit_per_minute: int = 30
    auth_rate_limit_per_minute: int = 30

    # Order confirmation & simulator (Phase 3)
    confirmation_ttl_seconds: int = 300
    sim_accepted_seconds: int = 30
    sim_preparing_seconds: int = 120
    sim_out_for_delivery_seconds: int = 300
    sim_delivered_seconds: int = 600

    # Gemini & LangGraph Agent (Phase 5)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    agent_max_tool_calls: int = 8
    agent_max_iterations: int = 12
    agent_timeout_seconds: int = 90

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_mcp_server_url(self) -> str:
        port = os.environ.get("PORT")
        if port and "127.0.0.1" in self.mcp_server_url:
            return f"http://127.0.0.1:{port}/mcp"
        return self.mcp_server_url


settings = Settings()
