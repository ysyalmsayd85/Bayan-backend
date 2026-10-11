# Operations — Local development

> **Verified against:** `800f0f2`, 2026-10-10. Merges FE `docs/SETUP.md` +
> `RUN_BACKEND_LOCALLY.md` + BE `docs/SETUP.md` (identical staleness fixed in §4).

## 1. Layout (actual — the old docs are wrong here)

```
<root>/Bayan-frontend-main/Bayan-frontend-main/   # FE root (package.json, .env.example)
<root>/Bayan-backend-main/Bayan-backend-main/     # BE root (compose, pyproject.toml)
```

Old docs' `backend/…`, `frontend/…`, `../backend/…` sibling paths do not exist.

## 2. Bring-up (three terminals)

```bash
# 1. infra (from BE root): PG15 :5432 + Redis 7 :6379
cp .env.example .env   # set BOT_TOKEN, ADMIN_ID, DATABASE_URL, JWT_SECRET_KEY(≥32B), GROQ_API_KEY, AUDIT_HMAC_KEY
docker compose up -d postgres redis
# 2. backend: alembic upgrade head; uv run pytest … (AGENTS.md); python -m entrypoints.api_main  # :8000
# 3. frontend (from FE root): cp .env.example .env.local  # NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
pnpm install && pnpm dev                                  # :3000
```

BE canonical runner is `uv` (`AGENTS.md`); FE package manager is `pnpm`.
`start_server.py` / `create_all_tables.py` / `seed_admin.py` exist for dev convenience;
`alembic upgrade head` (56 revisions) is the real schema path.

## 3. Root helpers — BROKEN paths (fix before use)

`prepare-dev-env.sh` (idempotent env prep, browser cache, dev rate-limit overrides) and
`run-e2e.sh` (project-local Playwright browsers) both set
`FRONTEND=$REPO_ROOT/Bayan-frontend-main` / `BACKEND=$REPO_ROOT/Bayan-backend-main`
— one level short of the real roots (verified: outers contain only the inner dir, no
`package.json`/`.env.example`). `cp $FRONTEND/.env.example` and `cd $FRONTEND && pnpm
exec playwright test` fail as written. Fix: append the inner dirname (or re-extract
without double nesting), then re-verify. Playwright config itself is sound
(`playwright.config.ts`: `:3000` baseURL, staging project, conditional webServer).

## 4. Stale merged away

Sibling-path layouts; `REMEDIATION_PLAN.md`, `adr/`, `erd/`, FE `AGENTS.md` (none exist);
`pip install -e ".[dev]"` (use `uv`); vitest "382+ tests / 12 specs" (269 files / 38 specs);
flag-defaults paragraph (`.env.example` is truth); `docs/API_CONTRACT.md` links (now
`docs/04-contracts/`); "API exclusively via REST + SSE" (WS + presigned PUTs too).
