# API CONTRACT — Bayan Library Core

> **Version:** 3.0
> **Status:** NORMATIVE (regenerated from code, Phase 2 — ends v2.8-vs-3.0-final confusion)
> **Verified against:** `800f0f2` (post-Phase-1 tree), 2026-10-10
> **API Prefix:** `/api/v1` (D11 — verified `presentation/api/app.py:195`; system probes `/`, `/health*`, `/metrics` at root via `add_api_route`)
> **Auth:** JWT Bearer (`Authorization: Bearer <access_token>`) for user endpoints; httpOnly `bayan_refresh` cookie rotation for refresh (cookie mode); admin JWT-or-API-key for admin endpoints (D12)
> **Supersedes:** v2.8 (`archive/contracts/API_CONTRACT-v2.8.md`, `zamzam-bot` era, Railway URLs, 110 catalogued ops)

## 1. Surface summary (code truth, not doc claims)

| Source | Count | Method |
|---|---|---|
| Router decorators (`@*.get/post/put/patch/delete`) | **197** ops, 31 files | `docs/_evidence/endpoints.inventory.json` (every op has file:line) |
| Native WebSocket `WS /api/v1/ws/{user_id}` | 1 | `presentation/api/routers/websocket_router.py:115` (`@router.websocket`, R11 first-frame auth) |
| System probes (def-based, root) | 5 (`/`, `/health`, `/health/ready`, `/health/deep`, `/metrics`) | `presentation/api/routers/health.py` + `presentation/api/app.py` (`add_api_route`) |
| Conditional (local backend only) | 1 (`PUT /api/v1/internal/storage/upload/{object_key}`) | Mounted only when `STORAGE_BACKEND=local` (`app.py:199-204`); never exists on R2/prod |
| **Total served surface** | **≈203** | |

Method split of the 197: GET 78 (incl. 77 decorator GETs + …), POST 80, DELETE 23, PUT 12, PATCH 4 (see `docs/_evidence/endpoints.static-inventory.txt`).
Neither old number is trusted: v2.8 catalogued ~110 ops, `PROJECT_MAP` claimed `3.0-final` with no matching inventory, Sep audits claimed 137/143/200/206. The §2 catalog below replaces all of them.

Response shapes: `docs/_evidence/openapi.baseline-f339a46.json` (verbatim app export at extraction, 166 paths/194 ops) covers all carried-over ops. The 8 post-extraction ops have no exported schema yet — see Known gaps.

## 2. Binding decisions (carried from v2.8, re-verified where marked)

| # | Decision | Status in v3.0 |
|---|---|---|
| D1 | Password login (Argon2) alongside Google/Telegram | CARRIED (`auth_router.py` login/register/OTP endpoints; `argon2-cffi` in `pyproject.toml`) |
| D2 | Public field `name`, backend maps to `display_name` | CARRIED (not re-verified field-by-field) |
| D3 | Refresh rotation; reuse invalidates session + audit log | VERIFIED client-side (`lib/api/client.ts` R4-05 rotation lock/epoch); server rotation CARRIED |
| D4 | Client never sends `session_id`; backend reads `sid` claim | CARRIED |
| D5 | Unified TokenOut `{access_token, refresh_token, token_type, expires_in, user_id, tenant_id, is_new_user}` | CARRIED |
| D6 | Search params `q/category_id/page/page_size/sort`; browse mode; both-empty → 422 | CARRIED |
| D7 | Free-form requests, `book_id` optional, no `isbn` | PRESENT (`POST /requests` `requests_router.py:74`; optionality CARRIED) |
| D8 | Request list wrapped `{requests, total}` | CARRIED |
| D9 | `DELETE /requests/{id}`, owner-only, PENDING-only | VERIFIED (`requests_router.py:144`) |
| D10 | Unified error body | **CORRECTED** — 3 shapes in the wild, see `appendix-error-codes.md` |
| D11 | All API routes under `/api/v1`; system at root | VERIFIED (`app.py:195`; local-storage conditional) |
| D12 | Browser admin = JWT with `admin` role (`require_admin_any`); API key machine-only | VERIFIED (router-level `Depends(require_admin_any)` on all `admin_*`, `rbac`) |
| D13 | Sessions under `/sessions` + DELETE one/all-except-current | VERIFIED (`session_router.py:54,81,106`) |
| D14 | No silent failure (ApiError everywhere) | CARRIED (FE) |
| D15 | Chat over HTTP: `POST /chat/send` SSE + history | PRESENT (`chat_router.py:120`; streaming behavior CARRIED) |
| D16 | `POST /books/{id}/request` `{book_title?, book_author?}` | **REMOVED** — no such route in code (no decorator, not in snapshot); request flow is top-level `/requests` only |
| D17 | Chat reactions like/dislike/bookmark | **IMPLEMENTED** (was PLANNED in v2.8; `chat_router.py:406,431`) |
| D8b | Presigned upload (D8-flow): `POST /admin/books/upload-urls` + local `PUT /internal/storage/upload/{key}` | VERIFIED present (`admin_books_router.py:97`, `local_storage_router.py:56` conditional) |
| D18 | Billing checkout + history (webhook-confirmed tier) | **IMPLEMENTED** (was PLANNED; `billing_router.py:166,185,224`) |

Corrections vs v2.8 prose: **token storage** is in-memory access + httpOnly `bayan_refresh` cookie (`lib/api/constants.ts:55-78`, `REFRESH_COOKIE='bayan_refresh'`; `sessionStorage` holds only a non-secret marker in non-cookie debug mode) — `communication-report.md`'s "`sessionStorage` refresh" is false. **WS auth** is R11 first-frame `{"type":"auth","token"}` within 30 s; `?token=` in URL is rejected (1008) (`websocket_router.py:115-160`). **Repo** is `bayan-core`, not `zamzam-bot`. **Live Railway URL** in v2.8 is stale (local-first per current env).

## 3. Endpoint catalog

Normative per-op list with file:line — [`endpoints.catalog.md`](./endpoints.catalog.md) (generated from `docs/_evidence/endpoints.inventory.json`; 197 ops across 31 router files; auth column is router-level: `admin` = `require_admin_any`, `user(JWT)` = `get_current_user`, `public` = no user dep, `mixed` = per-endpoint).
Non-decorator surface: `WS /api/v1/ws/{user_id}` (`websocket_router.py:115`, R11) + system probes (`health.py`, `app.py`).

## 4. Delta classification (v2.8 → v3.0, and extraction → HEAD)

Method: v2.8's 109 unique method+path mentions vs code inventory; extraction snapshot (166 paths, `openapi.baseline-f339a46.json`) vs code inventory. Raw diffs are dominated by naming artifacts — classified below, not just listed.

**A. Artifacts, not changes (~25 v2.8 mentions):** v2.8 used generic `{request_id}`/`{type}`/`{id}` placeholders and often omitted the `/api/v1` prefix (`/chat/history`, `/requests/…`, `/books/…`, `/reviews/…`, `/billing/…`, `/sessions`, trailing-comma prose). All resolve to catalogued v3.0 paths (e.g. `{request_id}` → `{collection_id}/{notification_id}/{review_id}/{user_id}` as appropriate).

**B. Genuinely REMOVED since v2.8 (3):** `GET /api/v1/books/suggestions*` (prefix-suggest), `GET /api/v1/users/me/downloads`, `POST /api/v1/books/{id}/request` (D16 — request flow consolidated to top-level `/requests`).

**C. Genuinely ADDED since v2.8 (by domain):** full `/admin/system/*` suite (~40 ops: health/metrics/config/cache/jobs/audit/ingestion/maintenance/storage/services/backup/monitoring/reports/admin-room/queue/presence), `/admin/books` ingest pipeline (8), vocabulary/SRS (9), offline downloads (4), authors (2), `/translate`, `/recommendations`, gamification (3), api-keys (3), 2FA/TOTP + OTP + password-reset + email-change (~10), chat conversations/messages/images/reacts (~12), compliance reports + self-publishing (10), push subscribe (2), reading-progress variants (5), sessions DELETEs (2), billing webhook/tiers/current (3), notification prefs (2), library collections/recently-viewed (11), user prefs/avatar/login-history (5), reader notes/anchors (4), local-storage upload (1 conditional).

**D. Extraction (f339a46) → HEAD (8 added, 0 removed):** note anchors GET/PUT/DELETE (`reader_router.py:266,282,304`), notes PATCH (`reader_router.py:242`), push subscribe POST/DELETE (`push_router.py:58,84`), 2FA status (`users_router.py:486`), local upload PUT (`local_storage_router.py:56`). The 5 apparent removals (`/`, `/health*`, `/metrics`) are def-based routes still served — zero true removals. The 34 apparent admin-path diffs were a parser artifact (nested include prefixes); served paths unchanged at `/api/v1/admin/system/*`.

## 5. Known gaps (must close in Phase 4 or on next live run)

1. **No live OpenAPI export this phase** — no BE runtime in this environment (no `uv`/venv/Postgres/Redis; Phase 0 `tool-gates.txt`). Shapes for carried ops come from `openapi.baseline-f339a46.json`; the 8 new ops have source-level `response_model=` only. Repro: `uv sync`, compose up, `curl localhost:8000/openapi.json` → save as `openapi.v3.0.json`, diff vs catalog.
2. **`contract-verify.spec.ts` not run** — needs live BE (`STAGING_URL` or `:8000`) + FE `node_modules`/browsers, none present. The 8 new ops + 3 removals are unverified against a running server.
3. **Per-endpoint request/response bodies** for v3.0 are not inlined here (v2.8's bodies were never re-verified live either); authoritative until gap 1 closes: router file + `openapi.baseline-f339a46.json`.
4. **D2/D4/D5/D6/D8 bodies** carried without field-level re-verification.

## 6. Rollout rule — contract-first flag flips (merged from LINKING_PLAN, Phase 5)

From `archive/plans/active/BAYAN_FRONTEND_BACKEND_LINKING_PLAN.md:12` + FP-8: the backend
is never guessed — each integration ships an exact schema asserted by
`tests/api/*.contract.test.ts` + `tests/e2e/contract-verify.spec.ts`. Feature flags in
`lib/feature-flags.ts` stay OFF until the schema ships and a contract test passes; then
the flag flips and the local fallback is removed. FP-8 hygiene (explicit `=== 'true'`
enable, documented defaults) still applies when touching flags.
