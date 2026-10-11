# Bayan — System overview

> **Verified against:** `800f0f2` (post-Phase-1 tree), 2026-10-10. Counts from `docs/_evidence/`.
> Merges the overviews of both `README.md` files + both `PROJECT_MAP.md` files (stale parts dropped, see §5).

## 1. What it is

Bayan is an Arabic digital library platform: book search/discovery/reading (web PWA),
AI chat assistant, self-publishing, reviews, gamification, billing, and admin —
served by one Next.js frontend talking to one FastAPI backend (plus Telegram bot + worker).

## 2. Stack (from `package.json` / `pyproject.toml`, not old docs)

| Layer | Truth |
|---|---|
| Frontend `bayan-library 0.1.0` | Next.js 16.3.3 + React 19 + TS 5.7, Tailwind v4, Zustand v5, axios, pnpm. Pure SPA (no `app/api`) |
| Backend `bayan-core 0.1.0` | Python ≥3.11 (`3.11-slim` image), FastAPI + Uvicorn, SQLAlchemy async/`asyncpg`, Alembic (**56** revisions), punq DI |
| Data/infra | Postgres 15, Redis 7, R2-or-local storage, Groq → Gemini LLM fallback, Stripe (mock default), Argon2, PyJWT HS256, aiogram |
| Config | Dual singletons — `config/settings.py` (infra) + `config/auth_settings.py` (identity); wrong class = silently ignored (`extra="ignore"`) |

## 3. Service map (from `docker-compose.yml` + both `Dockerfile`s)

```
browser :3000 (FE, node:22-alpine; NEXT_PUBLIC_* baked at build time)
  → :8000 /api/v1 (API; Bearer JWT + httpOnly bayan_refresh rotation)
  → WS   /api/v1/ws/{userId} (R11 first-frame auth) + SSE /chat/send + presigned PUTs
  :8080 bot (aiogram) · :9090 worker (5 jobs, Redis streams/DLQ) · PG :5432 · Redis :6379
```

Local default: `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1` (25 `NEXT_PUBLIC_*` keys, ~19 `FEATURE_*` flags).

## 4. Repo layout (actual — note double nesting from extraction)

```
./docs/                        ← living docs (this file, 01-07, _evidence) + archive/ (history)
Bayan-frontend-main/Bayan-frontend-main/  app/ (19 pages) · components/ · lib/ (33 api modules, 16 stores, 39 hooks, 10 locales)
Bayan-backend-main/Bayan-backend-main/    domain/ application/ infrastructure/ presentation/ entrypoints/ config/ migrations/ (56)
```

Scale: 269 FE test files / 38 e2e specs; 188 BE test files; ~203 endpoint surface; 53 tables. Details: `docs/04-contracts/`, `docs/_evidence/baseline-counts.txt`.

## 5. Doc map (start here, then go deep)

| Need | Read |
|---|---|
| Architecture | `docs/01-architecture.md` (Phase 3.2) |
| Backend (setup/api/auth/data/worker/ops) | `docs/02-backend/` (Phase 3.3) |
| Frontend (routes/state/i18n/offline/design) | `docs/03-frontend/` (Phase 3.4) |
| Binding API contract v3.0 | `docs/04-contracts/API_CONTRACT.md` ✅ done (Phase 2) |
| Run/test/deploy | `docs/05-operations/` (Phase 3.5); until then: FE `docs/SETUP.md`, BE `docs/SETUP.md`, `AGENTS.md` (BE gates) |
| Security model | `docs/security.md` (BE) → `docs/06-security.md` (Phase 3.6) |
| History (frozen) | `archive/README.md` (index) |
| Active fix plans | `archive/plans/active/` (FIX_PLAN R1–R30, LINKING_PLAN, TENANCY P2) |

## 6. Stale claims this replaces (do not cite the old files)

FE `README`/`PROJECT_MAP`: `SYSTEM_AUDIT_REPORT.md` never existed; Railway prod URL stale (local-first); guard table predates `middleware.ts`; flag defaults differ from `.env.example`; module counts predate Phases 5–7. BE `README`: `BAYAN_BACKEND_FIX_PLAN.md` link dangles (file is `archive/plans/active/BAYAN_FIX_PLAN.md`); `TENANCY_PHASE_2_PLAN.md` moved to `archive/plans/active/`. BE `PROJECT_MAP`: `zamzam-bot/` tree, 36 migrations (now 56), 12 routers (now 36 files), SvelteKit UI (now Next.js).

## 7. Maintenance (Phase 5 schedule)

- Contract regen on **every** `presentation/api/routers/*` or `migrations/versions/*`
  change (CI enforces: `.github/workflows/docs.yml` freshness job).
- Full doc audit only when §0-scale counts drift (routes, modules, tables, migrations).
- This plan is retired to `archive/plans/`; `docs-v3.0` tags the cutover.
