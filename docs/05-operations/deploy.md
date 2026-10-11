# Operations — Deploy

> **Verified against:** `800f0f2`, 2026-10-10. Expands FE `docs/deployment_guide.md`
> (backend deploy) with FE bake-time rules + the Railway postmortem (fixed).

## 1. Backend

`docker compose up -d` (api :8000, bot :8080, worker, PG, Redis). Env: §local-dev §2 +
`GEMINI_API_KEY` (fallback), `SMTP_*`, `API_CORS_ORIGINS` (alias of `CORS_ORIGINS`,
default `["http://localhost:3000"]`). `alembic upgrade head`; docs at `/docs` +
`/openapi.json` (`EXPOSE_API_DOCS`); `GET /metrics` (api + bot). Image
`python:3.11-slim` (guide's "3.12+" is dev-drift). Admin: `ADMIN_ID` (Telegram seeder)
+ `SUPER_ADMIN_EMAILS` (web seeder) — different identity planes.

## 2. Frontend — env is BAKED, not read (the Railway lesson)

`NEXT_PUBLIC_*` inlines into JS at `pnpm build`. The Jul 2026 outage (Google sign-in
"No response", archived `Bayan-Diagnostic-Report-EN.md`): builder stage had **no**
`ARG`s, so Railway service vars never entered the build and `NEXT_PUBLIC_API_BASE_URL`
+ CSP `connect-src` baked empty. **Fixed in code:** `Dockerfile` now declares 32 `ARG`s
incl. `ARG NEXT_PUBLIC_API_BASE_URL` (`:16`) — but any deploy that builds without
`--build-arg NEXT_PUBLIC_API_BASE_URL=<prod>/api/v1` reproduces the outage. Checklist:
pass all needed `ARG`s at build, confirm `/api/v1` suffix, set `NEXT_PUBLIC_ENV`
correctly (dev relaxations key off it), allowlist the API origin in CORS.

## 3. Stale in the old guide (do not follow)

`python -m scripts/backfill` (no such script) · `ADMIN_ID` as sole super-admin path ·
bot health via `pgrep` · Railway prod URLs as current targets.
