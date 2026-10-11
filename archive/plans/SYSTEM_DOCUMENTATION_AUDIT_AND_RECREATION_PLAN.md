# Bayan System — Comprehensive Documentation Audit & Recreation Plan

> **RETIRED 2026-10-10 (Phase 5 cutover, tag `docs-v3.0`).** All phases executed:
> 0 baseline (`docs/_evidence/`, tag `docs-baseline-2026-10-10`), 1 archive (60 moves,
> 3 deletes), 2 contract v3.0 (`docs/04-contracts/`), 3.1–3.6 living docs (`docs/00,01,
> 02-backend,03-frontend,05-operations,06-security,07-decisions`), 4 gates + docs CI,
> 5 cutover (README pointers, PROJECT_MAPs shrunk, R1–R4 closed, flag-flip merged).
> Pending outside this plan: human review sign-offs, Actions-green confirmation,
> live OpenAPI export + `contract-verify` run, R5–R30 tracked issues, root-script path
> fix, perf-budget re-establishment. Maintenance: contract regen per router/migration
> change; full audit only on count drift.
> Date: 2026-10-10 (UTC) — Revised with code-verified ground truth
Scope: All 83 `*.md` files under `/workspaces/my/` + verification directly from code (not from old docs)
Method: Full read of every `.md` + direct code inspection (commands listed per fact so anyone can re-verify)

## 0. Verified ground truth (from the system itself — supersedes all file claims)

All counts below were obtained 2026-10-10 from the working tree at `git HEAD c2b2996` ("Final version: all fixes applied"). Where an old `.md` disagrees, the code value here wins.

### 0.1 Frontend — `Bayan-frontend-main/Bayan-frontend-main/` (`bayan-library 0.1.0`)
- Stack: Next.js `16.3.3` + React 19 + TS 5.7, Tailwind v4, Zustand v5, axios, framer-motion, Base-UI + shadcn, pnpm. Pure SPA — no `app/api` routes. Verified via `package.json`.
- Routes (verified `ls app/` + `find app -maxdepth 2 -name page.tsx`): 16 static `page.tsx` (`/`, admin, auth, bayan, billing, design-system, discover, explore, library, profile, publish, reader, recommendations, requests, reviews, vocabulary) + 2 dynamic (`/book/[id]/page.tsx`, `/author/[name]/page.tsx`) = **18 route entries**. Old docs claim 14/17/18/19/20 — 18 is current.
- `lib/api/`: **34 entries** (33 modules + `index.ts`): account, admin-system-extended, admin-system, admin, admins, api-keys, auth, billing, books, chat, client, constants, contracts, discover, gamification, library, notifications, offline, presigned-upload, profile, publish, push-notifications, rbac, reader, reading-progress, recommendations, refresh-instrumentation, report, requests, reviews, roles, vocabulary, websocket. Old docs claim 22/27 — 33 modules is current.
- State/hooks/i18n (verified `ls`): **16 Zustand stores** (admin, auth, book, chat, discover, gamification, language, library, profile, reader, request, review, search, subscription, ui, vocabulary); **39 hook files** (`use-*.ts`); **10 locales** (`ar,bn,en,es,fr,hi,pt,ru,ur,zh` + `detect-language.ts,rtl.ts`); `en.json` **1763 lines**. Old TRANSLATION spec premise "no vocab/SRS" is false — `vocabulary-store.ts`, `use-vocabulary.ts`, `/vocabulary/page.tsx`, `vocabulary_router.py` all exist.
- Env/flags (verified `.env.example`): **25 `NEXT_PUBLIC_*` keys**, default `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1`, `NEXT_PUBLIC_AUTH_REFRESH_COOKIE=true`, ~19 `FEATURE_*` flags (library, reader, reviews, notifications, discover, profile-extended, admin-extended, chat, billing, gamification, licensing, reporting, highlights, progress-sync, magic-link, fav-categories, privacy, history, self-publishing). Old docs claim 27 flags — 25 keys is current.
- Auth (verified `lib/api/client.ts:59-224,516`): in-memory access token + httpOnly `bayan_refresh` cookie (SameSite=Strict) in cookie mode; `BroadcastChannel('bayan-auth')` rotation propagation; R4-05 refresh-owner lock + sessionEpoch. This supersedes `communication-report.md` (`sessionStorage refresh`) and any `lib/api/csrf.ts` references (file deleted per FIX PLAN §2.5).
- Route protection + CSP (verified `middleware.ts`): protected `['/','/explore','/billing','/library','/profile','/requests','/reviews','/vocabulary','/admin']`; public `['/auth','/bayan','/discover','/design-system','/publish']`; `/book/,/reader/` bypass gate (reader has own checks); nonce-based CSP, no `unsafe-inline` in prod, dev-only `unsafe-eval` + `ws://localhost:3000`. This supersedes `FRONTEND_ANALYSIS.md` ("no CSP").
- Tests (verified `find`): **269 `*.test.*` files**, **38 `tests/e2e/*.spec.ts`** files. Old docs claim 91/94/220/607/510/2414/2504 — file counts here are current; test-case counts require a run (Phase 0).
- Dockerfile: `node:22-alpine` 3-stage, `ARG` per `NEXT_PUBLIC_*` flag (build-time bake — root cause pattern behind `Bayan-Diagnostic-Report-EN.md` still applies).

### 0.2 Backend — `Bayan-backend-main/Bayan-backend-main/` (`bayan-core 0.1.0`)
- Stack (verified `pyproject.toml`, `Dockerfile`, `docker-compose.yml`): Python `>=3.11` (`python:3.11-slim`), FastAPI+Uvicorn, SQLAlchemy async + asyncpg, Alembic, punq DI, Redis 7, Postgres 15, boto3/R2, Groq + google-genai (graceful-degrade), Stripe (mock default), Argon2, PyJWT HS256, aiogram, pywebpush, prometheus-client, OTEL. Compose services: `migrations, bayan-api(:8000), bayan-bot(:8080), bayan-worker(:9090), redis, postgres`. Entrypoints: `entrypoints/api_main.py|bot_main.py|worker_main.py`. Dockerfile `EXPOSE 8000 + 8080`, `CMD ./start_api_and_bot.sh`.
- Routers (verified `ls presentation/api/routers/*.py` + `grep -rh "@router\.(get|post|put|patch|delete)"`): **36 router files** (35 + `__init__`) with **182 `@router.*` decorators** counted, plus `health.py` (def-based `root/health_liveness/health_readiness/health_deep`) and `websocket_router.py` (native WS, not `@router.get`) and `compliance_router.py` (6 routers in one file) — true endpoint total is **~190+**, consistent with Sep claims of ~200/206, NOT the 135/137/143/160 in older docs. Prefixes verified: `/auth,/books(reader+books),/authors,/categories,/discover,/chat,/vocabulary,/translate,/library(/users/me),/requests,/reviews,/recommendations,/billing,/roles,/api-keys,/sessions,/offline,/users,/notifications,/push,/gamification,/admin*(7 routers),/compliance,/reports,/internal/storage,/health`.
- Reader fix verified: `reader_router.py:317-318` defines `@router.get("/{book_id}/content")` under `prefix="/books"` — FIX_PLAN R1 (dead content route) is DONE in code.
- Data (verified `grep -rh __tablename__ --include=*.py`): **54 occurrences, 53 unique tables** (achievements, admin_audit_log, admins, api_keys, authors, banned_users, billing_events, book_contents, book_ingestion_jobs, book_requests, books, categories, chat_message_reactions, chat_messages, collection_books, collections, content_reports, conversations, daily_checkins, daily_download_queue, discover_seasonal, login_events, notification_outbox, notification_preferences, notifications, permissions, push_subscriptions, reader_bookmarks, reader_note_anchors, reader_notes, reading_progress, recently_viewed, recovery_codes, review_helpful, reviews, role_permissions, roles, saved_books, self_pub_submissions, tenants, user_accounts, user_achievements, user_downloads, user_gamification, user_identities, user_preferences, user_profiles, user_roles, user_sessions, user_totp, users, users_profiles, vocabulary_reviews, vocabulary_words). Migrations: **56 version files**, latest `0052..0056` (push_subscriptions, rating denormalization, note anchors, tenant-scoped constraints, legacy timestamp align). Old docs claim 36/38/42/44/45/54/55 — **56 revisions / 53 tables** is current.
- Config (verified `config/settings.py:41,126-153,400`, `auth_settings.py:17`): dual `Settings` + `AuthSettings`; tenant model = logical `tenant_id` + fail-closed schema-per-tenant backstop (`TENANT_SCHEMA_ALLOWLIST=[public,tenant_default]`, `TENANT_SCHEMA_PREFIX=tenant_`, default-tenant-must-resolve-to-public rule); `COOKIE_SECURE: bool|None` drives `Secure` on `bayan_refresh`. This is the newest security truth and supersedes `communication-report.md` WS `?token=` pattern (see R11 first-frame-only rule in deep-integration audit).
- Tests (verified `find tests`): **188 `test_*.py` files (199 `*.py` total)**. Old docs claim 719/871/1001/1787/2322 — file count here is current; case count requires a run (Phase 0).
- Git: `log --oneline -8` shows HEAD `c2b2996` with recent `Phase 07 billing/admin`, `Phase 6 chat`, `Phase 5 content surfaces` commits — consistent with `perf-phase-05..07` being the newest evidence. Working tree clean except this plan file.

### 0.3 What this changes vs. the per-file audit below
- Every count-based "outdated" verdict below is now anchored to the §0 numbers, not to another doc's numbers.
- `TRANSLATION_VOCABULARY_DESIGN_SPEC.md`, `SAAS_EVALUATION_REPORT.md` ("no tests/CI"), `ENHANCEMENT_PLAN.md` ("zero tests"), `FRONTEND_ANALYSIS.md` ("no CSP") are confirmed false by code, not just by newer docs.
- `API_CONTRACT v2.8 (137)` vs `PROJECT_MAP 3.0-final` vs code (~190+): contract regen in Phase 2 is mandatory; neither number is trusted.
- `bi.md/bix.md/HHH.md` deletion rationale stands — their outputs (`QA_E2E 09-19`, `FULL_SYSTEM_AUDIT 09-12`) are themselves now behind HEAD (`Phase 07` + `c2b2996` fixes).

Classification used:
- `LIVING`: normative system documentation that should be maintained.
- `REPORT`: point-in-time audit / assessment / test log / incident diagnosis (historical evidence).
- `PLAN`: proposal / execution plan / backlog (actionable at a date, rots fast).
- `PROMPT`: task brief / instruction to an agent (scratch, consumed once output exists).
- `GUIDE`: operator runbook that is living if current.

Rule: only ~15 files qualify as LIVING. The rest must be archived, merged, or deleted. Nothing is deleted for being "dead" — reason + replacement is given per file.

---

## A. Top-level `/workspaces/my/*.md` (9 files) — NONE are living docs

### A1. `bi.md` — 10.7 KB, 401 lines
Function: Prescriptive local-dev brief. Directs to prepare Bayan for LOCAL only (localhost:3000 FE -> localhost:8000 BE -> PG/Redis), inspect-first, no redesign, prove with live tests, and defines "how to run locally" checklist.
Type: PROMPT / scratch.
Currency: Premise still matches defaults, but checklist role is consumed.
Recommendation: **DELETE after this plan is accepted.** Migrate any still-useful run steps into new `docs/05-operations/local-dev.md`.

### A2. `bix.md` — 31.4 KB, 1569 lines
Function: Prescriptive E2E brief. Defines a complete local E2E functional audit as a real human user (P0-P3 triage, fix only blockers, continue-on-non-blocker) and specifies output file `QA_E2E_AUDIT_REPORT.md`.
Type: PROMPT / scratch.
Currency: Consumed — `QA_E2E_AUDIT_REPORT.md` (2026-09-19) exists.
Recommendation: **DELETE.** Historical instruction, no normative content. Keep only the output report (archived).

### A3. `HHH.md` — 19.7 KB, 1011 lines
Function: Prescriptive deep-audit brief. Orders a read-only evidence-based full-system audit (inventory, FE↔BE contracts, DB, auth, AI, i18n, valuation) and specifies output `BAYAN_FULL_SYSTEM_AUDIT_REPORT.md`, explicitly no code changes.
Type: PROMPT / scratch.
Currency: Consumed — full report 2026-09-12 exists.
Recommendation: **DELETE.** Same rationale as bix.md.

### A4. `BAYAN_FULL_SYSTEM_AUDIT_REPORT.md` — 71.2 KB, 726 lines
Function: Evidence-based full-system audit dated 2026-09-12 (HEAD 3f08ad5). Inventories ~206 REST +1 WS +4 health, 54 migrations/55 tables, 2322 BE + 2080 FE tests executed. Verdict early-MVP with 2 CRITICAL blockers (dead `GET /books/{id}/content` at `reader_router.py:310`, RBAC `ON CONFLICT(code)` vs migration 0051), BE ~85%/FE ~82%/integration ~72%/E2E ~65%/prod ~25%.
Type: REPORT.
Currency: Partially outdated — FIX_PLAN Phase-1 claims R1-R4 COMPLETE, auth fixes applied, QA-E2E 09-19 fixed tenant-scoping/SavedBookOut.id/cover-hex. Still valid as baseline.
Recommendation: **ARCHIVE to `archive/audits/`.** Extract blocker resolutions into new architecture overview; do not maintain.

### A5. `BAYAN_DEEP_INTEGRATION_SECURITY_AUDIT_REPORT.md` — 47.2 KB, 374 lines
Function: Companion security deep-dive 2026-09-13 (read-only). Maps 10 transport channels (JSON/SSE/WS/blob/presigned-PUT/SSR/SW-replay/poll/cookies/broadcast), 200 REST+1 WS under `/api/v1`, and details 7 auth-transfer defects (cookie-path logout, `bayan_session` collision, `secure=True` on http, no TrustedHost, offline token-in-URL, IDB-staged token, WS token-in-URL).
Type: REPORT.
Currency: Partially outdated by own annotations: R6-R10 FIXED via FIX PLAN §2.1-§2.5 (cookie path `/`, drop httpOnly `bayan_session`, COOKIE_SECURE settings-driven, TrustedHost outermost, delete `lib/api/csrf.ts`). Unresolved MEDIUMs (offline/IDB/WS/admin-limiter/prefs) still current.
Recommendation: **ARCHIVE to `archive/audits/`.** Migrate unresolved MEDIUMs into new `docs/06-security.md` backlog.

### A6. `BAYAN_FIX_PLAN.md` — 29.3 KB, 316 lines
Function: Consolidated deduplicated remediation plan R1-R30 in Phases 1-6 with file targets and verification gates. Phase-1 marked COMPLETE (reader route+range, RBAC tenant upsert, regenerated `neon_database.sql` 54 tables, raw-SQL parity).
Type: PLAN (active).
Currency: Current actionable plan; Phases 2-6 open. Status may lag QA-E2E 09-19 tenant fixes.
Recommendation: **KEEP active at root until R1-R30 closed, then ARCHIVE.** Do not merge into living docs; reference from new overview.

### A7. `FRONTEND_DEEP_AUDIT_REPORT.md` — 44.9 KB, 524 lines
Function: Frontend-only full-surface audit 2026-09-20. Covers Next.js 16 App Router, 20 routes, 23-tab admin, 12 findings D1-D12 (roles-tab privilege pitfall, chat silent failures, a11y gaps, presigned-PUT bypass, etc.).
Type: REPORT.
Currency: Current — newest audit date; descriptive, not normative.
Recommendation: **ARCHIVE to `archive/audits/`.** Promote D1-D12 fixes into backlog, not into living docs.

### A8. `FRONTEND_100_PERCENT_MASTER_PLAN.md` — 27.1 KB, 297 lines
Function: Execution plan derived from frontend audit + `bi.md`. Defines Phases 0-8 with gates G1-G10 (tsc/eslint/i18n/vitest/e2e/axe/lighthouse/control-matrix/build) and specifies per-phase reports to `docs/perf-phase-NN-*.md`.
Type: PLAN.
Currency: Current as process; execution evidence now exists in `perf-phase-*` series.
Recommendation: **ARCHIVE to `archive/plans/` after extracting gate definitions** into new `docs/05-operations/e2e-qa.md`. Do not maintain as living doc.

### A9. `QA_E2E_AUDIT_REPORT.md` — 11.4 KB, 88 lines
Function: Live E2E verification log 2026-09-19 (Playwright chromium 1280x800 + 390x844 + curl + SQL). Traces register->browse->search->detail->save->read->download->reviews. Verdict 0 open P0, 15 P1 fixed+re-verified (cover-hex `next/image` crash, Default-tenant invisibility, `SavedBookOut.id` int->str 500). Follow-ups are P2/P3 + seed-FK hardening.
Type: REPORT.
Currency: Current functional verdict unless code changed since 09-19.
Recommendation: **ARCHIVE to `archive/audits/`.** Keep as last green E2E proof; replace on next full run.

---

## B. Frontend `Bayan-frontend-main/Bayan-frontend-main/` root (11 files)

### B1. `README.md` — 135 lines / 7.3 KB
Function: Canonical frontend entrypoint (Arabic). Documents unified-frontend v3.0-final Jul 2026: install/run, env/flags, routes, directory structure, workflow, production requirements. First file a developer reads.
Type: LIVING.
Currency: Current as entry, but references `SYSTEM_AUDIT_REPORT.md` which does not exist under that name.
Recommendation: **KEEP + FIX.** Rewrite as pointer to new `docs/00-overview.md`; fix dangling link. SPLIT detailed setup into `docs/03-frontend/setup.md`.

### B2. `ARCHITECTURE.md` — 87 lines / 4.5 KB
Function: Defines frontend layering (`app/components/lib`), reader/chat/admin/discovery subsystems, token/security posture, contract-registry + testing gates. Normative layer rules.
Type: LIVING.
Currency: Mostly current; references missing `BAYAN_FRONTEND_REMEDIATION_PLAN.md` (dangling).
Recommendation: **KEEP + UPDATE.** Merge into new `docs/01-architecture.md`; fix dangling ref.

### B3. `PROJECT_MAP.md` — 317 lines / 20 KB
Function: Living route/API-module/store/hook map, version-stamped v1.2.0-v3.0-final, Phases 5-8, flags, `API_CONTRACT_VERSION: 3.0-final`. Intended as map of record.
Type: LIVING (map).
Currency: Current but version-stamped; claims 3.0-final while `docs/handoff/API_CONTRACT.md` is v2.8 — must reconcile.
Recommendation: **KEEP but SPLIT.** Break 300+ lines into `docs/03-frontend/routes.md + state-data.md`; keep thin index here or move entirely to `docs/`.

### B4. `DESIGN_SYSTEM.md` — 62 lines / 3 KB
Function: Canonical UI primitives reference (`components/ui`), shared patterns, hooks, oklch colors, a11y + test patterns. Prevents UI drift.
Type: LIVING.
Currency: Current; short reference, not a report.
Recommendation: **KEEP + EXPAND** into `docs/03-frontend/design-system.md`. No split needed.

### B5. `AUDIT_REPORT.md` — 306 lines / 16 KB
Function: Full-system audit 2026-07-14 (~280 files, 91 test files, findings H1-H10/M1-M11/L1-L9). Historical quality gate snapshot.
Type: REPORT.
Currency: Outdated/superseded by Aug 26-29 audits: claims no `error.tsx`, 1390-line settings monolith, zero account/admin-system/websocket tests — all later fixed/split.
Recommendation: **ARCHIVE to `archive/audits/`.** Do not cite for current status.

### B6. `BAYAN_FRONTEND_AUDIT_REPORT.md` — 602 lines / 60 KB
Function: Evidence-based product audit 2026-08-29. Inventories 18 routes, 137-endpoint contract, verdict ~80% complete / Production Candidate, lists pending highlight/progress/magic-link/2FA/billing contracts + SW cross-origin bug.
Type: REPORT (latest comprehensive baseline).
Currency: Current as baseline; basis for Linking Plan.
Recommendation: **ARCHIVE to `archive/audits/` but keep indexed.** Extract pending contracts into backlog.

### B7. `BAYAN_FRONTEND_BACKEND_LINKING_PLAN.md` — 330 lines / 31 KB
Function: Linking-phase plan from Aug-29 audit. Defines FP-0..FP-n frontend + BP-n backend packages, reader matrix (content/offline/translation/word-panel/audio/highlights), contract-first + flag-flip rule.
Type: PLAN.
Currency: Not superseded; overlaps with missing `FRONTEND_100_PERCENT_MASTER_PLAN.md` referenced in perf reports.
Recommendation: **KEEP active until linking closed, then ARCHIVE.** Merge flag-flip rule into new contracts doc.

### B8. `BAYAN_FRONTEND_DEEP_SYSTEM_AUDIT.md` — 940 lines / 48 KB
Function: Second-pass audit 2026-08-26. Counts 17 routes, ~352 TSX/232 TS, 31 hooks/15 stores/27 API modules/~220 tests, 82% complete, plus $185-280k valuation section.
Type: REPORT + valuation.
Currency: Superseded/refined by 2026-08-29 report; valuation stale.
Recommendation: **ARCHIVE.** Do not carry valuation forward.

### B9. `FRONTEND_SELF_DISCOVERY_REPORT.md` — 1324 lines / 67 KB
Function: Exhaustive file-by-file inventory 2026-08-26 (routes/components/lib/tests/scripts/docs/CI). Serves as file map baseline.
Type: REPORT (discovery baseline).
Currency: Superseded by Deep Audit + Aug-29 Audit; use only as file map.
Recommendation: **ARCHIVE.** Replace with generated file map in new docs.

### B10. `FRONTEND_ANALYSIS.md` — 240 lines / 9.3 KB
Function: Build/i18n/CSS/PWA/layout/route-protection analysis (283 files, 94 tests, 908 en keys, no CSP, thin e2e).
Type: REPORT.
Currency: Outdated: CSP added per `security-audit.md`, e2e now 24 specs, counts stale.
Recommendation: **ARCHIVE.** Migrate CSP/e2e facts to new docs, discard counts.

### B11. `TRANSLATION_VOCABULARY_DESIGN_SPEC.md` — 1554 lines / 71 KB
Function: Reader translation->vocab/SRS design spec 2026-08-27. Specifies word-panel, vocab store, SRS/review scheduling. States premise "no vocab/SRS/word-bank exists".
Type: PLAN / design spec.
Currency: Superseded by implementation: vocab/SRS/review now exist per Project Map + perf Phase 4/5 reports.
Recommendation: **ARCHIVE to `archive/plans/`.** Keep only delta (unimplemented SRS tuning) for new reader doc; do not treat premise as current.

---

## C. Frontend `docs/` (25 files + handoff)

### C1. `docs/ERROR_CODES.md` — 52 lines / 2 KB
Function: Canonical `{detail,code}` error table (auth/domain/infra/quota/email-verify). Contract for FE error handling.
Type: LIVING.
Currency: Current.
Recommendation: **KEEP.** Merge into `docs/03-frontend/state-data.md` or `docs/04-contracts/` appendix.

### C2. `docs/SETUP.md` — 202 lines / 5.5 KB
Function: Unified full-stack setup (backend/Bayan-backend-main + frontend/Bayan-frontend-main), compose, env, test commands.
Type: LIVING.
Currency: Current, but assumes sibling `backend/` + `REMEDIATION_PLAN.md` layout that differs in this workspace.
Recommendation: **KEEP + FIX paths.** MERGE with `RUN_BACKEND_LOCALLY.md` (overlap) into `docs/05-operations/local-dev.md`.

### C3. `docs/RUN_BACKEND_LOCALLY.md` — 129 lines / 3.7 KB
Function: Self-contained local run guide (PG/Redis/API:8000 + FE:3000), env, commands. Operator-focused subset of SETUP.
Type: LIVING.
Currency: Current; overlaps SETUP.md.
Recommendation: **MERGE into SETUP** (see C2). Keep one file, delete the other after merge.

### C4. `docs/deployment_guide.md` — 67 lines / 2.3 KB
Function: Backend deploy reference: Python/PG/Redis/SMTP/Groq, env, compose services, Alembic, CORS, `/metrics`. Only deploy doc in repo.
Type: LIVING (backend ops).
Currency: Current as reference; frontend deploy is only env-var notes in README.
Recommendation: **KEEP + EXPAND** into `docs/05-operations/deploy.md` with frontend deploy added.

### C5. `docs/E2E_CHECKLIST.md` — 63 lines / 2.3 KB
Function: Release-gate checklist v3.0-final (Phases 2/4/5/6/7 + lint/build/607+ tests/16 routes). Go/no-go list.
Type: LIVING checklist.
Currency: Current; must stay in sync with phase reports.
Recommendation: **KEEP.** Promote to `docs/05-operations/e2e-qa.md` checklist section.

### C6. `docs/handoff/API_CONTRACT.md` — 2174 lines / 57 KB
Function: Binding API contract v2.8: domains D1-D18, error body, 137/137 tests pass, live Railway + local URLs. Normative contract of record.
Type: LIVING (contract).
Currency: Current normative reference; conflicts with PROJECT_MAP claim 3.0-final — reconcile version.
Recommendation: **KEEP as SINGLE contract.** Promote to `docs/04-contracts/API_CONTRACT.md`, bump to v3.0 after OpenAPI regen. SPLIT appendix (error codes, examples) if >2000 lines impedes review.

### C7. `docs/handoff/PHASE3_REPORT.md` — 202 lines / 11 KB
Function: Contract-verification gate log 2026-07-04: 135/135 pass, D7 fix, JWT/Redis fixes, Phases 3.5/4 closure. Handoff proof.
Type: REPORT.
Currency: Superseded by v2.8 137/137; historical only.
Recommendation: **ARCHIVE.**

### C8. `docs/security-audit.md` — 209 lines / 10 KB
Function: Phase 9 client security audit 2026-08-26: CSP table, `npm audit`, httpOnly `bayan_refresh` cookie, in-memory access token. Security reference + remediation list C-1/C-2.
Type: REPORT (security reference).
Currency: Relatively current; C-1/C-2 CSP follow-ups remain.
Recommendation: **ARCHIVE report, MIGRATE CSP table + cookie policy** into new `docs/06-security.md`.

### C9. `docs/profile-settings-audit.md` — 341 lines / 18 KB
Function: 29-file profile/settings audit 2026-08-26 (~3200 lines). Notes 1390-line monolith already decomposed. Minor-issue list.
Type: REPORT.
Currency: Largely current detail; minor issues only.
Recommendation: **ARCHIVE.** Carry open minor issues to backlog, not living doc.

### C10. `docs/SAAS_EVALUATION_REPORT.md` — 671 lines / 38 KB
Function: SaaS evaluation Jul 2026: 62/82 endpoints, 14 routes, verdict "Tests: None, CI: None, Monetization: None".
Type: REPORT.
Currency: Heavily outdated — contradicted by billing UI, 600->2500 tests, CI/e2e.
Recommendation: **ARCHIVE.** Do not cite; premise false today.

### C11. `docs/SYSTEM_ASSESSMENT.md` — 405 lines / 17 KB
Function: Full-stack hexagonal/DDD assessment 2026-07-15 (~1060 files, ~123k LOC, mypy/ruff/pytest findings, phased roadmap).
Type: REPORT.
Currency: Stale counts/architecture snapshot.
Recommendation: **ARCHIVE.**

### C12. `docs/RAILWAY_DIAGNOSIS.md` — 206 lines / 9.1 KB
Function: Backend outage diagnosis 2026-07-05: `POST /auth/register` hangs on blocking `smtplib` -> event-loop block. Root-cause + fix proposal.
Type: REPORT (incident).
Currency: Historical; API_CONTRACT v2.8 notes "SMTP non-blocking fix" — verify before citing as open.
Recommendation: **ARCHIVE to `archive/incidents/`.**

### C13. `docs/UI_UX_IMPLEMENTATION_PLAN.md` — 213 lines / 13.5 KB
Function: 4-phase UI/UX plan (category colors -> dual-system consolidation -> glass a11y -> loading/SEO), 8-12 sprints. Based on missing `UI_UX_DESIGN_REPORT.md`.
Type: PLAN.
Currency: Partially done (`category-colors.ts`, `DESIGN_SYSTEM.md` exist); treat as backlog, not status.
Recommendation: **ARCHIVE to `archive/plans/`.** Extract undone backlog into new design-system doc.

### C14. `docs/design-proposal.md` — 154 lines / 6.6 KB
Function: Visual refresh proposal: indigo/amber, Reem Kufi 700-900, bento grids, motion; ~15 files, 4-5h estimate.
Type: PLAN (proposal).
Currency: Point-in-time; check against current `globals.css` before reuse.
Recommendation: **ARCHIVE.** Verify completion before executing.

### C15. `docs/implementation-plan.md` — 277 lines / 13.5 KB
Function: 5-stage design-refresh implementation companion to design-proposal (~4-5h): tokens/typography -> bento -> polish.
Type: PLAN.
Currency: Verify completion first.
Recommendation: **ARCHIVE with design-proposal.** MERGE the two if revived (they are a pair).

### C16. `docs/ENHANCEMENT_PLAN.md` — 1782 lines / 74 KB
Function: 6-feature FE/BE plan Jul 2026 (testing, publishing, monitoring, analytics, scan-from-image, uploads/dedup) with costs/timelines.
Type: PLAN.
Currency: Outdated premise §1 claims "zero automated tests" — now 2000+ tests; costs/timelines stale.
Recommendation: **ARCHIVE.** Re-estimate from current test/CI baseline if revived. SPLIT by feature if revived (single 1782-line file is unreviewable).

### C17. `docs/frontend-review-coverage-report.md` — 463 lines / 18 KB
Function: Review coverage 2026-08-26: 358 source files, 67 touched (19%), untouched domains listed.
Type: REPORT.
Currency: Stale after Sep-Oct perf phases.
Recommendation: **ARCHIVE.**

### C18. `docs/READINESS_ASSESSMENT.md` — 201 lines / 9.9 KB
Function: Production readiness 2026-07-15: 7.8/10, 44k lines, 637 tests, coverage thresholds unmet.
Type: REPORT.
Currency: Outdated counts/thresholds.
Recommendation: **ARCHIVE.**

### C19. `docs/performance-report.md` — 159 lines / 6.7 KB
Function: Phase 7 Lighthouse/perf audit 2026-08-26: LCP/CLS/TBT budgets, `startTransition`, AVIF/WebP, bundle table.
Type: REPORT.
Currency: Superseded by `perf-phase-00..07` series for evidence; budgets still valid.
Recommendation: **ARCHIVE report, KEEP budgets** by migrating table to new ops/perf doc.

### C20. `docs/integration-testing.md` — 241 lines / 10.5 KB
Function: Phase 10 live-backend integration guide + audit 2026-08-26: 120+ endpoints/22 modules, Playwright config, Docker+API prerequisites.
Type: GUIDE + REPORT.
Currency: Process still valid; results superseded by perf-phase E2E runs.
Recommendation: **ARCHIVE results, MERGE process** into new `e2e-qa.md`.

### C21-C27. `docs/perf-phase-00-baseline-report.md` (338 lines/34KB), `01-shell-report.md` (192/23KB), `02-auth-account-report.md` (388/42KB), `03-discovery-report.md` (268/20KB), `04-reader-report.md` (371/37KB), `05-content-surfaces-report.md` (98/9.6KB), `06-bayan-chat-report.md` (126/18KB), `07-billing-admin-report.md` (112/10KB) — 8 files, Sep 20-Oct 1
Function: Gated execution logs for MASTER_PLAN Phases 0-7. Each locks a slice: 00 baseline (commit 04461e1, local PG/Redis/API/FE), 01 shell/infra (middleware/CSP/offline SW fix, D12 lockstep), 02 auth/account (8 auth screens, rate-limit hardening), 03 discovery (`/`,`/explore`,`/discover`,`/book/[id]`,`/author`, G1-G6+G8, 262 files/2414 tests, 44 E2E), 04 reader (25/25 E2E + 11/11 a11y dev, 263 files/2463 tests, R4-05 fix), 05 library/requests/reviews/vocab/publish (29/29 green, 263 files/2471 tests), 06 AI chat (266 files/2504 tests), 07 billing/admin (bulk-upload/ingest/roles, presigned-upload D8). All reference missing `FRONTEND_100_PERCENT_MASTER_PLAN.md`.
Type: REPORTs (newest series, current foundation).
Currency: Current with stated qualifiers (e.g., Phase 4 prod E2E not re-run).
Recommendation: **ARCHIVE to `archive/perf-phases/` after extracting gates/budgets.** Do not maintain 8 logs as living docs; summarize into 1 perf + 1 QA table in new docs.

### C28. `tests/system-simulation-report.md` — 230 lines / 9.1 KB
Function: 18-phase Vitest simulation log 2026-07-09: 114 steps, 510 tests pass, 3 fixed bugs.
Type: REPORT.
Currency: Superseded — later suites report 2400-2500 tests / 263-266 files.
Recommendation: **ARCHIVE.**

---

## D. Backend `Bayan-backend-main/Bayan-backend-main/` (34 files)

### D1. `README.md` — 78 lines / ~4KB
Function: Canonical backend entrypoint. Defines stack (FastAPI/SQLAlchemy/Postgres/Redis/R2/Groq/Gemini), dual `Settings`/`AuthSettings` contract, conventions. First read for BE devs.
Type: LIVING.
Currency: Current; references `BAYAN_BACKEND_FIX_PLAN.md` not found (dangling).
Recommendation: **KEEP + FIX link.** Merge overview into new `docs/00-overview.md`.

### D2. `AGENTS.md` — 44 lines / ~2KB
Function: Agent/CI gates: `ruff check`, `ruff format --check`, strict `mypy`, canonical `pytest` invocation + fixtures policy. Normative quality gate.
Type: LIVING.
Currency: Current.
Recommendation: **KEEP.** Promote to `docs/05-operations/e2e-qa.md` appendix or keep standalone.

### D3. `tests/load/README.md` — 76 lines / ~3KB
Function: k6 load-suite operator guide (seed corpus, `run_k6.sh`, `compare_baseline.py` regression gate, rate-limit caveats, CI wiring).
Type: LIVING (guide).
Currency: Current.
Recommendation: **KEEP.** Merge into new `docs/05-operations/load-perf.md`.

### D4. `docs/security.md` — 147 lines / ~8KB
Function: Authoritative tenancy + `X-Tenant-ID` entitlement model (logical vs schema-per-tenant, admin override + audit, token-in-response R16 policy). Claims code-enforced decision record.
Type: LIVING (decision record).
Currency: Newest security source; supersedes token-storage claims in `communication-report.md`.
Recommendation: **KEEP.** Core of new `docs/06-security.md` + `docs/02-backend/auth-tenancy.md`.

### D5. `docs/RESTORE_RUNBOOK.md` — 117 lines / ~5KB
Function: Backup/restore ops runbook (`pg_dump -Fc` worker loop, `verify_backup`, manual restore, CI round-trip idea, P4-9 DoD).
Type: LIVING (runbook).
Currency: Partially current — P4-9 checklist has 1 unchecked item (live `pg_dump` restore smoke test).
Recommendation: **KEEP + COMPLETE checklist.** Merge into `docs/02-backend/ops.md`.

### D6. `docs/SETUP.md` — 202 lines / ~6KB
Function: Full-stack local setup (backend + Next.js frontend, env vars, Docker services, test commands, mermaid topology).
Type: LIVING.
Currency: Partially stale — layout (`backend/...`/`frontend/...`, `REMEDIATION_PLAN.md`, `adr/`, `erd/`, `deployment_guide.md (planned)`) does not match current single-repo layout.
Recommendation: **KEEP + FIX paths.** MERGE with frontend `docs/SETUP.md` into single `local-dev.md` (two SETUPs today is a bug).

### D7. `docs/SYSTEM_ASSESSMENT.md` — 405 lines / ~17KB
Function: 2026-07-15 full-stack assessment (LOC/layer tables, mypy/ruff, test coverage, auth/bot/worker findings, phased roadmap).
Type: REPORT.
Currency: Superseded — counts (503 BE files, 36 migrations, 140 paths) predate Aug/Sep (650 modules, 38 revisions, 143 endpoints); ruff 76 errors fixed since.
Recommendation: **ARCHIVE.**

### D8. `docs/TENANCY_PHASE_2_PLAN.md` — 95 lines / ~5KB
Function: Unstarted epic plan for F2 tenant hardening (backfill `tenant_id` on 13+ tables, repo-scope helper, cleanup migration). Explicitly non-blocking, defers to Phase-1 enforcement in `docs/security.md`.
Type: PLAN (pending).
Currency: Still pending, not stale.
Recommendation: **KEEP as backlog** in new `auth-tenancy.md` appendix until scheduled, then archive.

### D9-D22. `reports/architecture/*.md` — 14 files, 2026-08-03, Graphify 9265 nodes / 37460 edges (all REPORTs, collectively summarized by COMPREHENSIVE_SYSTEM_REPORT)
- `ARCHITECTURE_REPORT.md` (~18KB/222 lines). Function: Top-level Clean/Hexagonal validation (0 import cycles, layer LOC, shared hub `result/ids/errors`). Recommendation: ARCHIVE, keep synthesis.
- `BACKEND_ARCHITECTURE_REPORT.md` (~7KB/97). Function: Backend layer walkthrough (composition root, string-DI, domain purity, 3 processes). Recommendation: ARCHIVE, migrate layer diagram to new `01-architecture.md`.
- `FRONTEND_ARCHITECTURE_REPORT.md` (~5KB/60). Function: Backend-repo proxy of frontend contract (Next.js 16/Zustand/Tailwind + Telegram handlers). No live FE source audited. Recommendation: ARCHIVE (derivative).
- `API_REPORT.md` (~6KB/78). Function: 143 endpoints / 29 routers inventory; flags no versioning, 3x rate limiters, duplicated pagination, thin error contracts. Newer truth vs older 160-endpoint reports. Recommendation: ARCHIVE, carry findings to contract doc.
- `DATABASE_REPORT.md` (~7KB/76). Function: 44-table ORM audit (legacy vs central auth duality, 0 `relationship()` legacy, sparse indexes, linear 38-revision Alembic chain). Recommendation: ARCHIVE, migrate ER delta to new `data.md`.
- `PERFORMANCE_REPORT.md` (~5KB/69). Function: Async/pool/cache audit; top finding no app-level cache + N+1 + OFFSET + unbounded harvest fan-out (P1-P9). Recommendation: ARCHIVE, carry P1-P9 to perf backlog.
- `DEPENDENCY_REPORT.md` (~11KB/167). Function: Import-graph coupling (fan-in/fan-out leaders, port->adapter map, dead modules, hidden coupling). R1 dead-list partially corrected by COMPREHENSIVE §2.8. Recommendation: ARCHIVE.
- `VISUALS.md` (~5KB/82). Function: Graph artifact index + regeneration/viewer guide (`.graphify/graph.json` 24.6M, GraphML/SVG/HTML/wiki/studio). Tooling guide. Recommendation: ARCHIVE or move to `archive/` tooling note.
- `KNOWLEDGE_GRAPH_REPORT.md` (~5KB/80). Function: Graph build/quality meta-report (node/link mix, god nodes `AppError/Result`, 408 communities, 6 hyperedges). Recommendation: ARCHIVE.
- `SYSTEM_HEALTH_REPORT.md` (~6KB/102). Function: Readiness snapshot + 7-dimension scorecard (Arch 8.5...Perf 6.0) + Top-10 remediation. Source for COMPREHENSIVE §8. Recommendation: ARCHIVE, carry Top-10 to backlog.
- `REFACTORING_PLAN.md` (~7KB/119). Function: Sequenced R1-R24 plan (housekeeping->isolation->capability->hardening) with dependencies/metrics. Largely unexecuted, still actionable. Recommendation: KEEP as backlog appendix until scheduled, then archive.
- `CALL_FLOW_REPORT.md` (~21KB/282). Function: Traced entry-surface flows (HTTP/Telegram/worker): auth, register + C2/C3/C7/C8 findings (dual-repo login, refresh-reuse untested). Recommendation: ARCHIVE, migrate flow diagrams to new architecture doc.
- `SECURITY_REPORT.md` (~6KB/71). Function: Auth/JWT/RBAC/secrets/CORS/input/supply-chain audit; 9 findings S1-S9 (HS256, role-flag admin, ContextVar leak). Recommendation: ARCHIVE, migrate S1-S9 to `06-security.md` backlog.
- `CODE_QUALITY_REPORT.md` (~5KB/73). Function: LOC/duplication/smell register (846-line `setup_features()`, 657-line `SqlalchemyBookRepo`, 9 dead modules). Recommendation: ARCHIVE, carry smells to backlog.

### D23. `COMPREHENSIVE_SYSTEM_REPORT.md` — ~26KB/280 lines
Function: Synthesis of all 14 architecture reports. Lists 36 errors/flaws (E1-E36) + sequenced remediation. Single entry to the 14-file set.
Type: REPORT (synthesis).
Currency: Newest architecture synthesis; supersedes reading the 14 individually.
Recommendation: **ARCHIVE but keep indexed** as `archive/architecture/` entrypoint. Extract E1-E36 into backlog.

### D24. `COMPONENT_STATUS_REPORT.md` — ~60KB/787 lines
Function: 2026-07-12 live-tested inventory (174 DI components healthy, 160 endpoints via OpenAPI+HTTP).
Type: REPORT.
Currency: Superseded — 160 endpoints / 174 components / 45 tables predate 143-endpoint Aug graph + Sep Phase 0-5.
Recommendation: **ARCHIVE.**

### D25. `PROGRESS_REPORT.md` — ~15KB/265 lines
Function: 2026-07-12 bugfix/test progress (871->1001 pytest pass, BUG-1..BUG-9 ledger, 20 test files fixed).
Type: REPORT.
Currency: Superseded by `PHASE_0_5_COMPLETION_REPORT.md` (1787 passed, 0 failed).
Recommendation: **ARCHIVE.**

### D26. `SIMULATION_REPORT.md` — ~5KB/90 lines
Function: 2026-07-12 consolidated endpoint-simulation ledger (5 runs, 68.6%->86.9%, DateTime `timestamptz` root-cause). Self-declared consolidated; originals in `docs/archive/`.
Type: REPORT.
Currency: Superseded — claims HEALTHY at 86/99 sim + 214 mypy errors; predates green CI.
Recommendation: **ARCHIVE.**

### D27. `PHASE_0_5_COMPLETION_REPORT.md` — ~12KB/143 lines
Function: 2026-09-02 verification vs completion plan (P0-P1 complete, P3 ~85%, P4 ~80%, P5 ~30% with per-item evidence). Newest completion status in backend set.
Type: REPORT.
Currency: Current as status snapshot.
Recommendation: **ARCHIVE to `archive/` after extracting open P4/P5 items** into new overview backlog.

### D28. `DATABASE_SYSTEM_REPORT.md` — ~10KB/184 lines
Function: Mixed 42-table + ingestion-pipeline ("immigration") guide with issues-fixed section. Part guide, part log.
Type: GUIDE + REPORT.
Currency: Partially stale — says 36 migrations / Neon; newer reports say 38 revisions.
Recommendation: **SPLIT:** migrate guide halves to new `docs/02-backend/data.md`, archive fixed-issues log.

### D29. `INTERNAL_CONNECTIONS_REPORT.md` — ~11KB/184 lines
Function: Port->adapter + DI wiring audit with fixed/activated flags (FileStorage, Quota, NotificationDispatcher, RateLimiter, Search, Queue).
Type: REPORT.
Currency: Likely superseded — describes fixes already assumed done by Aug architecture set; billing still mock.
Recommendation: **ARCHIVE.** Verify wiring from code for new architecture doc, not from this log.

### D30. `communication-report.md` — ~17KB/429 lines
Function: Frontend↔backend contract reference (REST `/api/v1`, WS, SSE chat, Google OAuth trace, token handling). Snapshot-flavored contract.
Type: GUIDE (contract) but stale in parts.
Currency: Partially outdated — token storage (`sessionStorage refresh`) contradicts `docs/security.md` §5 (in-memory access + httpOnly `bayan_refresh`); WS `?token=` contradicts R11 first-frame-only rule.
Recommendation: **SPLIT:** archive OAuth trace/logs, migrate corrected REST/WS/SSE tables to new `04-contracts/` after fixing token sections.

### D31. `mobile_web_development_report.md` — ~56KB/1826 lines
Function: Client-build bible (API ref, auth, data models, Android/iOS/web architecture, design system, push, offline, roadmap, security checklist). Cites SvelteKit reference client.
Type: GUIDE (client).
Currency: Partially outdated — SvelteKit reference vs current Next.js frontend; pre-Phase-5 API assumptions.
Recommendation: **SPLIT:** keep API/model/offline/security checklists after rebasing to Next.js, archive SvelteKit-specific halves.

### D32. `PROJECT_MAP.md` — ~75KB/1068 lines
Function: Self-declared backend single source of truth (system overview, directory/domain maps, data flow, deployment). Intended living map.
Type: LIVING (intended) but stale in parts.
Currency: Stale parts — `zamzam-bot/` paths, 36 migrations, SvelteKit, `SAAS_TRANSFORMATION_PLAN`/`Bayan_Fix_Plan` root files no longer present. Use Aug reports + README for current counts.
Recommendation: **SPLIT by force** (1068 lines unmaintainable): `00-overview.md` + `02-backend/{api,data,worker-bot,ops}.md`. Then DELETE original or keep 20-line pointer.

### D33. `Bayan-Diagnostic-Report-EN.md` — ~16KB/246 lines
Function: 2026-07-19 Railway incident diagnosis (Google sign-in `No response from server` = `NEXT_PUBLIC_API_BASE_URL` not baked at build + CSP `connect-src`; super-admin email env mismatch). Incident record + fix.
Type: REPORT (incident).
Currency: Valid as incident record; fix may/may not be applied — verify Dockerfile `ARG` before closing.
Recommendation: **ARCHIVE to `archive/incidents/`.** Verify fix, then close.

### D34. `scan_results/SYSTEM_SCAN_REPORT.md` — ~10KB/251 lines
Function: 2026-06-30 env/test bring-up log (719 passed, `.env` creation, Docker, `zamzam_test` DB).
Type: REPORT.
Currency: Superseded — `zamzam-*` naming, 724-test scale predate `bayan_test` + 1787-test Sep state; historical only.
Recommendation: **ARCHIVE.**

---

## E. Reorganization strategy (merge / split)

Problem: two `PROJECT_MAP.md`, two `docs/SETUP.md`, two `docs/SYSTEM_ASSESSMENT.md`, `API_CONTRACT v2.8` vs `PROJECT_MAP 3.0-final`, endpoint counts 137/143/200+, docs assume `backend//frontend/` layout, dangling refs, 1782-line ENHANCEMENT_PLAN + 1068-line PROJECT_MAP + 2174-line API_CONTRACT unreviewable as single files, 8 perf-phase logs + 14 architecture reports will rot if kept living.

Target (single `docs/` at workspace root, `archive/` read-only):

```
docs/
  00-overview.md               # MERGE both READMEs + both PROJECT_MAP overviews (thin, pointers only)
  01-architecture.md           # MERGE frontend ARCHITECTURE.md + backend BACKEND_ARCHITECTURE_REPORT + COMPREHENSIVE §1 + CALL_FLOW diagrams
  02-backend/{setup,api,auth-tenancy,data,worker-bot,ops}.md  # SPLIT backend PROJECT_MAP; MERGE SETUP+RUN_BACKEND_LOCALLY+deployment_guide+RESTORE_RUNBOOK+security.md+D8 plan
  03-frontend/{setup,routes,state-data,i18n,offline-pwa,design-system}.md  # SPLIT frontend PROJECT_MAP; MERGE DESIGN_SYSTEM+ERROR_CODES+E2E_CHECKLIST
  04-contracts/API_CONTRACT.md # PROMOTE handoff/API_CONTRACT to single binding contract, regen to v3.0, SPLIT appendix if needed
  05-operations/{local-dev,e2e-qa,load-perf,deploy}.md  # MERGE E2E_CHECKLIST+tests/load/README+perf budgets (not logs)+AGENTS gates
  06-security.md               # MERGE backend docs/security.md + frontend security-audit CSP + SECURITY_REPORT S1-S9 + unresolved MEDIUMs
  07-decisions/ADR-*.md        # NEW: R16 token, tenancy, presigned-upload D8, SMTP non-blocking, WS auth
archive/
  audits/ plans/ incidents/ perf-phases/ architecture/
  README.md                    # index: date, scope, superseded-by per file
```

Merge list: SETUP+RUN_BACKEND_LOCALLY; deployment_guide(FE+BE); design-proposal+implementation-plan (pair); 14 architecture -> 1 synthesis pointer; 8 perf-phases -> 1 perf table + 1 QA table.
Split list: backend PROJECT_MAP (1068) -> 5 files; frontend PROJECT_MAP (317) -> 3 files; API_CONTRACT (2174) -> core + appendix; DATABASE_SYSTEM_REPORT / communication-report / mobile_web_development_report -> guide halves vs log halves; ENHANCEMENT_PLAN (1782) -> per-feature if revived.

## F. Execution plan — 6 phases (code-verified, gated, reversible)

Principles: (1) code is truth — every doc claim cites a file:line or a run log; (2) no history rewrite — reports move with `git mv`, never edited; (3) gates block progress — a phase is DONE only when its exit checks pass; (4) small diffs — one PR per phase.

### Phase 0 — Freeze & capture baseline (read-only, ~0.5 day)
Goal: replace all disputed counts with run evidence at a pinned commit.
1. `git rev-parse HEAD` (expect `c2b2996`), `git status --short` must show only this plan file. Tag `docs-baseline-2026-10-10`.
2. From code (no test run needed): regenerate §0 tables — `find app -name page.tsx | sort`, `ls lib/api lib/stores lib/hooks lib/i18n`, `grep -c NEXT_PUBLIC .env.example`, `ls presentation/api/routers/*.py`, `grep -rh "@router\." | wc -l`, `grep -rh __tablename__ | sort -u`, `ls migrations/versions/*.py | wc -l`. Save output to `docs/_evidence/baseline-counts.txt`.
3. Live runs (record versions + pass/fail, do not fix): FE `pnpm tsc --noEmit`, `eslint .`, `node scripts/validate-i18n-keys.mjs`, `vitest run`, `playwright test --list`; BE `ruff check`, `ruff format --check`, `mypy`, `pytest -q`. Save logs to `docs/_evidence/`. Export BE OpenAPI (`/openapi.json`) to `docs/_evidence/openapi.baseline.json`.
4. Exit: `baseline-counts.txt` + OpenAPI snapshot + tool logs committed. If any run fails, log it — do not fix in Phase 0.

### Phase 1 — Archive & delete (safe moves only, ~0.5 day)
Goal: clear the living tree without losing history.
1. Create `archive/{audits,plans,incidents,perf-phases,architecture}/` + `archive/README.md` (table: file, date, scope, superseded-by, code-truth pointer to §0).
2. `git mv` every file marked ARCHIVE in §A–D (all REPORTs, `perf-phase-*`, 14 `reports/architecture/*`, old assessments, `PHASE3_REPORT`, `RAILWAY_DIAGNOSIS`, `Bayan-Diagnostic-Report`, `SYSTEM_SCAN_REPORT`, root audits `FULL_SYSTEM/DEEP_INTEGRATION/FRONTEND_DEEP/QA_E2E`). Keep `COMPREHENSIVE_SYSTEM_REPORT.md` as `archive/architecture/00-index.md`.
3. Keep active: `BAYAN_FIX_PLAN.md` (R1-R30), `BAYAN_FRONTEND_BACKEND_LINKING_PLAN.md`, `FRONTEND_100_PERCENT_MASTER_PLAN.md`, `TENANCY_PHASE_2_PLAN.md`, `REFACTORING_PLAN.md` — move to `archive/plans/active/` with status header (open items + code pointer, e.g., R1 DONE per `reader_router.py:317`).
4. DELETE `bi.md`, `bix.md`, `HHH.md` via `git rm` (consumed prompts; rationale + content summary already in §A1–A3). If vetoed, move to `archive/plans/consumed/` instead.
5. Exit: `git status` shows only renames/deletes; `find . -name "*.md" -not -path "./archive/*" -not -path "./node_modules/*"` returns only the ~15 LIVING files + this plan; all old links still resolve via git history.

### Phase 2 — Regenerate the contract (code truth, ~1 day)
Goal: one binding API contract to replace v2.8-vs-3.0-final-vs-code confusion.
1. From `docs/_evidence/openapi.baseline.json`: build endpoint inventory grouped by router prefix (§0.2 list). Diff vs `docs/handoff/API_CONTRACT.md` D1–D18; classify each delta as added/removed/renamed/behavior-changed.
2. Verify auth/transport from code, not docs: `client.ts` (cookie vs header mode), `middleware.ts` (protected/public lists), `websocket_router.py` (first-frame auth, origin check), `chat_router.py` (SSE), `local_storage_router.py` / `presigned-upload.ts` (D8 flow). Correct the two known-false sections (`sessionStorage refresh`, WS `?token=`).
3. Publish `docs/04-contracts/API_CONTRACT.md` v3.0 (core) + `appendix-error-codes.md` (from `ERROR_CODES.md` + `ErrorBody` in `client.ts`) + `openapi.v3.0.json` snapshot. Stamp `API_CONTRACT_VERSION: 3.0` + `git rev` + generation date. Old v2.8 moves to `archive/`.
4. Exit: contract version == code routers; every endpoint row cites a router file:line; FE `contract-verify.spec.ts` passes against local BE or delta is logged as known-gap.

### Phase 3 — Write the new docs (from code, ~2–3 days)
Goal: minimal living set per §E target tree. Each file cites code paths; no claim copied from an archived doc without re-verification.
1. `docs/00-overview.md`: merge both READMEs + both PROJECT_MAP overviews (thin, ≤150 lines, pointers only). Include §0 stack table + service map (`:3000→:8000→PG/Redis`, bot `:8080`, worker `:9090`) from `docker-compose.yml` + both Dockerfiles.
2. `docs/01-architecture.md`: merge frontend `ARCHITECTURE.md` layer rules + backend Clean/Hexagonal layout (`domain/application/infrastructure/presentation/entrypoints/config`) + call-flow diagrams re-traced from `CALL_FLOW_REPORT` claims against current routers + tenant backstop diagram from `settings.py:126-153`.
3. `docs/02-backend/*` (split ex-1068-line PROJECT_MAP): `setup.md` (fix `backend/...` paths), `api.md` (router→prefix table from Phase 2), `auth-tenancy.md` (from `docs/security.md` + `auth_settings.py` + `COOKIE_SECURE`), `data.md` (53-table list + 56-migration chain + guide halves of `DATABASE_SYSTEM_REPORT`), `worker-bot.md` (entrypoints + jobs + Telegram handlers), `ops.md` (deploy + `RESTORE_RUNBOOK` + P4-9 checklist completion).
4. `docs/03-frontend/*` (split ex-317-line PROJECT_MAP): `routes.md` (18 entries + middleware gates), `state-data.md` (33 API modules + 16 stores + 39 hooks + error-code appendix), `i18n.md` (10 locales, 1763-key `en.json`, validate script), `offline-pwa.md` (SW/IndexedDB/offline routes from code + `public/sw.js`), `design-system.md` (expand `DESIGN_SYSTEM.md`, absorb verified parts of `design-proposal` only after `globals.css` check).
5. `docs/05-operations/*`: `local-dev.md` (merge the two SETUPs + `RUN_BACKEND_LOCALLY`, fix double-nested paths), `e2e-qa.md` (`E2E_CHECKLIST` + `AGENTS.md` gates + `integration-testing.md` process), `load-perf.md` (`tests/load/README` + Phase 7/Lighthouse budgets only), `deploy.md` (expand `deployment_guide` with FE bake-time `ARG`s + Railway `NEXT_PUBLIC_API_BASE_URL` pitfall from `Bayan-Diagnostic-Report-EN`).
6. `docs/06-security.md` + `docs/07-decisions/ADR-*.md`: merge `docs/security.md` + CSP table + S1–S9 + unresolved MEDIUMs (offline/IDB/WS/admin-limiter/prefs); ADRs for R16 token, tenancy backstop, D8 presigned upload, SMTP non-blocking, WS auth.
7. Exit: each new file has a `Verified against` header (commit + commands); no dangling refs (`grep -rn "REMEDIATION_PLAN\|SYSTEM_AUDIT_REPORT.md\|UI_UX_DESIGN_REPORT\|FRONTEND_100_PERCENT_MASTER_PLAN.md"` returns only archive pointers).

### Phase 4 — Gates & wiring (~0.5 day)
1. Re-run Phase 0 tool gates; doc build/lint must be green. Add CI job: (a) doc-link check, (b) `API_CONTRACT_VERSION` bump required when `presentation/api/routers/*` or `migrations/versions/*` change, (c) i18n key check.
2. Review: one reviewer per `02-backend`, `03-frontend`, `04-contracts`, `05-operations/06-security`. Each finding must cite code.
3. Exit: CI green; review sign-offs recorded in PR.

### Phase 5 — Cutover & retirement (~0.5 day)
1. Replace root pointers: both `README.md` point to `docs/00-overview.md`; both `PROJECT_MAP.md` shrink to ≤20-line pointers (or `git mv` to archive after a release). Delete `bi/bix/HHH` if deferred in Phase 1.
2. Close or re-file active plans: FIX_PLAN R1–R4 marked DONE with code cites (R1 `reader_router.py:317`); remaining R-items become tracked issues; LINKING_PLAN flag-flip rule merged into `04-contracts`.
3. Final `git log --stat` review + tag `docs-v3.0`. Schedule: contract regen on every router/migration change; full doc audit only when §0 counts drift.
4. Exit: living tree = `docs/` + thin READMEs + `AGENTS.md` + `tests/load/README.md`; everything else lives in `archive/` with an index; this plan file moves to `archive/plans/` as completed.
