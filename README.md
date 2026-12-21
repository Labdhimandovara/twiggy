# Twiggy Genie

AI-powered food ordering platform for **India AI Open — Round 2 (AI Engineer: Build)**, accessible through its own conversational Next.js web application and a remote MCP server (`/mcp`).

> **Current Status:** Phase 0 (Dataset Intelligence & Project Foundation).

---

## Implemented vs. Planned

| Area | Status | Notes |
| :--- | :--- | :--- |
| Dataset Audit (`scripts/audit_dataset.py`, `docs/DATASET_ANALYSIS.md`) | **Implemented & Verified** | 120 restaurants (`R001`–`R120`), 3,000 dishes (`D0001`–`D3000`), 40 intents audited; 8 prompt injections and edge cases documented. |
| Architecture & Safety Design (`ARCHITECTURE.md`, `docs/REQUIREMENTS_MATRIX.md`) | **Implemented** | Covers DB schema, per-user isolation, confirmation tokens, >₹2,000 re-confirm, Haversine ETA, and injection defence. |
| Backend Foundation (`backend/app/main.py`) | **Implemented & Tested** | FastAPI app with `GET /health` and CORS; Pytest health test. |
| Frontend Foundation (`frontend/src/app/page.tsx`) | **Implemented & Tested** | Next.js + TypeScript + Tailwind landing page displaying live backend `/health` connectivity. |
| Auth, Profiles & `/api/eval/token` | Planned (Phase 1–2) | Not yet implemented. |
| PostgreSQL Schema, Seeding & Commerce Services | Planned (Phase 1–2) | Not yet implemented. |
| Deterministic Guardrails & Order Simulator | Planned (Phase 2) | Not yet implemented. |
| Remote MCP Server (`/mcp`, 8 tools) | Planned (Phase 3) | Not yet implemented. |
| LangGraph Genie Agent (Gemini + MCP Client) | Planned (Phase 4) | Not yet implemented. |
| Streaming Chat UI, Tool Calls & Live Cart | Planned (Phase 5) | Not yet implemented. |
| Automated Eval Suite (`evals/`) & Deployment | Planned (Phase 6) | Not yet implemented. |

---

## Local Setup

### 1. Environment Variables
Copy `.env.example` to `.env` (and `frontend/.env.local` if needed):
```bash
cp .env.example .env
```

### 2. Local Dataset Setup
See [`data/README.md`](data/README.md) for extracting `twiggy_genie_v1.zip` into `data/raw/twiggy_genie_v1/` and running:
```bash
python scripts/audit_dataset.py
```

### 3. Backend (FastAPI)
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Run backend tests:
```bash
cd backend
pytest
```

### 4. Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000` to view the landing page and verify backend `/health` connectivity.
