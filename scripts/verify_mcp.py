"""End-to-end verification script using the official MCP SDK Streamable HTTP client.

Executes the full 15-step MCP protocol flow:
1. Create an evaluation token via POST /api/eval/token
2. Connect to /mcp with Bearer authentication
3. Initialize MCP session
4. Discover tools via tools/list
5. Verify all 8 exact tool names
6. search_restaurants
7. get_menu
8. add_to_cart
9. view_cart
10. preview_order
11. Verify no order exists yet
12. Simulate explicit user approval in test harness
13. place_order
14. track_order
15. cancel_order
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.mcp.client import TwiggyMcpClient  # noqa: E402

EXPECTED_TOOLS = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]


async def run_verification(base_url: str) -> None:
    base = base_url.rstrip("/")
    mcp_url = f"{base}/mcp"

    # 1. Create an evaluation token
    async with httpx.AsyncClient(timeout=30.0) as http:
        eval_resp = await http.post(
            f"{base}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
        eval_resp.raise_for_status()
        token = eval_resp.json()["token"]
        print("1. Created eval token (redacted): <BEARER_TOKEN>")

        # 2-3. Connect to /mcp & initialize MCP session
        async with TwiggyMcpClient(mcp_url, token) as client:
            print("2-3. Connected & initialized Streamable HTTP MCP session at", mcp_url)

            # 4-5. Discover tools & verify exact 8 names
            tools = await client.list_tools()
            tool_names = [t.name for t in tools]
            print("4-5. Discovered tools:", tool_names)
            assert set(tool_names) == set(EXPECTED_TOOLS), f"Mismatch: {tool_names}"

            # 6. search_restaurants
            s_res = await client.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 5})
            assert not s_res.is_error, s_res.raw_text
            print(f"6. search_restaurants -> {s_res.data['total']} open restaurants")

            # 7. get_menu on R001
            m_res = await client.call_tool("get_menu", {"restaurant_id": "R001"})
            assert not m_res.is_error, m_res.raw_text
            print(f"7. get_menu(R001) -> {m_res.data['total']} eligible dishes")

            # 8. add_to_cart D0001
            a_res = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            assert not a_res.is_error, a_res.raw_text
            print(f"8. add_to_cart(D0001) -> total ₹{a_res.data['total_amount']}")

            # 9. view_cart
            v_res = await client.call_tool("view_cart", {})
            assert not v_res.is_error, v_res.raw_text
            print(f"9. view_cart -> {v_res.data['total_items']} item(s), remaining ₹{v_res.data['remaining_budget']}")

            # 10. preview_order
            p_res = await client.call_tool("preview_order", {})
            assert not p_res.is_error, p_res.raw_text
            conf_id = p_res.data["confirmation_id"]
            print(f"10. preview_order -> total ₹{p_res.data['total_amount']}, ETA {p_res.data['estimated_delivery_minutes']}m, conf=<REDACTED>")

            # 11. Verify no order exists yet
            orders_before = await http.get(
                f"{base}/api/orders", headers={"Authorization": f"Bearer {token}"}
            )
            assert orders_before.status_code == 200 and orders_before.json() == []
            print("11. Verified 0 orders exist before explicit approval.")

            # 12. Simulate explicit user approval in test harness
            print("12. [Harness] Simulated explicit user approval for preview.")

            # 13. place_order
            pl_res = await client.call_tool("place_order", {"confirmation_id": conf_id})
            assert not pl_res.is_error, pl_res.raw_text
            order_id = pl_res.data["id"]
            print(f"13. place_order -> order_id={order_id}, status={pl_res.data['status']}")

            # 14. track_order
            tr_res = await client.call_tool("track_order", {"order_id": order_id})
            assert not tr_res.is_error, tr_res.raw_text
            print(f"14. track_order -> status={tr_res.data['status']}, can_cancel={tr_res.data['can_cancel']}")

            # 15. cancel_order
            ca_res = await client.call_tool("cancel_order", {"order_id": order_id, "reason": "MCP verification cleanup"})
            assert not ca_res.is_error, ca_res.raw_text
            print(f"15. cancel_order -> status={ca_res.data['status']}")

            # Cleanup eval user's test order history is isolated; print summary
            print(json.dumps({"status": "ALL_15_MCP_STEPS_PASSED", "tools": tool_names}))


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Twiggy Genie Streamable HTTP MCP server.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Backend base URL")
    args = parser.parse_args()
    asyncio.run(run_verification(args.base_url))


if __name__ == "__main__":
    main()
