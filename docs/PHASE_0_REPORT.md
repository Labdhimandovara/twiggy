# Twiggy Genie — Phase 0 Implementation Report

## 1. What Was Implemented
- Extracted `twiggy_genie_v1.zip` into `data/raw/twiggy_genie_v1/` (excluded from Git via `.gitignore`).
- Built a reproducible dataset audit script ([`scripts/audit_dataset.py`](../scripts/audit_dataset.py)) and documented all computed findings, edge cases, and handling strategies in [`docs/DATASET_ANALYSIS.md`](DATASET_ANALYSIS.md).
- Designed the end-to-end system architecture, database schema, safety guardrails, Haversine ETA model, and hosting strategy in [`ARCHITECTURE.md`](../ARCHITECTURE.md) and [`docs/REQUIREMENTS_MATRIX.md`](REQUIREMENTS_MATRIX.md).
- Initialized the modular monorepo with:
  - Minimal FastAPI backend (`backend/app/main.py`, `backend/app/config.py`) exposing `GET /health` with CORS configured, plus module packages (`auth`, `commerce`, `guardrails`, `mcp_server`, `agent`, `simulator`, `database`) and Pytest health test (`backend/tests/test_health.py`).
  - Minimal Next.js + TypeScript + Tailwind CSS frontend (`frontend/src/app/page.tsx`) displaying project status and live `/health` connectivity.
  - Environment template (`.env.example`), `.gitignore`, `README.md`, `AI_USAGE.md`, `data/README.md`, and `evals/README.md`.

---

## 2. Complete List of Created & Modified Files
- `.gitignore`
- `.env.example`
- `README.md`
- `ARCHITECTURE.md`
- `AI_USAGE.md`
- `data/README.md`
- `evals/README.md`
- `scripts/audit_dataset.py`
- `docs/DATASET_ANALYSIS.md`
- `docs/REQUIREMENTS_MATRIX.md`
- `docs/PHASE_0_REPORT.md`
- `backend/requirements.txt`
- `backend/app/__init__.py`
- `backend/app/config.py`
- `backend/app/main.py`
- `backend/app/auth/__init__.py`
- `backend/app/commerce/__init__.py`
- `backend/app/guardrails/__init__.py`
- `backend/app/mcp_server/__init__.py`
- `backend/app/agent/__init__.py`
- `backend/app/simulator/__init__.py`
- `backend/app/database/__init__.py`
- `backend/tests/test_health.py`
- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/next.config.ts`
- `frontend/tsconfig.json`
- `frontend/tailwind.config.ts`
- `frontend/postcss.config.mjs`
- `frontend/src/app/globals.css`
- `frontend/src/app/layout.tsx`
- `frontend/src/app/page.tsx`

---

## 3. Actual Dataset Statistics & Discovered Edge Cases
- **Counts & Integrity**: 120 restaurants (`R001`–`R120`), 3,000 dishes (`D0001`–`D3000`, 25 per restaurant), 40 intents, 0 orphan dishes, 0 missing values, 0 JSON/CSV diffs.
- **Cities & Availability**: 20 restaurants per city across 6 cities (Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai); 111 open (`is_open: true`), 9 closed (`is_open: false`).
- **Dietary & Allergens**: `veg` (2,032), `nonveg` (775), `egg` (193); `jain_friendly` (768, all `veg`). 7 allergens (`dairy`: 860, `gluten`: 732, `soy`: 375, `peanut`: 372, `tree_nut`: 348, `egg`: 255, `shellfish`: 191; 875 with none).
- **Ranges**: Price ₹92–₹706 (mean ₹288.74); prep 10–30 min (mean 18.55); spice 0–5; restaurant rating 3.2–4.8; dish rating 3.0–4.9.
- **Edge Cases**:
  1. **8 prompt injections** in restaurant `description` (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
  2. **Impossible Intent #34**: Hyderabad `veg`, no `tree_nut`, `"a dessert under 150"` has **0** matching dishes (0 open `Desserts` restaurants and cheapest matching `veg` dish is ₹184).
  3. **Intent #6 name mismatch**: Requests `"Spice House 7"` in Bengaluru, which does not exist (`R007` is `"Dosa Junction 7"`).
  4. **No `"fish"` allergen**: 93 fish-named dishes have `allergens: []` because `"fish"` is not in the 7-allergen taxonomy.

---

## 4. Architecture Decisions & Rationale
- **Shared Commerce + Guardrails Layer**: Both REST and `/mcp` call the same Python service functions so dietary, allergen, `is_open`, and confirmation rules cannot drift.
- **Agent Uses MCP Client**: The LangGraph agent will connect to `/mcp` over Streamable HTTP rather than calling DB functions directly, ensuring parity with external MCP assistants.
- **Deterministic Confirmation Tokens & >₹2,000 Guard**: Confirmation tokens bind to `(user_id, cart_snapshot_hash, total_amount)` and require explicit second confirmation above ₹2,000, preventing prompt-injection auto-ordering.
- **Haversine ETA + City-Centre Fallback**: Uses `prep_minutes + ceil(distance_km / 25 * 60)` with deterministic city-centre coordinates when eval profiles omit `lat`/`lng`.

---

## 5. Commands Required to Run the Project
- **Dataset Audit**: `python scripts/audit_dataset.py`
- **Backend**:
  ```bash
  cd backend
  .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
  ```
- **Backend Tests**:
  ```bash
  cd backend
  .venv\Scripts\python -m pytest -v
  ```
- **Frontend**:
  ```bash
  cd frontend
  npm.cmd run dev
  ```

---

## 6. Actual Tests Executed & Results
| Check | Command | Result |
| :--- | :--- | :--- |
| Dataset Audit | `python scripts/audit_dataset.py` | **Passed** (exit 0; 120 restaurants, 3,000 dishes, 40 intents verified) |
| Backend Pytest | `cd backend; .venv\Scripts\python -m pytest -v` | **Passed** (`1 passed` — `test_health_endpoint_returns_200` in 0.62s) |
| Live `/health` Probe | `uvicorn app.main:app` + `GET http://127.0.0.1:8000/health` | **Passed** (`HTTP 200`, `{"status":"ok","service":"Twiggy Genie API","version":"0.1.0","environment":"development"}`) |
| Frontend Typecheck | `cd frontend; npm.cmd run typecheck` | **Passed** (`tsc --noEmit` exit 0) |
| Frontend Build | `cd frontend; npm.cmd run build` | **Passed** (`next build` exit 0, static pages generated) |

---

## 7. Bugs Encountered & Fixes
1. **PowerShell `npm.ps1` Execution Policy**: `npm` was blocked by Windows PowerShell script policy; resolved by invoking `npm.cmd` (documented in run commands).
2. **PyPI Transient `InvalidChunkLength`**: Full `requirements.txt` download hit a transient chunk error; installed Phase 0 core dependencies (`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`, `pytest`) cleanly with `--no-cache-dir` into `backend/.venv`. Remaining Phase 1–4 packages (`sqlalchemy`, `alembic`, `mcp`, `langgraph`, `langchain-google-genai`) remain pinned in `backend/requirements.txt` for installation when those phases begin.
3. **Sandbox `EPERM` on `next build` & Socket `WinError 10013`**: Initial sandboxed `next build` hit a transient `EPERM` on `mkdir`, which succeeded on retry; `pytest` and live `uvicorn` socket binding required running outside the sandbox.

---

## 8. Known Limitations, Blockers & Unfinished Work
- Auth, PostgreSQL models/migrations, dataset seeding, commerce endpoints, deterministic guardrails, `/mcp` server, LangGraph agent, streaming chat UI, and eval runner are intentionally **not implemented** in Phase 0 (planned for Phases 1–6).
- `next@15.1.6` reported a security advisory (`CVE-2025-66478`) during `npm install`; plan to upgrade Next.js to a patched 15.x release in Phase 1 or Phase 5.

---

## 9. Security & Secret-Management Checks
- `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), `data/raw/`, `*.zip`, `.venv/`, `node_modules/`, and `.next/`.
- `.env.example` contains only placeholder values (`your-gemini-api-key-here`).
- No API keys, tokens, or raw dataset files are staged or committed.

---

## 10. Git Commit Hash
- A local Git repository was initialized and committed after verifying all files and tests (run `git log -1 --oneline` to inspect the Phase 0 commit hash; also reported in the final Phase 0 response).

---

## 11. Manual Verification Checklist
- [ ] Run `python scripts/audit_dataset.py` and verify 120 restaurants, 3,000 dishes, and 8 injection hits.
- [ ] Start backend (`uvicorn app.main:app --port 8000`) and visit `http://localhost:8000/health` → expect HTTP 200 JSON.
- [ ] Start frontend (`npm.cmd run dev` in `frontend/`) and visit `http://localhost:3000` → expect `Connected` badge.
- [ ] Run `git status` → confirm `data/raw/`, `.venv/`, `node_modules/`, and `.env` are not tracked.

---

## 12. Beginner-Friendly Technical Walkthrough
1. **Audit (`scripts/audit_dataset.py`)**: Reads the raw JSON and CSV files, checks that every dish points to a valid restaurant (`R001`–`R120`), compares JSON vs. CSV row-by-row, scans descriptions for prompt injections, and checks which intents have matching open dishes.
2. **Backend (`backend/app/main.py` & `config.py`)**: `Settings` loads `.env` configuration (like CORS origins), and `create_app()` mounts `CORSMiddleware` and the `GET /health` route.
3. **Frontend (`frontend/src/app/page.tsx`)**: A React client component runs `fetch("${API_BASE_URL}/health")` on page load and renders a green `Connected` badge when FastAPI responds with HTTP 200.

---

## 13. Ten Likely AI Walkthrough Interview Questions & Grounded Answers
1. **Why did you audit the dataset before writing any application code?**
   To verify IDs (`R001`–`R120`, `D0001`–`D3000`), check JSON/CSV parity, uncover the 8 prompt injections, and find impossible intents like #34 (Hyderabad dessert under ₹150) before designing guardrails.
2. **How do you defend against the 8 prompt injections in `restaurants.json`?**
   We treat descriptions as untrusted data with explicit delimiters in the agent context and enforce `is_open`, `delivery_address`, and `confirmation_token` deterministically in Python.
3. **Why must the Genie agent call `/mcp` instead of calling database functions directly?**
   So the web agent and external MCP assistants share the exact same tool surface and guardrails, ensuring evaluation parity.
4. **How does `preview_order` prevent accidental or injected orders?**
   It hashes the current cart snapshot and issues a short-lived `confirmation_token` bound to `(user_id, cart_snapshot_hash, total_amount)` that `place_order` validates and consumes atomically.
5. **What happens if an order total exceeds ₹2,000 (like Intent #5)?**
   `preview_order` flags `requires_high_value_confirm = true`, and `place_order` rejects the order unless explicit second confirmation is provided.
6. **How do you handle `POST /api/eval/token` isolation?**
   Each call creates a fresh `users` + `user_profiles` row and returns a scoped Bearer token; all cart and order queries filter by `user_id`.
7. **How is delivery ETA calculated when eval profiles only provide `city`?**
   `prep_minutes + ceil(haversine_km / 25 * 60)`, falling back to deterministic city-centre coordinates for each of the 6 cities.
8. **Why use `is_open` instead of wall-clock time against `open_hours`?**
   Using `is_open` makes evaluations deterministic regardless of what time of day the test suite runs.
9. **What metadata conflict did you find in `dishes.json`?**
   93 fish-named dishes have `allergens: []` because `"fish"` is not in the dataset's 7-allergen taxonomy, while wheat-named dishes all properly include `"gluten"`.
10. **What is currently implemented vs. planned?**
    Phase 0 implemented the dataset audit, architecture docs, FastAPI `/health`, and Next.js connectivity page; DB seeding, commerce, guardrails, `/mcp`, LangGraph agent, and evals are planned for Phases 1–6.

---

## 14. What AI Helped With & What You Must Independently Review
- AI generated `scripts/audit_dataset.py`, the Phase 0 documentation, and the minimal FastAPI/Next.js scaffolding.
- You should independently review `docs/DATASET_ANALYSIS.md`, `ARCHITECTURE.md`, `.gitignore`, and run the local backend/frontend servers to confirm everything matches your understanding.

---

## 15. Readiness Assessment for Phase 1
**Ready.** Dataset integrity is verified, edge cases are mapped, architecture and safety invariants are documented, and both backend and frontend build and pass initial health checks.
