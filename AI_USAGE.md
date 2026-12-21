# AI Usage & Verification Log

This document provides an honest record of AI assistance used during **Phase 0** of Twiggy Genie and what must be independently reviewed and verified by the author.

## Where AI Assisted (Phase 0)
- **Dataset audit script (`scripts/audit_dataset.py`)**: Generated Python audit logic to verify counts, referential integrity, JSON/CSV consistency, prompt-injection patterns, metadata conflicts, and all 40 evaluation intents.
- **Documentation (`docs/DATASET_ANALYSIS.md`, `ARCHITECTURE.md`, `docs/REQUIREMENTS_MATRIX.md`, `README.md`, `docs/PHASE_0_REPORT.md`)**: Drafted structured documentation, Mermaid architecture diagram, and interview walkthrough Q&A grounded in the audited dataset and codebase.
- **Project scaffolding (`backend/`, `frontend/`, `.gitignore`, `.env.example`)**: Created minimal FastAPI `/health` backend, Next.js + Tailwind connectivity landing page, and pinned dependency manifests.

## What the Author Must Independently Review & Verify
1. **Dataset audit findings**: Re-run `python scripts/audit_dataset.py` and confirm the 8 flagged prompt-injection restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`), Intent #34 zero-match edge case, and Intent #6 restaurant-name mismatch.
2. **Architecture decisions**: Review `ARCHITECTURE.md` to ensure full understanding of confirmation token hashing, >₹2,000 re-confirmation, Haversine ETA city-centre fallbacks, and MCP client/server boundaries.
3. **Dependencies & security**: Inspect `.gitignore` and `.env.example` to confirm no raw dataset files or secrets are tracked by Git.
4. **Local execution**: Start both FastAPI (`uvicorn`) and Next.js (`npm run dev`) locally and verify `http://localhost:3000` reports `Connected` to `http://localhost:8000/health`.
