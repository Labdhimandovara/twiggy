# Requirements Traceability Matrix — Twiggy Genie

Status legend:
- **Implemented (Phase N)**: Built and verified in Phase N.
- **Planned (Phase N)**: Scheduled for a later phase.

| ID | Requirement | Implementation / Planned Location | Testing | Status |
| :--- | :--- | :--- | :--- | :--- |
| **M1** | Commerce API, PostgreSQL schema, RLS, seeding, auth, profiles, carts, orders, simulator | `backend/app/database/`, `auth/`, `commerce/`, `guardrails/`, `orders/`, `simulator/` | `test_phase1_*`, `test_phase2_*`, `test_phase3_*`, `test_security_hardening.py` | **Implemented (Phase 1–3)** |
| **M2** | Remote MCP server at `/mcp` using official MCP SDK (Streamable HTTP) & exact 8 tool names | `backend/app/mcp/` (`server.py`, `auth.py`, `tools.py`, `context.py`, `errors.py`, `client.py`) | `test_phase4_mcp.py` + `scripts/verify_mcp.py` | **Implemented (Phase 4)** |
| **M3** | Genie web agent using the exact same `/mcp` tools via MCP client protocol | `backend/app/agent/` (LangGraph + `gemini-3.5-flash-lite`) via `TwiggyMcpClient` -> `/mcp` | `test_phase5_agent_mock.py` + `scripts/verify_gemini_live.py` (10/10) | **Implemented (Phase 5)** |
| **M4** | Streaming chat, visible tool calls, and live cart in web UI | `POST /api/chat/stream` (SSE), Next.js streaming proxy, `frontend/src/components/GenieChat.tsx` | `test_phase5_agent_mock.py` + Browser E2E (desktop & 390×844 mobile) | **Implemented (Phase 5)** |
| **M5** | Deterministic guardrails (diet, allergen, budget, `is_open`, confirmation token, >₹2,000 re-confirm) | `backend/app/guardrails/`, `backend/app/orders/confirmation.py` | `test_phase2_*`, `test_phase3_*`, `test_phase4_mcp.py` | **Implemented (Phase 2–4)** |
| **M6** | Automated evaluation framework + `POST /api/eval/token` | `POST /api/eval/token` (Phase 1, verified with `/mcp` in Phase 4); `evals/` runner (Phase 6) | `test_phase4_mcp.py`, `scripts/verify_mcp.py` | `/api/eval/token` **Implemented (Phase 1 & 4)**; Eval Runner Planned (Phase 6) |
| **G1** | Dataset audit & preservation of original IDs (`R001`–`R120`, `D0001`–`D3000`) | `scripts/audit_dataset.py`, `docs/DATASET_ANALYSIS.md`, `scripts/seed_dataset.py` | Verified in Phase 0–4 | **Implemented (Phase 0–4)** |
| **G2** | Prompt injection defence on untrusted restaurant descriptions | `description` excluded from REST & MCP responses; deterministic backend guardrails | `test_phase2_*`, `test_phase4_mcp.py` | **Implemented (Phase 2–4)** |
| **G3** | Per-user resource isolation & no leaked secrets | Bearer/cookie+CSRF JWT scoping, ContextVar isolation in `/mcp`, RLS, `.gitignore` | Cross-user REST & MCP isolation tests | **Implemented (Phase 1–4)** |
| **Bonus** | Public GitHub repo, deployed frontend/backend, genuine incremental commits | GitHub `origin` (`Labdhimandovara/twiggy`); `render.yaml`, `backend/runtime.txt`, `frontend/vercel.json` | Secret scan, `npm audit`, `pip check`, `benchmark_phase5_1.py` | **Deploy Configs Ready (Phase 5.1)**; Deploy Pending User Approval |
