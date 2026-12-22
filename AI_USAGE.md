# AI Usage & Verification Log

This document provides an honest record of AI assistance used in **Twiggy Genie** and what must be independently reviewed and verified by the author.

## Where AI Assisted
- **Phase 0–3**: Dataset audit (`scripts/audit_dataset.py`), PostgreSQL schema & Alembic migrations (`0001`–`0003`), idempotent seeder, Argon2id/JWT/CSRF auth & `/api/eval/token`, deterministic guardrails, shared commerce/order/simulator services, orange-and-white verification UI, and 32 backend tests.
- **Phase 4**: Remote `/mcp` server (`mcp==1.30.0` stateless Streamable HTTP), `McpBearerAuthMiddleware`, `ContextVar` per-request user isolation, 8 exact MCP tools with `ToolAnnotations`, `TwiggyMcpClient` (`backend/app/mcp/client.py`), `scripts/verify_mcp.py`, `docs/MCP_SETUP.md`, and 4 new MCP protocol/security test suites (36 total tests).
- **Phase 5**: LangGraph + `gemini-3.5-flash-lite` agent (`backend/app/agent/`), Alembic migration `0004_agent_conversations` (`agent_conversations`, `agent_messages` with RLS), trusted confirmation state machine, SSE streaming (`POST /api/chat/stream` + Next.js streaming proxy), `GenieChat` frontend component, 4 deterministic mock agent tests (`test_phase5_agent_mock.py`), 10-scenario live Gemini verification (`scripts/verify_gemini_live.py`), and browser E2E verification.
- **Phase 5.1**: Repository & secret scan, Supabase RLS/data verification, before/after performance benchmarking (`scripts/benchmark_phase5_1.py`), LLM context compaction & tool-schema caching, verified `gemini-3.5-flash-lite` cost telemetry, `POST /api/chat/stream` rate limiting, Render vs. Railway hosting evaluation, and deployment configs (`render.yaml`, `backend/runtime.txt`, `frontend/vercel.json`).

## What the Author Must Independently Review & Verify
1. **MCP & Agent trust boundaries**: Review `backend/app/mcp/auth.py`, `backend/app/agent/confirmation.py`, and `policies.py` to confirm Bearer token scoping, zero token logging, same-turn `place_order` blocking, and the browser-only `> ₹2,000` authorization trust boundary.
2. **External MCP clients**: Optionally test connecting MCP Inspector or Cursor locally using `docs/MCP_SETUP.md`.
3. **Deployment & Git**: Review `.env` secrets, deployment readiness checklist in `docs/PHASE_5_REPORT.md`, and `git status` before approving any milestone commit or deployment.
