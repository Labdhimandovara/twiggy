# Twiggy Genie — Phase 5.3 Implementation Report: Database Migration & Final Reliability

**Phase:** 5.3 — Singapore Database Migration & Persistent Reliability  
**Git Branch:** `master` (verified via `git branch --show-current`)  
**Status:** Implemented & Verified Locally (Awaiting Explicit User Approval for Production DB Cutover, Git Commit/Push, and Redeploy)

---

## 1. Singapore Supabase Project & Free-Tier Eligibility

- Verified via `supabase_mcp` (`get_organization`, `create_project`):
  - Organization `Labdhi Mandovara` (`mejllibmsyvrvezfwwkt`) is on `plan: "free"` (`tier_free`).
  - Region `ap-southeast-1` (Singapore) is supported on the Free Tier at **$0/month**.
  - Created new project **`twiggy-genie-sg`** (`ref: xhjmlpgjqlgrwowhjugu`, region `ap-southeast-1`, Postgres `17.12`, status `ACTIVE_HEALTHY`).
  - Original European project **`twiggy-genie-dev`** (`fmxlnflmazneqzntjfbs`, `eu-west-1`) remains completely intact and untouched.

---

## 2. Database Migration, RLS, Grants & Test DB Isolation

- Created dedicated least-privilege application role `twiggy_app` and isolated test database `twiggy_genie_test` (owned by `twiggy_app`) on `xhjmlpgjqlgrwowhjugu`.
- Executed `alembic upgrade head` (`0001_initial_schema` through `0005_operation_records`) on both Singapore `postgres` and `twiggy_genie_test`.
- Migrated all existing data from `eu-west-1` to `ap-southeast-1` using [scripts/migrate_eu_to_sg.py](file:///c:/Users/91958/Desktop/twiggy-genie/scripts/migrate_eu_to_sg.py) without modifying the EU source:
  - `users`: 40/40 (`match: true`)
  - `user_profiles`: 40/40 (`match: true`)
  - `addresses`: 3/3 (`match: true`)
  - `restaurants`: 120/120 (`match: true`)
  - `dishes`: 3000/3000 (`match: true`)
  - `carts`: 18/18 (`match: true`)
  - `cart_items`: 1/1 (`match: true`)
  - `order_confirmations`: 15/15 (`match: true`)
  - `orders`: 11/11 (`match: true`)
  - `order_items`: 11/11 (`match: true`)
  - `order_status_events`: 17/17 (`match: true`)
  - `agent_conversations`: 37/37 (`match: true`)
  - `agent_messages`: 145/145 (`match: true`)
- **Security Verification**: All 14 application tables have `rowsecurity = true` (`RLS` enabled) and `anon`/`authenticated` table grants = **0**.

---

## 3. Persistent PostgreSQL Idempotency & Checkout Constraints

- **Migration `0005_operation_records`** ([0005_operation_records.py](file:///c:/Users/91958/Desktop/twiggy-genie/backend/alembic/versions/0005_operation_records.py)) & `OperationRecord` ([models.py](file:///c:/Users/91958/Desktop/twiggy-genie/backend/app/database/models.py)):
  - Stores `(user_id, operation_type, operation_key, request_hash, status, response_json)` with a unique constraint and RLS enabled.
  - [idempotency.py](file:///c:/Users/91958/Desktop/twiggy-genie/backend/app/agent/idempotency.py) uses PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE` (`claim_operation`, `complete_operation`, `fail_operation`) wired into [router.py](file:///c:/Users/91958/Desktop/twiggy-genie/backend/app/agent/router.py).
  - Survives server restarts, concurrent duplicate submissions (`409 OPERATION_IN_PROGRESS`), payload mismatches (`409 IDEMPOTENCY_CONFLICT`), and failed/interrupted turns (`fail_operation` allows safe retry).
  - Preserves all 8 mandatory `/mcp` tool contracts untouched.
- **Checkout-Time Temporary Constraint Revalidation**:
  - Added `validate_temporary_constraints_for_cart()` in [constraints.py](file:///c:/Users/91958/Desktop/twiggy-genie/backend/app/agent/constraints.py) and wired it into `check_tool_authorization` ([policies.py](file:///c:/Users/91958/Desktop/twiggy-genie/backend/app/agent/policies.py)) for both `preview_order` and `place_order`.
  - Enforces `temp_diet`, additive `temp_allergens` / `temp_unsupported_allergens`, `total_order_budget`, and `max_eta_minutes` even when constraints change mid-conversation after items are already in the cart.

---

## 4. Measured Before-and-After Benchmarks

Executed via [scripts/benchmark_phase5_3.py](file:///c:/Users/91958/Desktop/twiggy-genie/scripts/benchmark_phase5_3.py) (`n=8` SQL samples per region from India local; plus full E2E flow against Singapore DB):

### SQL Latency: `eu-west-1` vs. `ap-southeast-1` (Measured from Local)
| Query | EU p50 / p90 / p95 (ms) | SG p50 / p90 / p95 (ms) | Speedup (p50 / p90) |
| :--- | :--- | :--- | :--- |
| `SELECT 1` | 199.70 / 308.75 / 479.41 | 99.40 / 106.38 / 197.03 | **2.01× / 2.90×** |
| `open_rest` | 241.27 / 391.99 / 638.33 | 97.83 / 103.17 / 190.04 | **2.47× / 3.80×** |
| `dishes_join` | 1148.86 / 1201.04 / 1710.41 | 495.96 / 709.47 / 797.58 | **2.32× / 1.69×** |

### End-to-End Flow on Singapore DB (`ap-southeast-1`)
| Step | Path | Success | Wall Latency (ms) | TTFT (ms) | Tokens | Phase 5.1 Baseline |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `search_restaurants` | Gemini + MCP | `true` | 26,385.69 | 24,492.94 | 4,888 | ~22–28s |
| `add_to_cart` | Hybrid -> MCP | `true` | 7,431.65 | 5,669.48 | **0** | ~12–18s |
| `view_cart` | Hybrid -> MCP | `true` | 6,201.77 | 4,418.94 | **0** | 12,770 ms |
| `preview_order` | Hybrid -> MCP | `true` | 8,925.89 | 6,933.00 | **0** | 18,540 ms |
| `place_order` | Hybrid -> MCP | `true` | 8,653.79 | 6,717.80 | **0** | ~18s+ |

### Limitations (Honest Reporting)
- **Render-to-SG Direct Measurement**: Production Render (`twiggy-genie-api-kcsb`, Singapore) is still pointed at `eu-west-1` because switching production DB credentials requires explicit user approval. Therefore, **Render-to-SG** latency has not been directly measured from inside the Render container yet (only Local-to-EU vs. Local-to-SG was measured).

---

## 5. Verification Results

- **Targeted Phase 5.3 Reliability Suite (`tests/test_phase5_3_reliability.py`)**: **4/4 passed** (94.01s), covering PostgreSQL `OperationRecord` persistence across restarts + payload conflict (`409`), failed-operation retry after interruption, checkout-time temporary constraint blocking after mid-conversation change, and deliberate SSE client disconnect + cart reconciliation.
- **Full Backend Regression (`cd backend; .venv\Scripts\python -m pytest -v`)**: **48 passed, 0 failed, 0 skipped** in 749.00s (one uninterrupted run covering Phase 0–5.3 + security hardening).
- **Frontend Build**: Unchanged since Phase 5.2 verified `npx.cmd tsc --noEmit` & `npm.cmd run build` (0 errors).

---

## 6. Proposed Deployment Plan (Awaiting Approval)

1. **Git Milestone Commit (`master`)**: Commit Phase 5.2 + Phase 5.3 local changes on `master` and push to `origin/master` (no secrets; `.env.sg` is gitignored via `.env.*`).
2. **Production DB Cutover**: Update Render environment variables `DATABASE_URL` and `TEST_DATABASE_URL` to the Singapore (`ap-southeast-1`) `twiggy_app` URLs (keeping `eu-west-1` intact as rollback).
3. **Redeploy & Measure**: Trigger Render + Vercel redeploy, then run `scripts/measure_baseline_5_2.py` against the live Render Singapore -> Supabase Singapore topology to verify actual Render-to-SG latency.
