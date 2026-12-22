"""Pytest fixtures for isolated PostgreSQL testing with strict DB identity guards."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
import socket
import sys
import threading
import time

import httpx
import uvicorn

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.database.session import get_db
from app.main import app, create_app
from app.mcp.context import set_mcp_session_factory

DESIGNATED_TEST_DB_NAMES = frozenset({"twiggy_genie_test"})


def assert_safe_test_database(test_engine: Engine, dev_database_url: str) -> tuple[str, str]:
    """Verify live connected DB identity is an explicitly designated test database.

    Aborts destructive schema resets if the connected database cannot be
    identified, is not explicitly designated as a test database, or matches
    the development database.
    """
    try:
        with test_engine.connect() as conn:
            row = conn.execute(text("SELECT current_database(), current_user")).fetchone()
    except Exception as exc:
        raise RuntimeError(f"Unable to verify test database identity: {exc}") from exc

    if not row or not row[0] or not row[1]:
        raise RuntimeError("Aborting destructive tests: database identity could not be established.")

    actual_db = str(row[0])
    actual_user = str(row[1])
    dev_db_name = make_url(dev_database_url).database

    if actual_db in {"postgres", "template0", "template1"}:
        raise RuntimeError(f"Aborting destructive tests: refusing to target system/dev DB '{actual_db}'.")

    if dev_db_name and actual_db == dev_db_name:
        raise RuntimeError(
            f"Aborting destructive tests: connected DB '{actual_db}' matches development DB."
        )

    if actual_db not in DESIGNATED_TEST_DB_NAMES and not actual_db.endswith("_test"):
        raise RuntimeError(
            f"Aborting destructive tests: DB '{actual_db}' is not an explicitly designated test database."
        )

    if actual_user == "postgres":
        raise RuntimeError("Aborting destructive tests: refusing to run tests as primary 'postgres' role.")

    return actual_db, actual_user


@pytest.fixture(scope="session")
def test_engine():
    """Create an engine bound strictly to the isolated PostgreSQL test database."""
    if settings.test_database_url == settings.database_url:
        raise RuntimeError(
            "TEST_DATABASE_URL must be distinct from DATABASE_URL to protect primary data."
        )

    engine = create_engine(settings.test_database_url, pool_pre_ping=True, future=True)
    assert_safe_test_database(engine, settings.database_url)

    # Reset schema in isolated test DB via Alembic downgrade/upgrade (never DROP SCHEMA public)
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.test_database_url.replace("%", "%%"))
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(test_engine) -> Generator[Session, None, None]:
    """Provide a SQLAlchemy session against the isolated test PostgreSQL DB."""
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session")
def _session_test_client(test_engine) -> Generator[TestClient, None, None]:
    """Session-scoped FastAPI TestClient so MCP session_manager.run() starts once."""
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def client(_session_test_client: TestClient) -> Generator[TestClient, None, None]:
    """Per-test TestClient with clean cookies."""
    _session_test_client.cookies.clear()
    yield _session_test_client
    _session_test_client.cookies.clear()


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def live_test_server(test_engine):
    """Single session-scoped uvicorn Streamable HTTP + SSE server for Phase 4 & 5 tests."""
    from scripts.seed_dataset import seed_database

    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    with TestingSessionLocal() as db:
        seed_database(db)

    live_app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    live_app.dependency_overrides[get_db] = _override_get_db
    set_mcp_session_factory(TestingSessionLocal)

    port = _find_free_port()
    live_app.state.mcp_url_override = f"http://127.0.0.1:{port}/mcp"

    config = uvicorn.Config(live_app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    yield live_app, base_url, TestingSessionLocal
    server.should_exit = True
    thread.join(timeout=5)
