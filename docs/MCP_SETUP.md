# Twiggy Genie — Remote MCP Server Setup & Client Guide

Twiggy Genie exposes a remote Model Context Protocol (MCP) server using the **official Python MCP SDK (`mcp==1.30.0`)** and **stateless Streamable HTTP** transport at `/mcp`.

---

## 1. Endpoints
- **Local MCP endpoint**: `http://127.0.0.1:8000/mcp`
- **Production MCP endpoint (planned after Phase 5)**: `https://<your-render-or-railway-domain>/mcp`
- **Evaluation token endpoint**: `POST /api/eval/token`

---

## 2. Authentication (`Authorization: Bearer <token>`)
Every request to `/mcp` (`initialize`, `tools/list`, `tools/call`) requires a valid JWT Bearer token in the `Authorization` header.

### Generate an Evaluation Bearer Token
```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Pune",
    "budget": 500
  }'
```
Response:
```json
{
  "token": "<YOUR_BEARER_TOKEN>"
}
```
*(Note: Never commit or paste real tokens into configuration files.)*

---

## 3. Tested Clients

### A. Official Python MCP SDK Client (Tested & Verified)
Use `TwiggyMcpClient` (`backend/app/mcp/client.py`) or `mcp.client.streamable_http.streamable_http_client`:
```python
import asyncio
from app.mcp.client import TwiggyMcpClient

async def main():
    async with TwiggyMcpClient("http://127.0.0.1:8000/mcp", "<YOUR_BEARER_TOKEN>") as client:
        tools = await client.list_tools()
        print([t.name for t in tools])
        res = await client.call_tool("search_restaurants", {"city": "Pune", "limit": 5})
        print(res.data)

asyncio.run(main())
```
Run the full 15-step end-to-end verification script:
```bash
backend\.venv\Scripts\python scripts/verify_mcp.py --base-url http://127.0.0.1:8000
```

---

## 4. External Clients (Documented — Not Tested in Headless Environment)

### A. MCP Inspector
1. Start the backend (`uvicorn app.main:app --port 8000`).
2. Run `npx @modelcontextprotocol/inspector`.
3. Select **Streamable HTTP**, URL `http://127.0.0.1:8000/mcp`, and add header `Authorization: Bearer <YOUR_BEARER_TOKEN>`.

### B. Cursor (`.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_BEARER_TOKEN>"
      }
    }
  }
}
```

### C. Claude-Compatible Remote MCP Clients
Clients that support remote Streamable HTTP MCP servers with custom `Authorization: Bearer` headers can connect directly to `http://127.0.0.1:8000/mcp`. Clients that only support local `stdio` servers require a `stdio`-to-Streamable-HTTP bridge (such as `mcp-remote`).

---

## 5. Exact Eight MCP Tools
1. `search_restaurants` (`readOnlyHint=true`) — Discover open restaurants in a city with `>=1` eligible dish.
2. `get_menu` (`readOnlyHint=true`) — Retrieve eligible dishes for a `restaurant_id`.
3. `add_to_cart` — Add/set/remove/clear cart items with deterministic diet, allergen, `is_open`, and budget checks.
4. `view_cart` (`readOnlyHint=true`) — Inspect cart items, total, remaining budget, ETA, and compatibility warnings.
5. `preview_order` — Generate an expiring opaque `confirmation_id` without placing an order.
6. `place_order` (`destructiveHint=true`) — Atomically place a simulated order using `confirmation_id`. Orders `> ₹2,000` require prior interactive browser authorization.
7. `track_order` — Sync and return simulated order status (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
8. `cancel_order` (`destructiveHint=true`) — Cancel an order in `PLACED` or `ACCEPTED` status.

---

## 6. Troubleshooting
- **HTTP 401 `Authorization: Bearer <token> header required`**: Ensure `Authorization: Bearer <token>` is sent on every `/mcp` request (`initialize`, `tools/list`, `tools/call`).
- **HTTP 422 `HIGH_VALUE_CONFIRMATION_REQUIRED`**: Orders `> ₹2,000` require explicit interactive browser authorization via `POST /api/orders/authorize-high-value` (Bearer-only AI clients cannot self-authorize).
- **HTTP 422 `UNSUPPORTED_ALLERGEN`**: Profile declares an allergen outside the 7 canonical dataset tags (e.g. `fish`); system fails closed.
