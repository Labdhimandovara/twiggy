# Twiggy Genie — Persistent Engineering & Workflow Rules (`AGENTS.md`)

These rules govern every phase of development for **Twiggy Genie** (India AI Open, Round 2).

## Mandatory Phase Workflow
For every subsequent phase:
1. Read existing architecture (`ARCHITECTURE.md`), requirements (`docs/REQUIREMENTS_MATRIX.md`), implementation reports (`docs/PHASE_*_REPORT.md`), and repository instructions (`README.md`, `AGENTS.md`).
2. Inspect the current implementation before modifying code.
3. Reuse configured Supabase and GitHub integrations independently.
4. Execute routine development, testing, and database operations independently.
5. Install compatible dependencies when required.
6. Manage database migrations (Alembic as single source of truth) and seeding directly.
7. Implement only the approved phase.
8. Avoid unnecessary dependencies and overengineering.
9. Run unit, integration, security, and regression tests.
10. Investigate and fix actual failures without weakening assertions.
11. Verify frontend builds (`tsc --noEmit`, `next build`, `npm audit`) and backend functionality.
12. Update project documentation (`README.md`, `ARCHITECTURE.md`, `AI_USAGE.md`, `docs/REQUIREMENTS_MATRIX.md`, `docs/PHASE_*_REPORT.md`).
13. Check for secrets and unintended changes (`git status`, secret scan).
14. Inspect Git status and recommend meaningful milestone commits.
15. **Keep all changes local until explicit Git commit and push approval. Never automatically commit, push, or deploy.**
16. Produce a detailed implementation report and technical walkthrough.
17. Stop and wait for user approval before beginning the next phase.
18. Ask the user only when genuine blockers or sensitive decisions require intervention.

## Deployment & Infrastructure Plan
- Initial deployment is planned **after Phase 5** (subject to compatibility and explicit user approval).
- **Vercel** will host the Next.js frontend.
- **Render or Railway** will host FastAPI, MCP, and the LangGraph agent.
- **Supabase** will continue to provide persistent PostgreSQL storage.
- Never modify infrastructure-level database permissions without approval.
- Preserve all existing authentication, RLS, CSRF, CORS, and test isolation protections.

## Explicit Approval Gates
Always ask for explicit user approval before:
- Creating Git commits (`git commit`).
- Pushing changes to GitHub (`git push`).
- Deploying to production or purchasing/upgrading paid plans.
- Deleting infrastructure or non-test data.
- Changing public access permissions or infrastructure-level DB permissions.
- Exposing sensitive credentials.
- Making irreversible architectural changes.
- Performing actions outside the approved project scope.

## GitHub Milestone Commit Protocol
Whenever a meaningful milestone is ready:
1. Provide: proposed commit message, summary of changes, files included, actual test results, security verification, current Git status, and reason this is an appropriate milestone to commit.
2. Ask: `"Phase X is verified and ready for a milestone commit. Would you like me to commit these changes?"`
3. Wait for explicit approval before committing, and ask separately before pushing to GitHub.
4. Never fabricate commit timestamps/history, squash/amend/rewrite existing commits without approval, or force-push.

## Engineering Quality & Safety Standards
- Keep business logic separate from API, MCP, and frontend layers; avoid duplicating logic.
- Preserve exact competition API contracts (`/api/eval/token`, `/mcp`, and the 8 exact MCP tool names).
- Never weaken deterministic safety guardrails (diet, allergen, `is_open`, budget, confirmation tokens, >₹2,000 re-confirm) for convenience.
- Never hardcode or manipulate evaluation results.
- Never claim a feature works or tests pass without actual verification.
- Never expose credentials in reports, logs, screenshots, GitHub, or frontend code.
- Never silently substitute PostgreSQL with SQLite.

## Incremental Verification & Execution Efficiency
- **Incremental verification**: Inspect `git diff` and identify affected components before testing. Run targeted tests relevant to modified code during implementation; run the full regression suite and production build once at the final phase completion checkpoint. If final verification fails, fix the affected component and run targeted tests before repeating the final check.
- **Avoid redundant operations**:
  - Do not reinstall dependencies unless dependency files change or installation is broken.
  - Do not rerun dataset audits unless dataset-related files change or integrity verification is required.
  - Do not reseed the database repeatedly when existing data is already verified.
  - Do not rerun migrations unnecessarily when the database is already at the latest revision.
  - Do not repeatedly restart healthy development servers.
  - Do not rebuild the entire frontend after backend-only changes.
  - Do not repeatedly redeploy production for intermediate local changes.
- **Execution efficiency**:
  - Reuse verified results when relevant code, dependencies, and environment remain unchanged.
  - Maintain a concise verification ledger (test, result, diff scope).
  - Parallelize independent checks where safe; avoid re-reading entire previous reports when a summary suffices; do not regenerate unchanged documentation; investigate actual failures rather than repeating failing commands.
  - Never skip necessary security or final regression testing merely to save time.
