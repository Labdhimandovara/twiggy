"""Phase 5.1 before/after performance benchmark for DB, MCP, and Gemini + LangGraph."""

from __future__ import annotations

import asyncio
import json
import socket
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from sqlalchemy import text

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.main import create_app  # noqa: E402
from app.mcp.client import TwiggyMcpClient  # noqa: E402


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def _parse_sse(text_body: str) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for frame in text_body.strip().split("\n\n"):
        if not frame.strip():
            continue
        evt = "message"
        data_lines: list[str] = []
        for line in frame.splitlines():
            if line.startswith("event:"):
                evt = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            try:
                out.append((evt, json.loads("\n".join(data_lines))))
            except Exception:
                pass
    return out


async def _bench_mcp(mcp_url: str, token: str) -> dict[str, float]:
    t0 = time.perf_counter()
    async with TwiggyMcpClient(mcp_url, token) as client:
        t_init = (time.perf_counter() - t0) * 1000
        t1 = time.perf_counter()
        await client.list_tools()
        t_list = (time.perf_counter() - t1) * 1000
        t2 = time.perf_counter()
        await client.call_tool("search_restaurants", {"city": "Bengaluru", "max_price": 300, "limit": 5})
        t_call = (time.perf_counter() - t2) * 1000
    return {"mcp_init_ms": round(t_init, 2), "mcp_list_ms": round(t_list, 2), "mcp_search_ms": round(t_call, 2)}


def main() -> int:
    # 1. DB connection & simple query latency
    db_acq_ms: list[float] = []
    db_query_ms: list[float] = []
    for _ in range(3):
        t0 = time.perf_counter()
        with SessionLocal() as db:
            db_acq_ms.append(round((time.perf_counter() - t0) * 1000, 2))
            t1 = time.perf_counter()
            db.execute(text("SELECT count(*) FROM restaurants WHERE is_open = true")).scalar()
            db_query_ms.append(round((time.perf_counter() - t1) * 1000, 2))

    # 2. Live server for MCP + Genie turns
    port = _find_free_port()
    app = create_app()
    app.state.mcp_url_override = f"http://127.0.0.1:{port}/mcp"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    try:
        tok = httpx.post(
            f"{base_url}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            timeout=15.0,
        ).json()["token"]

        mcp_bench = asyncio.run(_bench_mcp(f"{base_url}/mcp", tok))

        prompts = [
            "Find vegetarian food under 300 in Bengaluru",
            "Add one of the first dish to my cart",
            "What is my cart total?",
            "Preview my order",
            "Yes, place the order.",
        ]
        latencies: list[float] = []
        ttfts: list[float] = []
        tokens_list: list[int] = []
        conv_id: str | None = None
        turn_rows: list[dict[str, Any]] = []

        for idx, p in enumerate(prompts, 1):
            r = httpx.post(
                f"{base_url}/api/chat/stream",
                headers={"Authorization": f"Bearer {tok}"},
                json={"message": p, "conversation_id": conv_id},
                timeout=90.0,
            )
            ev = _parse_sse(r.text)
            done = next((d for t, d in ev if t == "done"), {})
            conv_id = done.get("conversation_id") or conv_id
            m = done.get("metrics") or {}
            lat = float(m.get("total_latency_ms") or 0.0)
            ttft = float(m.get("ttft_ms") or 0.0)
            tot_tok = int(m.get("total_tokens") or 0)
            latencies.append(lat)
            if ttft > 0:
                ttfts.append(ttft)
            tokens_list.append(tot_tok)
            turn_rows.append(
                {
                    "turn": idx,
                    "prompt": p,
                    "latency_ms": lat,
                    "ttft_ms": ttft,
                    "input_tokens": m.get("input_tokens"),
                    "output_tokens": m.get("output_tokens"),
                    "total_tokens": tot_tok,
                    "model_calls": m.get("model_invocations"),
                    "tools": m.get("tool_names"),
                }
            )

        summary = {
            "db_acq_ms_mean": round(statistics.mean(db_acq_ms), 2),
            "db_query_ms_mean": round(statistics.mean(db_query_ms), 2),
            **mcp_bench,
            "turns": turn_rows,
            "latency_p50_ms": _pct(latencies, 50),
            "latency_p90_ms": _pct(latencies, 90),
            "latency_p95_ms": _pct(latencies, 95),
            "latency_mean_ms": round(statistics.mean(latencies), 2),
            "ttft_p50_ms": _pct(ttfts, 50),
            "tokens_mean": round(statistics.mean(tokens_list), 2),
            "tokens_max": max(tokens_list),
        }
        print(json.dumps(summary, indent=2))
        return 0
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
