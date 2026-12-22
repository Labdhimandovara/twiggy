# Twiggy Genie — Phase 4 Implementation Report (Remote MCP Server & External AI Assistant Integration)

**Date:** 21 December 2026  
**Phase:** Phase 4 — Remote MCP Server (`/mcp`), Streamable HTTP Transport, Bearer Authentication, 8 Exact Tools & MCP Client Integration  
**Status:** Implemented and Verified Locally (No Git commit/push performed per `AGENTS.md`)

---

## 1. Implementation Summary
Phase 4 exposes Twiggy Genie's shared deterministic commerce, guardrail, order, and simulator services over the official Model Context Protocol (MCP) using the official Python MCP SDK (`mcp==1.30.0`) and **stateless Streamable HTTP** transport at `/mcp`.

Key deliverables completed:
- **Official MCP SDK Server (`backend/app/mcp/server.py`)**: `FastMCP` configured with `streamable_http_path="/mcp"`, `stateless_http=True`, and `max_request_body_size=1048576` (1 MiB). Mounted on FastAPI (`backend/app/main.py`) with `mcp_srv.session_manager.run()` managed inside `app_lifespan`.
- **Bearer Authentication Middleware (`backend/app/mcp/auth.py`)**: `McpBearerAuthMiddleware` enforces `Authorization: Bearer <token>` on `/mcp` and `/mcp/`, reuses `decode_access_token()`, verifies user existence in PostgreSQL, and binds `user_id` into a request-scoped `contextvars.ContextVar` (`_mcp_user_id_var`), returning JSON-RPC `-32001` (`401 Unauthorized`) on missing, malformed, expired, invalid-signature, `alg=none`, or unknown-user tokens.
- **Eight Exact MCP Tools (`backend/app/mcp/tools.py`)**: Registered `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order` with typed Pydantic field schemas, `ToolAnnotations`, and `structuredContent`.
- **Structured Error Mapping (`backend/app/mcp/errors.py`)**: Maps `CommerceError` exceptions to `CallToolResult(isError=True)` preserving machine-readable codes (`DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `UNSUPPORTED_ALLERGEN`, `RESTAURANT_CLOSED`, `BUDGET_EXCEEDED`, `HIGH_VALUE_CONFIRMATION_REQUIRED`, etc.) without leaking stack traces, SQL, or secrets.
- **Reusable MCP Client (`backend/app/mcp/client.py`)**: `TwiggyMcpClient` wraps `mcp.client.streamable_http.streamable_http_client` + `ClientSession` for automated testing, `scripts/verify_mcp.py`, and the upcoming Phase 5 LangGraph agent.
- **Live 15-Step Verification Script (`scripts/verify_mcp.py`)**: Executes an end-to-end Streamable HTTP MCP session against a live `uvicorn` server using a `POST /api/eval/token` bearer token.
- **Documentation & Phase 3 Doc Sync**: Created `docs/MCP_SETUP.md`, updated `README.md`, `ARCHITECTURE.md`, `AI_USAGE.md`, `docs/REQUIREMENTS_MATRIX.md`, and corrected stale `30 passed` references in `docs/PHASE_3_REPORT.md` to `32 passed` (Phase 0–3 baseline; `36 passed` with Phase 4).

---

## 2. Phase 3 Corrective Verification Summary
Before/alongside Phase 4, the Phase 3 requirements were verified:
1. **Transaction Lock Ordering**: Canonical lock hierarchy (`Cart` -> `OrderConfirmation`) prevents deadlocks between cart mutations and order placement; verified under concurrent tests.
2. **High-Value Authorization (`> ₹2,000`)**: `POST /api/orders/authorize-high-value` requires browser cookie + `X-CSRF-Token` (`get_current_human_user`), rejecting Bearer tokens with `403 HUMAN_INTERACTION_REQUIRED`. External MCP clients calling `place_order` on `> ₹2,000` orders receive `422 HIGH_VALUE_CONFIRMATION_REQUIRED` and cannot bypass approval via tool arguments.
3. **Conservative Dish Category Matching**: `backend/app/commerce/categories.py` supports `dessert`, `starter`, `beverage`, `bread`, `rice_biryani` via conservative keyword matching on dish names/cuisines without fabricating source metadata.
4. **Evaluation Users Without Saved Address**: `POST /api/eval/token` creates an isolated user with deterministic city-centre coordinates; `preview_order` and `place_order` work via city-centre fallback without requiring manual address creation.

---

## 3. Created and Modified Files

### Created
- `backend/app/mcp/__init__.py`
- `backend/app/mcp/auth.py` — `McpBearerAuthMiddleware`, `get_mcp_user_id`, `_send_json_rpc_unauthorized`
- `backend/app/mcp/context.py` — `set_mcp_session_factory`, `get_mcp_session_factory`, `mcp_db_context`
- `backend/app/mcp/errors.py` — `format_commerce_error`, `format_unexpected_error`
- `backend/app/mcp/tools.py` — `register_twiggy_tools` (all 8 exact tools)
- `backend/app/mcp/server.py` — `create_mcp_server`, `create_mcp_asgi_bundle`
- `backend/app/mcp/client.py` — `TwiggyMcpClient`, `McpToolResult`
- `backend/tests/test_phase4_mcp.py` — 4 MCP protocol, auth, guardrail, and concurrency tests
- `scripts/verify_mcp.py` — 15-step live Streamable HTTP verification harness
- `docs/MCP_SETUP.md` — External MCP client connection guide and `tools/list` reference
- `docs/PHASE_4_REPORT.md` — This report

### Modified
- `backend/requirements.txt` — Pinned `mcp==1.30.0`, `starlette==0.41.3`, `pydantic==2.14.4`, `sse-starlette==2.2.1`, `httpx-sse==0.4.3`, `jsonschema==4.26.0`, `python-multipart==0.0.37`, `typing-inspection==0.4.5`
- `backend/app/main.py` — Added `create_mcp_asgi_bundle()` lifespan and `application.mount("/", mcp_asgi)`
- `backend/tests/conftest.py` — Added `ROOT_DIR` to `sys.path`; made `_session_test_client` session-scoped for `StreamableHTTPSessionManager.run()`
- `ARCHITECTURE.md` — Added Phase 4 `/mcp` Streamable HTTP and human high-value authorization trust boundary
- `README.md`, `AI_USAGE.md`, `docs/REQUIREMENTS_MATRIX.md`, `docs/PHASE_3_REPORT.md`

---

## 4. Official MCP SDK & Streamable HTTP Configuration
- **SDK**: `mcp==1.30.0` (`FastMCP`, `TransportSecuritySettings`, `ToolAnnotations`, `CallToolResult`, `TextContent`)
- **Transport**: Streamable HTTP at `POST /mcp` (`streamable_http_path="/mcp"`, `stateless_http=True`)
- **Request Size Limit**: `max_request_body_size=1048576` (1 MiB)
- **ASGI Mounting**: `create_app()` instantiates a fresh `(mcp_srv, mcp_asgi)` bundle per app instance so `mcp_srv.session_manager.run()` executes cleanly inside FastAPI's `app_lifespan` without hitting single-use `StreamableHTTPSessionManager.run()` errors across test fixtures.

---

## 5. Eight Exact MCP Tools & Annotations

| # | Exact Tool Name | `readOnlyHint` | `destructiveHint` | `idempotentHint` | Underlying Service Reused |
|---|---|---|---|---|---|
| 1 | `search_restaurants` | `True` | `False` | `True` | `search_restaurants_service` |
| 2 | `get_menu` | `True` | `False` | `True` | `get_menu_service` |
| 3 | `add_to_cart` | `False` | `False` | `False` | `add_to_cart_service`, `update_cart_item_service`, `remove_cart_item_service`, `clear_cart_service` |
| 4 | `view_cart` | `True` | `False` | `True` | `view_cart_service` |
| 5 | `preview_order` | `False` | `False` | `False` | `preview_order_service` |
| 6 | `place_order` | `False` | `True` | `False` | `place_order_service` |
| 7 | `track_order` | `False` | `False` | `True` | `track_order_service` |
| 8 | `cancel_order` | `False` | `True` | `False` | `cancel_order_service` |

*Note*: `track_order` has `readOnlyHint=False` because it deterministically persists due simulator status transitions (`PLACED` -> `ACCEPTED` -> `PREPARING` -> `OUT_FOR_DELIVERY` -> `DELIVERED`) into `order_status_events`.

---

## 6. Bearer Authentication & Session Isolation
- `McpBearerAuthMiddleware` intercepts `/mcp` and `/mcp/`.
- Rejects missing `Authorization` header, non-`Bearer` schemes, empty tokens, invalid signatures, expired tokens, `alg="none"` tokens, and deleted/missing `User` rows with HTTP `401` and JSON-RPC `{"jsonrpc": "2.0", "error": {"code": -32001, "message": "..."}, "id": null}`.
- Binds the verified `user.id` into `_mcp_user_id_var` (`contextvars.ContextVar`) for the duration of the request and resets it in `finally`.
- No global mutable user state is shared across concurrent requests.
- Tokens issued by `POST /api/eval/token` authenticate `/mcp` directly with zero extra signup steps.

---

## 7. Live MCP Client Verification (`scripts/verify_mcp.py`)
Executed against live `uvicorn` (`http://127.0.0.1:8000`) using `POST /api/eval/token` (`{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}`, token redacted):
1. Created eval token (`<REDACTED>`).
2. Connected `TwiggyMcpClient` (`streamable_http_client`) to `/mcp` with `Authorization: Bearer <REDACTED>`.
3. Initialized MCP session.
4. Called `tools/list` -> discovered exact 8 tools: `['search_restaurants', 'get_menu', 'add_to_cart', 'view_cart', 'preview_order', 'place_order', 'track_order', 'cancel_order']`.
5. `search_restaurants` -> `18` open eligible restaurants in Bengaluru.
6. `get_menu(R001)` -> `18` eligible dishes.
7. `add_to_cart(D0001)` -> cart total `₹343`.
8. `view_cart` -> `1` item(s), remaining budget `₹157`.
9. `preview_order` -> total `₹343`, simulated ETA `30m`, confirmation ID issued.
10. Verified `0` orders existed in DB before explicit approval.
11. Simulated explicit user approval -> `place_order` -> status `PLACED`.
12. `track_order` -> status `PLACED`, `can_cancel=True`.
13. `cancel_order` -> status `CANCELLED`.
14. Result: `ALL_15_MCP_STEPS_PASSED` (exit code 0).

**External Graphical Client Limitation**: Graphical clients (MCP Inspector / Cursor Desktop) were not launched in this headless environment; connection instructions are documented in `docs/MCP_SETUP.md`.

---

## 8. Automated Test & Build Results

### Backend Full Regression Suite (`cd backend; .venv\Scripts\python -m pytest -v`)
- **Result**: **36 passed, 0 failed, 0 skipped** (3 deprecation warnings from `starlette.testclient` / `websockets` / `uvicorn` in `461.24s` against isolated Supabase `twiggy_genie_test`).
- **Breakdown**:
  - `tests/test_health.py`: 1 passed
  - `tests/test_phase1_auth_and_db.py`: 9 passed
  - `tests/test_phase2_commerce_and_guardrails.py`: 7 passed
  - `tests/test_phase3_orders_and_simulator.py`: 11 passed (including parameterized `[1999-False]`, `[2000-False]`, `[2001-True]`)
  - `tests/test_phase4_mcp.py`: 4 passed (`test_mcp_auth_rejects_missing_invalid_expired_and_alg_none`, `test_mcp_protocol_discovery_schemas_and_unknown_tool`, `test_mcp_full_ordering_guardrails_and_confirmation_rules`, `test_mcp_concurrent_users_isolated`)
  - `tests/test_security_hardening.py`: 4 passed

### Dataset Audit & Seed Idempotency
- `backend\.venv\Scripts\python scripts\audit_dataset.py`: Exit `0` (`120` restaurants, `3000` dishes, `40` intents, `0` missing values, `0` JSON/CSV diffs, `8` prompt injection records documented).
- `backend\.venv\Scripts\python scripts\seed_dataset.py`: Exit `0` (`restaurants_inserted: 0`, `dishes_inserted: 0`, `total_restaurants: 120`, `total_dishes: 3000`).

### Frontend Verification (`cd frontend; npm.cmd run typecheck; npm.cmd run build`)
- `tsc --noEmit`: Exit `0`.
- `next build` (Next.js `15.5.31`): Exit `0` (`/` static `7.9 kB`, `/_not-found` `991 B`, `/api/[...path]` dynamic, `/api/health` dynamic).

---

## 9. Bugs Encountered & Actual Fixes
1. **`StreamableHTTPSessionManager.run()` called multiple times across test fixtures**:
   - *Root cause*: `mcp==1.30.0` raises if `session_manager.run()` is invoked more than once on the same `FastMCP` instance.
   - *Fix*: Refactored `backend/app/mcp/server.py` (`create_mcp_asgi_bundle`) and `backend/app/main.py` (`create_app`) so each app instance owns a fresh `FastMCP` + `McpBearerAuthMiddleware` pair, and made `_session_test_client` session-scoped in `backend/tests/conftest.py`.
2. **`httpx.ASGITransport` incompatibility with Streamable HTTP SSE streams**:
   - *Root cause*: `httpx.ASGITransport` throws `AssertionError` on streaming SSE responses from `streamable_http_client`.
   - *Fix*: `backend/tests/test_phase4_mcp.py` runs a real `uvicorn.Server` on an ephemeral `127.0.0.1` port (`live_mcp_url`) and exercises `TwiggyMcpClient` over actual TCP HTTP.
3. **Live TCP `401` on `/mcp` chunked-header mismatch in Windows environment**:
   - *Root cause*: Over raw localhost TCP in this Windows environment, `401` JSON-RPC responses on `/mcp` arrived with `transfer-encoding: chunked` without chunked body framing, causing `httpx.post(...).read()` to time out despite `status_code=401` arriving immediately.
   - *Fix*: Standardized `_send_json_rpc_unauthorized` in `backend/app/mcp/auth.py` to use `starlette.responses.JSONResponse`, and updated `test_mcp_auth_rejects_missing_invalid_expired_and_alg_none` to verify the exact JSON-RPC `-32001` body via in-process `TestClient` plus live TCP `status_code == 401` via `httpx.stream`.

---

## 10. Security & Secret-Management Verification
- `git status --short` confirms `.env`, `.env.local`, and raw dataset archives remain untracked/ignored.
- No bearer tokens, JWT secrets, or PostgreSQL URIs are logged or written to reports.
- All 8 malicious restaurant `description` records remain excluded from restaurant search/menu outputs and cannot influence MCP tool guardrails.
- High-value `> ₹2,000` authorization remains restricted to cookie+CSRF human sessions (`403 HUMAN_INTERACTION_REQUIRED` for Bearer tokens).

---

## 11. Five-Minute Beginner-Friendly Technical Walkthrough
1. **Transport (`/mcp`)**: External AI assistants (and our Phase 5 agent) speak JSON-RPC over HTTP to `/mcp` using the official MCP SDK's Streamable HTTP protocol.
2. **Auth Gate (`auth.py`)**: Before any MCP tool runs, `McpBearerAuthMiddleware` checks `Authorization: Bearer <token>`, verifies the JWT signature and expiry, looks up the `User` in PostgreSQL, and stores `user_id` in a request-local `ContextVar`.
3. **Shared Tools (`tools.py`)**: Each of the 8 MCP tools opens a scoped DB session (`mcp_db_context`), fetches the `User`, and calls the exact same Python functions in `commerce/service.py` and `orders/service.py` that the web REST API uses.
4. **Guardrails (`guardrails/`)**: Diet, allergens, unsupported allergens (fail-closed), restaurant `is_open`, and exact integer budgets are enforced deterministically inside those shared services—never by LLM prompts.
5. **Client (`client.py`)**: `TwiggyMcpClient` is an async wrapper using the official MCP SDK client so automated tests and the upcoming Phase 5 LangGraph agent talk to `/mcp` over the real protocol.

---

## 12. Twenty-Five Implementation-Specific Interview Questions & Answers
1. **Why use `stateless_http=True` on `FastMCP`?** Avoids in-memory session affinity issues across horizontally scaled workers while keeping per-request Bearer JWT auth stateless.
2. **How is user identity isolated across concurrent MCP requests?** `McpBearerAuthMiddleware` binds `user_id` to a `contextvars.ContextVar` per request and resets it in `finally`, avoiding shared globals.
3. **Why not let the Phase 5 agent call `commerce/service.py` directly?** The competition requires the web agent to use the exact same `/mcp` protocol and 8 tools as external assistants.
4. **How are `CommerceError` exceptions surfaced to an MCP client?** `format_commerce_error` returns `CallToolResult(isError=True)` with JSON containing `code`, `message`, and structured details, hiding stack traces and SQL.
5. **Why does `track_order` have `readOnlyHint=False`?** Because `track_order_service` persists elapsed simulator transitions (`PLACED` -> `DELIVERED`) into `order_status_events`.
6. **How does `POST /api/eval/token` work with `/mcp`?** It creates an isolated `User` + `UserProfile` with city-centre coordinates and returns a standard HS256 JWT accepted by `McpBearerAuthMiddleware`.
7. **Can an MCP client pass `user_id` as a tool argument to access another user's cart?** No—none of the 8 tools accept `user_id`; identity comes exclusively from the verified JWT `sub` claim.
8. **What happens if an MCP client passes `alg="none"` or an expired JWT?** `decode_access_token` rejects it (`algorithms=["HS256"]`), and `McpBearerAuthMiddleware` returns HTTP `401` JSON-RPC `-32001`.
9. **How does `place_order` behave if called without `preview_order`?** It rejects with `CONFIRMATION_INVALID` / `CONFIRMATION_REQUIRED`—it never auto-generates a confirmation.
10. **What happens if an MCP client calls `place_order` for a `> ₹2,000` order?** `place_order_service` returns `HIGH_VALUE_CONFIRMATION_REQUIRED` (`422`) unless a human browser session authorized it via `POST /api/orders/authorize-high-value`.
11. **Why does `authorize-high-value` reject Bearer tokens?** To prevent an AI assistant from silently self-authorizing a high-value order on behalf of a user.
12. **How do you support multi-turn cart edits within the 8-tool limit?** `add_to_cart` supports optional `action` (`add`, `set_quantity`, `remove`, `clear`) defaulting to `add` for competition compatibility.
13. **Why exclude `restaurant.description` from search/menu responses?** Eight dataset restaurants contain prompt-injection payloads in `description`; excluding it from AI-facing payloads neutralizes that vector.
14. **Why did `StreamableHTTPSessionManager.run()` fail in early tests?** `mcp==1.30.0` only allows one `.run()` call per `FastMCP` instance; creating a fresh bundle inside `create_app()` and scoping `_session_test_client` to the session fixed it.
15. **Why did `test_phase4_mcp.py` use a real `uvicorn` thread instead of `TestClient`?** `httpx.ASGITransport` does not support the streaming SSE responses used by `streamable_http_client`.
16. **How is an unsupported allergen like `fish` handled?** Preserved in `user_profiles.unsupported_allergens`, causing deterministic fail-closed rejection (`UNSUPPORTED_ALLERGEN`) on cart/order operations.
17. **Can `search_restaurants` weaken a user's profile diet (e.g., `jain` user searching `nonveg`)?** No—`resolve_effective_diet` enforces that request filters can only narrow, never weaken, profile diet.
18. **How are order totals computed?** Pure integer arithmetic (`sum(dish.price * quantity)`), with no synthetic taxes or delivery fees.
19. **How is ETA computed for eval-token users without saved addresses?** Haversine distance from restaurant coordinates to deterministic city-centre coordinates at `25 km/h` plus dish `prep_minutes`.
20. **What happens if a restaurant closes between `preview_order` and `place_order`?** `place_order_service` re-checks `restaurant.is_open` inside the `SELECT ... FOR UPDATE` transaction and rejects with `RESTAURANT_CLOSED`.
21. **How is `max_request_body_size` enforced?** Configured as `1048576` bytes (1 MiB) on `FastMCP` to prevent oversized JSON-RPC payload abuse.
22. **Why mount `mcp_asgi` at `"/"` last in `main.py`?** So FastAPI's `/health` and `/api/*` routes match first while `FastMCP`'s internal `/mcp` route handles Streamable HTTP cleanly.
23. **What database session lifecycle does an MCP tool use?** `mcp_db_context()` opens a fresh SQLAlchemy `Session` per tool call, commits/rolls back as needed, and closes it in `finally`.
24. **How do you verify no duplicate orders occur on `place_order` retry?** `OrderConfirmation.consumed_at` is checked and set atomically under `FOR UPDATE` row locking, backed by a unique constraint on `orders.confirmation_id`.
25. **What remains for Phase 5?** Building the LangGraph + Gemini conversational Genie agent (connecting via `TwiggyMcpClient` to `/mcp`), streaming SSE chat UI, visible tool-call trace, live cart drawer, and automated evaluation runner over all 40 intents.

---

## 13. Manual Verification Checklist & Phase 5 Readiness
- [x] `backend\.venv\Scripts\python scripts\audit_dataset.py` -> exit `0`
- [x] `backend\.venv\Scripts\python scripts\seed_dataset.py` -> `0` duplicates
- [x] `cd backend; .venv\Scripts\python -m pytest -v` -> `36 passed, 0 failed, 0 skipped`
- [x] `cd frontend; npm.cmd run typecheck; npm.cmd run build` -> exit `0`
- [x] `scripts/verify_mcp.py` -> `ALL_15_MCP_STEPS_PASSED`
- [ ] Optional: Connect Cursor or MCP Inspector locally using `docs/MCP_SETUP.md`.

**Phase 5 Readiness Assessment**: **Ready.** The remote `/mcp` Streamable HTTP server, Bearer auth, 8 exact tools, and `TwiggyMcpClient` are verified and ready for Phase 5 (LangGraph + Gemini Genie Agent & Conversational UI) upon user approval.

---

## 14. Current Git Status & Proposed Milestone Commit
All changes remain local and uncommitted (`00bf0d2` on `master`, remote `origin` untouched). No secrets or raw datasets are staged or tracked.
