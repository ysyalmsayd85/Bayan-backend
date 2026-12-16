# Bayan Backend

> **Start here:** [`docs/00-overview.md`](../../docs/00-overview.md) (system overview) ·
> contract [`docs/04-contracts/API_CONTRACT.md`](../../docs/04-contracts/API_CONTRACT.md) ·
> backend docs [`docs/02-backend/`](../../docs/02-backend/) · history [`archive/`](../../archive/).
> This file keeps the settings + conventions reference below.

Backend for the Bayan Arabic library platform (Web / Mobile / Telegram).
FastAPI + SQLAlchemy (async) + pydantic-settings; Postgres primary
(+ optional read replica), Redis for cache/queues, Cloudflare R2 or local
storage for book files, GROQ/Gemini for AI features.

## Documentation

- Security & tenancy model: [`docs/security.md`](docs/security.md)
- Setup / local run: [`docs/SETUP.md`](docs/SETUP.md)
- Restore runbook: [`docs/RESTORE_RUNBOOK.md`](docs/RESTORE_RUNBOOK.md)
- Tenancy Phase 2 epic (not started): [`archive/plans/active/TENANCY_PHASE_2_PLAN.md`](../../archive/plans/active/TENANCY_PHASE_2_PLAN.md)
- Fix plan (phased bugfix roadmap): [`archive/plans/active/BAYAN_FIX_PLAN.md`](../../archive/plans/active/BAYAN_FIX_PLAN.md) (Phase 1 R1–R4 closed, code-verified)

## Worker processes

- Core worker (harvest/discovery/auth/monitoring/backup/health): `python -m entrypoints.worker_main`
- Library worker (book content extraction only): `python -m entrypoints.library_worker_main`

Run **exactly one** library-worker instance. The extraction query selects books with a `file_url` but no `book_contents` row and uses no row claim/lease lock; concurrent replicas can duplicate download/extraction work (upsert is idempotent by PK, but work is duplicated).

Library worker required env: `DATABASE_URL` (and optional `DATABASE_READ_URL`), plus storage config (`STORAGE_BACKEND=local|r2`, `STORAGE_PATH` for local default `./data/storage`, or R2 `R2_*` settings required by `config.settings`). It initializes only DB engine + storage adapter + reader/book repos and exits cleanly on SIGINT/SIGTERM.

## Settings classes — two sources of truth, do not mix them up

The project deliberately splits environment-driven configuration into **two
pydantic-settings classes**. Both read the same `.env` file, both are
case-sensitive, both tolerate extra env vars, and both are exposed through a
process-wide `lru_cache` singleton. **Adding an env var to the wrong class means
it is silently ignored at runtime** (`extra="ignore"`), so know which one you
need before editing.

### 1. `Settings` — `config/settings.py` → `get_settings()`

The main application configuration: infrastructure and feature plumbing.

| Area | Notable fields |
|---|---|
| Database / Redis | `DATABASE_URL`, `DATABASE_READ_URL`, `REDIS_URL` |
| Tenancy | `TENANT_SCHEMA_ALLOWLIST`, `TENANT_SCHEMA_PREFIX`, `TENANT_DEFAULT_SCHEMA` |
| Storage | `STORAGE_BACKEND`, `R2_*`, `BULK_UPLOAD_MAX_*`, `ARCHIVE_MAX_*` |
| AI | `GROQ_API_KEY`, `GEMINI_API_KEY`, `LLM_PRIMARY_MODEL`, `LLM_FALLBACK_MODEL` |
| Downloads | `DOWNLOAD_TOKEN_SECRET`, `DOWNLOAD_TOKEN_TTL_SECONDS`, `DOWNLOAD_LIMIT_*` |
| Platform | `ENVIRONMENT`, `CORS_ORIGINS`, `EXPOSE_API_DOCS`, `SUPER_ADMIN_EMAILS`, `ADMIN_*`, `TRUSTED_PROXY_COUNT` |

Always import as `from config.settings import get_settings` and call
`get_settings()`.

### 2. `AuthSettings` — `config/auth_settings.py` → `get_auth_settings()`

Authentication & identity configuration only.

| Area | Notable fields |
|---|---|
| JWT | `JWT_SECRET_KEY` (required, ≥ 32 bytes), `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS` |
| Magic link / tokens | `MAGIC_LINK_EXPIRE_MINUTES`, `LINK_TOKEN_EXPIRE_MINUTES`, `VERIFICATION_CODE_EXPIRE_MINUTES` |
| OAuth / Telegram | `BOT_TOKEN`, `GOOGLE_OAUTH_*`, `HASHER_ALGORITHM` |
| TOTP | `TOTP_ENCRYPTION_KEY` (required in production) |
| Email / deletion | `SMTP_*`, `ACCOUNT_DELETION_GRACE_DAYS` |
| Login rate limits | `AUTH_RATE_LIMIT_ATTEMPTS`, `AUTH_RATE_LIMIT_WINDOW_MINUTES` |

Always import as `from config.auth_settings import get_auth_settings` and call
`get_auth_settings()`.

### Rules of thumb (Phase 4 codification)

- **Auth/JWT/identity env vars belong in `AuthSettings`.**
- **Everything else belongs in `Settings`.**
- Never reach into `get_settings()` for a JWT/auth value and never reach into
  `get_auth_settings()` for a storage/DB/features value.
- Both singletons are cached: call `get_settings.cache_clear()` /
  `get_auth_settings.cache_clear()` in tests after `monkeypatch.setenv`.
- `BOT_TOKEN` exists in **both** classes: `Settings.BOT_TOKEN` is the API-side
  value, `AuthSettings.BOT_TOKEN` is optional (F-17) and required only by the
  bot process. Prefer the auth one for identity flows.
- Validation gotchas: `JWT_SECRET_KEY` requires ≥ 32 bytes, `TOTP_ENCRYPTION_KEY`
  is mandatory when `ENVIRONMENT=production`, and `STORAGE_BACKEND=r2` makes the
  `R2_*` credentials required.

## Conventions

- Domain/use cases are dependency-injected via ports
  (`application/ports/`); infrastructure implements them in
  `infrastructure/adapters/`.
- Barring the auth split above, configuration is read only at bootstrap /
  via the two singletons, never ad-hoc from `os.environ`.