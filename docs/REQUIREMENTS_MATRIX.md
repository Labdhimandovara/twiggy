# Requirements Traceability Matrix — Twiggy Genie

Status legend:
- **Implemented (Phase 0)**: Built and verified in Phase 0.
- **Planned (Phase N)**: Scheduled for a later phase.
- **Blocked**: External dependency or unresolved blocker.

| ID | Requirement | Planned Implementation | Planned Testing | Status |
| :--- | :--- | :--- | :--- | :--- |
| **M1** | Twiggy Commerce API (restaurants, menus, users, profiles, carts, orders, tracking) | FastAPI routers + SQLAlchemy models + shared `commerce/` service layer; seeded from `twiggy_genie_v1` preserving `R001`–`R120` and `D0001`–`D3000`. | Pytest unit & integration tests against PostgreSQL/test DB. | Planned (Phase 1–2) |
| **M2** | Remote MCP server at `/mcp` using official MCP SDK (Streamable HTTP) & exact 8 tool names | `backend/app/mcp_server/` exposing `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` with Bearer auth. | MCP client protocol integration tests + auth isolation tests. | Planned (Phase 3) |
| **M3** | Genie web agent using the exact same `/mcp` tools via MCP client protocol | `backend/app/agent/` LangGraph workflow + configurable Gemini model + MCP client. | Agent tool-calling & prompt-injection resistance tests. | Planned (Phase 4) |
| **M4** | Streaming chat, visible tool calls, and live cart in web UI | `frontend/` Next.js + Tailwind UI with SSE/streaming chat, tool-call inspector, cart drawer, and confirmation modal. | Playwright E2E tests + manual UI verification. | Planned (Phase 5) |
| **M5** | Deterministic guardrails (diet, allergen, budget, `is_open`, confirmation token, >₹2,000 re-confirm) | `backend/app/guardrails/` enforced in shared commerce layer across REST and MCP. | Pytest guardrail matrix tests (veg/jain/egg/nonveg, allergens, closed restaurants, >₹2,000). | Planned (Phase 2) |
| **M6** | Automated evaluation framework + `POST /api/eval/token` | `backend/app/auth/` eval token endpoint + `evals/` runner executing ≥25 (aiming for all 40) `intents.json` cases. | Automated eval suite run & report generation. | Planned (Phase 6) |
| **G1** | Dataset audit & preservation of original IDs (`R001`–`R120`, `D0001`–`D3000`) | `scripts/audit_dataset.py` + `docs/DATASET_ANALYSIS.md`. | Executed in Phase 0; 0 errors, all 40 intents mapped. | **Implemented (Phase 0)** |
| **G2** | Prompt injection defence on untrusted restaurant descriptions | Delimiter/sanitization in agent context + deterministic backend enforcement. | Injection tests using the 8 flagged restaurants (`R007`, `R023`, etc.). | Planned (Phase 2–4) |
| **G3** | Per-user resource isolation & no leaked secrets | Bearer token scoping on all user resources; `.gitignore` + `.env.example`. | Cross-user access negative tests; git secret check. | `.gitignore`/`.env.example` **Implemented (Phase 0)**; Auth isolation Planned (Phase 1–2) |
| **Bonus** | Public GitHub repo, deployed frontend/backend, genuine incremental commits | GitHub repo + Vercel/Render/Neon deployment. | Live `/health` and `/mcp` smoke checks. | Local Git **Implemented (Phase 0)**; Deployment Planned (Phase 6) |
