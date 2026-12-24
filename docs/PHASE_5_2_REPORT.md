# Twiggy Genie — Phase 5.2 Implementation & Optimization Report

**Phase:** 5.2 — Performance, Reliability, Hybrid Routing & Safety Optimization  
**Status:** Implemented & Verified Locally (Awaiting User Approval for Optional DB Region Migration & Deployment)  
**Production Deployment:** Live and untouched at `https://twiggy-genie-jet-iota.vercel.app` (Frontend) + `https://twiggy-genie-api-kcsb.onrender.com` (Backend/MCP) + Supabase `eu-west-1` (`postgres`).

---

## 1. Instrumented Baseline & Root-Cause Investigation

Measured using `scripts/measure_baseline_5_2.py` against live Supabase `eu-west-1`, Render Singapore, and Vercel:

### SQL Latency & Query Plan (`EXPLAIN (ANALYZE, BUFFERS)`)
- `SELECT 1` from local -> Supabase `eu-west-1`: **p50 = 181.62 ms**, p90 = 362.53 ms.
- `open_rest_blr` (18 rows): **p50 = 175.16 ms**.
- `dishes_join` (273 rows): **p50 = 243.44 ms**, p90 = 368.1 ms.
- `EXPLAIN (ANALYZE, BUFFERS)` on `dishes_join`:
  - `Planning Time`: **0.306 ms**
  - `Execution Time`: **0.349 ms**
  - `Buffers`: `shared hit=10`
- **Root Cause**: **99.7% of SQL latency** is cross-continent network round-trip time (~180 ms per query) between Singapore/India and Supabase `eu-west-1`, not SQL execution or missing indexes. Every sequential ORM round-trip adds ~180 ms.

### HTTP & Remote MCP Warm Latency
- `render_health` (`/health`): **p50 = 467.65 ms**, p90 = 565.45 ms.
- `vercel_health` (`/api/health` proxy): **p50 = 950.25 ms**, p90 = 1163.87 ms.
- `render_eval_token` (`POST /api/eval/token`): **1295.86 ms**.
- Remote MCP (`/mcp`):
  - `initialize`: **p50 = 1150.59 ms**
  - `tools/list`: **p50 = 1899.43 ms**
  - `search_restaurants`: **p50 = 2445.41 ms**
  - `view_cart`: **p50 = 2087.31 ms**

---

## 2. Database Region Latency Comparison & Safe Migration Plan

| Option | Region Topology | Est. DB RTT | Hosting / Plan Notes | Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| **A (Current)** | Supabase `eu-west-1` + Render Singapore | ~180 ms/query | $0/mo; already live | Baseline (high RTT) |
| **B (Recommended)** | Supabase Singapore (`ap-southeast-1`) + Render Singapore | ~2–5 ms/query | $0/mo Supabase Free Tier supports `ap-southeast-1` (pauses after 7d inactivity) | **Best** (~35×–90× RTT reduction) |
| **C (Alternative)** | Supabase `eu-west-1` + Render Frankfurt | ~10–20 ms/query | Render cannot change region in-place; requires new service + higher RTT from India | Viable fallback |

### Safe Migration Plan for Option B (Pending Explicit User Approval)
1. **Backup**: `pg_dump` full schema + data from `eu-west-1` (`postgres`).
2. **Create Target**: Provision new Supabase project in `ap-southeast-1` (Singapore) + isolated `twiggy_genie_test` DB.
3. **Roles & Migrations**: Create `twiggy_app` role, run `alembic upgrade head` (`0001`–`0004` including RLS and grants).
4. **Seed & Verify**: Run `scripts/seed_dataset.py` (120 restaurants, 3,000 dishes) and migrate any required user/order rows.
5. **Cutover & Rollback**: Update Render `DATABASE_URL` and `TEST_DATABASE_URL`, verify `/health`, `/mcp`, and login; keep `eu-west-1` untouched as instant rollback target.

---

## 3. Runtime & Query Optimizations Implemented

1. **SQL Round-Trip Reduction**:
   - `backend/app/commerce/repository.py` (`get_dish_with_restaurant`): replaced 2 sequential `db.get()` queries with a single `select(Dish, Restaurant).join(...)` query (saves ~180 ms RTT per call).
   - `backend/app/mcp/context.py` (`mcp_db_context`): eagerly loads `User.profile` via `joinedload(User.profile)` in 1 query instead of lazy-loading on first attribute access (saves ~180 ms RTT per MCP request).
2. **Loopback MCP Connectivity**:
   - `backend/app/config.py` (`resolved_mcp_server_url`): automatically uses `http://127.0.0.1:${PORT}/mcp` when `PORT` is set (e.g. Render) unless `MCP_SERVER_URL` is explicitly overridden, eliminating public internet hop overhead while preserving real Streamable HTTP `/mcp` protocol.
3. **Hybrid Deterministic MCP Routing (`backend/app/agent/hybrid.py` + `router.py`)**:
   - Explicit UI structured actions (`action`: `view_cart`, `clear_cart`, `remove_item`, `set_quantity`, `add_to_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) and unambiguous NL commands (`"what is my cart total"`, `"clear my cart"`, `"track my order"`, `"cancel my order"`, ordinal `"add one of the first dish"`, explicit confirmation approval) execute directly through `TwiggyMcpClient` -> `/mcp` with **0 Gemini calls**.
   - `graph.py` also short-circuits terminal single-tool calls (`view_cart`, `place_order`, `track_order`, `cancel_order`) via `render_deterministic_reply` to avoid redundant final LLM turns.
4. **Temporary Conversation Constraints (`backend/app/agent/constraints.py` + `policies.py` + `graph.py`)**:
   - Extracts session-scoped `temp_diet` (never weakening profile diet), `temp_allergens` (additive to profile allergens), `total_order_budget`, `max_eta_minutes`, and `spice_preference` into `conv.constraints_json`.
   - Injects active constraints into MCP `search_restaurants` / `get_menu` / `add_to_cart` / `preview_order` arguments and enforces `validate_temporary_constraints_for_dish` in `check_tool_authorization`.

---

## 4. SSE Stall Fix, Idempotency & Cold-Start UX

1. **Backend SSE Heartbeats (`backend/app/agent/router.py`)**:
   - `event_generator` uses `asyncio.wait_for(queue.get(), timeout=5.0)` and emits `: heartbeat\n\n` every 5 seconds of inactivity so Render/Vercel proxies never drop idle streams.
2. **Idempotency (`client_request_id`)**:
   - `ChatStreamRequest.client_request_id` keys an in-process bounded TTL cache (`_IDEMPOTENCY_CACHE`, 120s TTL, max 500 entries) by `(user_id, conversation_id, client_request_id)` so retries replay cached SSE events without duplicating `add_to_cart` or `place_order` mutations.
3. **Frontend Streaming & Reconciliation (`frontend/src/lib/api.ts`, `GenieChat.tsx`, `page.tsx`)**:
   - `streamGenieChat` enforces a 65s read-inactivity timeout, handles `\r\n` and `: heartbeat` frames, and throws if a stream ends without a terminal `done` or `error` event.
   - `GenieChat.tsx` generates a per-submission `clientRequestId`, automatically runs `Promise.all([onCartSync(), onOrderSync()])` on unexpected stream termination (showing `"Reconciling cart and order state..."`), and routes `Confirm & Place Order` via structured `action: { type: "place_order", confirmation_id }`.
   - `page.tsx` shows `"Waking backend..."` during cold starts and preserves form inputs with a manual `Retry Connection` action on disconnect.

---

## 5. Development Workflow Optimization (`AGENTS.md`)

- Identified and eliminated redundant full-suite/build/audit reruns during iterative edits.
- Updated `AGENTS.md` with permanent **Incremental Verification & Execution Efficiency** rules: targeted tests during implementation, full regression + production build once at the final phase checkpoint, and reusing verified results when relevant code/environment is unchanged.

---

## 6. Evaluation Harness & Verification Results

- **Deterministic Eval Harness (`evals/run_evals.py --mode deterministic`)**: **6/6 passed** (`mcp_tool_discovery`, `intent_1_veg_no_peanut_budget_300`, `adversarial_invalid_confirmation_rejected`, `adversarial_closed_restaurant_rejected`, `intent_2_jain_mumbai`, `adversarial_unsupported_allergen_fish_fail_closed`).
- **Frontend Verification**: `npx.cmd tsc --noEmit` and `npm.cmd run build` **passed** (exit code 0). `npm audit` reported the known transitive `postcss <=8.5.22` advisories inside `next` (only remediable via major `next@16.5.3` upgrade; no runtime exposure on static CSS).
- **Backend Regression Suite (`pytest -v`)**: **44 passed, 0 failed, 0 skipped** in 728.10s (one uninterrupted run covering `test_health.py`, `test_phase1_auth_and_db.py`, `test_phase2_commerce_and_guardrails.py`, `test_phase3_orders_and_simulator.py`, `test_phase4_mcp.py`, `test_phase5_agent_mock.py`, `test_phase5_2_optimization.py`, and `test_security_hardening.py`).

---

## 7. Next Approval Gates

1. **Optional DB Region Migration**: Approve creating a new Supabase `ap-southeast-1` (Singapore) project using the safe migration plan above.
2. **Git Milestone Commit & Push**: Approve committing Phase 5.2 local changes to GitHub (`origin/main`).
3. **Production Redeploy**: Approve deploying the Phase 5.2 updates to Render & Vercel.
