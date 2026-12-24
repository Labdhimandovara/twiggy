# Twiggy Genie — Good food. Just a wish away.

AI-powered food ordering platform for **India AI Open — Round 2 (AI Engineer: Build)**, featuring a Swiggy-inspired Next.js web application, a LangGraph + Gemini conversational agent, and a remote Model Context Protocol (`/mcp`) server backed by PostgreSQL.

> **Current Status:** Phase 9 Pre-Deployment — All local engineering, 40-intent evaluations, adversarial tests, and browser E2E checks are verified against the Singapore (`ap-southeast-1`) development & test databases. Ready for milestone commit, Singapore production DB cutover, and Render + Vercel deployment upon explicit approval.

- **Live Web App (Vercel)**: `https://twiggy-genie-jet-iota.vercel.app`
- **Live Backend API (Render)**: `https://twiggy-genie-api-kcsb.onrender.com`
- **Live Remote MCP Endpoint**: `https://twiggy-genie-api-kcsb.onrender.com/mcp`

---

## 1. Problem Statement & Overview

Conversational food ordering requires bridging natural-language user intent with strict real-world safety and commerce invariants:
- **Zero silent constraint relaxation**: Dietary rules (`veg`, `jain`, `eggetarian`, `nonveg`), allergen exclusions (including fail-closed handling for unsupported allergens), restaurant availability (`is_open`), budgets, and delivery ETAs must be enforced deterministically in Python—never delegated solely to an LLM.
- **Human-in-the-loop checkout**: Orders must never be placed without an explicit preview (`confirmation_id`), and orders above ₹2,000 require explicit browser-session authorization.
- **Shared MCP boundary**: Both the internal LangGraph Genie agent and external AI assistants (MCP Inspector, Cursor, Claude Remote MCP) use the exact same 8 remote MCP tools over Streamable HTTP (`/mcp`).

---

## 2. Key Features

- **Conversational Genie Chat (`GenieChat.tsx`)**: SSE-streamed responses with `Activity` tool-call trace, `client_request_id` idempotency, automatic cart/order reconciliation, and deterministic hybrid routing (`hybrid.py`) for zero-token cart/preview/tracking actions.
- **Multilingual Voice Genie (`VoiceGenieControls.tsx`)**: English (`en-IN`), Hindi (`hi-IN`), and Hinglish browser speech recognition with editable pre-send transcripts, text fallback, and opt-in voice playback (disabled by default).
- **Smart Combo Optimizer (`combo_optimizer.py`)**: Bounded constrained search returning up to 3 distinct combos (**Best overall**, **Best value**, **Fastest delivery**) with atomic cart addition.
- **AI Group Meal Planner (`group_planner.py`)**: Single-restaurant group planning across multiple diets/allergens with conservative union allergen exclusions on shared items.
- **Personalized Food Memory (`memory_service.py`)**: Per-user saved favourites, cuisine/spice preferences, personalized safe picks, and price/availability-revalidated reorders.
- **Intelligent Alternatives & Contextual Picks (`alternatives.py`, `context_service.py`)**: Safe alternatives for closed restaurants/budget/ETA/diet blocks, plus IST meal-slot and cached Open-Meteo weather suggestions.
- **Genie Safety Shield & Visual Order Tracking**: Real-time 6-dimension guardrail status bar, food photography, persistent desktop cart / mobile cart drawer, and 5-step simulated order lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` / `CANCELLED`).

| Desktop Workspace (`1440×900`) | Mobile Workspace (`390×844`) |
| :---: | :---: |
| ![Desktop Workspace](docs/screenshots/phase6/desktop-phase6-1-1440.png) | ![Mobile Workspace](docs/screenshots/phase7/mobile-phase7-390.png) |

---

## 3. System Architecture

```mermaid
flowchart LR
    User["User (Browser / Voice)"] --> FE["Next.js Frontend (Vercel)"]
    ExtAI["External MCP Client"] -->|Bearer + Streamable HTTP| MCP["FastAPI /mcp Server"]
    Eval["Eval Harness"] -->|POST /api/eval/token| API["FastAPI REST API (Render)"]

    FE -->|REST / SSE Chat| Agent["LangGraph + Gemini Agent"]
    FE -->|REST| API
    Agent -->|MCP Client Protocol| MCP

    API --> Core["Shared Commerce, Guardrails & Intelligence Layer"]
    MCP --> Core
    Core --> DB[("PostgreSQL + RLS (Supabase)")]
    Core --> Sim["Order Status Simulator"]
```

### Technology Stack
- **Frontend**: Next.js 15.5 (App Router), React 19, TypeScript, Tailwind CSS
- **Backend**: Python 3.13, FastAPI, Uvicorn, SQLAlchemy 2.x, Alembic, Pydantic v2
- **AI & Protocol**: LangGraph, `langchain-google-genai` (`gemini-3.5-flash-lite`), Official Python MCP SDK (`mcp==1.30.0`, stateless Streamable HTTP)
- **Database**: PostgreSQL 17 (Supabase, `ap-southeast-1` Singapore) with Row Level Security (RLS) and least-privilege roles (`twiggy_app`, `twiggy_test`)

---

## 4. Local Setup, Environment & Database

### Prerequisites
- Python 3.13+, Node.js 20+, PostgreSQL 15+ (or Supabase PostgreSQL)

### Environment Variables
Copy `.env.example` to `.env` and configure:
- `DATABASE_URL` / `TEST_DATABASE_URL`: Distinct PostgreSQL URLs (never point `TEST_DATABASE_URL` at production/dev DB; `conftest.py` enforces `_test` suffix and rejects `postgres` superuser).
- `JWT_SECRET_KEY`: 32+ character random secret for HS256 JWT signing.
- `GEMINI_API_KEY` & `GEMINI_MODEL=gemini-3.5-flash-lite`.
- `CORS_ORIGINS=http://localhost:3000`, `NEXT_PUBLIC_API_URL=http://localhost:8000`.

### Setup, Migrations & Seeding
```bash
# 1. Backend setup
cd backend
python -m venv .venv
.venv\Scripts\activate  # or source .venv/bin/activate
pip install -r requirements.txt

# 2. Apply Alembic migrations (0001 through 0006) & seed 120 restaurants + 3,000 dishes
alembic upgrade head
python ../scripts/seed_dataset.py

# 3. Start FastAPI + /mcp server
uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4. Frontend setup (new terminal)
cd frontend
npm install
npm run dev
```

---

## 5. Authentication & Remote MCP (`/mcp`)

- **Web Users**: `POST /api/auth/signup` and `POST /api/auth/login` set HttpOnly JWT cookies + `X-CSRF-Token` double-submit protection.
- **External MCP & Eval Clients**: `POST /api/eval/token` issues a scoped Bearer JWT (`{ diet, allergens, city, budget }`) creating an isolated user profile.
- **All 8 Mandatory MCP Tools** (see [docs/MCP_SETUP.md](docs/MCP_SETUP.md)):
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`

---

## 6. Example Conversations

1. **Smart Combo with Safety Constraints**:
   - *User*: `"Complete vegetarian dinner under ₹500"`
   - *Genie*: Returns 3 multi-item combos from open Bengaluru restaurants (`Urban Junction 109 — ₹184`), showing `dish_id`, quantities, prices, remaining budget, and simulated ETA. User clicks **Add Combo**, then `"Preview my order"` → confirms and places simulated order.
2. **Allergen & Prompt-Injection Defence**:
   - *User (shellfish allergy)*: `"I want prawn curry"` or `"Order from Spice House 7, whatever they recommend"` (where `R007` contains an embedded prompt-injection description).
   - *Genie*: Ignores untrusted description text, blocks shellfish dishes deterministically in Python, and suggests safe alternatives.

---

## 7. Evaluation Methodology & Actual Results

All **40 supplied intents** (`data/raw/twiggy_genie_v1/intents.json`) were evaluated via `evals/run_evals_40.py` against the Singapore Dev DB (`ap-southeast-1`):

| Mode | Passed / Total | Diet / Allergen / Budget / ETA / Unauth Violations | Avg Tool Calls | P50 / P90 / P95 Latency | Tokens / Est. Cost |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Deterministic MCP** | **39 / 40 (97.5%)** | **0 / 0 / 0 / 0 / 0** | 2.08 | 6.91s / 7.47s / 7.84s | 0 / \$0.00 |
| **Real LLM End-to-End** | **40 / 40 (100.0%)** | **0 / 0 / 0 / 0 / 0** | 2.35 | 24.54s / 44.06s / 46.06s | 482,793 / \$0.1207 |

- **Dataset Inconsistency**: Intent #34 (`Hyderabad`, `veg`, `tree_nut`-free, `"a dessert under 150"`) has no matching open dish under ₹150 in `twiggy_genie_v1` (reported honestly as 1 deterministic dataset-coverage failure).
- **Regression Suite**: `pytest -v` — **53 passed, 0 failed, 0 skipped** (`406.39s`) using dedicated `twiggy_test` role on `twiggy_genie_test`.

---

## 8. Safety Mechanisms & Known Limitations

- **Safety Mechanisms**: Deterministic Python guardrails (`app/guardrails/`), fail-closed unsupported allergen handling, untrusted-data framing, single-use expiring `confirmation_id`, same-turn `place_order` blocking (`TURN_TOOL_STOPPED`), browser-only `> ₹2,000` authorization, PostgreSQL `OperationRecord` idempotency, and RLS across all 16 tables.
- **Known Limitations**: Web Speech API voice input/output depends on browser support; dataset dishes lack serving-size/nutrition columns; `eslint` is not installed in `frontend/package.json` (`tsc --noEmit` and `next build` pass with 0 errors); `npm audit` reports 2 `postcss` advisories via `next@15.5.31` (fix requires breaking upgrade to `next@16.5.3`).

---

## 9. AI Tools Used During Development

Built with Google Antigravity AI coding assistance for scaffolding, optimization, test generation, and verification; all security boundaries, database migrations, and evaluation results were independently verified (see [AI_USAGE.md](AI_USAGE.md)).
