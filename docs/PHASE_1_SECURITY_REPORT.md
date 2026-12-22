# Twiggy Genie — Phase 1 Security Hardening & Verification Report

## 1. Security Issues Discovered
1. **Supabase RLS Disabled (`rls_disabled`)**: All 12 tables in `public` had `rowsecurity = false`, triggering Supabase's critical `rls_disabled` advisory.
2. **Shared Dev/Test Database Credentials**: Initially, `twiggy_app` owned both `postgres` (dev) and `twiggy_genie_test` (test), and `conftest.py` only compared URL strings (`TEST_DATABASE_URL == DATABASE_URL`) without verifying live connected DB identity (`current_database()`, `current_user`).
3. **Missing CSRF Protection on Cookie-Authenticated Mutations**: `HttpOnly` cookie auth (`twiggy_access_token`) lacked double-submit CSRF verification on state-changing routes (`POST`, `PUT`, `PATCH`, `DELETE`).
4. **Permissive CORS Wildcards & Missing `jti` Requirement**: `CORSMiddleware` allowed `allow_methods=["*"]` and `allow_headers=["*"]`, and `decode_access_token()` did not require `jti`.
5. **Cross-Origin Production Cookie Risk**: Direct browser requests from Vercel to a separate backend domain risk `SameSite=Lax` cookie issues unless routed via a same-origin proxy.

---

## 2. Actual Fixes Implemented
1. **Alembic Migration `0002_supabase_rls_and_grants.py`**:
   - Enabled Row Level Security (`ENABLE ROW LEVEL SECURITY`) on all 12 `public` tables (`alembic_version`, `users`, `user_profiles`, `addresses`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `order_status_events`).
   - Revoked `ALL` on all tables, sequences, and `USAGE` on `public` schema from `PUBLIC`, `anon`, and `authenticated`.
2. **Credential & Database Isolation**:
   - Created a dedicated `twiggy_test` role owning `twiggy_genie_test` and revoked `twiggy_app` access to `twiggy_genie_test` (and `twiggy_test` table access to `postgres`).
   - Added `assert_safe_test_database()` in `backend/tests/conftest.py` to query live `SELECT current_database(), current_user`, aborting if the DB is `postgres`/`template*`, matches `DATABASE_URL`'s DB name, is not explicitly designated (`twiggy_genie_test` or `*_test`), or uses the `postgres` role.
   - Replaced `DROP SCHEMA public CASCADE` in `conftest.py` with `alembic.command.downgrade("base")` + `upgrade("head")`.
3. **Double-Submit CSRF Protection & JWT Hardening (`backend/app/auth/security.py`, `router.py`)**:
   - `signup` and `login` set both `twiggy_access_token` (`HttpOnly`, `SameSite=Lax`) and `twiggy_csrf_token` (`HttpOnly=False`, `SameSite=Lax`); `logout` clears both.
   - `get_current_user()` enforces `hmac.compare_digest(csrf_cookie, csrf_header)` (`X-CSRF-Token`) on state-changing requests authenticated via cookie (while Bearer-authenticated `/mcp` and API clients remain exempt).
   - `decode_access_token()` enforces explicit `algorithms=[settings.jwt_algorithm]` and requires `["sub", "exp", "iat", "jti"]`.
4. **Restrictive CORS (`backend/app/main.py`)**:
   - Restricted `allow_methods` to `["GET", "POST", "PUT", "DELETE", "OPTIONS"]` and `allow_headers` to `["Authorization", "Content-Type", "X-CSRF-Token"]`.
5. **Same-Origin Next.js API Proxy (`frontend/src/app/api/[...path]/route.ts`, `api/health/route.ts`)**:
   - Proxies `/api/*` and `/api/health` through the Next.js server, forwarding `Cookie`, `Set-Cookie`, `Authorization`, and `X-CSRF-Token` so browser auth remains same-origin in production (Vercel → Render/Railway).
   - Added Saved Delivery Addresses list & "Add Address" form in `frontend/src/app/page.tsx`.

---

## 3. Supabase RLS & Role Configuration
- `supabase_mcp` `list_tables` verified all 12 tables in `public` have `"rls_enabled": true`.
- `twiggy_app` (non-superuser, `rolbypassrls=false`, `rolcreatedb=false`, `rolcreaterole=false`) owns the 12 tables in `postgres`, so FastAPI queries succeed while `anon`/`authenticated` have zero table grants and zero permissive RLS policies.
- `twiggy_test` owns `twiggy_genie_test` and its `public` schema.

---

## 4. Unauthorized Data API Access Test Results
Tested `https://fmxlnflmazneqzntjfbs.supabase.co/rest/v1/<table>?select=*&limit=1` with `apikey: <NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY>` (`anon` role) **after** `0002_supabase_rls_and_grants`:
- `users`: **HTTP 401** (`42501: permission denied for table users`)
- `user_profiles`: **HTTP 401** (`42501: permission denied for table user_profiles`)
- `addresses`: **HTTP 401** (`42501: permission denied for table addresses`)
- `carts`: **HTTP 401** (`42501: permission denied for table carts`)
- `order_confirmations`: **HTTP 401** (`42501: permission denied for table order_confirmations`)
- `orders`: **HTTP 401** (`42501: permission denied for table orders`)
- `restaurants`: **HTTP 401** (`42501: permission denied for table restaurants`)

---

## 5. Test Database Isolation Verification
- `assert_safe_test_database()` verified live connection to `('twiggy_genie_test', 'twiggy_test')`.
- Regression tests in `backend/tests/test_security_hardening.py`:
  - `test_abort_if_test_db_matches_dev_db` → **Passed**
  - `test_abort_if_test_db_is_postgres_or_undesignated` → **Passed** (aborts on `postgres`, `twiggy_prod`, and `postgres` role)

---

## 6. Browser End-to-End Test Results
Executed via browser subagent against live FastAPI (`127.0.0.1:8000`) + Next.js (`localhost:3000`):
1. `/api/health` proxy badge showed **Connected** (`Twiggy Genie API`, `0.1.0`, `development`).
2. Signed up `e2e_phase1_test@example.com` (`Bengaluru`, `veg`, `peanut`, budget `500`, address `Indiranagar 100ft Road`) → `POST /api/auth/signup` succeeded.
3. Profile view loaded with `E2E Tester` and `Indiranagar 100ft Road`.
4. Updated profile to `Mumbai`, `jain`, budget `700`, and added `fish` in Other Allergens → saved cleanly.
5. Verified amber fail-closed Safety notice appeared for unsupported allergen `fish`.
6. Added second address (`Work`, `BKC Bandra East`) → appeared in Saved Delivery Addresses.
7. Reloaded page → session and all preferences + both addresses persisted.
8. Clicked `Sign out` → Sign In form appeared; `/api/auth/me` returned **HTTP 401** (`{"detail":"Authentication required."}`).
9. Signed back in → all persisted preferences (`Mumbai`, `jain`, `peanut`, `fish`, `700`, both addresses) confirmed intact.

---

## 7. Full Regression Test Results
| Check | Result |
| :--- | :--- |
| `python scripts/audit_dataset.py` | **Passed** (`120` restaurants, `3,000` dishes, `40` intents, `0` diffs) |
| `alembic upgrade head` (`0002_supabase_rls_and_grants`) | **Passed** (`postgres` & `twiggy_genie_test`) |
| `scripts/seed_dataset.py` (re-run idempotency) | **Passed** (`restaurants_inserted: 0, dishes_inserted: 0, total_restaurants: 120, total_dishes: 3000`) |
| `cd backend; .venv\Scripts\python -m pytest -v` | **14 passed, 0 failed, 0 skipped** (`50.44s`) |
| `cd frontend; npm.cmd run typecheck` | **Passed** (`tsc --noEmit` exit `0`) |
| `cd frontend; npm.cmd run build` | **Passed** (`next build` exit `0`) |
| Browser E2E (9-step flow) | **9/9 Passed** |

---

## 8. Remaining Security Advisories
1. **PostCSS (`<=8.5.22`, 1 moderate, 1 high)**:
   - `npm ls postcss` shows `next@15.5.31` bundles `postcss@8.4.31` and `postcss@8.4.49` is used by Tailwind CSS `3.4.17`.
   - **Practical exposure**: Very low. PostCSS runs only at build time on trusted local CSS files (`globals.css`), never on untrusted user CSS at runtime. Fixing via `npm audit fix --force` would force a breaking major upgrade to `next@16.5.3`.
2. **Supabase `rls_enabled_no_policy` (`INFO` level)**:
   - All 12 tables have RLS enabled with zero permissive policies (`get_advisors` returns `INFO` only, `0` critical/warn lints). This is intentional fail-closed protection for PostgREST while FastAPI connects as `twiggy_app`.

---

## 9. Important Modified & Created Files
- [`backend/alembic/versions/0002_supabase_rls_and_grants.py`](../backend/alembic/versions/0002_supabase_rls_and_grants.py): `upgrade()`, `downgrade()`
- [`backend/tests/conftest.py`](../backend/tests/conftest.py): `assert_safe_test_database()`, `test_engine()`
- [`backend/tests/test_security_hardening.py`](../backend/tests/test_security_hardening.py): 4 security regression tests
- [`backend/app/auth/security.py`](../backend/app/auth/security.py): `generate_csrf_token()`, `decode_access_token()`, `get_current_user()`
- [`backend/app/auth/router.py`](../backend/app/auth/router.py): `_set_auth_cookie()`, `logout()`
- [`backend/app/main.py`](../backend/app/main.py): Restrictive `CORSMiddleware`
- [`frontend/src/app/api/[...path]/route.ts`](../frontend/src/app/api/[...path]/route.ts) & [`frontend/src/app/api/health/route.ts`](../frontend/src/app/api/health/route.ts): Same-origin Next.js proxy
- [`frontend/src/lib/api.ts`](../frontend/src/lib/api.ts) & [`frontend/src/app/page.tsx`](../frontend/src/app/page.tsx): `X-CSRF-Token` header & address management UI

---

## 10. Bugs Encountered & Fixes
1. **`REVOKE ALL ON DATABASE postgres FROM PUBLIC` blocked Supavisor `EAUTHQUERY` & `supabase_mcp`**:
   - *Root cause*: Supavisor's `auth_query` and `supabase_mcp` rely on `PUBLIC` having `CONNECT` on `postgres`.
   - *Fix*: User ran `GRANT CONNECT ON DATABASE postgres TO PUBLIC;` in Supabase SQL Editor; `0002_supabase_rls_and_grants.py` restricts privileges at the schema/table/RLS level instead of revoking `CONNECT` on `postgres`.
2. **`DROP SCHEMA public CASCADE` failed for `twiggy_test`**:
   - *Root cause*: `public` in `twiggy_genie_test` was owned by `twiggy_app` from an earlier run.
   - *Fix*: Transferred `public` schema ownership in `twiggy_genie_test` to `twiggy_test` and updated `conftest.py` to reset via `alembic.command.downgrade("base")` + `upgrade("head")`.

---

## 11. Beginner-Friendly Explanation: RLS, Grants, JWT, CSRF & CORS
- **Database Grants**: Permission slips saying *who* (which database role like `anon` or `twiggy_app`) is allowed to `SELECT`, `INSERT`, `UPDATE`, or `DELETE` a table.
- **Row Level Security (RLS)**: A lock inside PostgreSQL itself. Even if a role had a grant, RLS blocks every row unless a policy explicitly allows it. With RLS enabled and no public policies, public API callers see nothing.
- **JWT (JSON Web Token)**: A tamper-evident digital pass signed with `JWT_SECRET_KEY`. We enforce `HS256` explicitly and require `sub`, `exp`, `iat`, and `jti` so attackers cannot forge unsigned (`alg=none`) or expired tokens.
- **CSRF (Cross-Site Request Forgery)**: When a browser automatically sends an `HttpOnly` cookie, a malicious site could try to trigger a form submission. Our double-submit `X-CSRF-Token` header check proves the request came from our own frontend JavaScript, not a third-party site.
- **CORS (Cross-Origin Resource Sharing)**: Rules telling browsers which frontend origins (`http://localhost:3000`), HTTP methods, and headers may call the backend directly. Our same-origin Next.js `/api/*` proxy avoids cross-site cookie issues in production too.

---

## 12. Ten Implementation-Specific Security Interview Questions & Answers
1. **Why did revoking `CONNECT` on `postgres` from `PUBLIC` break `twiggy_genie_test`?** Because Supavisor's `auth_query` connects to `postgres` first to authenticate roles before routing to `twiggy_genie_test`.
2. **How do you block Supabase Data API (`anon`) access without breaking FastAPI?** `0002_supabase_rls_and_grants.py` enables RLS with zero permissive policies and revokes all table/schema grants from `anon`/`authenticated`, while FastAPI connects as table owner `twiggy_app`.
3. **Why is `assert_safe_test_database()` stronger than comparing `DATABASE_URL == TEST_DATABASE_URL`?** It queries live `SELECT current_database(), current_user` and aborts on `postgres`, non-`_test` DBs, or matching DB names even if two different URLs alias the same database.
4. **Why exempt Bearer-token requests from CSRF checks?** CSRF exploits automatic browser cookie attachment; `Authorization: Bearer` headers are never attached automatically by browsers, so `/mcp` and `/api/eval/token` clients work without CSRF headers.
5. **How does `decode_access_token()` prevent `alg=none` attacks?** It passes `algorithms=[settings.jwt_algorithm]` (`["HS256"]`) and `options={"require": ["sub", "exp", "iat", "jti"]}` to `PyJWT`.
6. **Why use a Next.js `/api/[...path]` proxy in production?** It keeps cookies first-party (same-origin on Vercel), avoiding `SameSite=None` third-party cookie blocking in modern browsers.
7. **Why not run `npm audit fix --force` for PostCSS?** It would force a breaking major upgrade to `next@16.5.3`, while PostCSS only runs at build time on trusted local CSS.
8. **How are `twiggy_app` and `twiggy_test` isolated?** `twiggy_test` owns `twiggy_genie_test` and has no table grants in `postgres`; `twiggy_app` has `CONNECT` revoked on `twiggy_genie_test`.
9. **What happens if `frontend` forgets `X-CSRF-Token` on `PUT /api/profile`?** `get_current_user()` rejects the cookie-authenticated mutation with `403 Forbidden`.
10. **Why is `rls_enabled_no_policy` (`INFO`) acceptable here?** Because all client access goes through FastAPI (`twiggy_app`), not Supabase PostgREST (`anon`/`authenticated`).

---

## 13. Manual Verification Checklist
- [ ] Run `cd backend; .venv\Scripts\python -m pytest -v` → confirm `14 passed`.
- [ ] Start backend + frontend and test signup, profile update, address add, reload persistence, logout, and sign-in at `http://localhost:3000`.
- [ ] Inspect `git status` → confirm `.env` and `data/raw/` are untracked.

---

## 14. Current Git Status & Proposed Milestone Commit
- Local commit `00bf0d2` on `master`; `origin` (`https://github.com/Labdhimandovara/twiggy.git`) has not been pushed to.
- Proposed commit message: `feat(phase-1): postgresql schema, rls hardening, dataset seeder, argon2/jwt/csrf auth, eval token, and onboarding ui`

---

## 15. Phase 2 Readiness Assessment
**Ready.** All Phase 1 functional and security hardening requirements are implemented and verified across PostgreSQL, Alembic, PostgREST, Pytest (14/14), Next.js build, and live browser E2E.
