# Twiggy Genie — Git ZIP Content Audit

**Source reviewed:** `twiggy-genie-main.zip` (GitHub source archive supplied in this chat)  
**Scope:** file inventory, key configuration/docs, dataset counts, Python syntax compilation.  
**Important:** This is a static ZIP review. I did not connect to Neon/Vercel, run the full pytest suite, install npm packages, or verify live login/demo credentials.

## Result

The ZIP contains the main application source, frontend, backend, AI agent, MCP server, datasets, deployment files, docs, and tests. It is a substantial project archive, not an empty or partial skeleton.

- 228 archive entries (including the root folder).
- Dataset JSON: 120 restaurants, 3,000 dishes, 40 intents.
- Python `compileall`: passed (syntax compilation only).
- Present: `frontend/`, `backend/`, `ai_agent/`, `mcp_server/`, `api/`, `data/`, `docs/`, `evals/`, `scripts/`, `tests/`, `twiggy_genie_v1/`.
- Present: Vercel config, Render blueprint, Dockerfile, SQL migrations, demo seed script, auth/chat persistence tests, and AI regression tests.

## Content gaps / fixes recommended

1. **Production database documentation is missing/outdated.** `backend/config.py` explicitly requires PostgreSQL when `APP_ENV=production`, but the README and root `ARCHITECTURE.md` mainly describe SQLite and do not document the production Neon PostgreSQL setup. Add production DB setup, SSL/pooled-vs-unpooled connection guidance, migration order, backup/restore, and deployment environment variables.
2. **Deployment documentation is incomplete.** `vercel.json` and `api/index.py` are present, but README deployment instructions are mainly Render/Docker-oriented. Add exact Vercel root-directory/build/output/function settings, rewrites, required env vars, and smoke-test URLs. Explain whether Render is an alternative or the intended backend.
3. **Environment-variable docs are inconsistent.** `backend/.env.example` currently defaults to `gemini-3-flash-preview` and `qwen/qwen3.8-27b`; README lists different model defaults. Update README from the actual config and explain which provider/model has been tested.
4. **Shared demo account setup is not documented clearly in the main README.** The seed script and configuration are present, but add safe setup steps, explain that the demo account must be seeded in the intended database, and document that demo data is shared between visitors. Never publish a real production password in README.
5. **Evaluation evidence needs a reproducible current run.** `evals/run_evals.py` and evaluation docs are present. Add the exact command, environment, date, output artifact, and clearly distinguish deterministic tests from live-LLM results. Do not claim a test count unless it matches a fresh run.
6. **Repository ZIP limitations (normal for a GitHub ZIP):** it does not contain `.git` history/branches, real `.env` secrets, installed `node_modules`, Python virtual environment, generated frontend `dist`, or a live Neon database backup. These are normally excluded and should not be added to a public repository. Clone the repository to get Git history; configure secrets in deployment settings; use a separate protected DB backup.

## Files present that should be retained

- `README.md`, `ARCHITECTURE.md`, `docs/`
- `backend/`, `ai_agent/`, `mcp_server/`, `api/`
- `frontend/`
- `data/` and `twiggy_genie_v1/`
- `backend/migrations/`
- `evals/`, `tests/`, `scripts/`
- `vercel.json`, `render.yaml`, `Dockerfile`, dependency manifests

## Verification still required before calling it release-ready

- Run the complete backend test suite from a clean environment.
- Run `npm ci` and `npm run build` in `frontend/`.
- Verify production environment variables without printing secret values.
- Confirm production Neon migration versions and database backup.
- Verify deployed `/api/health`, login/demo availability, chat SSE, REST ordering flow, and `/mcp` with a test account.
- Confirm the deployed Vercel commit matches the reviewed Git commit.

**Bottom line:** I did not find the core application folders missing from this ZIP. The biggest missing content is documentation and release verification for the actual Neon + Vercel + demo-account setup. The ZIP is not a full machine backup and should not contain secrets or database credentials.
