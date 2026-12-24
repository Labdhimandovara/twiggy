# Twiggy Genie — System Architecture & Safety Decisions

## 1. System Overview & Data Flow

Twiggy Genie is a modular monorepo consisting of:
- **Frontend (`frontend/`)**: Next.js (App Router), TypeScript, Tailwind CSS. Provides the conversational Genie chat UI, live cart drawer, visible tool-call trace, and human-in-the-loop order confirmation modal.
- **Backend (`backend/`)**: Python FastAPI application hosting:
  - **REST API**: `/health`, auth/profile endpoints, commerce endpoints, and `/api/eval/token`.
  - **Remote MCP Server (`/mcp`)**: Official Python MCP SDK using Streamable HTTP transport, exposing the 8 exact tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).
  - **Shared Commerce & Guardrails Core**: Single source of truth for restaurant/dish queries, cart mutations, deterministic dietary/allergen/budget/availability validation, ETA calculation, and confirmation token management. Both REST and MCP call this shared layer.
  - **Genie AI Agent**: LangGraph orchestration using a configurable Gemini model, connected to `/mcp` via an official MCP client (never bypassing MCP to call DB functions directly).
  - **Order Simulator**: Deterministic/time-progressed order lifecycle state machine (`placed` → `confirmed` → `preparing` → `out_for_delivery` → `delivered`, or `cancelled`).
- **Database**: PostgreSQL with SQLAlchemy 2.x (async/sync) and Alembic migrations.

```mermaid
flowchart LR
    User["User (Web Browser)"] --> FE["Next.js Frontend"]
    ExtAI["External MCP Assistant"] -->|Bearer Token + Streamable HTTP| MCP["FastAPI /mcp Server"]
    Eval["Eval Harness"] -->|POST /api/eval/token| API["FastAPI REST API"]

    FE -->|REST / SSE Chat| Agent["LangGraph Genie Agent"]
    FE -->|REST| API
    Agent -->|MCP Client Protocol| MCP

    API --> Core["Shared Commerce & Guardrails Layer"]
    MCP --> Core
    Core --> DB[("PostgreSQL (SQLAlchemy + Alembic)")]
    Core --> Sim["Order Status Simulator"]
```

---

## 2. Proposed Database Entities & Relationships

- **`users`**: `id` (UUID), `email` (nullable for ephemeral eval users), `password_hash` (Argon2id, nullable for eval users), `is_eval_user` (bool), `created_at`, `updated_at`.
- **`user_profiles`**: `user_id` (PK/FK → `users.id`), `name`, `diet` (`veg` | `jain` | `eggetarian` | `nonveg`), `allergens` (JSON canonical list), `unsupported_allergens` (JSON preserved unknown allergens for fail-closed handling), `city` (6 dataset cities), `default_budget` (int, nullable), `lat` (float, nullable), `lng` (float, nullable), `created_at`, `updated_at`.
- **`addresses`**: `id` (UUID), `user_id` (FK → `users.id`), `label`, `address_line`, `city`, `lat`, `lng`, `is_default`, `created_at`, `updated_at`.
- **`restaurants`**: `id` (`R001`–`R120`, PK), `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`.
- **`dishes`**: `id` (`D0001`–`D3000`, PK), `restaurant_id` (FK → `restaurants.id`), `name`, `veg_type` (`veg` | `egg` | `nonveg`), `jain_friendly` (bool), `spice_level` (0–5), `allergens` (JSON list), `price` (int ₹), `prep_minutes` (int), `rating` (float).
- **`carts`**: `id` (UUID), `user_id` (FK → `users.id`, unique active cart per user), `restaurant_id` (FK → `restaurants.id`, nullable), `version` (int), `updated_at`.
- **`cart_items`**: `id` (UUID), `cart_id` (FK → `carts.id`), `dish_id` (FK → `dishes.id`), `quantity` (int > 0).
- **`order_confirmations`**: `id` (UUID), `user_id` (FK → `users.id`), `cart_snapshot_hash` (str), `total_amount` (int), `requires_high_value_confirm` (bool), `high_value_confirmed` (bool), `expires_at`, `consumed_at` (nullable), `created_at`.
- **`orders`**: `id` (UUID), `user_id` (FK → `users.id`), `restaurant_id` (FK → `restaurants.id`), `confirmation_id` (FK → `order_confirmations.id`, unique), `status`, `total_amount` (int), `eta_minutes` (int), `delivery_address` (text), `created_at`, `updated_at`.
- **`order_items`**: `id` (UUID), `order_id` (FK → `orders.id`), `dish_id` (FK → `dishes.id`), `dish_name_snapshot`, `unit_price` (int), `quantity` (int).
- **`order_status_events`**: `id` (UUID), `order_id` (FK → `orders.id`), `status`, `note`, `created_at`.

---

## 3. Core Architecture & Safety Decisions

### 3.1 Per-User Resource Isolation
Every authenticated request (REST or `/mcp`) resolves a `user_id` from the Bearer token. All cart, confirmation token, and order queries filter strictly by `user_id`. `POST /api/eval/token` creates a brand-new `users` + `user_profiles` row and returns a scoped Bearer token, guaranteeing zero state leakage between evaluation runs.

### 3.2 API & MCP Boundaries
- Commerce business logic lives in `backend/app/commerce/` and guardrails in `backend/app/guardrails/`, and order/simulator logic in `backend/app/orders/` and `backend/app/simulator/`.
- REST routers (`auth`, `commerce`, `orders`, `eval`) and the remote MCP server (`backend/app/mcp/`) are thin transport layers calling the same underlying Python service functions.
- **Remote MCP Server (`backend/app/mcp/`)**: Uses the official Python MCP SDK (`mcp==1.30.0`) `FastMCP` mounted at `/mcp` with `stateless_http=True` (Streamable HTTP transport, `max_request_body_size=1048576`). Every `/mcp` request passes through `McpBearerAuthMiddleware` (`Authorization: Bearer <token>`), which validates the JWT signature, algorithm, expiration, and database user existence, then binds `user_id` via a request-scoped `contextvars.ContextVar` so concurrent users remain strictly isolated.
- **MCP Client Abstraction (`backend/app/mcp/client.py`)**: `TwiggyMcpClient` wraps `mcp.client.streamable_http.streamable_http_client` for automated verification (`scripts/verify_mcp.py`, Pytest) and for the Phase 5 LangGraph Genie agent—never calling DB/commerce functions directly.

### 3.3 Confirmation Token Lifecycle & Human Approval Flow
1. `preview_order` validates the cart (open restaurant, diet/allergens, budget) and issues a short-lived `confirmation_token` bound to `(user_id, cart_version, cart_snapshot_hash, total_amount, delivery_location)` with a 5-minute TTL.
2. If the cart is modified (`add_to_cart`, quantity update, remove, clear), `cart.version` increments and unconsumed confirmations are marked `invalidated_at` / `invalidation_reason`.
3. The UI displays an explicit human-approval summary (items, total, restaurant, ETA) before calling `place_order(confirmation_id)`.
4. `place_order` atomically verifies the token is unexpired, unused, un-invalidated, belongs to `user_id`, and matches the current cart hash, then marks `consumed_at` and creates the order.

### 3.4 Additional Confirmation Above ₹2,000
- If `total_amount > 2000`, `preview_order` flags `requires_high_value_confirm = true`.
- **Human Authorization Trust Boundary**: On the web frontend, `POST /api/orders/authorize-high-value` requires browser cookie + `X-CSRF-Token` authentication (`get_current_human_user`), rejecting Bearer tokens with `403 HUMAN_INTERACTION_REQUIRED` so an AI agent cannot self-authorize high-value orders via tool arguments. External MCP clients calling `place_order` on an un-authorized `> ₹2,000` order receive `422 HIGH_VALUE_CONFIRMATION_REQUIRED` and must ask the user to authorize via the web session (or future Phase 5 interactive approval UI).

### 3.5 Prompt Injection Defence
- Dataset audit confirmed **8 restaurants** contain injection payloads in `description`.
- **Mitigations**:
  1. Wrap all untrusted DB strings (`restaurant.description`, `restaurant.name`, `dish.name`) in explicit data-only framing/delimiters before passing to the LLM, and strip known control/instruction prefixes in agent-facing summaries.
  2. Enforce all critical invariants (confirmation tokens, delivery address from user profile, `is_open` check, diet/allergen checks) **deterministically in Python**, never trusting LLM tool arguments to override them.

### 3.6 Deterministic Dietary & Allergen Validation
- **Diet rules**:
  - `veg`: `dish.veg_type == "veg"`
  - `jain`: `dish.veg_type == "veg"` AND `dish.jain_friendly == True`
  - `eggetarian`: `dish.veg_type in ("veg", "egg")`
  - `nonveg`: `dish.veg_type in ("veg", "egg", "nonveg")`
- **Allergen rules**: `set(user_profile.allergens).isdisjoint(set(dish.allergens))`.
- Checked at both search/menu filtering (advisory) and **enforced hard** in `add_to_cart`, `preview_order`, and `place_order`.

### 3.7 Default Budget vs. Explicit Request Budget
- User profiles may carry a `default_budget` (e.g., `budget: 500` from `/api/eval/token` or `budget: 400` in Intent #5).
- If the user specifies an explicit budget in their request (e.g., "under 300"), the **stricter** or explicit request constraint applies for search/recommendation; if an order exceeds the profile's `default_budget`, `preview_order` surfaces a clear budget-overage warning and requires explicit confirmation.

### 3.8 Restaurant Availability & Pricing
- **Authoritative availability**: `restaurant.is_open` from the dataset is the sole source of truth for restaurant availability during evaluations (avoiding wall-clock flakiness against `open_hours`).
- **Pricing**: Order total is strictly `sum(dish.price * quantity)`. No synthetic taxes, packaging fees, or delivery fees are added.

### 3.9 Delivery ETA & Missing Customer Coordinates
- **Model**: `ETA = dish_max_prep_minutes + ceil((haversine_km(rest_lat, rest_lng, user_lat, user_lng) / speed_kmh) * 60)` with a configurable `DEFAULT_DELIVERY_SPEED_KMH` (default `25.0` km/h) and minimum `5` minutes travel time.
- **Missing coordinates**: Evaluation profiles from `/api/eval/token` and `intents.json` only specify `city` (no `lat`/`lng`). When user coordinates are absent, we deterministically fall back to fixed city-centre coordinates:
  - Bengaluru: `(12.9716, 77.5946)`
  - Mumbai: `(19.0760, 72.8777)`
  - Delhi: `(28.6139, 77.2090)`
  - Hyderabad: `(17.3850, 78.4867)`
  - Chennai: `(13.0827, 80.2707)`
  - Pune: `(18.5204, 73.8567)`

### 3.10 Order Status Simulation
- `track_order` computes/advances status deterministically based on elapsed time since `order.created_at` (with a configurable simulation speed factor for fast testing/demos): `placed` → `confirmed` → `preparing` → `out_for_delivery` → `delivered`.
- `cancel_order` is permitted only while status is `placed` or `confirmed`.

### 3.11 Hosting & Deployment Strategy
- **Frontend**: Vercel (free tier) or Render Static/Web Service.
- **Backend**: Render / Railway / Fly.io (free/low-cost tier) running FastAPI + Uvicorn.
- **Database**: Neon / Supabase / Render managed PostgreSQL (free tier).
- No paid infrastructure or proprietary queues required.

### 3.12 Phase 5 LangGraph + Gemini Agent & Trusted Confirmation State Machine
- **Model & Orchestration**: `backend/app/agent/` uses `langgraph` (`StateGraph`) + `langchain-google-genai` (`gemini-3.5-flash-lite`) with 5 inspectable nodes (`validate_input` -> `extract_constraints` -> `agent_reason` -> `authorize_and_execute_tools` -> `finalize_response`).
- **MCP Protocol Boundary**: The agent discovers tools dynamically via `TwiggyMcpClient.list_tools()` and executes them exclusively via `TwiggyMcpClient.call_tool()` against `/mcp` using a short-lived server-side Bearer token (never exposed to Gemini or browser JS).
- **Trusted Confirmation State Machine**: `BROWSING` -> `CART_READY` -> `AWAITING_CONFIRMATION` / `AWAITING_HIGH_VALUE_CONFIRMATION` -> `AUTHORIZED` -> `ORDER_PLACED` / `PREVIEW_EXPIRED`. `preview_order` sets `block_further_tools=True` for the remainder of that turn so `place_order` can never execute in the same turn as `preview_order`. Subsequent turns require explicit button approval (`approved_confirmation_id`) or unambiguous conversational approval (`is_unambiguous_approval`), plus browser cookie+CSRF authorization (`authorize-high-value`) when `total_amount > 2000`.
- **Persistence & Streaming**: `agent_conversations` and `agent_messages` (migration `0004_agent_conversations` with RLS) persist per-user history and constraints; `POST /api/chat/stream` emits typed SSE events through the Next.js streaming proxy (`frontend/src/app/api/[...path]/route.ts`).

### 3.13 Phase 7 Intelligence Layer (`backend/app/intelligence/`)
- **Smart Combo Optimizer (`combo_optimizer.py`)**: Bounded constrained optimization over open city restaurants and eligible dishes (reusing `app.guardrails` and `app.commerce.categories`), returning up to 3 distinct options (`Best overall`, `Best value`, `Fastest delivery`) or explicit limiting constraints with safe alternatives. Atomic multi-item cart addition (`add_combo_to_cart_service` + `OperationRecord` idempotency) enforces single-restaurant cart rules and full pre-mutation guardrail checks.
- **AI Group Meal Planner (`group_planner.py`)**: Reuses the combo optimizer to generate single-restaurant group plans across multiple dietary/allergen profiles, enforcing account-level safety on the entire cart and conservative union allergen exclusions on shared items.
- **Personalized Food Memory (`memory_service.py`)**: Per-user `user_favorites` and `user_food_preferences` (migration `0006_food_memory_tables` with RLS), plus `preview_reorder` revalidation against live prices, `is_open`, diet, allergens, and budget.
- **Intelligent Alternatives & Contextual Recommendations (`alternatives.py`, `context_service.py`)**: Safe alternatives respecting cart lock and hard constraints; IST meal-slot + optional cached Open-Meteo weather (1.5s timeout, graceful fallback).
- **MCP Contract Preservation**: `/mcp` preserves the exact 8 mandatory tools untouched.

---

## 4. Assumptions Not Specified in the Competition Brief
1. **Single-restaurant cart**: A cart holds items from one restaurant at a time; adding a dish from a different restaurant requires clearing or rejecting with a clear message.
2. **Allergen taxonomy**: Validation relies on the dataset's 7 structured allergens (`gluten`, `tree_nut`, `peanut`, `soy`, `dairy`, `egg`, `shellfish`).
3. **Evaluation token TTL**: Ephemeral eval tokens default to 24 hours TTL unless configured otherwise.
4. **Delivery speed**: `25 km/h` average urban courier speed for Haversine ETA calculations.
