# Twiggy Genie — Phase 1 Implementation Report

## 1. Implementation Summary
Phase 1 established the persistent PostgreSQL data layer, idempotent dataset seeding, Argon2id/JWT authentication, user profile & address management, the `POST /api/eval/token` evaluation endpoint, and the frontend signup/login/profile onboarding UI — plus upgraded Next.js to `15.5.31` to resolve `CVE-2025-66478`.

---

## 2. Complete List of Created & Modified Files

### Created
- `AGENTS.md`
- `backend/alembic.ini`
- `backend/alembic/env.py`
- `backend/alembic/script.py.mako`
- `backend/alembic/versions/0001_initial_schema.py`
- `backend/app/database/session.py`
- `backend/app/database/models.py`
- `backend/app/auth/constants.py`
- `backend/app/auth/security.py`
- `backend/app/auth/rate_limit.py`
- `backend/app/auth/schemas.py`
- `backend/app/auth/router.py`
- `backend/tests/conftest.py`
- `backend/tests/test_phase1_auth_and_db.py`
- `scripts/seed_dataset.py`
- `frontend/src/lib/api.ts`
- `docs/PHASE_1_REPORT.md`

### Modified
- `.env.example`
- `README.md`
- `ARCHITECTURE.md`
- `AI_USAGE.md`
- `docs/REQUIREMENTS_MATRIX.md`
- `backend/requirements.txt`
- `backend/app/config.py`
- `backend/app/main.py`
- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/src/app/page.tsx`

---

## 3. Supabase & GitHub Integration Status
- **Supabase (`twiggy-genie-dev`, ref `fmxlnflmazneqzntjfbs`, `eu-west-1`, PostgreSQL `17.12`)**:
  - Connected via `supabase_mcp` and via Session pooler (`aws-0-eu-west-1.pooler.supabase.com:5432`) using dedicated `twiggy_app` role.
  - Development database (`postgres`) and isolated test database (`twiggy_genie_test`) verified as genuinely separate (`DEV connected: ('postgres', 'twiggy_app')`, `TEST connected: ('twiggy_genie_test', 'twiggy_app')`).
- **GitHub (`https://github.com/Labdhimandovara/twiggy.git`)**:
  - Remote `origin` connected; remote is currently empty (`git ls-remote` returned no refs).
  - Phase 0 local commit `00bf0d2` preserved; Phase 1 changes remain uncommitted locally awaiting your explicit commit approval.

---

## 4. Actual Database Migration Results
Command executed against `DATABASE_URL` (`postgres` on Supabase):
```text
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_initial_schema, Initial database schema for Twiggy Genie (Phase 1).
```
Verified 12 tables in `public` schema via `supabase_mcp` `list_tables`:
`alembic_version`, `users`, `user_profiles`, `addresses`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `order_status_events`.

---

## 5. Database Schema & Relationships
```mermaid
erDiagram
    users ||--o| user_profiles : has
    users ||--o{ addresses : owns
    users ||--o| carts : owns
    users ||--o{ order_confirmations : creates
    users ||--o{ orders : places
    restaurants ||--o{ dishes : serves
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_by
    order_confirmations ||--o| orders : authorizes
    orders ||--o{ order_items : contains
    orders ||--o{ order_status_events : tracks
```
All monetary fields (`dishes.price`, `order_confirmations.total_amount`, `orders.total_amount`, `order_items.unit_price`) use exact `INTEGER` values (₹).

---

## 6. Actual Seeded Record Counts
Executed `scripts/seed_dataset.py` against `postgres` (twice) and in `test_seed_dataset_exact_counts_and_idempotency`:
- **Restaurants**: `120` (`R001`–`R120` preserved).
- **Dishes**: `3,000` (`D0001`–`D3000` preserved).
- **Second run idempotency output**:
  ```json
  {
    "restaurants_inserted": 0,
    "dishes_inserted": 0,
    "total_restaurants": 120,
    "total_dishes": 3000
  }
  ```

---

## 7. Authentication & API Endpoints (Examples Redacted)
- `POST /api/auth/signup` → creates `User` + `UserProfile` + optional `Address`, hashes password with Argon2id, sets `HttpOnly` cookie `twiggy_access_token`, returns `{"access_token": "<REDACTED>", "token_type": "bearer", "user": {...}}`.
- `POST /api/auth/login` → verifies Argon2id hash, sets `HttpOnly` cookie, returns `AuthResponse`.
- `POST /api/auth/logout` → clears `twiggy_access_token` cookie.
- `GET /api/auth/me` → returns authenticated `UserProfileOut` (no `password_hash`).
- `GET /api/profile`, `PUT /api/profile` → reads/updates authenticated user's profile (`diet`, `city`, `allergens`, `default_budget`).
- `GET /api/profile/addresses`, `POST /api/profile/addresses` → manages authenticated user's addresses.
- `POST /api/eval/token` → accepts `{"diet", "allergens", "city", "budget"}`, creates fresh `User(is_eval_user=true)` + `UserProfile` with deterministic city-centre coordinates, returns `{"token": "<REDACTED>"}`.

---

## 8. Test Results & Frontend Verification
- **Backend Pytest** (`cd backend; .venv\Scripts\python -m pytest -v` against `twiggy_genie_test`):
  - **14 passed, 0 failed, 0 skipped** (`50.44s`), including 4 security regression tests in `tests/test_security_hardening.py` (see [`docs/PHASE_1_SECURITY_REPORT.md`](PHASE_1_SECURITY_REPORT.md)).
- **Next.js Security Upgrade & Build**:
  - Upgraded `next` `15.1.6` → `15.5.31` (resolving `CVE-2025-66478` / `CVE-2025-55182` and `sharp` advisories).
  - `npm.cmd run typecheck` (`tsc --noEmit`): **Passed** (exit `0`).
  - `npm.cmd run build` (`next build`): **Passed** (exit `0`).
  - `npm.cmd audit`: **0 critical vulnerabilities**; 2 remaining advisories in `postcss <=8.5.22` (1 moderate, 1 high, build-time CSS dependency bundled by Next.js 15.x; resolving requires breaking major upgrade to `next@16.5.3`).

---

## 9. Bugs Encountered, Root Causes & Fixes
1. **`scripts/seed_dataset.py` negative `rowcount`**:
   - *Root cause*: `psycopg3` returned `-1` for `result.rowcount` on batched `INSERT ... ON CONFLICT DO NOTHING`, causing `dishes_inserted` to sum to `-6`.
   - *Fix*: Computed inserted counts from `total_after - total_before` queries inside `seed_database()`.
2. **Alembic `ConfigParser` `%` interpolation error in `backend/tests/conftest.py`**:
   - *Root cause*: URL-encoded password characters (`%23`, `%21`) in `TEST_DATABASE_URL` triggered `ValueError: invalid interpolation syntax` in `alembic_cfg.set_main_option("sqlalchemy.url", ...)`.
   - *Fix*: Escaped `%` as `%%` when passing the URL into `alembic_cfg.set_main_option`.

---

## 10. Important Files & Functions
- [`backend/app/database/models.py`](../backend/app/database/models.py): 11 ORM models (`User`, `UserProfile`, `Address`, `Restaurant`, `Dish`, `Cart`, `CartItem`, `OrderConfirmation`, `Order`, `OrderItem`, `OrderStatusEvent`).
- [`backend/app/auth/constants.py`](../backend/app/auth/constants.py): `normalize_city()`, `normalize_diet()`, `normalize_allergens()`, `CITY_CENTRE_COORDS`.
- [`backend/app/auth/security.py`](../backend/app/auth/security.py): `hash_password()`, `verify_password()`, `create_access_token()`, `decode_access_token()`, `get_current_user()`.
- [`backend/app/auth/router.py`](../backend/app/auth/router.py): `signup()`, `login()`, `logout()`, `get_me()`, `update_profile()`, `issue_eval_token()`.
- [`scripts/seed_dataset.py`](../scripts/seed_dataset.py): `seed_database()`.
- [`frontend/src/app/page.tsx`](../frontend/src/app/page.tsx): Auth & profile onboarding UI with HttpOnly cookie sessions.

---

## 11. Security Decisions & Remaining Limitations
- **Argon2id + HS256 JWT + HttpOnly Cookie**: Passwords hashed with `argon2-cffi`; frontend never stores JWTs in `localStorage`.
- **Fail-closed unsupported allergens**: Unknown allergens (e.g., `fish`) are preserved in `unsupported_allergens` and flagged via `has_unsupported_allergens` rather than silently discarded.
- **Supabase RLS Advisory**: `supabase_mcp` `list_tables` reported Row Level Security (RLS) disabled on all 12 `public` tables. Because `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` exists for the project, anyone with the anon key could query PostgREST unless RLS is enabled. You should decide whether to run `ALTER TABLE public.<table> ENABLE ROW LEVEL SECURITY;` (without public policies, which blocks `anon`/`authenticated` PostgREST access while leaving FastAPI's direct Postgres role `twiggy_app` unaffected).
- **Remaining `postcss` npm audit advisory**: Documented above; deferred to avoid an unapproved `next@16` major upgrade.

---

## 12. Five-Minute Beginner-Friendly Walkthrough
1. **Database (`models.py` + `0001_initial_schema.py`)**: Defines all 11 tables in PostgreSQL so users, profiles, restaurants, dishes, carts, confirmations, and orders are stored safely with foreign keys.
2. **Seeding (`scripts/seed_dataset.py`)**: Loads the 120 restaurants and 3,000 dishes into PostgreSQL using `ON CONFLICT DO NOTHING` so running it twice never creates duplicates.
3. **Authentication (`security.py` + `router.py`)**: When a user signs up, their password is scrambled with Argon2id (never stored in plain text) and they receive a signed JWT inside a secure `HttpOnly` cookie (or Bearer header for `/api/eval/token` and `/mcp`).
4. **Allergens & Eval Isolation (`constants.py` + `issue_eval_token`)**: Messy inputs like `"Peanuts"` or `"Tree Nuts"` normalize to `"peanut"` and `"tree_nut"`, while unknown allergens like `"fish"` are saved in `unsupported_allergens`. Every `POST /api/eval/token` call creates a brand-new user ID with city-centre coordinates.

---

## 13. Fifteen Likely Interview Questions & Grounded Answers
1. **Why use PostgreSQL instead of SQLite for development and tests?** To match production behavior (UUIDs, constraints, `ON CONFLICT DO NOTHING`, and schema isolation) without dialect drift.
2. **How do you keep `TEST_DATABASE_URL` from wiping development data?** `conftest.py` explicitly raises `RuntimeError` if `TEST_DATABASE_URL == DATABASE_URL` and runs against a separate `twiggy_genie_test` database.
3. **Why use integer rupees instead of floats for prices and totals?** Floating-point arithmetic introduces rounding errors; `INTEGER` guarantees exact currency totals.
4. **Why `Argon2id` over `bcrypt` or `SHA-256`?** Argon2id is memory-hard and resistant to GPU/ASIC brute-force attacks.
5. **How does the frontend avoid XSS token theft?** `signup` and `login` set an `HttpOnly`, `SameSite=Lax` cookie (`twiggy_access_token`), and `fetch` uses `credentials: "include"` with zero `localStorage` usage.
6. **How does the same auth layer support both the browser UI and `/mcp`?** `get_current_user()` accepts either `Authorization: Bearer <token>` (for `/mcp` and `/api/eval/token`) or the `HttpOnly` cookie (for the web UI).
7. **What happens if a user enters `"fish"` as an allergen?** It is preserved in `user_profiles.unsupported_allergens` with `has_unsupported_allergens=true` so Phase 2 ordering can fail closed instead of silently ignoring it.
8. **How do you ensure `seed_dataset.py` is idempotent?** It uses PostgreSQL `INSERT ... ON CONFLICT (id) DO NOTHING` and computes inserted counts from before/after row counts.
9. **How does `POST /api/eval/token` guarantee isolation between evaluation runs?** Every call generates a new `uuid.uuid4()` user and profile row and signs a JWT with `sub = str(eval_user.id)`.
10. **How are missing coordinates handled for eval users?** `CITY_CENTRE_COORDS` maps each of the 6 supported cities to deterministic `(lat, lng)` coordinates.
11. **How do you prevent client-side user ID spoofing?** Profile and address endpoints never accept a `user_id` parameter; ownership is derived strictly from `current_user.id` in the verified JWT.
12. **How is `order_confirmations` designed to prevent duplicate orders?** `orders.confirmation_id` has a `UNIQUE` foreign key constraint, and `order_confirmations` tracks `cart_snapshot_hash`, `expires_at`, `consumed_at`, and `requires_high_value_confirm`.
13. **Why did you upgrade Next.js to `15.5.31` instead of running `npm audit fix --force`?** `15.5.31` patches `CVE-2025-66478` within the 15.x line without forcing a breaking jump to Next.js 16.
14. **How do you protect `/api/eval/token` from abuse without breaking automated evals?** A per-IP sliding-window rate limiter (`EVAL_RATE_LIMIT_PER_MINUTE=60`) allows all 40 evaluation intents while throttling floods.
15. **What bug did you hit in `conftest.py` and how did you fix it?** URL-encoded `%23`/`%21` in `TEST_DATABASE_URL` broke Alembic's `ConfigParser` interpolation; escaping `%` as `%%` resolved it.

---

## 14. Manual Verification Checklist
- [ ] Start backend: `cd backend; .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000`
- [ ] Start frontend: `cd frontend; npm.cmd run dev`
- [ ] Open `http://localhost:3000`, verify `Connected` badge, create an account, sign out, sign back in, and update profile preferences.
- [ ] Decide whether to enable RLS on the 12 Supabase `public` tables (see Section 11).

---

## 15. AI Assistance & Independent Verification
See [`AI_USAGE.md`](../AI_USAGE.md) for the full breakdown of AI-generated files and what to review independently (`constants.py`, `security.py`, `.env`, and `git status`).

---

## 16. Current Git Status & Phase 2 Readiness
- **Git status**: Local Phase 0 commit `00bf0d2` on `master`; all Phase 1 files are uncommitted locally and `origin` (`https://github.com/Labdhimandovara/twiggy.git`) has not been pushed to, awaiting your approval.
- **Phase 2 readiness**: **Ready.** PostgreSQL schema, Alembic migrations, seeded dataset (120 restaurants, 3,000 dishes), and user/eval authentication are verified and passing.
