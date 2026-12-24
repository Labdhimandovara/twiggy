"""Phase 5.2 instrumentation script measuring DB, Render, Vercel, and MCP latencies."""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

import httpx
import truststore
from sqlalchemy import text

truststore.inject_into_ssl()

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import engine  # noqa: E402
from app.mcp.client import TwiggyMcpClient  # noqa: E402


def _pct(vals: list[float], p: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


async def _measure_remote_mcp(base_url: str, token: str) -> dict[str, list[float]]:
    init_ms: list[float] = []
    list_ms: list[float] = []
    search_ms: list[float] = []
    cart_ms: list[float] = []
    for _ in range(3):
        t0 = time.perf_counter()
        async with TwiggyMcpClient(f"{base_url}/mcp", token) as c:
            init_ms.append(round((time.perf_counter() - t0) * 1000, 2))
            t1 = time.perf_counter()
            await c.list_tools()
            list_ms.append(round((time.perf_counter() - t1) * 1000, 2))
            t2 = time.perf_counter()
            await c.call_tool("search_restaurants", {"city": "Bengaluru", "max_price": 300, "limit": 5})
            search_ms.append(round((time.perf_counter() - t2) * 1000, 2))
            t3 = time.perf_counter()
            await c.call_tool("view_cart", {})
            cart_ms.append(round((time.perf_counter() - t3) * 1000, 2))
    return {"mcp_init_ms": init_ms, "mcp_list_ms": list_ms, "mcp_search_ms": search_ms, "mcp_view_cart_ms": cart_ms}


def main() -> int:
    sql_results = {}
    with engine.connect() as c:
        queries = {
            "select_1": "SELECT 1",
            "open_rest_blr": "SELECT id, name FROM restaurants WHERE city='Bengaluru' AND is_open=true",
            "dishes_join": "SELECT d.id, d.name, d.price FROM dishes d JOIN restaurants r ON d.restaurant_id=r.id WHERE r.city='Bengaluru' AND r.is_open=true AND d.veg_type='veg' AND d.price<=300",
        }
        for name, sql in queries.items():
            times = []
            for _ in range(5):
                t0 = time.perf_counter()
                rows = c.execute(text(sql)).fetchall()
                times.append(round((time.perf_counter() - t0) * 1000, 2))
            sql_results[name] = {"rows": len(rows), "p50_ms": _pct(times, 50), "p90_ms": _pct(times, 90), "samples": times}

        plan = c.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + queries["dishes_join"])).fetchall()
        explain_tail = [r[0] for r in plan[-3:]]

    render_url = "https://twiggy-genie-api-kcsb.onrender.com"
    vercel_url = "https://twiggy-genie-jet-iota.vercel.app"

    http_results = {}
    for label, url in [("render_health", f"{render_url}/health"), ("vercel_health", f"{vercel_url}/api/health")]:
        times = []
        status = 0
        for _ in range(5):
            t0 = time.perf_counter()
            r = httpx.get(url, timeout=60)
            status = r.status_code
            times.append(round((time.perf_counter() - t0) * 1000, 2))
        http_results[label] = {"status": status, "p50_ms": _pct(times, 50), "p90_ms": _pct(times, 90), "samples": times}

    t0 = time.perf_counter()
    tok_resp = httpx.post(
        f"{render_url}/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        timeout=30,
    )
    eval_ms = round((time.perf_counter() - t0) * 1000, 2)
    tok = tok_resp.json()["token"]
    mcp_res = asyncio.run(_measure_remote_mcp(render_url, tok))

    print(json.dumps({
        "sql_from_local": sql_results,
        "explain_tail": explain_tail,
        "http_warm": http_results,
        "render_eval_token_ms": eval_ms,
        "render_mcp_warm": {k: {"p50_ms": _pct(v, 50), "samples": v} for k, v in mcp_res.items()},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
