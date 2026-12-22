# Twiggy Genie

AI-powered food ordering platform for **India AI Open — Round 2 (AI Engineer: Build)**, accessible through its own conversational Next.js web application and a remote MCP server (`/mcp`).

> **Current Status:** Phase 5.1 (Deployed & Verified Live on Vercel + Render + Supabase).

- **Live Web App (Vercel)**: `https://twiggy-genie-jet-iota.vercel.app`
- **Live Backend API (Render)**: `https://twiggy-genie-api-kcsb.onrender.com`
- **Live Remote MCP Endpoint**: `https://twiggy-genie-api-kcsb.onrender.com/mcp`

---

## Implemented vs. Planned

| Area | Status | Notes |
| :--- | :--- | :--- |
| Dataset Audit (`scripts/audit_dataset.py`, `docs/DATASET_ANALYSIS.md`) | **Implemented & Verified** | 120 restaurants (`R001`–`R120`), 3,000 dishes (`D0001`–`D3000`), 40 intents audited. |
| PostgreSQL Schema, RLS & Seeding (`backend/alembic/`, `scripts/seed_dataset.py`) | **Implemented & Verified** | 4 Alembic migrations (`0001`–`0004`); 14 tables with RLS; 120 restaurants & 3,000 dishes seeded idempotently. |
| Auth, Profiles, CSRF & `/api/eval/token` (`backend/app/auth/`) | **Implemented & Verified** | Argon2id, HS256 JWT, HttpOnly + `X-CSRF-Token`, Bearer auth, same-origin proxy, isolated eval users. |
| Commerce Engine & Guardrails (`backend/app/commerce/`, `backend/app/guardrails/`) | **Implemented & Verified** | Discovery, menus, category inference, Haversine ETA, ranking, atomic carts, diet/allergen/budget/`is_open` guardrails. |
| Order Execution, Confirmations & Simulator (`backend/app/orders/`, `backend/app/simulator/`) | **Implemented & Verified** | `preview_order`, opaque confirmations, >₹2,000 browser-only auth, atomic `place_order`, `track_order` simulator, `cancel_order`. |
| Remote MCP Server & Client (`backend/app/mcp/`, `scripts/verify_mcp.py`) | **Implemented & Verified** | Official `mcp==1.30.0` stateless Streamable HTTP at `/mcp`, Bearer auth, 8 exact tools, `TwiggyMcpClient` for Phase 5. |
| Orange & White Verification UI (`frontend/`) | **Implemented & Verified** | Auth/profile/addresses, search, menu, cart, checkout preview, high-value auth, order history, tracking, and cancellation. |
| LangGraph Genie Agent & Streaming Chat UI (`backend/app/agent/`, `GenieChat.tsx`) | **Implemented & Verified** | `gemini-3.5-flash-lite` via `TwiggyMcpClient` (`/mcp`), SSE `POST /api/chat/stream`, trusted confirmation state machine, live cart & preview cards. |
| Automated Eval Suite (`evals/`) & Production Deployment | Planned (Phase 6+) | Deployment readiness documented in `docs/PHASE_5_REPORT.md`. |

---

## Quick Verification Commands
- **Backend + MCP + Agent Tests**: `cd backend; .venv\Scripts\python -m pytest -v`
- **Live MCP Protocol Verification**: `backend\.venv\Scripts\python scripts/verify_mcp.py --base-url http://127.0.0.1:8000`
- **Live 10-Scenario Gemini Verification**: `backend\.venv\Scripts\python scripts/verify_gemini_live.py`
- **Frontend Build**: `cd frontend; npm.cmd run typecheck; npm.cmd run build`
- **MCP Client Setup Guide**: See [`docs/MCP_SETUP.md`](docs/MCP_SETUP.md).
