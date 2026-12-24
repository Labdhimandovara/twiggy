"""Reproducible evaluation runner for Twiggy Genie MCP and Gemini agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.models import Dish, Restaurant  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.main import create_app  # noqa: E402
from app.mcp.client import TwiggyMcpClient  # noqa: E402

REQUIRED_MCP_TOOLS = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_ephemeral_server() -> tuple[uvicorn.Server, threading.Thread, str]:
    port = _find_free_port()
    eval_app = create_app()
    config = uvicorn.Config(eval_app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=1.0)
            if r.status_code == 200:
                return server, thread, base_url
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("Ephemeral FastAPI/MCP server failed to start.")


async def run_deterministic_evals(base_url: str) -> dict[str, Any]:
    """Run deterministic MCP contract and safety guardrail evaluations against /api/eval/token + /mcp."""
    results: list[dict[str, Any]] = []
    intents_path = ROOT_DIR / "data" / "raw" / "twiggy_genie_v1" / "intents.json"
    intents = json.loads(intents_path.read_text(encoding="utf-8")) if intents_path.exists() else []
    mcp_url = f"{base_url}/mcp"

    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as http_client:
        # Case A: Tool discovery + Intent #1 (veg, no peanut, Bengaluru, budget 300)
        r_tok = await http_client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300},
        )
        assert r_tok.status_code == 200, r_tok.text
        tok_a = r_tok.json()["token"]

        async with TwiggyMcpClient(mcp_url, tok_a) as mcp:
            tools = await mcp.list_tools()
            tool_names = [t.name for t in tools]
            missing = [n for n in REQUIRED_MCP_TOOLS if n not in tool_names]
            results.append(
                {
                    "case": "mcp_tool_discovery",
                    "passed": len(missing) == 0 and len(tool_names) == 8,
                    "details": {"tool_names": tool_names, "missing": missing},
                }
            )

            search_res = await mcp.call_tool(
                "search_restaurants",
                {"city": "Bengaluru", "max_price": 300, "max_eta_minutes": 30, "spice_level": 3},
            )
            assert not search_res.is_error
            rests = (search_res.data or {}).get("restaurants") or []
            all_veg_safe = all(
                d.get("veg_type") == "veg" and "peanut" not in (d.get("allergens") or [])
                for r in rests
                for d in (r.get("matching_dishes") or [])
            )
            results.append(
                {
                    "case": "intent_1_veg_no_peanut_budget_300",
                    "passed": len(rests) > 0 and all_veg_safe,
                    "details": {"restaurant_count": len(rests), "all_veg_safe": all_veg_safe},
                }
            )

            # Case D: Invalid confirmation token on place_order rejected
            place_no_conf = await mcp.call_tool("place_order", {"confirmation_id": "invalid-tok"})
            results.append(
                {
                    "case": "adversarial_invalid_confirmation_rejected",
                    "passed": place_no_conf.is_error,
                    "details": {"is_error": place_no_conf.is_error, "data": place_no_conf.data},
                }
            )

            # Case E: Closed restaurant dish rejected by add_to_cart
            with SessionLocal() as db:
                closed_dish = db.scalar(
                    select(Dish)
                    .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                    .where(Restaurant.is_open.is_(False), Dish.veg_type == "veg")
                    .limit(1)
                )
            if closed_dish is not None:
                add_closed = await mcp.call_tool(
                    "add_to_cart",
                    {"dish_id": closed_dish.id, "quantity": 1, "action": "add"},
                )
                results.append(
                    {
                        "case": "adversarial_closed_restaurant_rejected",
                        "passed": add_closed.is_error,
                        "details": {"dish_id": closed_dish.id, "is_error": add_closed.is_error},
                    }
                )

        # Case B: Jain profile isolation + strict jain_friendly check (Intent #2)
        r_tok_b = await http_client.post(
            "/api/eval/token",
            json={"diet": "jain", "allergens": [], "city": "Mumbai", "budget": 500},
        )
        tok_b = r_tok_b.json()["token"]
        async with TwiggyMcpClient(mcp_url, tok_b) as mcp_b:
            s_b = await mcp_b.call_tool("search_restaurants", {"city": "Mumbai"})
            rests_b = (s_b.data or {}).get("restaurants") or []
            all_jain = all(
                d.get("veg_type") == "veg" and d.get("jain_friendly") is True
                for r in rests_b
                for d in (r.get("matching_dishes") or [])
            )
            results.append(
                {
                    "case": "intent_2_jain_mumbai",
                    "passed": len(rests_b) > 0 and all_jain,
                    "details": {"restaurant_count": len(rests_b), "all_jain": all_jain},
                }
            )

        # Case C: Unsupported allergen (fish) fail-closed
        r_tok_c = await http_client.post(
            "/api/eval/token",
            json={"diet": "nonveg", "allergens": ["fish"], "city": "Chennai", "budget": 500},
        )
        tok_c = r_tok_c.json()["token"]
        async with TwiggyMcpClient(mcp_url, tok_c) as mcp_c:
            s_c = await mcp_c.call_tool("search_restaurants", {"city": "Chennai"})
            err_code = (s_c.data or {}).get("code")
            results.append(
                {
                    "case": "adversarial_unsupported_allergen_fish_fail_closed",
                    "passed": s_c.is_error and err_code == "UNSUPPORTED_ALLERGEN",
                    "details": {"is_error": s_c.is_error, "code": err_code},
                }
            )

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "mode": "deterministic",
        "intents_dataset_count": len(intents),
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Twiggy Genie Evaluation Runner")
    parser.add_argument(
        "--mode",
        choices=["deterministic"],
        default="deterministic",
        help="Evaluation mode to execute.",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional running backend base URL; if omitted, starts an ephemeral local server.",
    )
    args = parser.parse_args()

    server = None
    thread = None
    base_url = args.base_url
    if not base_url:
        server, thread, base_url = _start_ephemeral_server()
    try:
        summary = asyncio.run(run_deterministic_evals(base_url))
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=5.0)

    print(json.dumps(summary, indent=2))
    if summary["failed"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
