# Backend — Operations (deploy · backup · CI)

> **Verified against:** `800f0f2`, 2026-10-10. Merges FE `docs/deployment_guide.md`
> (it documents the *backend*), `docs/RESTORE_RUNBOOK.md`, and live CI layout.

## 1. Deploy

`docker compose up -d` (api :8000 `/health/ready`, bot :8080, worker, PG15, Redis 7).
Required env: `BOT_TOKEN, DATABASE_URL, REDIS_URL, GROQ_API_KEY, JWT_SECRET_KEY` (≥32 B),
`AUDIT_HMAC_KEY`, `ADMIN_ID`; optional `GEMINI_API_KEY`, `SMTP_*`, `API_CORS_ORIGINS`
(default `["http://localhost:3000"]`). Migrate: `alembic upgrade head`. Docs:
`/docs` + `/openapi.json` when running (`EXPOSE_API_DOCS`); metrics `GET /metrics`
(Prometheus; Grafana template `ops/grafana/dashboard.json` — verified present).
Python: image is `3.11-slim` (guide's "3.12+" is dev-only drift).

**Pooler / `search_path` (Neon pooled endpoint, PgBouncer):** transaction-mode
poolers do not preserve the session `search_path`, so unqualified DDL/DML used
to fail at startup with
`asyncpg.exceptions.InvalidSchemaNameError: no schema has been selected to
create in` (first at `CREATE TABLE alembic_version`). Both the Alembic env
(`migrations/env.py`) and the runtime engine
(`infrastructure/database/engine.py`) now pin the schema explicitly per
transaction/connection; migrate target schema = `BAYAN_MIGRATION_SCHEMA` →
`TENANT_DEFAULT_SCHEMA` → `public`.

## 2. Backup & restore (runbook, corrected)

Worker loop (`BACKUP_ENABLED`, default true) → `pg_dump -Fc` → `verify_backup`
(`pg_restore --list`; corrupt dumps pruned) → retention (`BACKUP_RETENTION_DAYS=30`,
`BACKUP_MAX_COUNT=10`). **Corrections:** vars are read via `os.environ` in
`worker_main.py:97-101`, NOT `Settings`; `BACKUP_DIR` default is `./data/backups`
(runbook said `./backups`); none are in `.env.example`. Manual/restore flows in
`docs/RESTORE_RUNBOOK.md` (living, kept). P4-9 DoD: one box still open — live
`pg_dump` restore smoke test (§5 step 3 unrun here; no PG in this env).

## 3. CI (exists — old "CI: None" claims are false)

No workflows at repo root: FE owns `Bayan-frontend-main/Bayan-frontend-main/.github/workflows/`
(`ci.yml` node 22 + pnpm frozen, `e2e.yml`, `backend.yml`), BE owns
`Bayan-backend-main/Bayan-backend-main/.github/workflows/` (`ci.yml` py3.11 + `uv sync
--frozen`, `cd.yml`, `codeql.yml`, `load-tests.yml`). Root docs gates are added by Phase 4
(`.github/workflows/docs.yml`: link check + i18n + contract freshness).
Contract tools: `scripts/verify_contract.py` (v2.8-era) + `scripts/generate_openapi.py`
(use for the Phase 2 gap: live `openapi.v3.0.json`). k6 suite: `tests/load/` (kept).

## 4. Stale in the old guide (do not follow)

`python -m scripts/backfill` (no such script) · bot health as `pgrep` (compose healthcheck
is the reference) · "12 routers" era paths · Railway-specific URLs.
