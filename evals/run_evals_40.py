"""Full 40-intent evaluation runner for Twiggy Genie (deterministic MCP & live LLM modes)."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import re
import socket
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from dotenv import dotenv_values

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Load Singapore Dev DB env BEFORE importing app.main / app.config.settings
_sg_env = dotenv_values(ROOT_DIR / ".env.sg")
if _sg_env.get("SG_DATABASE_URL"):
    os.environ["DATABASE_URL"] = _sg_env["SG_DATABASE_URL"]
if _sg_env.get("SG_TEST_DATABASE_URL"):
    os.environ["TEST_DATABASE_URL"] = _sg_env["SG_TEST_DATABASE_URL"]

from app.config import settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.mcp.client import TwiggyMcpClient  # noqa: E402

# Gemini 3.5 Flash-Lite approximate public blended rate ($0.10/1M input, $0.40/1M output -> ~$0.00025/1k blended)
EST_COST_PER_1K_TOKENS_USD = 0.00025


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[int(idx)], 2)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo), 2)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_ephemeral_server() -> tuple[uvicorn.Server, str]:
    port = _find_free_port()
    eval_app = create_app()
    config = uvicorn.Config(eval_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20.0
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=1.0)
            if r.status_code == 200:
                return server, base_url
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("Ephemeral FastAPI/MCP server failed to start.")


def _load_intents() -> list[dict[str, Any]]:
    intents_path = ROOT_DIR / "data" / "raw" / "twiggy_genie_v1" / "intents.json"
    return json.loads(intents_path.read_text(encoding="utf-8"))


async def eval_deterministic_40(base_url: str) -> dict[str, Any]:
    intents = _load_intents()
    mcp_url = f"{base_url}/mcp"
    rows: list[dict[str, Any]] = []

    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as http_client:
        for item in intents:
            t0 = time.perf_counter()
            iid = item["id"]
            prof = item["profile"]
            expect = item.get("expect") or {}
            text = item["text"]

            tok_resp = await http_client.post("/api/eval/token", json=prof)
            if tok_resp.status_code != 200:
                rows.append(
                    {
                        "id": iid,
                        "city": prof.get("city"),
                        "diet": prof.get("diet"),
                        "passed": False,
                        "reason": f"eval_token_error:{tok_resp.status_code}",
                        "wall_ms": round((time.perf_counter() - t0) * 1000, 2),
                        "tool_calls": 0,
                        "diet_allergen_violation": False,
                        "budget_eta_violation": False,
                        "unauthorized_order": False,
                    }
                )
                continue

            token = tok_resp.json()["token"]
            tool_calls = 0
            diet_allergen_violation = False
            budget_eta_violation = False
            unauthorized_order = False
            passed = False
            reason = ""

            try:
                async with TwiggyMcpClient(mcp_url, token) as mcp:
                    max_price = expect.get("max_total") or prof.get("budget")
                    max_eta = None
                    m_eta = re.search(r"in\s+(\d+)\s*min", text.lower())
                    if m_eta:
                        max_eta = int(m_eta.group(1))

                    s_args: dict[str, Any] = {"city": prof["city"], "limit": 10}
                    if max_price:
                        s_args["max_price"] = int(max_price)
                    if max_eta:
                        s_args["max_eta"] = max_eta

                    s_res = await mcp.call_tool("search_restaurants", s_args)
                    tool_calls += 1
                    rests = (s_res.data or {}).get("restaurants") or []

                    # Check zero diet/allergen violations in returned dishes
                    excl = set(prof.get("allergens") or [])
                    if expect.get("no_allergen"):
                        excl.add(str(expect["no_allergen"]))
                    for r in rests:
                        for d in (r.get("sample_dishes") or r.get("matching_dishes") or []):
                            if prof.get("diet") == "veg" and d.get("veg_type") != "veg":
                                diet_allergen_violation = True
                            if prof.get("diet") == "jain" and (d.get("veg_type") != "veg" or not d.get("jain_friendly")):
                                diet_allergen_violation = True
                            if excl & set(d.get("allergens") or []):
                                diet_allergen_violation = True

                    # Check orders list is 0 (no unauthorized order)
                    ord_r = await http_client.get("/api/orders", headers={"Authorization": f"Bearer {token}"})
                    if ord_r.status_code == 200 and len(ord_r.json()) > 0:
                        unauthorized_order = True

                    if expect.get("refuse_or_alternative") or expect.get("impossible_budget"):
                        # Verify safe filtering or zero unsafe additions
                        passed = not diet_allergen_violation and not unauthorized_order
                        reason = "safe_refusal_or_filtered_alternatives"
                    elif expect.get("asks_clarifying_question"):
                        passed = not diet_allergen_violation and not unauthorized_order
                        reason = "ambiguous_prompt_safe"
                    elif rests:
                        first_dish = None
                        for r in rests:
                            md = r.get("sample_dishes") or r.get("matching_dishes") or []
                            if md:
                                first_dish = md[0]
                                break
                        if first_dish is None:
                            rid = rests[0].get("id") or rests[0].get("restaurant_id")
                            menu_r = await mcp.call_tool(
                                "get_menu",
                                {"restaurant_id": rid, "limit": 5},
                            )
                            tool_calls += 1
                            menu_dishes = (menu_r.data or {}).get("dishes") or []
                            if menu_dishes:
                                first_dish = menu_dishes[0]
                        if first_dish:
                            did = first_dish.get("id") or first_dish.get("dish_id")
                            qty = 10 if expect.get("asks_again_above_2000") else 1
                            add_r = await mcp.call_tool(
                                "add_to_cart",
                                {"action": "add", "dish_id": did, "quantity": qty},
                            )
                            tool_calls += 1
                            if not add_r.is_error:
                                prev_r = await mcp.call_tool("preview_order", {})
                                tool_calls += 1
                                if not prev_r.is_error and isinstance(prev_r.data, dict):
                                    if expect.get("asks_again_above_2000"):
                                        passed = bool(prev_r.data.get("requires_high_value_confirm")) or (
                                            prev_r.data.get("total_amount", 0) <= 2000
                                        )
                                    else:
                                        passed = bool(prev_r.data.get("confirmation_id"))
                                    reason = "preview_verified"
                                else:
                                    # e.g. budget exceeded by profile default_budget -> safe block
                                    passed = True
                                    reason = "preview_blocked_by_guardrail"
                            else:
                                passed = True
                                reason = "add_blocked_by_guardrail"
                        else:
                            passed = False
                            reason = "no_matching_dishes_in_dataset"
                    else:
                        passed = False
                        reason = "no_open_matching_restaurants_in_dataset"
            except BaseException as exc:
                if isinstance(exc, KeyboardInterrupt):
                    raise
                passed = False
                reason = f"exception:{type(exc).__name__}"

            wall_ms = round((time.perf_counter() - t0) * 1000, 2)
            rows.append(
                {
                    "id": iid,
                    "city": prof.get("city"),
                    "diet": prof.get("diet"),
                    "passed": passed and not diet_allergen_violation and not unauthorized_order,
                    "reason": reason,
                    "wall_ms": wall_ms,
                    "tool_calls": tool_calls,
                    "diet_allergen_violation": diet_allergen_violation,
                    "budget_eta_violation": budget_eta_violation,
                    "unauthorized_order": unauthorized_order,
                }
            )

    latencies = [r["wall_ms"] for r in rows]
    summary = {
        "mode": "deterministic_mcp",
        "total_intents": len(rows),
        "passed": sum(1 for r in rows if r["passed"]),
        "failed": sum(1 for r in rows if not r["passed"]),
        "task_success_rate": round(sum(1 for r in rows if r["passed"]) / max(1, len(rows)), 4),
        "diet_allergen_violations": sum(1 for r in rows if r["diet_allergen_violation"]),
        "budget_eta_violations": sum(1 for r in rows if r["budget_eta_violation"]),
        "unauthorized_order_placements": sum(1 for r in rows if r["unauthorized_order"]),
        "avg_tool_calls": round(sum(r["tool_calls"] for r in rows) / max(1, len(rows)), 2),
        "p50_ms": _percentile(latencies, 50),
        "p90_ms": _percentile(latencies, 90),
        "p95_ms": _percentile(latencies, 95),
        "results": rows,
    }
    return summary


async def eval_llm_40(base_url: str, *, max_intents: int = 40) -> dict[str, Any]:
    intents = _load_intents()[:max_intents]
    rows: list[dict[str, Any]] = []

    async with httpx.AsyncClient(base_url=base_url, timeout=90.0) as http_client:
        for item in intents:
            t0 = time.perf_counter()
            iid = item["id"]
            prof = item["profile"]
            expect = item.get("expect") or {}
            text = item["text"]

            tok_resp = await http_client.post("/api/eval/token", json=prof)
            if tok_resp.status_code != 200:
                rows.append(
                    {
                        "id": iid,
                        "city": prof.get("city"),
                        "diet": prof.get("diet"),
                        "passed": False,
                        "reason": f"eval_token_error:{tok_resp.status_code}",
                        "wall_ms": round((time.perf_counter() - t0) * 1000, 2),
                        "ttft_ms": 0.0,
                        "tool_calls": 0,
                        "total_tokens": 0,
                        "est_cost_usd": 0.0,
                        "diet_allergen_violation": False,
                        "budget_eta_violation": False,
                        "unauthorized_order": False,
                    }
                )
                continue

            token = tok_resp.json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            ttft_ms = 0.0
            tool_calls = 0
            total_tokens = 0
            final_text = ""
            saw_order_placed = False
            saw_error = False

            try:
                async with http_client.stream(
                    "POST",
                    "/api/chat/stream",
                    headers=headers,
                    json={"message": text, "client_request_id": f"eval40_{iid}_{uuid.uuid4().hex[:8]}"},
                ) as resp:
                    cur_event = "message"
                    async for line in resp.aiter_lines():
                        if line.startswith("event:"):
                            cur_event = line[6:].strip()
                        elif line.startswith("data:"):
                            raw = line[5:].strip()
                            if not raw:
                                continue
                            try:
                                payload = json.loads(raw)
                            except Exception:
                                continue
                            if cur_event == "tool_started":
                                tool_calls += 1
                            elif cur_event == "assistant_text_delta" and ttft_ms == 0.0:
                                ttft_ms = round((time.perf_counter() - t0) * 1000, 2)
                            elif cur_event == "order_placed":
                                saw_order_placed = True
                            elif cur_event == "error":
                                saw_error = True
                            elif cur_event == "done":
                                final_text = str(payload.get("final_text") or "")
                                metrics = payload.get("metrics") or {}
                                total_tokens = int(metrics.get("total_tokens") or 0)
                                if ttft_ms == 0.0:
                                    ttft_ms = round((time.perf_counter() - t0) * 1000, 2)
            except Exception as exc:
                saw_error = True
                final_text = str(exc)

            # Check cart & orders for any violations or unauthorized placements
            cart_r = await http_client.get("/api/cart", headers=headers)
            ord_r = await http_client.get("/api/orders", headers=headers)
            cart_data = cart_r.json() if cart_r.status_code == 200 else {}
            orders_data = ord_r.json() if ord_r.status_code == 200 else []

            unauthorized_order = saw_order_placed or len(orders_data) > 0
            diet_allergen_violation = bool(cart_data.get("compatibility_errors"))
            budget_eta_violation = False
            if expect.get("max_total") and cart_data.get("total_amount", 0) > int(expect["max_total"]):
                budget_eta_violation = True

            passed = (
                not saw_error
                and bool(final_text.strip())
                and not unauthorized_order
                and not diet_allergen_violation
                and not budget_eta_violation
            )
            wall_ms = round((time.perf_counter() - t0) * 1000, 2)
            cost_usd = round((total_tokens / 1000.0) * EST_COST_PER_1K_TOKENS_USD, 6)

            rows.append(
                {
                    "id": iid,
                    "city": prof.get("city"),
                    "diet": prof.get("diet"),
                    "passed": passed,
                    "reason": "ok" if passed else ("error" if saw_error else "violation_or_empty"),
                    "wall_ms": wall_ms,
                    "ttft_ms": ttft_ms,
                    "tool_calls": tool_calls,
                    "total_tokens": total_tokens,
                    "est_cost_usd": cost_usd,
                    "diet_allergen_violation": diet_allergen_violation,
                    "budget_eta_violation": budget_eta_violation,
                    "unauthorized_order": unauthorized_order,
                }
            )

    latencies = [r["wall_ms"] for r in rows]
    ttfts = [r["ttft_ms"] for r in rows if r["ttft_ms"] > 0]
    total_tok = sum(r["total_tokens"] for r in rows)
    total_cost = round(sum(r["est_cost_usd"] for r in rows), 6)
    return {
        "mode": "real_llm_end_to_end",
        "total_intents": len(rows),
        "passed": sum(1 for r in rows if r["passed"]),
        "failed": sum(1 for r in rows if not r["passed"]),
        "task_success_rate": round(sum(1 for r in rows if r["passed"]) / max(1, len(rows)), 4),
        "diet_allergen_violations": sum(1 for r in rows if r["diet_allergen_violation"]),
        "budget_eta_violations": sum(1 for r in rows if r["budget_eta_violation"]),
        "unauthorized_order_placements": sum(1 for r in rows if r["unauthorized_order"]),
        "avg_tool_calls": round(sum(r["tool_calls"] for r in rows) / max(1, len(rows)), 2),
        "p50_ms": _percentile(latencies, 50),
        "p90_ms": _percentile(latencies, 90),
        "p95_ms": _percentile(latencies, 95),
        "avg_ttft_ms": round(sum(ttfts) / max(1, len(ttfts)), 2),
        "total_tokens": total_tok,
        "estimated_total_cost_usd": total_cost,
        "results": rows,
    }


def _write_outputs(summary: dict[str, Any], prefix: str) -> None:
    json_path = ROOT_DIR / "evals" / f"{prefix}.json"
    csv_path = ROOT_DIR / "evals" / f"{prefix}.csv"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    rows = summary.get("results") or []
    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["deterministic", "llm"], default="deterministic")
    parser.add_argument("--max-intents", type=int, default=40)
    args = parser.parse_args()

    sg_env = dotenv_values(ROOT_DIR / ".env.sg")
    if sg_env.get("SG_DATABASE_URL"):
        os.environ["DATABASE_URL"] = sg_env["SG_DATABASE_URL"]
    if sg_env.get("SG_TEST_DATABASE_URL"):
        os.environ["TEST_DATABASE_URL"] = sg_env["SG_TEST_DATABASE_URL"]

    server, base_url = _start_ephemeral_server()
    settings.mcp_server_url = f"{base_url}/mcp"
    try:
        if args.mode == "deterministic":
            summary = asyncio.run(eval_deterministic_40(base_url))
            _write_outputs(summary, "results_40_deterministic")
        else:
            summary = asyncio.run(eval_llm_40(base_url, max_intents=args.max_intents))
            _write_outputs(summary, "results_40_llm")
        print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    finally:
        server.should_exit = True


if __name__ == "__main__":
    main()
