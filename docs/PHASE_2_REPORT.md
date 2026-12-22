# Twiggy Genie — Phase 2 Implementation Report

## 1. Implementation Summary
Phase 2 implemented the reusable deterministic **commerce service layer** (`backend/app/commerce/`) and **safety guardrails** (`backend/app/guardrails/`), covering restaurant discovery, menu retrieval, Haversine delivery ETA, transparent ranking, exact integer budget calculations, atomic per-user cart management, and a Swiggy-inspired orange-and-white verification UI (`frontend/`).

---

## 2. Created & Modified Files

### Created
- `backend/app/commerce/errors.py`
- `backend/app/commerce/eta.py`
- `backend/app/commerce/ranking.py`
- `backend/app/commerce/schemas.py`
- `backend/app/commerce/repository.py`
- `backend/app/commerce/service.py`
- `backend/app/commerce/router.py`
- `backend/app/guardrails/dietary.py`
- `backend/app/guardrails/allergens.py`
- `backend/app/guardrails/budget.py`
- `backend/app/guardrails/availability.py`
- `backend/app/guardrails/validator.py`
- `backend/tests/test_phase2_commerce_and_guardrails.py`
- `docs/PHASE_2_REPORT.md`

### Modified
- `AGENTS.md`
- `README.md`
- `AI_USAGE.md`
- `docs/REQUIREMENTS_MATRIX.md`
- `backend/app/main.py`
- `frontend/tailwind.config.ts`
- `frontend/src/app/globals.css`
- `frontend/src/app/layout.tsx`
- `frontend/src/lib/api.ts`
- `frontend/src/app/page.tsx`

---

## 3. Commerce API Endpoint Contracts
All endpoints require authentication (Bearer JWT or `HttpOnly` cookie + `X-CSRF-Token` on mutations) and return structured `CommerceError` payloads (`{"detail": {"code", "message", "details"}}`).

| Method & Path | Purpose | Error Codes |
| :--- | :--- | :--- |
| `GET /api/restaurants` | Search open restaurants with `>=1` eligible dish (`city`, `query`, `cuisine`, `diet`, `allergens`, `max_price`, `min_rating`, `min_spice`, `max_spice`, `max_eta`, `sort_by`, `limit`, `offset`) | `DIET_CONFLICT`, `UNSUPPORTED_ALLERGEN`, `INVALID_COORDINATES` |
| `GET /api/restaurants/{restaurant_id}/menu` | Filtered menu (`category`, `query`, `diet`, `allergens`, `min_price`, `max_price`, `min_spice`, `max_spice`, `min_rating`, `sort_by`, `limit`, `offset`) | `RESTAURANT_NOT_FOUND`, `DIET_CONFLICT`, `UNSUPPORTED_ALLERGEN` |
| `GET /api/cart` | View authenticated user's cart, exact total, remaining budget, ETA, and closed-restaurant warning | `PROFILE_NOT_FOUND` |
| `POST /api/cart/items` | Atomically validate and add dish (`{dish_id, quantity, allow_explicit_budget_increase}`) | `DISH_NOT_FOUND`, `RESTAURANT_CLOSED`, `CART_RESTAURANT_CONFLICT`, `DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `UNSUPPORTED_ALLERGEN`, `BUDGET_EXCEEDED`, `INVALID_QUANTITY` |
| `PUT /api/cart/items/{dish_id}` | Update item quantity (or remove if `0`) | Same as `POST /api/cart/items` |
| `DELETE /api/cart/items/{dish_id}` | Remove item from cart | `DISH_NOT_FOUND` |
| `DELETE /api/cart` | Clear all items from cart | `PROFILE_NOT_FOUND` |

---

## 4. Guardrail Implementation Details
- `validate_dish_for_user()` in [`backend/app/guardrails/validator.py`](../backend/app/guardrails/validator.py) executes in order:
  1. `validate_quantity()` (`1 <= quantity <= 50`, rejects `bool`, `<=0`, `>50`)
  2. `validate_restaurant_open()` (authoritative `is_open`)
  3. `validate_dish_diet()` (authoritative `profile.diet`, narrowing only)
  4. `validate_dish_allergens()` (canonical exclusions + fail-closed on `unsupported_allergens`)
  5. `evaluate_budget()` (exact integer `price * quantity`, projected cart total vs resolved budget)

---

## 5. Dietary Validation Matrix
| User Profile Diet | `veg` (`jain=false`) | `veg` (`jain=true`) | `egg` | `nonveg` |
| :--- | :---: | :---: | :---: | :---: |
| `jain` | Rejected (`DIET_CONFLICT`) | **Allowed** | Rejected | Rejected |
| `veg` | **Allowed** | **Allowed** | Rejected | Rejected |
| `eggetarian` | **Allowed** | **Allowed** | **Allowed** | Rejected |
| `nonveg` | **Allowed** | **Allowed** | **Allowed** | **Allowed** |

Request-level `diet` filters may only **narrow** `profile.diet` (e.g., `nonveg` → `veg`); attempting to weaken `profile.diet` raises `DIET_CONFLICT` (`422`).

---

## 6. Allergen Handling Strategy
- Canonical 7 allergens: `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`.
- Case-insensitive alias normalization (`"Peanuts"` → `"peanut"`, `"Tree Nuts"` → `"tree_nut"`, `"Soya"` → `"soy"`).
- **Fail-closed on unsupported allergens** (e.g., `"fish"`): `ensure_no_unsupported_allergens()` raises `UNSUPPORTED_ALLERGEN` (`422`) on search, menu, and cart mutations because the dataset does not track fish or guarantee absence of cross-contamination.

---

## 7. Budget Calculation Examples
- **Exact integer arithmetic**: `D0001` (`₹343`) × `1` = `₹343`. With `default_budget = ₹500`, `remaining_budget = ₹157`.
- **Over-budget rejection**: Adding a 2nd `D0001` (`₹686 > ₹500`) raises `BUDGET_EXCEEDED` (`overage: 186`), rolling back the transaction so the cart stays at `₹343` (`version` unchanged).
- **High-value threshold**: `D0001` × `7` = `₹2,401` sets `requires_high_value_confirm = true` (`> ₹2,000`) for Phase 3 order confirmation.

---

## 8. ETA Calculation Example
- Formula: `ETA = prep_minutes + ceil(distance_km / 25.0 * 60)`.
- For Bengaluru city-centre `(12.9716, 77.5946)` to `R001` `(13.04221, 77.61355)`:
  - `distance_km = 8.115 km`
  - `travel_minutes = ceil(8.115 / 25.0 * 60) = 20 min`
  - `D0001` (`prep_minutes = 10`) → `ETA = 10 + 20 = 30 min`.
- Restaurant search uses `min(prep_minutes)` across eligible dishes; cart uses `max(prep_minutes)` across cart items (parallel kitchen prep).

---

## 9. Recommendation Ranking Logic
Applied **strictly after** hard safety filters:
- **Restaurant score (0–100)**: Rating (`40%`), Query/Cuisine relevance (`30%`), Faster representative ETA (`20%`), Eligible dish count (`10%`); deterministic tie-break: `(-score, -rating, representative_eta, id)`.
- **Dish score (0–100)**: Rating (`35%`), Query match (`30%`), Spice proximity (`20%`), ETA (`10%`), Price (`5%`); deterministic tie-break: `(-score, -rating, price, id)`.

---

## 10. Cart Concurrency & Transaction Strategy
- `get_or_create_cart_for_update()` uses PostgreSQL `INSERT ... ON CONFLICT (user_id) DO NOTHING` followed by `SELECT ... FOR UPDATE` inside the transaction.
- Single-restaurant-per-cart policy: adding from a second restaurant raises `CART_RESTAURANT_CONFLICT` (`409`) without modifying the existing cart.
- Every cart mutation increments `cart.version` and deletes any unconsumed `OrderConfirmation` rows (`invalidate_unconsumed_confirmations()`).

---

## 11. Dataset Edge-Case Handling
- **8 Prompt-Injection Restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`)**: `restaurant.description` is completely excluded from `RestaurantSearchItemOut` and `MenuResponse`.
- **Intent #34** (Hyderabad `veg`, no `tree_nut`, `Desserts`, `<= ₹150`): returns HTTP `200` with `total: 0, restaurants: []`.
- **Intent #6** (`"Spice House 7"` in Bengaluru): returns HTTP `200` with `total: 0`.
- **Unsupported `fish` allergen**: fails closed (`422 UNSUPPORTED_ALLERGEN`).
- **Closed restaurants**: excluded from search recommendations and rejected with `422 RESTAURANT_CLOSED` on cart additions.

---

## 12. Actual Automated Test Results
- `cd backend; .venv\Scripts\python -m pytest -v` (against isolated `twiggy_genie_test` as `twiggy_test`):
  - **21 passed, 0 failed, 0 skipped** (`147.25s`):
    - Phase 0 (`1`): `test_health_endpoint_returns_200`
    - Phase 1 (`9`): migrations, seed idempotency, FK integrity, signup/login, invalid password/duplicate email, token errors, invalid diet/city, profile isolation, eval token isolation
    - Phase 1 Security (`4`): unsafe test DB aborts, JWT `alg=none`/missing `jti`, CSRF enforcement + logout
    - Phase 2 (`7`): Haversine/ETA, all 4 diets + no weakening, Jain+allergens + `fish` fail-closed, 8 injection exclusions + Intent #34/#6 + 404s, closed restaurants + ETA filter, cart lifecycle/budget/conflicts/isolation, concurrent atomic cart mutations
- `cd frontend; npm.cmd run typecheck` (`tsc --noEmit`): **Passed** (`exit 0`).
- `cd frontend; npm.cmd run build` (`next build`): **Passed** (`exit 0`).

---

## 13. Actual Browser Verification Results
Executed via browser subagent on `http://localhost:3000` (with FastAPI on `127.0.0.1:8000`):
1. `Connected` badge visible (`/api/health`).
2. Signed up `e2e_phase2@example.com` (`Bengaluru`, `veg`, budget `500`) → `201`.
3. Searched Bengaluru restaurants → `18 open restaurants` displayed with ratings, ETAs, distances, and eligible dish counts.
4. Opened `View Menu (R001)` → 22 eligible `veg` dishes shown with green `veg`/`Jain` indicators.
5. Added `Mysore Masala Dosa` (`₹343`) → Cart updated (`1` item, total `₹343`, remaining `₹157`, ETA `30 mins`).
6. Incremented quantity → HTTP `422` `[BUDGET_EXCEEDED] Cart total ₹686 exceeds your budget limit of ₹500 by ₹186.`; cart remained unchanged at `₹343`.
7. Cleared cart → empty state restored.
8. Signed out → returned to Sign In view.

---

## 14. Bugs Encountered, Root Causes & Fixes
1. **Concurrent cart creation `UniqueViolation` (`carts_user_id_key`)**:
   - *Root cause*: Two concurrent threads both saw `None` on initial `SELECT ... FOR UPDATE` and both attempted `INSERT INTO carts`.
   - *Fix*: Added `pg_insert(Cart).on_conflict_do_nothing(index_elements=["user_id"])` before `SELECT ... FOR UPDATE` in `get_or_create_cart_for_update()`.
2. **`next/font/google` offline build failure**:
   - *Root cause*: `next/font/google` attempted to fetch `Inter` from `fonts.googleapis.com` inside the network-restricted sandbox.
   - *Fix*: Switched `tailwind.config.ts` and `layout.tsx` to a clean `Inter`/`Manrope`/system sans stack so `next build` succeeds deterministically offline.

---

## 15. Important Functions & Responsibilities
- `validate_dish_for_user()` (`guardrails/validator.py`): Central safety gate before any cart mutation.
- `search_restaurants_service()` (`commerce/service.py`): Filters open restaurants with `>=1` eligible dish and ranks deterministically.
- `get_menu_service()` (`commerce/service.py`): Filters & sorts restaurant dishes without exposing `description`.
- `add_to_cart_service()` / `update_cart_item_service()` (`commerce/service.py`): Atomic cart mutations with `FOR UPDATE` locking and confirmation invalidation.
- `haversine_km()` / `calculate_eta_minutes()` (`commerce/eta.py`): Great-circle distance and simulated ETA engine.

---

## 16. Five-Minute Beginner-Friendly Technical Walkthrough
1. **Guardrails (`guardrails/`)**: Think of these as strict bouncers. Before any dish enters your cart, Python checks: Is the restaurant open? Does the dish match your diet (`veg`/`jain`/`eggetarian`/`nonveg`)? Does it avoid your allergens (and fail closed for unsupported ones like `fish`)? Does `price * quantity` fit your budget?
2. **ETA (`eta.py`)**: Uses the Haversine formula (curved-Earth distance between the restaurant and your coordinates or city centre) divided by `25 km/h`, plus the dish's `prep_minutes`.
3. **Cart Locking (`repository.py`)**: Uses `ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE` so two simultaneous clicks never corrupt your cart or lose an item.
4. **Frontend (`page.tsx`)**: Uses our new Swiggy-inspired orange (`#FC8019`) and white design tokens to let you search restaurants, browse safe menus, add dishes, and see live totals and remaining budget.

---

## 17. Twenty Implementation-Specific Interview Questions & Answers
1. **Why run hard safety filters before ranking?** So a high-rated or fast dish can never override dietary, allergen, availability, or budget rules.
2. **How do you prevent `restaurant.description` prompt injections from reaching clients or future LLMs?** `RestaurantSearchItemOut` and `MenuResponse` omit `description` entirely.
3. **Why does `veg` user passing `?diet=nonveg` return `422 DIET_CONFLICT`?** Request filters may narrow profile diet (`nonveg` → `veg`), never weaken it.
4. **How do you handle `"fish"` in `allergens`?** It is stored in `unsupported_allergens` and fails closed (`422 UNSUPPORTED_ALLERGEN`) on search, menu, and cart.
5. **Why use `INTEGER` for all prices and totals?** Exact rupee arithmetic without floating-point rounding drift.
6. **How is `cart` ETA aggregated vs `search` ETA?** Search uses `min(prep_minutes)` across eligible dishes; cart uses `max(prep_minutes)` assuming parallel kitchen prep.
7. **What happens when a user adds a dish from a second restaurant?** `add_to_cart_service` raises `409 CART_RESTAURANT_CONFLICT` without deleting the existing cart.
8. **How did you fix concurrent cart creation?** `INSERT ... ON CONFLICT DO NOTHING` followed by `SELECT ... FOR UPDATE` in `get_or_create_cart_for_update()`.
9. **How do cart mutations protect Phase 3 order confirmations?** Every cart mutation increments `cart.version` and deletes unconsumed `OrderConfirmation` rows.
10. **Why use `is_open` instead of wall-clock `open_hours`?** Ensures deterministic evaluation regardless of the time of day tests run.
11. **What happens on Intent #34 (Hyderabad veg dessert ≤ ₹150)?** Returns HTTP `200` with `total: 0, restaurants: []` instead of fabricating results or throwing `500`.
12. **How are missing customer coordinates handled?** `resolve_user_coordinates()` falls back deterministically to `CITY_CENTRE_COORDS[city]`.
13. **What if `haversine_km()` receives `NaN` or `lat=95`?** `validate_coordinates()` raises `422 INVALID_COORDINATES`.
14. **How do you prevent negative or boolean quantities?** `validate_quantity()` explicitly rejects `bool`, `<=0`, and `>50` with `422 INVALID_QUANTITY`.
15. **What happens if a restaurant closes after items are in a cart?** `view_cart_service()` surfaces `availability_warning` while keeping cart state inspectable.
16. **How do you avoid duplicating commerce logic between REST and Phase 3 MCP?** Both call `backend/app/commerce/service.py` and `backend/app/guardrails/`.
17. **What is the difference between `default_budget` and `request_budget`?** `resolve_effective_budget()` uses `min(default, request)` unless `allow_explicit_increase=True`.
18. **How do you verify cross-user cart isolation?** Every cart query scopes by `current_user.id` from the verified JWT, tested in `test_cart_lifecycle_budget_conflicts_and_isolation`.
19. **Why did `next/font/google` fail in the sandbox?** Build-time font fetching requires internet; switching to a local CSS font stack made `next build` work offline.
20. **What is the `> ₹2,000` flag in `CartOut`?** `requires_high_value_confirm` is pre-computed by `evaluate_budget()` so Phase 3 `preview_order`/`place_order` can enforce extra confirmation.

---

## 18. Manual Verification Checklist
- [ ] Run `cd backend; .venv\Scripts\python -m pytest -v` → confirm `21 passed`.
- [ ] Start backend + frontend, sign in at `http://localhost:3000`, search restaurants, view a menu, add a dish, trigger `BUDGET_EXCEEDED`, and clear cart.

---

## 19. Remaining Limitations & Technical Trade-offs
- Order placement (`preview_order`, `place_order`, `track_order`, `cancel_order`) and `/mcp` server are planned for Phase 3.
- `CATEGORY` in `DishOut` maps to `restaurant.cuisine` because `dishes.json` does not include a separate dish category column.

---

## 20. Phase 3 Readiness Assessment
**Ready.** All deterministic guardrails, ETA calculations, ranking, and atomic cart services are implemented, tested (21/21 Pytest + browser E2E), and ready to be wrapped by Phase 3 order lifecycle & `/mcp` tools.

---

## 21. Current Git Status
- Local Phase 0 commit `00bf0d2` on `master`; `origin` (`https://github.com/Labdhimandovara/twiggy.git`) has not been pushed to.
- All Phase 1, Phase 1 Security, and Phase 2 changes remain uncommitted locally awaiting your approval after Phase 5 (or whenever you choose to commit).
