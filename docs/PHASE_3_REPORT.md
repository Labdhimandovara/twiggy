# Twiggy Genie — Phase 3 Implementation Report

## 1. Implementation Summary
Phase 3 completed the **safe order execution, opaque confirmation, >₹2,000 high-value protection, and deterministic order lifecycle simulator** (`backend/app/orders/`, `backend/app/simulator/`), resolved the Phase 2 corrective items, applied Alembic migration `0003_order_lifecycle`, and extended the orange-and-white verification UI with checkout preview, explicit confirmation, order history, tracking, and cancellation.

---

## 2. Created & Modified Files

### Created
- `backend/alembic/versions/0003_order_confirmations_and_lifecycle.py` (`revision = "0003_order_lifecycle"`)
- `backend/app/simulator/clock.py`
- `backend/app/simulator/transitions.py`
- `backend/app/simulator/service.py`
- `backend/app/orders/__init__.py`
- `backend/app/orders/errors.py`
- `backend/app/orders/schemas.py`
- `backend/app/orders/confirmation.py`
- `backend/app/orders/repository.py`
- `backend/app/orders/service.py`
- `backend/app/orders/router.py`
- `backend/tests/test_phase3_orders_and_simulator.py`
- `docs/PHASE_3_REPORT.md`

### Modified
- `backend/app/config.py`
- `backend/app/database/models.py`
- `backend/app/guardrails/budget.py`
- `backend/app/guardrails/validator.py`
- `backend/app/commerce/schemas.py`
- `backend/app/commerce/repository.py`
- `backend/app/commerce/service.py`
- `backend/app/commerce/router.py`
- `backend/app/auth/router.py`
- `backend/app/main.py`
- `frontend/src/lib/api.ts`
- `frontend/src/app/page.tsx`
- `README.md`
- `AI_USAGE.md`
- `docs/REQUIREMENTS_MATRIX.md`

---

## 3. Phase 2 Corrective Changes
1. **Budget Authorization**: Removed `allow_explicit_budget_increase` bypass from schemas, guardrails, and cart services. `resolve_effective_budget()` strictly enforces `min(default_budget, request_budget)` and persists `carts.request_budget` server-side; raising the user's budget requires `PUT /api/profile`.
2. **Existing Cart Compatibility**: `_serialize_cart()` revalidates every existing cart item against current `UserProfile` (`diet`, `allergens`, `unsupported_allergens`, `city`, `default_budget`, `is_open`), surfacing `compatibility_errors` without silently deleting items, while `remove_cart_item` and `clear_cart` remain usable.
3. **Confirmation Invalidation Audit Trail**: `invalidate_unconsumed_confirmations()` marks unconsumed confirmations with `invalidated_at` and `invalidation_reason` (`cart_modified`, `profile_modified`, `address_modified`, `superseded_by_new_preview`) rather than deleting rows.

---

## 4. Database Migrations
Applied `0003_order_lifecycle` (revising `0002_supabase_rls_and_grants`) to Supabase PostgreSQL:
- Added `carts.request_budget`
- Added `order_confirmations.token_hash` (unique), `cart_id`, `cart_version`, `restaurant_id`, `effective_budget`, `eta_minutes`, `delivery_address`, `high_value_authorized_at`, `invalidated_at`, `invalidation_reason`
- Added `orders.cancelled_at`, `orders.cancellation_reason`
- Added `uq_order_status_events_order_status` unique constraint on `order_status_events(order_id, status)`

---

## 5. Order API Contracts
| Method & Path | Purpose | Error Codes |
| :--- | :--- | :--- |
| `POST /api/orders/preview` | Validate cart/profile/address and issue opaque confirmation | `EMPTY_CART`, `ADDRESS_REQUIRED`, `RESTAURANT_CLOSED`, `DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `UNSUPPORTED_ALLERGEN`, `BUDGET_EXCEEDED`, `CITY_MISMATCH` |
| `POST /api/orders/authorize-high-value` | Explicit 2nd-step authorization for totals `> ₹2,000` | `CONFIRMATION_INVALID`, `CONFIRMATION_ALREADY_USED`, `CONFIRMATION_INVALIDATED`, `CONFIRMATION_EXPIRED` |
| `POST /api/orders/place` | Atomically place simulated order with `confirmation_id` | `CONFIRMATION_REQUIRED`, `CONFIRMATION_INVALID`, `CONFIRMATION_ALREADY_USED`, `CONFIRMATION_INVALIDATED`, `CONFIRMATION_EXPIRED`, `CART_CHANGED`, `PRICE_CHANGED`, `PROFILE_CHANGED`, `HIGH_VALUE_CONFIRMATION_REQUIRED` |
| `GET /api/orders` | List user's orders with synced simulated statuses | — |
| `GET /api/orders/{order_id}` | Track single order & advance milestones | `ORDER_NOT_FOUND` |
| `POST /api/orders/{order_id}/cancel` | Cancel order during `PLACED` or `ACCEPTED` | `ORDER_NOT_FOUND`, `CANCELLATION_NOT_ALLOWED` |

---

## 6. Confirmation ID Generation & Validation
- `generate_confirmation_token()` generates `tg_conf_<32-byte-CSPRNG>` and stores only its `SHA-256` hex digest (`token_hash`) in `order_confirmations`.
- Bound to `user_id`, `cart_id`, `cart_version`, `restaurant_id`, `total_amount`, `effective_budget`, `delivery_address`, `expires_at` (`CONFIRMATION_TTL_SECONDS=300`), and `cart_snapshot_hash`.
- A valid `confirmation_id` proves a preview occurred; explicit user consent is enforced by the UI confirmation flow (and Phase 5 trusted conversation state).

---

## 7. Cart Snapshot Hashing
`compute_cart_snapshot_hash()` computes a `SHA-256` digest over canonical JSON (`sort_keys=True, separators=(",", ":")`) of `user_id`, `cart_id`, `cart_version`, `restaurant_id`, sorted `(dish_id, unit_price, quantity)`, `total_amount`, `delivery_address`, `city`, `(lat, lng)`, `diet`, sorted `allergens`, sorted `unsupported_allergens`, and `effective_budget`.

---

## 8. Transaction Boundaries & Locking Strategy
`place_order_service()` (as well as `preview_order_service()` and `authorize_high_value_service()`) executes in a single PostgreSQL transaction with a **single canonical lock acquisition order across all cart and order services**:
1. `Cart` (`FOR UPDATE` via `get_or_create_cart_for_update`)
2. `OrderConfirmation` (`FOR UPDATE`)
3. `Restaurant` (`FOR UPDATE`)
4. Revalidate all safety guardrails, prices, and snapshot hash
5. Insert `Order`, `OrderItem` snapshots, and `PLACED` `OrderStatusEvent`
6. Mark `conf.consumed_at = now` and clear `CartItem`s + reset `Cart`
7. `db.commit()` (or full `db.rollback()` on any error).

Because cart mutations (`add_to_cart`, `update_cart_item`, `remove_cart_item`, `clear_cart`) also acquire `Cart` → `OrderConfirmation` (via `invalidate_unconsumed_confirmations()`), ABBA deadlocks between cart mutations and order placement are eliminated.

---

## 9. Duplicate-Order Prevention
- `orders.confirmation_id` has a `UNIQUE` foreign-key constraint.
- `OrderConfirmation` is locked `FOR UPDATE` and `consumed_at` is checked/set atomically; retries return `409 CONFIRMATION_ALREADY_USED` with `existing_order_id`.

---

## 10. High-Value Authorization Flow (> ₹2,000)
- `requires_high_value_confirm` is `True` iff `total_amount > 2000` (`₹1,999` → False, `₹2,000` → False, `₹2,001` → True).
- `place_order_service()` rejects un-authorized `> ₹2,000` orders with `422 HIGH_VALUE_CONFIRMATION_REQUIRED`.
- `POST /api/orders/authorize-high-value` uses `get_current_human_user()`, which **rejects API/AI Bearer tokens** with `403 HUMAN_INTERACTION_REQUIRED` and requires an interactive browser session (`HttpOnly` cookie + `X-CSRF-Token`). Thus an AI assistant cannot call the authorization endpoint itself to forge human consent.

---

## 11. Order State Machine Diagram
```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    PLACED --> CANCELLED
    ACCEPTED --> PREPARING
    ACCEPTED --> CANCELLED
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

---

## 12. Simulator Architecture
Timestamp-based persistent simulator (`backend/app/simulator/`) using `SystemClock` in production and `ManualClock` in tests. `sync_order_progress()` locks the `Order`, computes all intermediate milestones due by `now` (`30s`, `120s`, `300s`, `600s` default), and inserts `OrderStatusEvent`s with `ON CONFLICT DO NOTHING` on `uq_order_status_events_order_status`.

---

## 13. Cancellation Policy & Assumptions
- **Conservative cutoff**: Cancellation is allowed in `PLACED` and `ACCEPTED`, and rejected (`409 CANCELLATION_NOT_ALLOWED`) once `PREPARING`, `OUT_FOR_DELIVERY`, or `DELIVERED`.
- Repeated cancellation returns the `CANCELLED` order idempotently. No real payment/refund is processed.

---

## 14. Actual Automated Test Results
- `cd backend; .venv\Scripts\python -m pytest -v` (against isolated `twiggy_genie_test`):
  - **32 passed, 0 failed, 0 skipped** (`338.78s`):
    - Phase 0 (`1`), Phase 1 (`9`), Phase 1 Security (`4`), Phase 2 (`7`), Phase 3 (`11`, including parameterized `1999/2000/2001` boundaries, confirmation security matrix, AI Bearer block on `authorize-high-value`, conservative `dessert`/`starter` category inference with `category_source`, eval-token full order lifecycle without signup/manual address, concurrency, rollback, snapshots, and simulator lifecycle).
- `cd frontend; npm.cmd run typecheck` & `npm.cmd run build`: **Passed** (`exit 0`).

---

## 15. Actual Browser Verification Results
Executed on `http://localhost:3000` (with FastAPI on `127.0.0.1:8000`):
1. `Connected` badge visible; signed up `e2e_phase3@example.com` (`Bengaluru`, `veg`, `5000`, `Indiranagar 100ft Road`).
2. Searched Bengaluru → opened `R001` menu → added `Mysore Masala Dosa` (`D0001`, `₹343`).
3. Clicked `Checkout (Preview Order)` → preview card rendered with itemized summary, address, ETA `30 mins`, and `0` orders created yet.
4. Clicked `Confirm & Place Simulated Order` → `Simulated Order Placed!`, cart cleared, order `37860c06-7923-4a2b-b527-d62beca3679f` appeared as `PLACED`.
5. Tracked and cancelled order → status updated to `CANCELLED` (and uncovered the `cancel_order_service` clock-ordering bug below, which was then fixed and re-verified via the 30-test suite).

---

## 16. Bugs Encountered & Fixes
1. **Alembic `version_num` 32-char limit**:
   - *Root cause*: Revision ID `"0003_order_confirmations_and_lifecycle"` (38 chars) exceeded `alembic_version.version_num` (`VARCHAR(32)`).
   - *Fix*: Shortened revision ID to `"0003_order_lifecycle"`.
2. **Cancel timestamp ordering (`PLACED → CANCELLED → ACCEPTED`)**:
   - *Root cause*: `cancel_order_service()` captured `now` *before* `sync_order_progress()`, so when the 30s `ACCEPTED` milestone fired milliseconds later, `ACCEPTED` had a later `created_at` than `CANCELLED`.
   - *Fix*: Re-capture `now` *after* `sync_order_progress()` and clamp `now >= order.updated_at`.

---

## 17. Important Functions & Responsibilities
- `preview_order_service()` (`orders/service.py`): Validates cart/profile/address and issues opaque `tg_conf_*` token.
- `authorize_high_value_service()` (`orders/service.py`): Second-step authorization for `> ₹2,000` orders.
- `place_order_service()` (`orders/service.py`): Atomic placement with `FOR UPDATE` locks and snapshot verification.
- `sync_order_progress()` (`simulator/service.py`): Idempotent timestamp-driven lifecycle transitions.
- `cancel_order_service()` (`orders/service.py`): Atomic cancellation with `PLACED`/`ACCEPTED` cutoff.

---

## 18. Five-Minute Beginner-Friendly Technical Walkthrough
1. **Preview (`preview_order`)**: Checks your cart, diet, allergens, budget, and address, then hands you an unpredictable `tg_conf_...` ticket valid for 5 minutes. No order is created yet.
2. **High-Value Guard**: If the total is over ₹2,000, `place_order` refuses unless you also complete the separate `authorize-high-value` step.
3. **Atomic Place (`place_order`)**: Locks your confirmation ticket, cart, and restaurant in PostgreSQL, re-checks that nothing changed since preview, saves an immutable snapshot of your order, marks the ticket used, and empties your cart — all or nothing.
4. **Simulator (`track_order` / `cancel_order`)**: Advances `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` based on elapsed time without needing background worker queues, and blocks cancellation once `PREPARING` begins.

---

## 19. Twenty-Five Implementation-Specific Interview Questions & Answers
1. **Why store `SHA-256(token)` instead of the raw `confirmation_id`?** So database read access cannot be used to forge or hijack active confirmation tokens.
2. **Why keep invalidated confirmations instead of deleting them?** Auditability and clear `CONFIRMATION_INVALIDATED` error messages instead of generic `404`s.
3. **What does `cart_snapshot_hash` include?** `user_id`, `cart_id`, `cart_version`, `restaurant_id`, sorted `(dish_id, unit_price, quantity)`, `total_amount`, `delivery_address`, `city`, `(lat, lng)`, `diet`, `allergens`, `unsupported_allergens`, and `effective_budget`.
4. **Why is `₹2,000` not flagged as high-value while `₹2,001` is?** Requirement specifies *strictly exceeding* ₹2,000 (`total_amount > 2000`).
5. **Why not pass `high_value_confirmed: true` directly in `place_order`?** To prevent an AI/client from bypassing the second confirmation step with a single Boolean.
6. **How do you prevent duplicate orders on concurrent `place_order` calls?** `FOR UPDATE` lock on `OrderConfirmation` + `UNIQUE` constraint on `orders.confirmation_id`.
7. **What happens if a DB error occurs after `Order` insert inside `place_order_service`?** `db.rollback()` reverts the `Order`, `OrderItem`s, `consumed_at`, and `Cart` atomically.
8. **Why store `dish_name_snapshot` and `unit_price` on `order_items`?** So historical orders stay immutable even if menu prices or names change later.
9. **How does `ManualClock` make simulator tests fast and deterministic?** Tests advance simulated time instantaneously without `time.sleep()`.
10. **How do you prevent duplicate `OrderStatusEvent` rows?** `uq_order_status_events_order_status` unique constraint + `ON CONFLICT DO NOTHING`.
11. **What is the cancellation cutoff policy?** Permitted in `PLACED` and `ACCEPTED`; rejected (`409 CANCELLATION_NOT_ALLOWED`) from `PREPARING` onward.
12. **How did you fix the `PLACED → CANCELLED → ACCEPTED` bug?** Captured `cancel` timestamp strictly *after* `sync_order_progress()` and clamped `now >= order.updated_at`.
13. **What happens when an eval user has no saved `Address` rows?** `_resolve_delivery_location()` falls back to `CITY_CENTRE_COORDS[profile.city]`; regular users require a saved address (`422 ADDRESS_REQUIRED`).
14. **Why remove `allow_explicit_budget_increase` from Phase 2?** To prevent clients/AI from silently overriding the user's authoritative budget.
15. **How does `_serialize_cart()` handle profile changes?** Revalidates every item and surfaces `compatibility_errors` without deleting items.
16. **Why does `0003` use revision `"0003_order_lifecycle"`?** PostgreSQL `alembic_version.version_num` is `VARCHAR(32)`.
17. **What happens if a restaurant closes between `preview_order` and `place_order`?** `place_order` revalidates `restaurant.is_open` and rejects with `422 RESTAURANT_CLOSED`.
18. **What happens if a user previews twice?** The first confirmation is marked `invalidated_at` with `superseded_by_new_preview`.
19. **How is cross-user order access prevented?** Every query filters by `Order.user_id == current_user.id`.
20. **Why is `cancel_order` idempotent on `CANCELLED`?** Repeated cancel calls return the `CANCELLED` order without raising errors or duplicate events.
21. **Why use a timestamp-based simulator instead of Celery/Redis?** Zero extra worker infrastructure needed; state persists in PostgreSQL across restarts.
22. **Does `preview_order` create an `Order` row?** Never — it only creates an `OrderConfirmation`.
23. **How are `PLACED` → `DELIVERED` intermediate events preserved if `track_order` is called late?** `compute_pending_transitions()` emits every due milestone in order.
24. **Why does `place_order` check `cart.version != conf.cart_version`?** Fast detection of any cart mutation since preview.
25. **How does Phase 3 prepare for Phase 4 MCP?** All 8 future MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) already exist as shared services.

---

## 20. Manual Verification Checklist
- [ ] Run `cd backend; .venv\Scripts\python -m pytest -v` → confirm `32 passed` (Phase 0–3 baseline; `36 passed` with Phase 4).
- [ ] Start backend & frontend, sign up, add address, search, add dish, preview order, place order, track, and cancel.

---

## 21. Security Limitations & Remaining Risks
- High-value authorization in MCP (Phase 4) will need to map cleanly to the competition's external `place_order` contract (documented for Phase 4).
- No real payment gateway is integrated (orders are simulated).

---

## 22. Phase 4 MCP Readiness Assessment
**Ready.** All 8 core commerce/order services and deterministic guardrails are implemented, tested (32/32 Pytest + browser E2E), and decoupled from REST transport.

---

## 23. Current Git Status
- Local Phase 0 commit `00bf0d2` on `master`; `origin` (`https://github.com/Labdhimandovara/twiggy.git`) untouched.
- Phases 1–3 changes remain uncommitted locally awaiting your approval.
