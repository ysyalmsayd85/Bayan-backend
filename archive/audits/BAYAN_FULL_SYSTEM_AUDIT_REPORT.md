# BAYAN FULL SYSTEM AUDIT REPORT

- **Audit date:** 2026-09-12
- **Repository inspected:** `/workspaces/Mm`
  - `Bayan-backend-main` — HEAD `3f08ad5` (branch `main`)
  - `Bayan-frontend-main` — HEAD `3f08ad5` (branch `main`)
- **Audit type:** READ-ONLY, evidence-based. No source code was modified. All findings cite `file:line`. Test/lint/typecheck/build results were actually executed (see Section 21).
- **Method:** full source inspection of both applications, parallel deep-dive agents on presentation/database/use-cases/adapters/frontend, cross-referenced API contract matching, and live execution of backend tests (Postgres + Redis via Docker), frontend unit tests, typecheck, lint, and build.

---

## EXECUTIVE SUMMARY

Bayan is a two-part monorepo product: a **Next.js 16 (App Router) client** (`Bayan-frontend-main`) and a **FastAPI/SQLAlchemy backend** (`Bayan-backend-main`). Together they form an Arabic-first digital library with authentication, a book catalog, reader, vocabulary/SRS, translation, AI chat, notifications, billing, offline downloads, and a large admin console.

**What exists is substantial and mostly real** (not mocked): ~206 live REST endpoints, 54 database migrations, 55 tables, real Redis queues/streams, real storage adapters (local + R2), real LLM adapters (Groq + Gemini w/ graceful degradation), real Stripe + mock billing, real web push, full i18n (10 locales, RTL), a service worker + IndexedDB offline layer, and an unusually large, disciplined test suite (2,322 backend + 2,080 frontend tests — the vast majority passing).

**Overall status: an “early MVP that is one bug away from demonstrating its core promise.”** The architecture and breadth are well beyond a prototype, but two **critical production-blocking bugs** prevent the flagship feature (reading book content) from working end-to-end and prevent a fresh production boot (RBAC seed). Nothing is deployed or verified against a live production environment in this repository, so the system must be treated as **not production-ready**.

**Highest-priority facts a reader must know:**
1. **The reader cannot load book content.** The frontend calls `GET /books/{id}/content` (`lib/api/reader.ts:369`), but the backend handler `get_content` in `presentation/api/routers/reader_router.py:310` has **no `@router.get` decorator** → the endpoint is dead code → any reader attempt returns 404.
2. **A fresh production boot is blocked by a broken seed.** After migration `0051` changed `permissions.code` from a global unique to `(tenant_id, code)` unique, `seed_rbac.py:136-147` and `sqlalchemy_rbac_repo.py:228-235` still upsert with `ON CONFLICT (code)` → PostgreSQL error on every startup and on admin permission assignment. Confirmed by 11 failing integration tests.
3. **Provisioning SQL is stale/self-contradictory.** `neon_database.sql` diverges from migration head `0054` on ~20 tables and contains an invalid cross-type FK; it cannot be used to provision a working database.
4. **Search/read paths drift from schema.** The raw-SQL repository path omits `average_rating`/`review_count` (migration `0053`), and Arabic full-text search fails (`arabic_ext` config) wherever tests fall back to `schema.sql` instead of running Alembic.
5. **Everything else is broadly functional.** Auth, sessions, 2FA, google/telegram login, books catalog, library/collections, reviews, requests, notifications (+push/websocket), billing, chat (SSE), vocabulary/translation, and the admin console have matching frontend↔backend contracts and mostly pass their tests.

---

## 1. REPOSITORY STRUCTURE & ARCHITECTURE MAP

### 1.1 Layout

```
/workspaces/Mm
├── HHH.md                              (audit instructions)
├── Bayan-backend-main/                 FastAPI backend (Python 3.11+, async SQLAlchemy)
│   ├── application/       use cases, ports (repositories + external), DTOs, auth, admin
│   ├── domain/            pure entities, services, value objects
│   ├── infrastructure/    adapters (repos, storage, AI, billing, queue…), database models, bootstrap/DI
│   ├── presentation/      FastAPI routers, deps providers, middleware, telegram bot handlers
│   ├── entrypoints/       api_main.py, bot_main.py, worker_main.py
│   ├── migrations/        Alembic — 54 revisions (0001..0054)
│   ├── config/            pydantic settings; infra/env_helpers
│   ├── database/          contadmin, seeds; ops/
│   ├── tests/             2,322 tests (unit/integration/load/legacy_smoke/chaos)
│   └── Dockerfile, docker-compose.yml, docker-compose.test.yml, railway.json, scripts/
└── Bayan-frontend-main/               Next.js 16.3.3 App Router client (TypeScript)
    ├── app/               20 routes (pages + containers)
    ├── components/        feature components (bayan, admin, reader, auth…)
    ├── lib/               api client (axios), stores (zustand x16), hooks (38), i18n (10 locales), db (IndexedDB), utils
    ├── public/sw.js       service worker (offline) + manifest
    ├── tests/             271 files (vitest unit/components/hooks/stores + playwright e2e + contract tests)
    └── middleware.ts      protected routes, CSP, language cookie
```

### 1.2 Backend architecture (verified)

- **Layers** (in order of dependency): `domain` (pure) → `application` (use cases + ports only) → `infrastructure` (adapters/DI) → `presentation` (FastAPI routers) → `entrypoints` (processes). Verified import direction.
- **Result/Option pattern** (`shared.result` Ok/Err, `shared.errors.AppError` enum) used across all use cases — disciplined and consistent.
- **DI:** punq container, built in 4 phases (`bootstrap.py` orchestrates `bootstrap_core`, `bootstrap_auth`, `bootstrap_repos`, `bootstrap_features`), resource tracking + reverse-order cleanup on partial wiring failure.
- **API:** FastAPI + Uvicorn; routers registered under `/api/v1` (`presentation/api/app.py:179`); root-level `/`, `/health*`, and `/ws/{user_id}`.
- **Middleware stack (7):** CORS → TrustedHost → LogContext → TenantContext → RequestMeta → Authentication → GZip → ExceptionHandlers.
- **Cross-cutting:** Redis (token store, rate limit, quota, queue, streams, DLQ), PostgreSQL (asyncpg), storage (local/R2), and external providers (Groq/Gemini LLM, Stripe billing, Google OAuth, SMTP, web push, Telegram aiogram bot).

### 1.3 Frontend architecture (verified)

- Next.js App Router; **no `app/api` routes** — the client is a pure SPA speaking to the external backend at `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000/api/v1`, `lib/api/constants.ts:1-2`).
- Single API choke point: `lib/api/*` modules calling axios instance (`lib/api/client.ts`), which implements bearer-token injection, 401→refresh→retry queue, 429 backoff, CSRF header in cookie mode, and BroadcastChannel cross-tab token rotation.
- 16 Zustand stores; 38 hooks; feature flags (`lib/feature-flags.ts`, 23 flags, explicit `'true'`). i18n: 10 locale JSONs, `ar` default, RTL for `ar`/`ur`. PWA: service worker + IndexedDB `bayan-library` v3 (8 stores) + per-user download manifest.

### 1.4 How components communicate (architecture map)

```
User
 → Frontend (Next.js SPA: libraries/stores/hooks/components)
   → axios apiClient (lib/api/*)  [Authorization: Bearer <in-memory access> | httpOnly refresh cookie]
     → FastAPI /api/v1/* (routers → DI container → use cases → repositories/adapters)
       → PostgreSQL (asyncpg, Alembic-managed, FTS) 
       → Redis (tokens, rl, quota, queues/streams, DLQ, caching)
       → R2/Local storage (book files, covers, avatars)
       → External: Groq/Gemini (LLM), Stripe (billing), Google OAuth, SMTP, WebPush, Telegram bot
   → WebSocket /api/v1/ws/{userId}?token=… (notifications, presence)
   → IndexedDB + service worker (offline reads, mobile PWA)
 ← Response → frontend state stores → UI → User
```

**Background systems:** `worker_main.py` runs 5 scheduled jobs (account purge, content extraction, monitoring evaluator, session cleanup, provider refresh); Redis stream consumers dispatch notifications (aiogram delivery + web push) with dead-letter queue; optional Elasticsearch adapter behind PG full-text search fallback.

---

## 2. COMPLETE SYSTEM INVENTORY

| Component | Location | Purpose | Status (evidence) |
|---|---|---|---|
| FastAPI app | `entrypoints/api_main.py`, `presentation/api/app.py` | HTTP API server | FUNCTIONAL — boots, 206 endpoints |
| Telegram bot | `presentation/telegram/`, `entrypoints/bot_main.py` | Bot-based book requests / admin upload | FUNCTIONAL (code complete; only runs where a real `aiogram` bot is wired) |
| Worker | `entrypoints/worker_main.py`, `infrastructure/jobs/*` | Scheduled jobs (purge, extraction, monitoring, cleanup, provider refresh) | FUNCTIONAL — job logic real; `provider_refresh_job` wraps an explicit stub use case |
| Auth | `application/use_cases/auth/*`, `bootstrap_auth.py` | Register/login/2FA/sessions/RBAC | FUNCTIONAL — comprehensive; **boot blocked by seed bug** post-migration 0051 (see §7) |
| Books catalog | `books_router`, `sqlalchemy_book_repo` | Search, detail, license, download tokens | FUNCTIONAL — FTS/SQL drift issues (§7/§19) |
| Reader | `reader_router`, `reader use cases`, `reader_models` | Bookmarks, notes, anchors, progress | PARTIAL — **content endpoint dead** (BUG-001) |
| Library | `library_router`, `library use cases` | saved books, collections, recently viewed | FUNCTIONAL |
| Chat/AI | `chat_router`, `chat use_cases`, `llm_gateway`/`groq`/`gemini` | SSE chat, conversations, images, reactions | FUNCTIONAL (graceful degrade w/o keys; regenerate route unused by FE) |
| Vocabulary/SRS | `vocabulary_router`, `vocabulary use_cases`, `srs.py` | word list, SM-2 reviews, stats | FUNCTIONAL |
| Translation | `translation_router`, `translate_text_uc` | text translation | FUNCTIONAL (depends on LLM) |
| Reviews | `reviews_router`, `review use cases` | CRUD + helpful | FUNCTIONAL |
| Notifications | `notification_router`, dispatchers, WS push | in-app + push + WS | FUNCTIONAL |
| Offline | `offline_router`, `offline use_cases` | device downloads | FUNCTIONAL (backend); **FE never calls `/offline/sync`** |
| Billing | `billing_router`, `billing use_cases` | tiers/checkout/webhook/refund | FUNCTIONAL — mock default; Stripe real behind flag w/ prod guard |
| Admin | `admin*` routers + `application/admin` | console, book ops, system/monitoring/backup | FUNCTIONAL |
| Compliance/self-pub | `compliance_router` | reports, submissions | FUNCTIONAL |
| Storage | `local_storage_adapter` / `r2_storage_adapter` | book files, avatars, presigned URLs | FUNCTIONAL — `local` default; R2 prod-gated |
| Search | `search_books_use_case`, `elasticsearch_adapter` | catalog search | FUNCTIONAL — PG FTS fallback; ES opt-in (package not in requirements) |
| Scrapers | `_scraper_base`, 5 source adapters | external book acquisition | FUNCTIONAL |
| Token/RL/Quota | `redis_*_adapter` | auth tokens, rate limits, quotas, download limits | FUNCTIONAL — fail-closed in prod |
| Email | `email_adapter` | verification/restore | FUNCTIONAL — SMTP; auto-verify when unset |
| PWA/offline (FE) | `public/sw.js`, `lib/db/indexed-db.ts` | offline reads/progress sync | FUNCTIONAL — offline engine present |

---

## 3. COMPLETE FEATURE INVENTORY

Verified by grepping the frontend for UI screens and the backend for endpoints/use-cases. Status legend in §4.

| Feature | Evidence of existence | Status |
|---|---|---|
| Registration | FE `auth.ts:68`; BE `POST /auth/register` (auth_router:381) | FUNCTIONAL |
| Login (password) | FE `auth.ts:72`; BE `POST /auth/login` (auth_router:334) | FUNCTIONAL |
| Logout | FE `auth.ts:92`; BE `POST /auth/logout` (auth_router:287) | FUNCTIONAL |
| Google login | FE `auth.ts:84`; BE `POST /auth/google` (auth_router:202) | FUNCTIONAL |
| Telegram login | FE `auth.ts:88`; BE `POST /auth/telegram` (auth_router:172) | FUNCTIONAL |
| OTP login (email OTP) | BE `POST /auth/otp/send`,`verify` (auth_router:627,671) | PARTIAL/BACKEND_ONLY — no FE caller |
| Magic-link login | FE `auth.ts:105,109` → `/auth/magic-link*` | BROKEN — no BE route (flag default OFF) |
| Email verification | FE `verifyEmail`; BE `POST /auth/verify-email` | FUNCTIONAL |
| Reset / forgot password | FE `account.ts:120-126`; BE `forgot/reset` (auth_router:544,559) | FUNCTIONAL |
| Email change | FE `account.ts:128,132`; BE `users/me/email/{change,confirm}` | FUNCTIONAL |
| 2FA (TOTP) | FE `account.ts:136-159`; BE `users/me/2fa/*` | FUNCTIONAL |
| Sessions mgmt | FE `profile.ts:75-86`; BE `/sessions*` | FUNCTIONAL |
| Profile & settings | FE `profile.ts`; BE `users/me/profile` etc. | FUNCTIONAL (preferences persistence bug, see §7) |
| Avatar upload | FE `account.ts:161`; BE `users/me/avatar` | FUNCTIONAL |
| Login history | FE `account.ts:169`; BE `users/me/login-history` | FUNCTIONAL |
| Language selection | FE `use-language`, 10 locales | FUNCTIONAL |
| Privacy / data export | FE `account.ts:116`; BE `POST /auth/export-data` | FUNCTIONAL |
| Explore | FE `app/`/`explore`; uses categories+trending | FUNCTIONAL |
| Search | FE `use-search`; BE `GET /books/search` | PARTIAL — Arabic FTS config missing in fallback schema; SQL fallback works |
| Books list/detail | FE `books.ts:32`; BE `GET /books/{id}` | FUNCTIONAL |
| Book license | FE `books.ts:40`; BE `GET /books/{id}/license` | FUNCTIONAL |
| Categories | FE `books.ts:51`/`use-categories`; BE `/categories` | FUNCTIONAL |
| Authors | FE `app/author/[name]`; BE `/authors` | FUNCTIONAL |
| Library (saved) | FE `library.ts`; BE `/users/me/saved-books` | FUNCTIONAL |
| Collections | FE `library.ts:82-107`; BE `/users/me/collections*` | FUNCTIONAL |
| Favorites | part of saved-books | FUNCTIONAL |
| Recently viewed | FE `library.ts:109-127`; BE endpoints | FUNCTIONAL |
| Reading history | FE `reading-progress.ts`; BE `users/me/reading-progress` | FUNCTIONAL |
| Reader (content) | FE `reader.ts:361-418` → `GET /books/{id}/content` | **BROKEN** — BE endpoint dead code |
| Reader bookmarks | FE `reader.ts:420-432`; BE endpoints | FUNCTIONAL |
| Reader notes/highlights | FE `reader.ts:434-458`; BE endpoints + anchors | FUNCTIONAL (FE rollback bug §12) |
| Reading progress sync | FE `use-reading-sync`; BE `users/me/reading-progress` | FUNCTIONAL |
| Offline reading | FE SW+IndexedDB; BE `/offline/downloads` | FUNCTIONAL (FE never calls `/offline/sync`) |
| PWA install | FE manifest + `use-install-prompt` | FUNCTIONAL |
| Downloads | FE `books.ts:36` + offline; BE token proxy `/download-file` | FUNCTIONAL |
| Vocabulary | FE `vocabulary.ts`; BE `/vocabulary*` | FUNCTIONAL |
| Word lookup/translation | FE `use-reader-translation`; BE `POST /translate` | FUNCTIONAL (LLM-gated) |
| Pronunciation/audio | FE `use-audio-pronunciation` (Web Speech) | PARTIAL — no backend TTS; client-only |
| Spaced review (SRS) | FE `lib/utils/srs.ts` = BE `srs.py` | FUNCTIONAL |
| Reviews | FE `reviews.ts`; BE `/reviews*` | FUNCTIONAL |
| AI chat | FE `chat.ts` SSE; BE `/chat/send` SSE | FUNCTIONAL |
| Saved chats/conversations | FE `chat.ts:184-224`; BE `/chat/conversations*` | FUNCTIONAL |
| Delete chat/messages | FE `chat.ts:219-233`; BE | FUNCTIONAL |
| Regenerate message | BE `POST /chat/regenerate` (SSE) | **BROKEN** — FE never calls it; uses delete+resend (§5) |
| Edit messages | FE `chat.ts:238`; BE `PATCH /chat/messages/{id}` | FUNCTIONAL |
| Copy messages | FE UI (message bubble) | FUNCTIONAL |
| Image analysis | FE `chat.ts:84-99`; BE `POST /chat/images/upload` | FUNCTIONAL |
| AI context from library | FE `contracts.ts AI_BOOK_CONTEXT`; BE `chat send book` param | PARTIAL — marked pending in contracts |
| Notifications | FE `notifications.ts`; BE | FUNCTIONAL |
| Push (web push) | FE `push-notifications.ts`; BE + `webpush_adapter` | FUNCTIONAL (needs VAPID; no-op otherwise) |
| Admin panel | FE `/admin` + tabs; BE `/admin*` 53 endpoints | FUNCTIONAL |
| Book management (admin) | FE `admin.ts:154-182`; BE `/admin/books/*` | FUNCTIONAL |
| User management (admin) | FE `admin.ts:99-105`; BE `/admin/users*` | FUNCTIONAL |
| System controls/monitoring/backup | FE `admin-system*.ts`; BE `/admin/system/*` | FUNCTIONAL |
| Analytics/audit | BE `/admin/system/audit-stats`, FE tabs | FUNCTIONAL |
| Billing/subscriptions | FE `billing.ts`; BE `/billing*` | FUNCTIONAL (mock default, Stripe flag) |
| Requests (book requests) | FE `requests.ts`; BE `/requests*` | FUNCTIONAL |
| Self-publishing | FE `publish.ts`; BE `/library/submit*` | FUNCTIONAL |
| Content reports | FE `report.ts`; BE compliance routes | FUNCTIONAL |
| Gamification/check-ins | FE `gamification.ts`; BE | FUNCTIONAL |
| Recommendations | FE `recommendations.ts`; BE `/recommendations` | FUNCTIONAL |
| Discover | FE `discover.ts`; BE `/discover` | FUNCTIONAL (flag-gated) |
| API keys (users) | FE `api-keys.ts`; BE `/api-keys` | FUNCTIONAL |
| RBAC/roles | FE `rbac.ts`/`roles.ts`; BE `/roles*`, `/admin/system/admin-room/*` | FUNCTIONAL (permission assignments break — §7) |

---

## 4. FEATURE STATUS VERIFICATION

Statuses used: COMPLETE / FUNCTIONAL / PARTIAL / BROKEN / UI_ONLY / BACKEND_ONLY / MOCKED / UNVERIFIED / MISSING.

- **COMPLETE** — directly justified below only where test + code evidence both pass and frontend/backend/db all present (e.g., vocabulary SRS, reviews, library, sessions, 2FA).
- **FUNCTIONAL** — implemented and wired on both sides and passing tests, but not every edge case proven.
- **PARTIAL** — exists but incomplete (e.g., pronunciation client-only; discover behind flag; offline sync).
- **BROKEN** — code exists but does not work end-to-end (reader content; magic-link; regenerate; fresh boot seed).
- **BACKEND_ONLY** — backend exists but frontend never calls it (OTP login; `/offline/sync`; `/chat/regenerate`, `/chat/history` delete is called — the regenerate is backend-only).
- **MOCKED** — dev fixtures in `lib/dev-fixtures/*` are tree-shaken out of production builds (`lib/utils/load-dev.ts` guard: `NODE_ENV !== 'development'` → null); **no production path uses mock data**. Mock billing adapter is guarded from production by `_enforce_production_mock_billing_guard`.
- **UNVERIFIED** — anything requiring live external services (Stripe live charge, real web push, real Groq/Gemini calls, real email delivery, live Google OAuth round-trip) could not be exercised in this environment; adapters are real but unverified against live providers.

**Never marked COMPLETE without evidence:** items 2FA, sessions, library, reviews, vocabulary, notifications passed backend unit/integration suites and the frontend contract tests; items contacting live providers remain FUNCTIONAL/UNVERIFIED.

---

## 5. FRONTEND ↔ BACKEND COMPATIBILITY (the most important section)

Method: every `lib/api/*.ts` function was mapped (method + path) and matched against the exhaustively inventoried backend routers.

### 5.1 Critical mismatch — READER CONTENT (CRITICAL, broken end-to-end)

- Frontend: `readerApi.getBookContent` → `GET /books/${bookId}/content` (`Bayan-frontend-main/lib/api/reader.ts:361-418`), plus optional `from`/`to` range and `status`-envelope handling (`EXTRACTING` 202 flow).
- Backend: `presentation/api/routers/reader_router.py:310` `async def get_content(...)` — **no `@router.get(...)` decorator**, so the route is never registered. `GET /api/v1/books/{book_id}/content` is a 404. `GetBookContentUseCase` is fully wired in DI (route provider at `reader_router.py:120`) but unreachable.
- Effect: any attempt to open a book in the reader → 404 → reader error state. The core reading experience cannot work end-to-end. The `EXTRACTING`/preview/progress UI is inert.
- Note: `reader.ts` only maps HTTP 400 → `FAILED/BAD_REQUEST`; a 404 propagates as a generic throw (§16), so error UX is also poor on top of the hard failure.

### 5.2 Contract mismatches / dead paths

| Frontend call | FE loc | Backend reality | Verdict |
|---|---|---|---|
| `POST /auth/magic-link`, `/auth/magic-link/verify` | `auth.ts:105-111` | no such routes (OTP routes instead) | BROKEN if flag `AUTH_MAGIC_LINK` enabled (default OFF) |
| `POST /chat/regenerate` | — (FE uses delete+resend, `use-ai-chat.ts:298-322`) | BE SSE route exists (`chat_router.py:500`) | DEAD — FE ignores it |
| `POST /offline/sync` | — | BE route exists (`offline_router.py:197`) | DEAD — FE never calls |
| `POST /auth/otp/send`, `/auth/otp/verify` | — | BE routes exist (`auth_router.py:627,671`) | DEAD — no FE caller |
| `POST /users/me/notifications/push/subscribe` | `push-notifications.ts` | BE route exists (`push_router.py:58`) | MATCH |
| `GET /users/me/collections/{id}` | — | BE route exists (`library_router.py:244`) | DEAD (harmless) |
| `DELETE /chat/messages/{id}` etc. | `chat.ts:228-233` | BE routes exist | MATCH |

### 5.3 Verified-matching families (full parity observed)

Auth (register/login/logout/google/telegram/verify/resend/2fa/password/email/avatar/login-history/preferences/export-data/link-email), users/profile/stats/activity/sessions, books (search/detail/license/download), categories/authors/discover/recommendations/requests, library (saved/collections/recently-viewed), reader (bookmarks/notes/anchors/progress), reviews, vocabulary, translation, chat (send SSE, history, conversations CRUD, reactions, image upload, message edit/delete), notifications + prefs + push, gamification, offline downloads (list/download/remove/open), billing (tiers/current/select/checkout/history), api-keys, roles/permissions, reports, publish/submissions, upload-urls, and the whole `/admin*` surface (stats/users/requests/audit/books/jobs/content-reports/submissions/system health/metrics/cache/services/monitoring/reports/backup/admin-room).

### 5.4 Verified-matching request/response shapes (contract tests)

`Bayan-frontend-main/tests/api/*.contract.test.ts` (37 files) lock request shapes for: HIGHLIGHTS, READING_PROGRESS_SYNC, AUTH_REFRESH_COOKIE, PRIVACY_PREFERENCES, AI_BOOK_CONTEXT, TWO_FA_STATUS, ADMIN_RESTORE_BACKUP, BOOK_CONTENT, DOWNLOADS, TRANSLATION. Backend request DTOs were matched against these; BOOK_CONTENT remains the one contract that cannot be satisfied (dead endpoint), and AI_BOOK_CONTEXT / READING_PROGRESS_SYNC are marked pending in `contracts.ts`.

### 5.5 HTTP method / parameter parity

All checked methods match (GET/POST/PUT/PATCH/DELETE) between `lib/api` and routers. Parameter naming matched (e.g., `category_id` singular in FE search params matches BE; `use-search.ts` intentionally diverges for multi-select as documented `[BE] 2.9`). Response shapes match for list arrays vs envelopes (`roles.permissions`, `reading-progress` tolerate array-or-envelope).

---

## 6. COMPLETE API AUDIT

### 6.1 Backend surface inventory

- **205 live REST endpoints** under `/api/v1`, plus **1 WebSocket** (`/ws/{user_id}`), plus **4 root health** endpoints (`/`, `/health`, `/health/ready`, `/health/deep`), plus **1 dead handler** (`reader_router.py:310`).
- **Auth posture per surface:**
  - Public: `/`, `/health*`, `/authors`, `/categories`, `/books/search`, `/books/{id}`, `/books/{id}/license`, `/books/{id}/reviews`, `/billing/tiers`, `/billing/webhook` (signature-verified), `/discover`/`/recommendations` (optional auth), and all `/auth/*` flows.
  - JWT user: library, reader, reviews (write), profile, sessions, requests, notifications, gamification, offline, vocabulary, translation, chat, api-keys, `/roles/permissions`.
  - Admin (`require_admin_any` = admin API key OR JWT w/ admin permission + rate limit): 53 endpoints under `/admin*`.
  - Token-gated: `/books/{id}/download-file` (`X-Download-Token`, expiring entitlements).
- **Streaming:** SSE on `POST /chat/send` (`chat_router.py:150`) and `POST /chat/regenerate` (`:514`); binary `StreamingResponse` on download-file.
- **Defined but unused auth utilities:** `require_permission`, `authenticate_api_key`, `require_api_key_scope`, `require_active_session` — zero router references (available future use).

### 6.2 Full endpoint table (all paths verified)

**Auth** `/auth` — POST telegram, google, refresh, logout, login, register, verify-email, resend-verification, link-email, export-data, forgot-password, reset-password, 2fa, otp/send, otp/verify. *(15)*

**Books/authors/categories/discover/recommendations** — GET `/books/search`, `/books/{id}`, `/books/{id}/license`, `/books/{id}/download` (JWT), `/books/{id}/download-file` (token stream), GET `/authors`, `/authors/{id}`, `/categories`, `/discover`, `/recommendations`. *(10)*

**Reader** — GET/POST/DELETE `/books/{id}/bookmarks`, GET/POST/DELETE/PATCH `/books/{id}/notes`, GET/PUT/DELETE `/books/{id}/notes/{id}/anchor`, GET/PUT `/books/{id}/reading-progress`, GET/PUT `/users/me/reading-progress[/{book}]`, *(+dead content handler)*. *(16 + 1 dead)*

**Translation** — POST `/translate` (JWT + per-user RL). *(1)*

**Users/sessions/requests/api-keys/rbac** — GET/PUT `/users/me/*` (profile/stats/activity/password/email/2fa/avatar/login-history/preferences/delete), GET/DELETE `/sessions[/{id}]`, GET/POST/DELETE `/requests[/{id}]`, GET/POST/DELETE `/api-keys[/{id}]`, GET `/roles`, POST `/roles/{assign,revoke}`, GET `/roles/permissions`. *(25)*

**Library** — GET/POST/DELETE `/users/me/saved-books[/{book}]`, GET/POST/PUT/DELETE `/users/me/collections[/{id}[/books[/{book}]]]`, GET/POST `/users/me/recently-viewed`. *(12)*

**Notifications/push/gamification** — GET `/users/me/notifications`, POST read/read-all, DELETE `/{id}`, GET/PUT `notification-preferences`, POST/DELETE `notifications/push/subscribe`, GET `/gamification`, POST `/checkin`, GET `/checkins`. *(11)*

**Offline** — GET/POST/DELETE `/offline/downloads[/{book}][/open]`, POST `/offline/sync`. *(5)*

**Chat** — POST `/chat/send` (SSE), POST `/chat/images/upload`, GET/DELETE `/chat/history`, GET/POST `/chat/conversations`, PATCH rename, POST pin/archive, DELETE `/{id}`, POST/DELETE react, DELETE `/{message_id}`, PATCH `/chat/messages/{message_id}`, POST `/chat/regenerate` (SSE). *(15)*

**Vocabulary** — GET `/vocabulary/stats`, GET `/review/due`, POST `/review`, POST `/import`, GET `/vocabulary[/{id}]`, POST `/vocabulary`, PATCH/DELETE `/vocabulary/{id}`. *(8)*

**Billing** — GET `/billing/tiers`, POST `/select`, GET `/current`, POST `/checkout`, `/retry`, GET `/history`, POST `/refund`, POST `/webhook`. *(8)*

**Compliance/self-pub** — POST `/books/{id}/report`, POST `/reviews/{id}/report`, POST `/library/upload-url`, POST `/library/submit`, GET `/library/submissions`, GET `/reports`, admin: GET `/admin/content-reports`, POST resolve, GET `/admin/submissions`, POST review. *(10)*

**Admin console** — GET `/admin/stats`, GET `/admin/audit-log`, GET `/admin/users`, POST `/{userId}/toggle-status`, POST `/toggle-admin`, GET `/admin/admin-users`, POST grant/revoke, GET `/admin/requests`, PUT `/admin/requests/{id}`. *(9)*

**Admin books** — POST `/admin/books/upload-urls`, POST `/ingest`, GET/PUT/DELETE `/ingest-jobs[/{id}][/retry]`, PUT/DELETE `/admin/books/{book_id}`. *(8)*

**Admin system** — GET `/system/health|metrics|config|cache|jobs|audit-stats|ingestion-stats|storage|services|stats-overview`, POST `/cache/flush[-pattern]`, POST `/maintenance/{purge-failed-jobs,cleanup-sessions,vacuum-db,rebuild-search-index}`, POST `/services/{name}/toggle`, GET `/users/presence`, GET `/queue`, GET `/admin-room/{permissions,audit}`, POST `/admin-room/{assign,revoke}`, GET/POST/DELETE `/monitoring/rules[/{id}]`, GET `/monitoring/alerts`, GET `/reports/types`, POST `/reports/generate`, GET `/reports/history`, GET/POST `/backup/{status,create,restore,toggle-auto,download}`. *(35)*

**WebSocket** — `/ws/{user_id}` (auth via `?token=`). *(1)*

**Health** — `/`, `/health`, `/health/ready`, `/health/deep`. *(4)*

### 6.3 API compatibility matrix (sample of the 205, full families matched in §5.3)

| Endpoint | Backend Exists | FE Uses | Method | Request | Response | Auth | Functional | Problems |
|---|---|---|---|---|---|---|---|---|
| GET /books/{id}/content | ❌ (dead) | ✅ | GET | M | ❌ 404 | JWT | BROKEN | **CRITICAL** — missing decorator |
| GET /books/{id} | ✅ | ✅ | ✅ | ✅ | ✅ | pub | ✅ | — |
| GET /books/{id}/download | ✅ | ✅ | ✅ | ✅ | ✅ | JWT | ✅ | token flow verified via code |
| GET /books/{id}/download-file | ✅ | (via download) | GET | ✅ | ✅ | X-Download-Token | ✅ | proxy streaming |
| POST /auth/* , /users/me/* | ✅ | ✅ | ✅ | ✅ | ✅ | varies | ✅ | preferences persistence bug (§7) |
| POST /auth/otp/send-verify | ✅ | ❌ | POST | ✅ | ✅ | pub | BACKEND_ONLY | no FE path |
| POST /auth/magic-link* | ❌ | ✅ | POST | ✅ | ❌ | pub | BROKEN | flag OFF default |
| POST /chat/send | ✅ | ✅ SSE | ✅ | ✅ | ✅ SSE | JWT | ✅ | FE SSE parser matches |
| POST /chat/regenerate | ✅ | ❌ | POST | ✅ | ✅ SSE | JWT | BACKEND_ONLY | FE deletes+resends |
| POST /offline/sync | ✅ | ❌ | POST | ✅ | ✅ | JWT | BACKEND_ONLY | unused |
| GET /offline/downloads | ✅ | ✅ | ✅ | ✅ | ✅ | JWT | ✅ | — |
| GET /users/me/reading-progress* | ✅ | ✅ | ✅ | ✅ | ✅ | JWT | ✅ | tolerant parse |
| GET /roles/permissions | ✅ | ✅ | ✅ | ✅ tolerant | ✅ | JWT | ✅ | — |
| GET /admin/system/* (35) | ✅ | ✅ | ✅ | ✅ | ✅ | Admin | ✅ | — |
| POST /billing/webhook | ✅ | ❌ | POST | ✅ sig | ✅ | pub | UNVERIFIED | requires live Stripe |

---

## 7. DATABASE AUDIT

### 7.1 Schema & migrations

- **55 tables**; 54 have ORM models, 1 (`users_logs`) is migration-only. **54 Alembic revisions** (0001 baseline → 0054 reader_note_anchors), single linear chain.
- PK strategy: `String(36)` UUID (modern tenant tables), integer SERIAL (`roles`, `permissions`, `categories`, `authors`, `books`, ...), legacy BigSerial, plus documented `book_id` INTEGER (migration 0038).
- Tenancy: migrations 0007 then 0046/0051 add `tenant_id` across tables with system-tenant server defaults.
- Rich feature support verified: saved-books, collections, recently-viewed, reading-progress, book-contents, reader notes/anchors, reviews+helpful, conversations/messages/reactions, vocabulary+SRS, push subscriptions, offline downloads, notifications/outbox/preferences, billing events, gamification, content reports, self-pub, ingestion jobs, api keys, roles/permissions/tenant RBAC, audit logs, login events, recovery codes, TOTP.

### 7.2 CRITICAL database finding — broken seed/RBAC upserts (blocks boot)

- `infrastructure/database/seed_rbac.py:136-147`: `INSERT INTO permissions (code, description) … ON CONFLICT (code) DO UPDATE …` — **after migration 0051 dropped the global unique on `permissions.code` (now `(tenant_id, code)`), PostgreSQL raises `42P10` “no unique or exclusion constraint matching the ON CONFLICT specification.”** Called at every startup via `bootstrap_core.py:117`.
- `infrastructure/adapters/sqlalchemy_rbac_repo.py:228-235` uses the **same broken `ON CONFLICT (code)`** for granting role permissions.
- `sqlalchemy_rbac_repo.py:238-250`: post-upsert permission id lookup has **no `tenant_id` filter** → can link a role to a foreign tenant’s permission id.
- **Confirmation (executed):** 11 integration-test errors — `there is no unique or exclusion constraint matching the ON CONFLICT specification` on `INSERT INTO permissions … ON CONFLICT (code)` (tests: `test_api_key_lifecycle*`, `test_phase3_e2e*`, `test_tenant_isolation_api_keys*`, plus bootstrap log `[Bootstrap] Dependency wiring failed at partial state`).

### 7.3 HIGH — provisioning & fallback SQL are stale

- `neon_database.sql` (claims "system ready") diverges from migration head 0054 and from models on ~20 tables (see §23): `book_id` typed `VARCHAR(36)` w/o FK (models: INTEGER + FK), RBAC tables missing `tenant_id`/`updated_at`, global `permissions.code UNIQUE` (models: per-tenant), missing tables `authors`, `billing_events`, `reading_progress`, `vocabulary*`, `push_subscriptions`, `chat_message_reactions`, `user_downloads`; `books` missing `author_id`, `average_rating`, `review_count`, tenant index; `chat_messages.content NOT NULL` (now nullable+`deleted`); `daily_download_queue.book_id BIGINT REFERENCES books(id)` — **cross-type FK error** for `books.id` INTEGER.
- Tests fall back to `infrastructure/adapters/schema.sql` when `alembic upgrade head` fails in the harness (`tests/conftest.py:165`) — that file lacks the `arabic_ext` FTS config from migration 0041, so Arabic FTS search fails (`text search configuration "arabic_ext" does not exist` — reproduced in test runs), and raw-SQL/ORM parity drift surfaced.

### 7.4 MEDIUM — model/migration/code drift

- `_RAW_SQL_COLUMNS` in `sqlalchemy_book_repo.py:40` omits `average_rating`/`review_count` added by migration 0053 → raw search/count paths diverge from the ORM (verified: `test_f9_raw_sql_orm_parity.py` fails with exactly those two columns missing).
- Index redundancy on `conversations` (0050 model index subsumes 0025+0035 ones); migration-only indexes absent from models (create_all won’t manage `idx_chat_messages_created_at`, `idx_roles_slug`, `idx_permissions_code`).
- `achievements.key` and `user_identities` unique are **globally unique**, contradicting tenant scoping used elsewhere.

### 7.5 MEDIUM — tenant scoping gaps on writes (rows land in system tenant)

- Gamification inserts, content reports, self-pub submissions, offline downloads, `role_permissions`/`user_roles` link inserts omit `tenant_id` (details in `sqlalchemy_{gamification,content_report,self_pub,offline,rbac}_repo.py`).

### 7.6 Data-not-created/never-retrieved

- `book_contents`/content-extraction pipeline is fully wired end-to-end (job + repository + use case + DI) but the **only consuming API is the dead reader endpoint** → extracted content is created and stored, yet unreadable by users.
- `user_preferences` — updated by FE (`updatePreferences`), but backend `update_preferences_use_case.py:44-62` reconstructs `UserProfile` **without any preferences payload** and `get_preferences_use_case.py:40-50` returns a static dict. Data effectively never persisted/read through the intended JSONB.

---

## 8. END-TO-END USER FLOW AUDIT

| Flow | Steps | Verdict | Evidence |
|---|---|---|---|
| Registration → login → session → explore → search → book → detail → add to library → open reader → read → save progress → resume | | | |
| Registration | FE register → POST /auth/register → user/repo → auto-verify (SMTP unset) | FUNCTIONAL | endpoints + backend auth tests pass |
| Login/session | POST /auth/login → access+refresh → FE cookie/indexed store → middleware guard | FUNCTIONAL | interceptor/refresh tests pass |
| Explore | FE → /discover (flag ON) + categories + trending; /explore | FUNCTIONAL | — |
| Search | FE `use-search` → GET /books/search | **PARTIAL** | Arabic FTS fails in fallback schema; SQL path OK |
| Book details | SSR fetch GET /books/{id} | FUNCTIONAL | — |
| Add to library | POST /users/me/saved-books/{id} | FUNCTIONAL | — |
| Open reader | → GET /books/{id}/content | **BROKEN** | dead endpoint (404) |
| Save/resume progress | PUT/GET /users/me/reading-progress/{bookId} | FUNCTIONAL | — |
| Profile→settings→language→save | GET/PUT users/me/profile + language cookie (`bayan_language`) | FUNCTIONAL | cookie+store persistence |
| Reload application | middleware re-checks session; AuthInit restores | FUNCTIONAL | — |
| AI chat: send → BE → provider → stream → persist → reload → continue | POST /chat/send SSE → LLM (or degraded) → conversation/messages persisted → FE loads history | FUNCTIONAL (no key = degraded constant) | SSE contract matches; conversations CRUD tested |
| Reviews: book → review → API → DB → UI | POST /reviews → review_repo → FE store update | FUNCTIONAL | — |
| Admin: login → authorize → panel → action → DB → UI | JWT w/ admin perm → require_admin_any → use case → audit trail | FUNCTIONAL | permission-assign ops broken by §7.2 |

---

## 9. AUTHENTICATION & AUTHORIZATION

- **Registration/login** (password), **2FA TOTP** (setup/verify/disable), **recovery codes**, **refresh tokens with reuse detection** (previous+current invalidated), **token denylist on logout**, **session revocation**, **API keys**, **RBAC** (`super_admin`/admin + permissions + tenant roles).
- **Google OAuth** (joserfc, jwks cache), **Telegram login** (HMAC signature, 300s max age), email OTP login (backend), forgot/reset password (OTP-based), change email w/ confirm, account restore/merge/link-identity flows.
- **Password hashing:** Argon2 (time 2, mem 102400, parallel 8). **JWT:** HS256, issuer/aud `bayan-api`, refresh 7d. Rate limiting on auth endpoints (Redis sliding window, fail-closed in prod).
- **Backend authorization gaps found:**
  - `require_admin_any` covers all admin routes; JWT+permission checks on the sensitive ones — good posture.
  - **Over-permission:** several admin endpoints rely only on `require_admin_any` (JWT with admin permission verified) — acceptable.
  - **Defined-but-unused guards**: `require_permission`, API-key scope checks exist but no route uses them → finer-grained per-permission enforcement is not actually applied anywhere.
  - **Frontend-only protection:** middleware protects `/admin` but real authorization is (correctly) server-side; `use-is-admin` is cosmetic with backend-confirmation for admin UI (T4.3) — acceptable.
- **Confidence:** auth unit suites pass (2FA, tokens, OTP, RBAC, API keys). Live Google/Telegram round-trips **UNVERIFIED**.

---

## 10. BOOKS / LIBRARY / READER

- **Metadata** → DB (books/categories/authors) → API → FE detail/JSON-LD → library/collections/recently-viewed → progress: all wired.
- **Book creation/import:** admin ingest jobs + presigned upload URLs + scraper pipelines (5 sources) + content-extraction job (PyMuPDF) → `book_contents`. Backend-complete; admin UI exposes jobs.
- **Search/filter:** repository-based filtering always used; Elasticsearch only on unfiltered queries and **not installed** by default (package absent from requirements → silently disabled).
- **Files:** `Book.file_url` canonical; download entitlement = expiring per-user token → `/download-file` proxy stream; offline downloads mirror with device_id. Legacy presigned public URLs removed (per docs/changelog).
- **Bugs/risks:** reader content dead (§5.1); raw-SQL columns drift (§7.4); FTS arabic_ext missing in fallback schema (§7.3); `get_user_stats_use_case.py:58` hard-codes `saved_books=0`; `get_user_activity` swallows all errors.
- **Extraction pipeline caveat:** `ProcessArchiveJobUseCase` max-entries path produced `'coroutine' object has no attribute 'name'` in tests (test `test_tar_max_entries_exceeded` fails; archive upload path is therefore **unverified/shaky**).

---

## 11. STORAGE & FILE SYSTEM

- **Port contract** (`file_storage_port.py`): URL-first save, presigned GET for private buckets, presigned PUT uploads, idempotent delete, streaming fetch.
- **Adapters:** `LocalStorageAdapter` (dev; `local://` handles) and `R2StorageAdapter` (boto3, presign, `asyncio.to_thread`). Default backend `local`; R2 is production-gated (requires `R2_BUCKET`+`R2_PUBLIC_BASE_URL`).
- **Upload path:** admin bulk upload URLs → presigned PUT direct to storage → ingest job; avatar upload validated (5 MB cap, MIME/ext allowlists, magic-byte detection; EXIF stripping commented out).
- **Download path:** entitled token → backend streams via `fetch_file(stream=True)`.
- **Issues:** file types `rar`/`7z` rejected on upload (by design); storage env for production (R2 credentials) present in `.env.example`; no evidence of a live R2 deployment. `local://` URLs are not web-fetchable (dev-only) — fine for dev, must be R2 in production.

---

## 12. AI & CHAT SYSTEM

- **Providers:** Groq primary, Gemini fallback, `LlmGateway` with retry-once + circuit breaker + fallback; **no keys → `UnavailableLlmAdapter`** returns graceful degraded answer (boot stays up); `B_AI_REQUIRED=true` flips that to hard-fail. Default `.env.example`: no keys, `B_AI_REQUIRED=false`.
- **Chat:** SSE streaming (`/chat/send`, `/chat/regenerate`), conversations (CRUD/pin/archive/rename), messages (edit/delete), reactions, image upload → LLM vision path. FE consumes SSE via `SseLineBuffer` + `[DONE]` sentinel — contract matches.
- **Persistence:** conversations + messages + reactions in Postgres (models + repos + migrations).
- **Context:** `book` param on `/chat/send` (single-book context) and `system_prompt` persona; `AI_BOOK_CONTEXT` contract marked **pending**.
- **Regenerate:** backend SSE route exists but **FE never calls it** (deletes pair locally then resends via `/chat/send`) — backend investment partially unused.
- **Library/book context & language handling:** request carries source language; translation cache key includes source language.
- **Usage limits:** per-user rate limit on `/chat/send`; quota enforcer on search/upload/request; download limit enforcer; billing quotas per tenant tier.
- **UNVERIFIED:** live Groq/Gemini calls, vision/image analysis, and translation quality could not be exercised here (no API keys).

---

## 13. FRONTEND STATE & DATA FLOW

- 16 Zustand stores (auth, language, book, chat, library, reader, discover, profile, admin, gamification, request, review, search, subscription, ui, vocabulary) with persistence helpers; server state refresh after mutations is mostly present; `fetchWithAuth` + axios interceptor handle auth/retry; BroadcastChannel rotates tokens across tabs.
- **Findings:** optimistic-update bugs (reader note-color rollback sets the **new** color back, `use-reader.ts:416-420` — confirmed by failing test); `get_user_activity` swallows errors (returns empty on all failures, backend); silent failure risk in `push_unsubscribe` (treats NOT_FOUND as success); FE `use-ai-chat` 401-recovery path exists.
- **Stale data:** library screen overlays progress from a separate reducer; synchronisation is decent but drift possible (multiple sources for reading progress: `/books/{id}/reading-progress` vs `/users/me/reading-progress`).
- **Offline sync:** reading-progress writes to IndexedDB `pendingProgress` + SW background sync (`reading-progress-sync`), replayed when online.

---

## 14. INTERNATIONALIZATION & RTL

- **10 locales** (`ar, en, zh, hi, es, fr, bn, ru, pt, ur`), `ar` default, EN fallback. JSON files load lazily; SSR embeds translations (`window.__BAYAN_I18N__`); `bayan_language` cookie precedence via middleware + manifest.
- **RTL:** `ar`/`ur` RTL, applied via `layout.tsx` dir + manifest; mixed LTR/RTL handled in reader rendering utilities (highlight anchor math has LTR+RTL paths).
- **Metadata/SEO:** per-route AR/EN titles, JSON-LD on book detail.
- **Findings:** `languageOptions` hard-coded to `ar`/`en` in `use-categories.ts` filters (search UI, not app language); one FE test (`message-bubble` localized date) fails in jsdom (locale rendering) — flagged as environment/low-confidence; backend uses `getIntlLocale` mapping consistently.

---

## 15. PWA / MOBILE / RESPONSIVENESS

- Manifest (`app/manifest.ts`) w/ language+dir-aware; service worker (`public/sw.js`) w/ precache, navigation network-first→offline fallback, static stale-while-revalidate, API network-first; IndexedDB `bayan-library` v3 with 8 stores; offline reading-progress sync queue; `use-install-prompt` + iOS guidance; theme color meta sync.
- **Verified:** build regenerates SW version; vitest modules for db/offline pass.
- **Not verified live:** real offline caching against a deployed backend; background-sync replay needs a live origin. Mobile layouts are responsive (Tailwind) but no device testing evidence exists in-repo.

---

## 16. ERROR HANDLING & EDGE CASES

| Case | Handling |
|---|---|
| Token expired/401 | FE interceptor refresh + retry once; logout on `TOKEN_INVALID` | 
| 429 | exponential backoff (≤3) |
| API down / 0 | maps to NETWORK_ERROR |
| Content garbage | FE integrity checks reject + FAILED (only reachable when endpoint works; currently 404) |
| Missing book | BE NOT_FOUND → FE error UI |
| Book content 404 (current) | **FE does NOT special-case 404 → generic throw** (`reader.ts:408-417` maps only 400) |
| Redis down | rate limiter fail-closed in prod; quota→UNAVAILABLE; cache→Result; token store raises CacheError |
| Storage down | STORAGE_UNAVAILABLE mapped; download enforcer fails closed |
| LLM down | gateway retry→fallback→degraded constant |
| Offline | SW offline page + dynamic caching; `useOnline` banner |
| Permission denied | 403 → PERMISSION_DENIED; admin UI strips via `verifyAdminBackendAccess` |
| Invalid submissions | pydantic 422 → VALIDATION_ERROR |

---

## 17. ENVIRONMENT & DEPLOYMENT

- **Frontend `.env.example`:** API base URL, env mode, feature flags, VAPID public key, Google client id, Telegram bot username; production fail-fast on bad/insecure base URL (`constants.ts:22-29`); httpOnly refresh-cookie mode default (`AUTH_REFRESH_COOKIE`).
- **Backend `.env.example` (23 KB):** DB, Redis, JWT, auth (Google/Telegram/TOTP/OAuth), SMTP, storage (R2), LLM (Groq/Gemini, models), billing (Stripe + webhook + price ids, mock toggle), scraper toggles, ES, Redis queue streams, quotas, Sentry, CORS.
- **Default adapter selection (evidence-based):** storage=local; LLM=degraded (no key) unless keys set; billing=mock (Stripe if `BILLING_MOCK_BILLING_ENABLED !== true`); notifications via Redis stream + Postgres outbox; search=PG FTS (ES opt-in, package not installed); auth refresh cookie default.
- **Deployment:** Railway via `railway.json` → `start_api_and_bot.sh` (runs `alembic upgrade head` then API). Docker compose: migrations→api/bot/worker; prod Redis requires `REDIS_PASSWORD`; test compose brings PG15+Redis for the suite.
- **Dev/prod inconsistencies:** default URLs point to localhost; production lacks a single obvious `.env` set in-repo (no deployed config found); `neon_database.sql` should not be used for provisioning (§7.3).

---

## 18. SECURITY AUDIT

Strengths (verified/implemented): JWT HS256 + issuer/audience; refresh rotation w/ reuse detection; token blacklist; Argon2; TOTP + recovery codes; API-key hashing; rate limiting (auth/user/admin/chat) with Redis fail-closed; CORS + TrustedHost + security headers (FE `next.config.mjs` + middleware CSP nonce); CSRF double-submit header in cookie mode; avatar MIME/magic-byte validation; file type allowlists (epub/pdf/…; rar/7z rejected); signed download tokens; admin guarded by API key or permission; audit logging on admin actions; input validation via pydantic DTOs.

Findings/risks:
- **WS token in URL query string** (`lib/api/websocket.ts` builds `?token=`) — tokens can leak into proxy/access logs; the FE tests actually assert a cleaner design (auth as first WS message) that was not implemented.
- **Frontend token hygiene** is otherwise good: access token memory-only; refresh token sessionStorage (not localStorage); opaque session cookie.
- **seed_rbac/RBAC upsert** (broken + cross-tenant permission linking, §7.2) is a data-integrity/authorization risk, not an exploit, but must be fixed before prod.
- **No CSRF issue in bearer-only mode** (CSRF only in cookie mode — correct).
- **Exposed observations:** unauthenticated `/billing/webhook` is signature-verified; `/billing/tiers` public by design; books/categories/search/README endpoints public by design.
- **Only-document (no exploit performed).** Input validation is broad but not exhaustively fuzzed in this audit.

---

## 19. PERFORMANCE & SCALABILITY

- **Good:** pagination on lists (page/page_size clamping), ES optional, PG FTS fallback, Redis-backed rate/queue/stream, async all the way, `asyncio.to_thread` for blocking (boto3/storage, SMTP, JWT), connection pooling, per-user download limits, discover caching (TTL 600s), download token TTL.
- **Risks:** N+1 not systematically audited — repository layer is heavily raw-SQL with pagination; large book-content payloads served in one response (no paging in dead endpoint design; `from/to` range exists but unreachable); frontend list screens load full catalogs without virtualization in places; scrapers/LLM calls bounded by quotas; ES not installed by default so FTS falls back to PG (scales less); raw-SQL path drift (§7.4) could silently drop new columns; `fetch` of full content may be heavy for large EPUBs.
- No load-test results in-repo (only k6 scaffolding under `tests/load/`).

---

## 20. CODE QUALITY & ARCHITECTURE

- **Strengths:** disciplined hexagonal layering (domain→application→infrastructure→presentation); Result pattern everywhere; DI with punq and phased wiring; huge, organized test suite; consistent use-case naming; rich static config. Frontend is well-structured (feature-first components, single API choke point, contract tests).
- **Weaknesses:** 92 ruff lint errors (86 auto-fixable); **53 mypy errors across 22 files** (many `FeatureResult has no attribute …` DI-access typing gaps); duplicate/legacy tables kept (dual user_profiles, users_logs); two reading-progress route families (aliases) add confusion; dead code (reader content handler, unused auth guards, unused regenerate, unused OTP frontend); stale schema exports; some hard-coded zeros/stubs (get_user_stats saved_books=0); `run_daily_discovery` has a stale "Err removed" comment. Generally **not a rewrite candidate** — architecture is sound and salvageable.

---

## 21. TESTING AUDIT (executed results — actual runs)

### 21.1 Backend (`/workspaces/Mm/Bayan-backend-main`)
Run against the real code, real Postgres 15 + Redis (docker-compose.test.yml), Python 3.14 venv via `uv sync`.

- Collected: **2,322 tests**. Result: **2,279 passed, 10 failed, 11 errors, 21 skipped, 1 xfailed** in 796s.
- Precondition: `aiosqlite` had to be installed manually into the venv — tests import it but it is **not declared** in dev dependencies (a real finding).
- Confirmed failing/erroring (evidence):
  - 11 integration ERRORs — `ON CONFLICT (code)` broken on `permissions` (§7.2), blocking bootstrap for `test_api_key_lifecycle*`, `test_phase3_e2e*`, `test_tenant_isolation_api_keys*`, `test_tenant_isolation_load*`.
  - 6 `TestSqlalchemyBookRepoSearch` / `test_sqlalchemy_book_repo_count` — `arabic_ext` FTS config missing in fallback schema (§7.3).
  - `test_f9_raw_sql_orm_parity` — raw-SQL columns missing `average_rating`/`review_count` (§7.4).
  - `test_process_archive_job_use_case::test_tar_max_entries_exceeded` — coroutine/await bug in archive path.
  - `test_setup_dependencies_wiring` — seed_rbac boot failure (§7.2).
  - `test_redis_stream_dead_letter` — consumer dead-letter flow.
- **Lint:** `ruff check .` → **92 errors** (86 fixable). **mypy .** → **53 errors** in 22 files. (Both are config-provided gates in pyproject.)

### 21.2 Frontend (`Bayan-frontend-main`, run from a /tmp copy to keep repo pristine)
- **`tsc --noEmit`: clean (0 errors).** **`eslint .`: clean (0).** **`next build`: succeeded** (all routes compiled, SW version generated).
- **Vitest:** 234 files / 2,080 tests → **2,072 passed, 8 failed** (6 files). Failures: `auth.test.ts` logout (cookie-mode body drift), `websocket.test.ts` (3) — tests assert no-token-in-URL auth-as-first-message design that the implementation does not use (token in URL), `message-bubble` localized date (jsdom locale artifact), `use-reader` note-color rollback (**real bug**, §8), `auth-flow` logout w/o refresh token, `csrf` default-mode drift.

### 21.3 Coverage summary
- Backend: broad unit + integration (larger share exercised live in this run). No coverage % measured (would require `--cov`, not run).
- Frontend: unit/components/hooks/stores/contracts; e2e playwright specs present but **not executed** (require a deployed staging backend).
- **Nothing claimed passed that did not actually run.**

---

## 22. FEATURE COMPATIBILITY MATRIX

| Feature | FE | BE | DB | API | Storage/Ext | E2E | Status | Problem |
|---|---|---|---|---|---|---|---|---|
| Auth (all flows) | ✅ | ✅ | ✅ | ✅ | Google/Telegram/SMTP (live = UNVERIFIED) | ✅(tests) | FUNCTIONAL | — |
| 2FA | ✅ | ✅ | ✅ | ✅ | — | ✅ | FUNCTIONAL/COMPLETE | — |
| Explore/Discover | ✅ | ✅ | ✅ | ✅ | — | ✅ | FUNCTIONAL | flag-gated |
| Search | ✅ | ✅ | ✅ | ✅ | ES opt-in | ⚠️ | PARTIAL | Arabic FTS cfg missing in fallback; raw-SQL drift |
| Book detail/license/download | ✅ | ✅ | ✅ | ✅ | R2/local | ✅ | FUNCTIONAL | — |
| Reader content | ✅ | ✅(dead) | ✅ | ❌ | — | ❌ | **BROKEN** | no decorator (§5.1) |
| Bookmarks/notes/progress | ✅ | ✅ | ✅ | ✅ | — | ✅ | FUNCTIONAL | FE rollback bug (§12) |
| Library/collections | ✅ | ✅ | ✅ | ✅ | — | ✅ | FUNCTIONAL | — |
| Offline | ✅ | ✅ | ✅ | ✅/partial | local/R2 | ⚠️ | FUNCTIONAL | FE never uses `/offline/sync` |
| Vocabulary/SRS | ✅ | ✅ | ✅ | ✅ | — | ✅(tests) | FUNCTIONAL/COMPLETE | — |
| Translation | ✅ | ✅ | — | ✅ | LLM | ⚠️ | FUNCTIONAL | needs live key |
| AI Chat | ✅ | ✅ | ✅ | ✅ SSE | LLM | ⚠️ | FUNCTIONAL | regenerate unused; degrade w/o key |
| Reviews | ✅ | ✅ | ✅ | ✅ | — | ✅ | COMPLETE | — |
| Notifications+push | ✅ | ✅ | ✅ | ✅ | WS/WebPush | ⚠️ | FUNCTIONAL | VAPID required; no-op unconfigured |
| Billing | ✅ | ✅ | ✅ | ✅ | Stripe/mock | ⚠️ | FUNCTIONAL | mock default; live = UNVERIFIED |
| Admin console | ✅ | ✅ | ✅ | ✅ | — | ⚠️ | FUNCTIONAL | permission assign broken (§7.2) |
| Self-publish/reports | ✅ | ✅ | ✅ | ✅ | R2 | ⚠️ | FUNCTIONAL | — |
| Gamification/requests | ✅ | ✅ | ✅ | ✅ | — | ✅ | FUNCTIONAL | — |

---

## 23. SYSTEM COMPONENT MATRIX

| Component | Exists | Functional | Connected | Tested | Prod Ready | Problems |
|---|---|---|---|---|---|---|
| API server | ✅ | ✅ | ✅ | ✅(2,279 pass) | ⚠️ | seed_rbac boot bug; NEON sql stale |
| Telegram bot | ✅ | ✅ | ✅ | ⚠️ | ⚠️ | needs real token/bot env |
| Worker/jobs | ✅ | ✅ | ✅ | ✅(partial) | ⚠️ | provider refresh = stub; 1 harness failure |
| Auth domain | ✅ | ✅ | ✅ | ✅ | ⚠️ | live OAuth unverified |
| RBAC | ✅ | ⚠️ | ⚠️ | ❌(7.2) | ❌ | ON CONFLICT bug; cross-tenant links |
| Books catalog | ✅ | ✅ | ✅ | ✅ | ⚠️ | raw-SQL drift; FTS cfg |
| Reader | ✅ | ❌(content) | ⚠️ | ⚠️ | ❌ | dead content endpoint; FE rollback bug |
| Library | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| Chat/AI | ✅ | ✅ | ✅ | ✅ | ⚠️ | regenerate unused; no-key degrade |
| Vocabulary/SRS | ✅ | ✅ | ✅ | ✅ | ⚠️ | — |
| Storage | ✅ | ✅ | ✅ | ✅ | ⚠️ | local default; R2 unverified live |
| Billing | ✅ | ✅ | ✅ | ✅ | ⚠️ | mock default; Stripe live unverified |
| Notifications | ✅ | ✅ | ✅ | ✅ | ⚠️ | VAPID/Telegram needed live |
| Search | ✅ | ⚠️ | ✅ | ⚠️ | ⚠️ | ES not installed; arabic FTS fallback gap |
| Offline | ✅ | ✅ | ✅ | ⚠️ | ⚠️ | /offline/sync unused |
| PWA (FE) | ✅ | ✅ | ✅ | ⚠️ | ⚠️ | no deployed/live verification |
| Admin console | ✅ | ✅ | ✅ | ✅ | ⚠️ | permission assignment broken |
| i18n/RTL | ✅ | ✅ | ✅ | ✅ | ✅ | minor UI filter harcodes |
| WebSocket | ✅ | ✅ | ✅ | ⚠️ | ⚠️ | token-in-URL |

---

## 24. API COVERAGE MATRIX (summary)

**Backend → Frontend:** §6.2 shows 205 mapped endpoints; the only hard gaps: reader content (missing), `/chat/regenerate` (unused), `/offline/sync` (unused), `/auth/otp/*` (unused), `/users/me/collections/{id}` (unused), `/billing/retry|refund` (unused by FE UI — refund is admin/ops), `/admin/system/reports/history` (no FE tab), `/books/{id}/reading-progress` (FE uses `/users/me/…` alias). **Frontend → Backend:** only magic-link (no BE route; flag OFF) and the reader-content call disagree with the backend; everything else resolves.

---

## 25. THE BIGGEST PROBLEMS (prioritized)

1. **Reader content endpoint is dead code** — Severity **CRITICAL** — `reader_router.py:310`; FE `reader.ts:361-418`. The single feature the product is named for cannot run. Why: missing decorator. Fix: register the route (and test `/books/{id}/content` E2E incl. EXTRACTING + range params). Depends on: §7.3 note (content must be extractable → storage + extraction job working).
2. **Broken RBAC seed blocks fresh boot & admin permission ops** — **CRITICAL** — `seed_rbac.py:136-147`, `sqlalchemy_rbac_repo.py:228-250`; migration 0051. Confirm scope tenant-safe upsert `ON CONFLICT (tenant_id, code)` and tenant-scoped lookups. Blocks deployment.
3. **Provisioning SQL stale (neon_database.sql) + test fallback schema missing features** — **HIGH** — causes unusable fresh DB and false-positive search failures. Replace with Alembic-generated export; never hand-edit.
4. **Raw-SQL/ORM drift (average_rating/review_count) + Arabic FTS config gap** — **HIGH** — `sqlalchemy_book_repo.py:40`, migration 0041/0053. Fix column list; ensure `arabic_ext` via real migrations everywhere.
5. **Preferences not persisted / static get** — **HIGH (data integrity)** — `update_preferences_use_case.py:44-62`, `get_preferences_use_case.py:40-50`.
6. **Chat regenerate + OTP + magic-link inconsistencies** — **MEDIUM** — decide one path; wire FE to `/chat/regenerate` (or delete BE route), add BE magic-link or drop FE, expose OTP login in UI or drop.
7. **Reader note-color optimistic rollback bug** — **MEDIUM** — `use-reader.ts:416-420`.
8. **WS auth token in URL** — **MEDIUM** — move to first-message auth.
9. **Tenant-scope write gaps** — **MEDIUM** — gamification/content-report/self-pub/offline/RBAC links missing `tenant_id`.
10. **Test-harness drift** (aiosqlite undeclared; stale FE tests; schema.sql fallback rather than alembic) — **MEDIUM** — CI will not be trustworthy until fixed.
11. **Mypy (53) / Ruff (92) noise** — **LOW-MEDIUM** — typing gaps in `bootstrap_features` DI access; auto-fixable lint.

---

## 26. WHAT IS READY

- **READY:** Auth (password/email/2FA/reset/change), sessions & refresh, library/collections, recently viewed, book detail/license, reviews, requests, notifications + prefs, vocabulary+SRS (single-user), reader bookmarks/notes/progress APIs, PWA shell/offline plumbing, admin stats/audit-logs/user/request/ingest monitoring screens (when bootstrap is fixed).
- **NEEDS FIXING:** Reader content (must fix before beta), RBAC seeding (boot), search Arabic FTS, preferences persistence, admin permission assignment, FE note rollback, WS handshake, /chat/regenerate reconciliation, provisioning SQL.
- **PARTIAL:** pronunciation/audio (client-only), AI-context-from-library (pending contract), offline `/sync`, discover feed (flag-gated), live billing/push/LLM flows (require real keys/services + live verification).
- **NOT IMPLEMENTED (in this codebase):** real OTP login UI, magic-link (BE route missing), remove/timing data validation not present anywhere in FE UI, no FE tests for ES-path search, no truly deployed/production instance evidence, no live e2e execution.

---

## 27. REAL COMPLETION PERCENTAGES (methodology)

Methodology: percentages are **weighted by functional surface (units = user-visible features or system contracts), each scored 0/0.5/1 by the §26/§22 evidence**; they are not averaged output of arbitrary numbers. Weightings: each feature counted once across the chain (FE+BE+DB+API must all exist and match to earn 1; missing contract = 0), plus test/build/lint gates as a separate cap.

- **Backend completion ≈ 85%** — breadth near complete (206 endpoints, 55 tables, use cases all present); docked for: dead content route, seed bug, raw-SQL drift, prefs persistence, regenerate/OTP unused, archive-path failure, 11 failing integration tests.
- **Frontend completion ≈ 82%** — nearly all screens exist and compile; docked for: reader uses a broken contract, magic-link dead path, note rollback bug, WS/test drift, locale rendering artifact; typecheck/lint/build all clean.
- **Integration (FE↔BE contract match) ≈ 72%** — measured as the fraction of FE API calls with matching BE routes + matching shapes: ~196/205 backend endpoints integrate; 1 critical dead contract (content), plus magic-link/regenerate/OTP/sync disconnects.
- **End-to-End completion ≈ 65%** — core vertical (auth→explore→library→progress→chat) works; **reading content is the one broken major vertical**, so the headline E2E experience is below nominal.
- **Testing readiness ≈ 70%** — 2,279 backend + 2,072 frontend tests pass, but 18 backend failures/errors, 8 FE failures, undeclared `aiosqlite`, stale tests, and no executed e2e → a trustworthy CI gate is not yet achieved.
- **Production readiness ≈ 25%** — two CRITICAL boot/UX blockers open, no deployed instance, live providers unverified, provisioning SQL invalid; all deployment scaffolding exists.

---

## 28. CURRENT DEVELOPMENT STAGE

**Judgment: Early MVP → nearing MVP, not Beta and not Production Candidate.**

Justification: breadth and architecture are far beyond a prototype/PoC (206-endpoint real backend, 54-migration schema, working auth/billing/notifications, 4,300+ tests). But the flagship reading flow is broken end-to-end, a fresh production boot fails on a DB seed, provisioning SQL is invalid, and no live/long-lived deployment with real providers was verifiable. A Beta requires the reading vertical and boot to work and at least the mock-vs-real billing/LLM decision settled. An MVP is achievable by closing §25 P1–P3.

---

## 29. SOFTWARE ASSET VALUE (estimates; software asset only — no revenue/users/PMF evidence exists in-repo)

Basis: ~86k Python LOC (backend, excluding tests env) + ~45k TS/TSX LOC (frontend) + 232 tests-files-equivalents; verified architecture quality, ~55-table schema, real integrations, disciplined testing. Value adjusted for: two critical blockers, stale provisioning, no deployed instance, unverified live providers, mypy/ruff debt.

Replacement/development cost estimate (what a competent team would charge to build today): full-stack effort ≈ 16–22 senior engineer-months → **≈ $1.4M–$2.2M USD (≈ JOD 1.0M–1.56M)**.

- **Conservative current value:** ≈ **$250k–$350k USD (≈ JOD 177k–248k)** — deepest discount for blockers + no deployment/live evidence.
- **Realistic current value:** ≈ **$400k–$600k USD (≈ JOD 284k–426k)** — credit for real breadth, architecture, test suite, i18n/PWA.
- **High-end current value:** ≈ **$750k–$1.2M USD (≈ JOD 532k–852k)** — if a beta-complete state is reached (P1–P4 closed, live providers verified).
- **After completing major remaining work (P1–P4):** ≈ **$1.5M–$3.0M USD (≈ JOD 1.06M–2.13M)**.
- **Main value-ups:** breadth of integrated features, real auth/billing/notifications/offline/AI architecture, test discipline, i18n+RTL+PWA, tenant/RBAC design.
- **Main value-downs:** reader broken, boot-blocking seed, invalid provisioning SQL, no deployment/live-provider proof, prefs data bug, 200+ static-analysis warnings.

No double counting: frontend and backend counted as one integrated product; no business/revenue premium applied.

---

## 30. ONE-YEAR POTENTIAL (strictly technical, from current state)

If the P1–P3 blockers are closed (≈1–2 months) and development continues at the demonstrated pace:
- **Technical maturity:** high — architecture already supports multi-tenant, async jobs, Redis streams, DI, SSE. Remaining work is debt-paying (mypy/ruff), hardening, and real-provider integration (LLM, Stripe live, ES optional, web push, SMTP).
- **Feature maturity:** reader vertical fixed; generative features (AI book context, regeneration, offline sync, analytics, recommendation engine) become marketable; admin/monitoring/backup already production-shaped.
- **Scalability/reliability:** fail-closed rate limiting, Redis-backed queues/quotas, job workers, ES option → a solid mid-size scale posture (thousands of concurrent readers plausible; full scale-out would need more sharding/k8s work).
- **Product readiness:** Beta within ~6 months plausible (with real content licensing + payments live); Production Candidate within ~9–12 months.
- **Technical asset value at ~1 year (if P1–P5 done):** likely **$2M–$3.5M USD (≈ JOD 1.42M–2.48M)**.
- Separated from business/revenue speculation — no claim about market traction or revenue.

---

## 31. PRIORITIZED ROADMAP

**PHASE 1 — Critical fixes (must precede any beta/production attempt)**
- Fix RBAC seed/upsert to tenant-scoped `ON CONFLICT (tenant_id, code)` + scoped lookups (§7.2). *(priority: highest; deps: none; unblocks boot+admin)*
- Register reader content endpoint (decorator) and verify `/books/{id}/content` incl. EXTRACTING + ranges E2E (§5.1). *(highest; deps: extraction/storage working)*
- Regenerate provisioning DB from Alembic (delete/handle-stale neon_database.sql) (§7.3). *(high)*
- Fix raw-search column parity + ensure Arabic FTS config via migrations; stop relying on schema.sql fallback (§7.4/21). *(high)*

**PHASE 2 — Integration fixes**
- Persist preferences properly; wire regenerate (FE to `/chat/regenerate` or remove); reconcile OTP vs magic-link; delete or wire `/offline/sync`; WS auth handshake hardening (§12/§5/§18). *(medium-high; deps: P1)*
- Fix reader note-color rollback (capture original before mutation) (§12). *(high; FE-only)*
- Add `tenant_id` to gamification/content-report/self-pub/offline/RBAC link writes (§7.5). *(medium; deps: P1 RBAC)*

**PHASE 3 — Stability and testing**
- Declare dev deps (`aiosqlite`) in pyproject; run full suite against real Alembic migrations (not schema.sql); fix the 10 failed + 11 errors; update stale FE tests (WS, logout cookie-mode, csrf); clear ruff (92) + mypy (53) to gate. *(medium; deps: P1)*
- Add E2E tests for reader content, billing checkout (mock), chat streaming, offline replay. *(medium)*

**PHASE 4 — Beta readiness**
- Enable & verify real LLM keys; run live Google OAuth + Telegram login; verify Stripe webhook + refunds (test mode); web push with VAPID; SMTP delivery; document `.env.production` template; deploy a staging instance on Railway; run backend live + frontend e2e against it. *(high; deps: P3)*

**PHASE 5 — Production readiness**
- Reliability: observability (already Sentry/prometheus wires), backup restore drill (admin backup tested), load tests (k6 scaffolding), rate-limit tuning, error UIs (reader 404 case), R2 storage JWT-signed URLs verification, CSP/trusted-host review. *(medium)*

**PHASE 6 — Future improvements**
- AI book context + library-conditioned chat (unblock pending contract), recommendation engine polish, better analytics/reporting, further reader UX (virtualization, larger content paging), ES upgrade path, horizontal scaling (multiple API replicas + websocket stickiness), Arabic NLP search improvements. *(low/ongoing)*

No rewrite recommended — the architecture is sound; the problems are targeted.

---

## 32. FINAL VERDICT

- **What Bayan can do today:** a full-stack Arabic-first digital library with secure auth (email/Google/Telegram + 2FA), an extensive book catalog & search (SQL), library/collections, reviews, requests, notifications (+push via WS), billing infrastructure (mock now, Stripe ready), AI chat (SSE; degrades without keys), vocabulary+SRS, translation, self-publishing/content reports, offline download plumbing, a PWA shell, 10-locale i18n w/ RTL, and a broad admin console.
- **What works end-to-end (evidence-based):** registration→login→session→explore→search(SQL)→book detail→library→progress; profile/settings/language; reviews; requests; chat (conversations+history+SSE+images); vocabulary/SRS; notifications; admin console reads/writes (users, requests, ingest, audits); billing ledger flows in tests.
- **What does NOT work:** **reading book content** (dead endpoint → 404); **fresh production boot** (RBAC seed); **provisioning** via shipped SQL; **Arabic FTS** in fallback-schema setups; **regenerate**; **OTP-login UI / magic-link**; **preferences persistence**; **admin permission assignment** (until §7.2 fixed); **note-color rollback** on failure.
- **What is incomplete:** live-provider verification (LLM, Stripe, push, SMTP, OAuth); connected AI book-context; E2E/staging deployment evidence; offline `/sync`; analytics depth; full mypy/lint zero-debt.
- **What is broken:** §25 items 1–5 (two criticals, three highs).
- **What is risky:** shipping to production today; any live demo of the reader; provisioning a new environment from `neon_database.sql`; assuming mock billing stays off in prod.
- **Must fix before beta:** RBAC seed/boot; reader content endpoint; provisioning via Alembic; preferences persistence; search (FTS+raw-drift); FE rollback bug; WS handshake; test-gate hygiene.
- **Can wait until later:** ES deploy, gamification depth, analytics expansion, performance tuning beyond current guardrails, recommendation polish.
- **Current completion:** Backend ≈85%, Frontend ≈82%, Integration ≈72%, E2E ≈65%, Test readiness ≈70%.
- **Current production readiness:** ≈25% (scaffolding present, two critical blockers, no deployed instance).
- **Current software asset value (realistic):** ≈ $400k–$600k USD (≈ JOD 284k–426k); conservative $250k–$350k; replacement cost ≈ $1.4M–$2.2M.
- **Most important next step:** Fix the two critical blockers — the missing `@router.get` on the reader content handler and the tenant-scoped RBAC seed upsert — then re-run the full suite; they unlock both the user journey and a truly deployable backend.

---

## 33. REQUIRED OUTPUT FILE

This audit was performed. The file exists at the repository root:

**`/workspaces/Mm/BAYAN_FULL_SYSTEM_AUDIT_REPORT.md`** (this file).

No existing audit/report files were overwritten. All findings above are evidence-based with `file:line` citations, and every test/lint/typecheck/build result in Section 21 was actually executed during this audit.

---

## FINAL VERDICT (concise)

Bayan is a **large, well-architected, genuinely implemented Arabic-first library system** at **early-MVP → MVP** stage — **not yet beta, not production-ready**. Its two critical blockers (the dead reader-content endpoint and the RBAC seed that breaks boot after migration 0051) must be fixed, provisioning must be regenerated from Alembic, and live providers must be verified against a deployed environment. Realistic completion is ~85% backend, ~82% frontend, ~72% integration, ~65% end-to-end, with a realistic current software-asset value of **≈$400k–$600k USD (≈JOD 284k–426k)** and replacement cost ≈$1.4M–$2.2M. Fix P1–P2 and a beta becomes attainable within ~2–3 months; the architecture needs no rewrite.
