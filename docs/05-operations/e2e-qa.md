# Operations — E2E & QA gates

> **Verified against:** `800f0f2`, 2026-10-10. Checklist carried from FE
> `docs/E2E_CHECKLIST.md` (counts corrected); process from archived
> `integration-testing.md` (env/config flow still valid, results stale).

## 1. Release checklist (all PASS against live BE at `NEXT_PUBLIC_API_BASE_URL`)

Session stability (StrictMode, two-tab refresh race → exactly ONE `/auth/refresh`,
backend-down → error state not loop) · account (password/email/2FA-TOTP/avatar/admin
gating/profile/notifications/delete/sessions) · multi-conversation chat (CRUD/pin/
archive/scoped messages/SSE `conversation_id`/stop) · sanitization + prefs persist ·
content supply (license badges, report flow, `/publish` behind flag).
Final: `pnpm lint` 0 errors · `pnpm build` 0 errors · `vitest run` green.

## 2. Suites & commands

- FE unit/contract: `pnpm test` (269 files; `tests/api/*.contract.test.ts` mock the
  client — no backend needed) · i18n: `node scripts/validate-i18n-keys.mjs` (PASS Phase 0).
- FE e2e: 38 specs (`tests/e2e/`), runner `run-e2e.sh` (see local-dev §3 path bug),
  `STAGING_URL=… pnpm test:e2e:staging` for staging; contract matrix:
  `STAGING_URL=… pnpm test:e2e:contracts` → `tests/e2e/CONTRACT_MATRIX.md`.
- BE: `uv run pytest tests/ -m "not integration" -q --timeout=120` with
  `DATABASE_URL` (bayan_test) + `REDIS_URL` + `ADMIN_API_KEY` (AGENTS.md); fixtures run
  real Alembic migrations. `tests/integration/` selected explicitly with `-m integration`.
- Gates: `tsc --noEmit`, eslint, `ruff check` + `ruff format --check`, strict `mypy`
  (migrations excluded). Tool status in this env: `docs/_evidence/tool-gates.txt`
  (only i18n runnable — no `node_modules`, no `uv`/PG/Redis).

## 3. Stale in the checklist (corrected, not deleted)

"`npx vitest run` — 607+ tests" (file count 269; case count unproven here) · "All 16
routes" (19 pages) · "Gamification UI hidden (flag OFF)" (`.env.example` default is
`true` — checklist/env disagree, reconcile before release) · `integration-testing.md`'s
"120+ endpoints / 22 modules" (203 surface / 33 modules now).
