"""Phase 5.3 comparable latency & token benchmark: EU-west-1 vs ap-southeast-1 + end-to-end flows."""

from __future__ import annotations

import json
import os
import socket
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from dotenv import dotenv_values, load_dotenv
from sqlalchemy import create_engine, text

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / ".env.sg")


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def measure_sql(url: str, label: str, n: int = 8) -> dict[str, Any]:
    eng = create_engine(url, pool_pre_ping=True)
    res: dict[str, Any] = {"label": label, "n": n}
    with eng.connect() as conn:
        conn.execute(text("SELECT 1")).scalar()
        t_ping, t_rest, t_dish = [], [], []
        for _ in range(n):
            t0 = time.perf_counter()
            conn.execute(text("SELECT 1")).scalar()
            t_ping.append((time.perf_counter() - t0) * 1000)

            t0 = time.perf_counter()
            conn.execute(
                text(
                    "SELECT id, name FROM restaurants "
                    "WHERE city = 'Bengaluru' AND is_open = true"
                )
            ).fetchall()
            t_rest.append((time.perf_counter() - t0) * 1000)

            t0 = time.perf_counter()
            conn.execute(
                text(
                    "SELECT d.id, d.name, d.price FROM dishes d "
                    "JOIN restaurants r ON d.restaurant_id = r.id "
                    "WHERE r.city = 'Bengaluru' AND r.is_open = true AND d.veg_type = 'veg'"
                )
            ).fetchall()
            t_dish.append((time.perf_counter() - t0) * 1000)

    eng.dispose()
    for k, arr in [("select_1_ms", t_ping), ("open_rest_ms", t_rest), ("dishes_join_ms", t_dish)]:
        res[k] = {
            "p50": _pct(arr, 50),
            "p90": _pct(arr, 90),
            "p95": _pct(arr, 95),
            "mean": round(statistics.mean(arr), 2),
        }
    return res


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for frame in raw.replace("\r\n", "\n").split("\n\n"):
        if not frame.strip():
            continue
        ev, lines = "message", []
        for ln in frame.split("\n"):
            if ln.startswith(":"):
                continue
            if ln.startswith("event:"):
                ev = ln[6:].strip()
            elif ln.startswith("data:"):
                lines.append(ln[5:].strip())
        if lines:
            out.append((ev, json.loads("\n".join(lines))))
    return out


def measure_e2e_sg() -> dict[str, Any]:
    """Run real local FastAPI -> /mcp -> Singapore DB flows (search, add, view, preview, place)."""
    sg_url = os.environ["SG_DATABASE_URL"]
    os.environ["DATABASE_URL"] = sg_url

    from app.config import settings

    settings.database_url = sg_url

    from sqlalchemy.orm import sessionmaker
    from app.database.session import get_db
    from app.main import create_app
    from app.mcp.context import set_mcp_session_factory

    sg_eng = create_engine(sg_url, pool_pre_ping=True)
    SgSession = sessionmaker(bind=sg_eng, autocommit=False, autoflush=False, expire_on_commit=False)

    bench_app = create_app()

    def _override_db():
        db = SgSession()
        try:
            yield db
        finally:
            db.close()

    bench_app.dependency_overrides[get_db] = _override_db
    set_mcp_session_factory(SgSession)

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    bench_app.state.mcp_url_override = f"{base_url}/mcp"

    server = uvicorn.Server(uvicorn.Config(bench_app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        try:
            if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    ops: dict[str, list[dict[str, Any]]] = {
        "search_gemini": [],
        "add_hybrid": [],
        "view_cart_hybrid": [],
        "preview_hybrid": [],
        "place_hybrid": [],
    }

    try:
        with httpx.Client(base_url=base_url, timeout=60.0) as client:
            tok = client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 600},
            ).json()["token"]
            headers = {"Authorization": f"Bearer {tok}"}

            # 1. Gemini NL Search
            t0 = time.perf_counter()
            r_s = client.post(
                "/api/chat/stream",
                headers=headers,
                json={"message": "Find vegetarian food under 400 in Bengaluru"},
            )
            wall_s = (time.perf_counter() - t0) * 1000
            ev_s = _parse_sse(r_s.text)
            done_s = next((d for t, d in ev_s if t == "done"), {})
            conv_id = next(d["conversation_id"] for t, d in ev_s if t == "conversation_started")
            recs = next((d.get("restaurants", []) for t, d in ev_s if t == "recommendations"), [])
            m_s = done_s.get("metrics") or {}
            ops["search_gemini"].append(
                {
                    "ok": bool(done_s) and len(recs) > 0,
                    "wall_ms": round(wall_s, 2),
                    "ttft_ms": m_s.get("ttft_ms"),
                    "total_tokens": m_s.get("total_tokens", 0),
                }
            )
            dish_id = (
                (recs[0].get("matching_dishes") or [{}])[0].get("dish_id")
                if recs and isinstance(recs[0], dict)
                else None
            ) or "D0001"

            # 2. Hybrid add_to_cart
            t0 = time.perf_counter()
            r_a = client.post(
                "/api/chat/stream",
                headers=headers,
                json={
                    "conversation_id": conv_id,
                    "message": "Add dish",
                    "action": {"type": "add_to_cart", "dish_id": dish_id, "quantity": 1},
                },
            )
            wall_a = (time.perf_counter() - t0) * 1000
            ev_a = _parse_sse(r_a.text)
            done_a = next((d for t, d in ev_a if t == "done"), {})
            m_a = done_a.get("metrics") or {}
            ops["add_hybrid"].append(
                {
                    "ok": any(t == "cart_updated" for t, _ in ev_a),
                    "wall_ms": round(wall_a, 2),
                    "ttft_ms": m_a.get("ttft_ms"),
                    "total_tokens": m_a.get("total_tokens", 0),
                }
            )

            # 3. Hybrid view_cart
            t0 = time.perf_counter()
            r_v = client.post(
                "/api/chat/stream",
                headers=headers,
                json={"conversation_id": conv_id, "message": "What is my cart total?"},
            )
            wall_v = (time.perf_counter() - t0) * 1000
            ev_v = _parse_sse(r_v.text)
            done_v = next((d for t, d in ev_v if t == "done"), {})
            m_v = done_v.get("metrics") or {}
            ops["view_cart_hybrid"].append(
                {
                    "ok": any(t == "tool_completed" and d.get("tool") == "view_cart" for t, d in ev_v),
                    "wall_ms": round(wall_v, 2),
                    "ttft_ms": m_v.get("ttft_ms"),
                    "total_tokens": m_v.get("total_tokens", 0),
                }
            )

            # 4. Hybrid preview_order
            t0 = time.perf_counter()
            r_p = client.post(
                "/api/chat/stream",
                headers=headers,
                json={
                    "conversation_id": conv_id,
                    "message": "Preview order",
                    "action": {"type": "preview_order"},
                },
            )
            wall_p = (time.perf_counter() - t0) * 1000
            ev_p = _parse_sse(r_p.text)
            done_p = next((d for t, d in ev_p if t == "done"), {})
            m_p = done_p.get("metrics") or {}
            conf_id = next((d["confirmation_id"] for t, d in ev_p if t == "order_preview"), None)
            ops["preview_hybrid"].append(
                {
                    "ok": conf_id is not None,
                    "wall_ms": round(wall_p, 2),
                    "ttft_ms": m_p.get("ttft_ms"),
                    "total_tokens": m_p.get("total_tokens", 0),
                }
            )

            # 5. Hybrid place_order
            t0 = time.perf_counter()
            r_o = client.post(
                "/api/chat/stream",
                headers=headers,
                json={
                    "conversation_id": conv_id,
                    "message": "Yes, confirm and place order",
                    "approved_confirmation_id": conf_id,
                    "action": {"type": "place_order", "confirmation_id": conf_id},
                },
            )
            wall_o = (time.perf_counter() - t0) * 1000
            ev_o = _parse_sse(r_o.text)
            done_o = next((d for t, d in ev_o if t == "done"), {})
            m_o = done_o.get("metrics") or {}
            ops["place_hybrid"].append(
                {
                    "ok": any(t == "order_placed" for t, _ in ev_o),
                    "wall_ms": round(wall_o, 2),
                    "ttft_ms": m_o.get("ttft_ms"),
                    "total_tokens": m_o.get("total_tokens", 0),
                }
            )
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
        set_mcp_session_factory(None)
        sg_eng.dispose()

    return ops


def main() -> None:
    eu_url = os.environ["DATABASE_URL"]
    sg_url = os.environ["SG_DATABASE_URL"]
    eu_sql = measure_sql(eu_url, "eu-west-1", n=8)
    sg_sql = measure_sql(sg_url, "ap-southeast-1", n=8)
    e2e_sg = measure_e2e_sg()
    print(json.dumps({"sql_eu": eu_sql, "sql_sg": sg_sql, "e2e_sg": e2e_sg}, indent=2))


if __name__ == "__main__":
    main()
