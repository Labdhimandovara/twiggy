# Twiggy Genie Evaluation Harness

This directory contains reproducible evaluation scripts for Twiggy Genie covering:
1. **Deterministic MCP Contract Evaluation (`--mode deterministic`)**:
   - Provisions fresh isolated users via `POST /api/eval/token`.
   - Connects over official Streamable HTTP `/mcp` via `TwiggyMcpClient`.
   - Verifies all 8 mandatory MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).
   - Evaluates dietary, allergen (including unsupported `fish` fail-closed), budget, ETA, closed-restaurant, confirmation token, and >₹2,000 high-value guardrails against real Supabase dataset records.
2. **Live Gemini Subset Evaluation (`--mode live-gemini`)**:
   - Runs representative natural-language scenarios through `/api/chat/stream` -> LangGraph -> `/mcp` and reports pass/fail, latency, and token metrics.

## Usage

From `backend/` virtual environment:

```powershell
cd c:\Users\91958\Desktop\twiggy-genie
backend\.venv\Scripts\python evals\run_evals.py --mode deterministic
```
