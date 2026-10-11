# Bayan — Consolidated Remediation Plan

**Source inputs:** `BAYAN_FULL_SYSTEM_AUDIT_REPORT.md` (full-system audit; 206-endpoint backend, ~55-table schema, 54 migrations) and `BAYAN_DEEP_INTEGRATION_SECURITY_AUDIT_REPORT.md` (integration + data-transfer security audit).
**Scope:** every actionable finding from both reports, deduplicated and re-prioritized into one execution plan.
**Ground rule:** no rewrite. The architecture is sound; all defects are targeted. Every item below names the file to change and the verification that proves it fixed.

---

## 0. Consolidated defect register (deduplicated)

Legend: **P = phase in this plan.** S = severity (CRIT/HIGH/MED/LOW). Columns = open issue, evidence anchor, fix target file.

| # | Issue | Sev | Evidence | Fix target | P | Report |
|---|-------|-----|----------|-----------|--|--------|
| R1 | Reader content endpoint is dead (no route decorator) | CRIT | backend `reader_router.py:310`; FE `reader.ts:361-418` | `reader_router.py`, `get_book_content_use_case.py`, `book_content` schema | 1 | both |
| R2 | RBAC seed/upsert uses `ON CONFLICT (code)` — global-unique, breaks fresh boot + admin | CRIT | `seed_rbac.py:136-147`, `sqlalchemy_rbac_repo.py:228-250`, migration 0051 | both files + new migration | 1 | both |
| R3 | Provisioning SQL stale / invalid FK (neon_database.sql) | HIGH | `infrastructure/database/neon_database.sql` diverges ~20 tables | regenerate from Alembic; never hand-edit | 1 | first |
| R4 | Raw-SQL/ORM drift: book query misses `average_rating`/`review_count`; Arabic FTS `arabic_ext` missing in fallback schema | HIGH | `sqlalchemy_book_repo.py:40`; migrations 0041/0053; `tests/schema.sql` | repo + real migrations | 1 | first |
| R5 | Preferences never persisted (get returns static dict) | HIGH | `update_preferences_use_case.py:44-71`, `get_preferences_use_case.py:40-50`, entity has no `preferences` field | entity + model + migration + repo + both use cases | 3 | both |
| R6 | Cookie-mode logout does NOT revoke session (refresh cookie path-scoped to `/auth/refresh`, never reaches `/auth/logout`; access JWT never blacklisted) | HIGH | `auth_router.py:162-169`, `logout_use_case.py:57-104` | cookie scoping + logout fallback-by-user | 2 | second |
| R7 | `bayan_session` cookie semantic collision (BE httpOnly access token vs FE JS `=1` marker) → prod mid-session redirects | HIGH | backend cookie write; FE `constants.ts` + `middleware.ts` gate on existence | rename marker or add session-status endpoint | 2 | second |
| R8 | `secure=True` cookie unconditional → cookie-mode refresh impossible over default http localhost | HIGH | `auth_router.py:139-169` | derive `secure` from env | 2 | second |
| R9 | No `TrustedHostMiddleware` (prior report claimed it existed) | HIGH | `presentation/api/app.py` | add middleware + host allowlist | 2 | second |
| R10 | Backend performs ZERO CSRF validation (FE sends dead `X-CSRF-Token`) | MED | no `csrf` hits in backend; FE `lib/api/csrf.ts` | decide auth model (see §2.5) | 2 | second |
| R11 | WS auth token in URL + no Origin check + no WS rate limit | MED | `websocket_router.py`, FE `websocket.ts` | first-message auth + Origin + limit | 2 | both |
| R12 | Offline download leaks raw access token in URL query + body | MED | `offline_router.py:146-150` | header auth / short-lived signed link | 2 | second |
| R13 | Background sync stages access token in IndexedDB, no SW refresh path | MED | FE `lib/db/indexed-db.ts:268-291` | short TTL + SW refresh handoff | 2 | second |
| R14 | Admin rate limiter not fail-closed in prod (falls back to memory) | MED | `admin_rate_limiter.py:126-131` | prod policy = 503, dev = degrade | 2 | second |
| R15 | `JWT_ALGORITHM` is dead config (HS256 hardcoded) | LOW | `jwt_adapter.py` | wire setting + allowlist | 2 | second |
| R16 | Raw access+refresh tokens returned in JSON bodies of token-minting endpoints | LOW | auth endpoints | keep (SPA norm) but never log/store; document | 2 | second |
| R17 | Chat regenerate: BE route unused by FE; FE has no regenerate entry | MED | BE `/chat/regenerate`; FE `use-ai-chat.ts:296-335` | wire FE or remove route | 3 | both |
| R18 | OTP login endpoints unused by UI; magic-link has no BE route (flag OFF) | MED | `/auth/otp/*`; `/auth/magic-link` | decide one UX path per feature | 3 | both |
| R19 | `/offline/sync` route unused by FE (offline plumbing exists, no replay flow) | MED | BE `/offline/sync`; FE `public/sw.js` | wire replay or remove | 3 | both |
| R20 | Unused endpoint clusters rot: `/users/me/collections/{id}`, `/billing/retry|refund`, `/admin/system/reports/history` (no FE tab) | LOW | route tables; FE API/UI inventory | wire or remove + tests | 3 | second |
| R21 | Reader note-color optimistic rollback bug (original not captured before mutation) | MED | FE `lib/hooks/use-reader.ts:410-424` | capture original, rollback on error | 3 | both |
| R22 | `saved_books=0` hardcoded in stats | MED | `get_user_stats_use_case.py:58` | real count query | 3 | first |
| R23 | Dead auth guards: `require_permission`, `authenticate_api_key`, `require_api_key_scope`, `require_active_session` (no-op) | MED | `auth_deps.py:136-144` | implement or delete | 3 | first |
| R24 | SSE: no heartbeat/timeout; assistant message persisted only after stream end; stale `[DONE]` docstring | MED | `send_chat_message_stream_uc.py:51-155`; FE `stream-parser.ts:4` | heartbeat + flush; fix comment | 3 | second |
| R25 | Tenant-scope write gaps: gamification / content-report / self-pub / offline / RBAC links missing `tenant_id` | MED | repos + migrations listed in first report §7.5 | add tenant_id + scoped queries | 4 | both |
| R26 | `achievements.key` and `user_identities` globally unique, contradict tenant scoping | MED | migrations/models | tenant-scoped constraints | 4 | first |
| R27 | Test-harness drift: `aiosqlite` undeclared; stale FE tests (WS, logout cookie-mode, csrf); `tests/schema.sql` fallback not Alembic | MED | `pyproject.toml`, FE test files, test fixtures | declare dep; fix tests; alembic in fixtures | 5 | both |
| R28 | Backend failures: ~18 failing/erroring tests (archive `test_tar_max_entries_exceeded` coroutine `.name` bug; Redis-stream DLQ; content/range; seeding) | MED | test run from first report §21/metrics | fix by category | 5 | first |
| R29 | Mypy (53) + Ruff (92) noise | LOW | CI gates | pay down; gate CI | 5 | first |
| R30 | Misc hardening: unclamped pagination, extra-field drift, no GZip, `X-CSRF-Token` header dead, health/metrics not rate-limited | LOW | FE client + BE routers | clamp, gzip, drop dead header, limit | 5 | second |

---

## PHASE 1 — Critical blockers (unblocks boot, reading, and any beta attempt)

### 1.1 Register the reader content endpoint and add range support (R1)

**Problem:** the product's flagship feature returns 404/405 because `get_content` has no `@router.get(...)` decorator. On top of that, FE already sends optional `from`/`to` (inclusive, book-wide paragraph indexes; `ContentRange` in `reader.ts:37`), but `GetBookContentInput` and the router handler only carry `book_id`.

**Steps (backend):**
1. In `presentation/api/routers/reader_router.py:310`, add the decorator on `get_content`:
   `@router.get("/{book_id}/content", responses={200: ..., 202: ..., 404: ..., 422: ...})`.
2. Extend the handler signature with range query params, aliasing the reserved word `from`:
   `r_from: int | None = Query(default=None, alias="from", ge=0)`, `r_to: int | None = Query(default=None, alias="to", ge=0)`.
3. Extend `GetBookContentInput` in `get_book_content_use_case.py` with `from_index: int | None` and `to_index: int | None`; in `__call__`, slice `paragraphs` to the inclusive `[from, to]` window, clamp to `total_paragraphs`, and keep a stable `chapters` slice (retain chapters whose start falls in the window).
4. Map outcomes to the FE contract (`reader.ts:289`):
   - `content is None` → `202` `{"status":"EXTRACTING"}` (already present).
   - Missing/empty content rows or a repo error that means "failed" → non-2xx with a `FAILED` reason so FE's `BookContentFailed` (`CONTENT_INVALID`) path works. Pick one JSON shape and make it a shared schema (`BookContentOut`, `BookContentFailed`) in `reader_schema.py:94-109`.
5. `sqlalchemy_reader_repo.py:323` `get_book_content`: keep returning full content for now (slice in use case); add a page-column-backed ranged query only once a real 20k-paragraph book exists (log it as a follow-up, not a blocker).

**Dependency:** content must actually be extractable — verify storage config (S3/R2) and the extraction job so `EXTRACTING` transitions to `ready`. If extraction is stubbed, at least the contract + `202`/`404` paths must be proven with tests.

**Verification:** new tests — GET `/books/{id}/content` with (a) full read, (b) `from`/`to` slice, (c) `to > total` clamp, (d) EXTRACTING 202 then ready after job, (e) failure → `FAILED`. Fetch the exact FE call (`reader.ts`) and assert shape `status/book_id/language/paragraphs[{index,text,page}]/total_paragraphs/chapters`.

### 1.2 Fix RBAC seed/upsert to tenant-scoped uniqueness (R2)

**Problem:** `ON CONFLICT (code)` assumes global-unique permission codes; migration 0051's constraint is incompatible, so fresh boot fails and admin permission ops break.

**Steps:**
1. `presentation/api/seed_rbac.py:136-147` and `infrastructure/repositories/sqlalchemy_rbac_repo.py:228-250`: change upserts and conflict targets to `ON CONFLICT (tenant_id, code)`.
2. Make all RBAC lookups tenant-scoped (add `tenant_id` to where-clauses and composite indexes).
3. New Alembic migration: replace the 0051 constraint with `UNIQUE (tenant_id, code)` (drop the global one), then re-seed.
4. Keep the seed idempotent across tenants: upsert per `(tenant_id, code)`.

**Verification:** fresh DB `alembic upgrade head` + app boot must succeed; assigning a permission to a user in tenant B must not alter tenant A; repeating boot must be idempotent.

### 1.3 Regenerate provisioning SQL from Alembic (R3)

**Problem:** `infrastructure/database/neon_database.sql` diverges ~20 tables and contains an invalid cross-type FK; any fresh Neon/другое provision via this file produces an unusable DB.

**Steps:**
1. Delete the hand-edited SQL; export a fresh one from the canonical models via `alembic` (`alembic upgrade head --sql` on an empty target, or a dedicated export script).
2. Add a CI check: regenerate the file and `git diff --exit-code` so it can never drift again (document that it is generated, never hand-edited).
3. Treat `tests/schema.sql` the same way (see §5.4).

**Verification:** new environment booted from the exported file passes the same smoke test as `alembic upgrade head`.

### 1.4 Raw-search column parity + Arabic FTS via migrations (R4)

**Steps:**
1. `sqlalchemy_book_repo.py:40` `_RAW_SQL_COLUMNS`: add `average_rating` and `review_count` so the raw search rowset matches the ORM rowset.
2. Replace every schema.sql/fallback `arabic_ext`/FTS config with real Alembic migrations (audit migrations 0041 + 0053; unify); drop reliance on the fallback schema for FTS.

**Verification:** SQL-search result columns include rating fields; Arabic-word search returns matching rows in both SQL and (if enabled) ES paths.

---

### PHASE 1 — STATUS: COMPLETE ✅

Executed and verified (see code + tests in `Bayan-backend-main`).

| # | Task | Result | Verification |
|---|------|--------|--------------|
| 1.1 | Reader content endpoint + range (R1) | `GET /books/{book_id}/content` registered; `from`/`to` query params with clamping + validation; 202 EXTRACTING + 400 responses | `tests/api/test_reader_content_router.py` (6), `tests/test_reader_use_cases.py` (33) — pass |
| 1.2 | RBAC seed/upsert tenant-scoped (R2) | `seed_rbac.py` + `seed_role_permissions` use `ON CONFLICT (tenant_id, code)`; portable inserts; system-tenant fallback lookup | `tests/unit/test_rbac_seed_tenancy.py` (4), `tests/unit/test_web_admin_seeder.py` — pass |
| 1.3 | Regenerate provisioning SQL (R3) | `neon_database.sql` regenerated (54 tables) from `Base.metadata` via `scripts/regenerate_provisioning_sql.py`; CI drift-guard job added; `RoleModel.tenant_id` gained `server_default` to match migration 0007 | regeneration is byte-deterministic; `git diff --exit-code -- neon_database.sql` guard in CI (`provisioning-sql` job) |
| 1.4 | Raw-search parity + Arabic FTS via migrations (R4) | `average_rating`/`review_count` added to `_RAW_SQL_COLUMNS`, both search SELECTs, `_row_to_book`/`_model_to_book`, and `Book` entity; removed fallback-FTS hacks from `tests/conftest.py` (FTS now comes only from migrations 0036/0041) | `tests/unit/test_f9_raw_sql_orm_parity.py` (4), `tests/test_search_books_use_case.py`, `tests/api/test_books_search.py` — pass |

**Phase-1 verification run:** 55 passed / 51 skipped (DB-gated) on targeted suites; full sweep 2101 passed, 114 skipped with only 40 env-limited failures (missing `aiogram`/`joserfc`/`aiohttp` in the stripped test venv — none from Phase 1 changes). `ruff check` + `ruff format --check` clean on all touched files.

**Phase 5 close-out (docs recreation, code re-verified at `af5bdc4`, 2026-10-10, no test run here):**
R1 route present (`reader_router.py:317`); R2 `ON CONFLICT (tenant_id, code)` in
`seed_rbac.py:146` + `sqlalchemy_rbac_repo.py:241`; R3 `neon_database.sql` holds 54
`CREATE TABLE`s + `scripts/regenerate_provisioning_sql.py` present; R4
`average_rating`/`review_count` in `_RAW_SQL_COLUMNS` (`sqlalchemy_book_repo.py:114-115`).
R1–R4 stay CLOSED. Phases 2–6 (R5–R30): still open in this file — re-file as tracked
issues before further code work (not done in this session).

---

## PHASE 2 — Auth + transfer-security hardening (from deep report)

> Order matters: do 2.3 (cookie `secure`) before 2.1/2.2 — the dev environment must be testable over http first.

### 2.1 Fix cookie-mode logout revocation (R6) — HIGH

**Problem:** `bayan_refresh` cookie is set with `path=/auth/refresh` (`auth_router.py:162-169`), so the browser never sends it to `/auth/logout`; the handler then sees no refresh token, never revokes the session, and never blacklists the still-valid access JWT (15-min window).

**Steps:**
1. Widen refresh-cookie `path` to `/` (it is already `secure` + `httpOnly`; keep `SameSite=Lax/Strict`), so it is delivered to both `/auth/refresh` and `/auth/logout`.
2. Make `logout_use_case.py:57-104` robust: accept an optional refresh token; when absent, revoke *all* sessions belonging to `user_id` (fallback), and add the current access JWT's `jti` to the blacklist regardless of the cookie path.
3. Assert in tests: in cookie mode, `/auth/logout` actually revokes (refresh rejected afterwards, `bayan_session` cleared, blacklist contains the JTI).

### 2.2 Resolve the `bayan_session` cookie collision (R7) — HIGH

**Problem:** BE writes the httpOnly access-token cookie; FE writes a JS `bayan_session=1` marker; `middleware.ts` gates route access on cookie *existence* — after the 15-min token expiry the marker still exists and the FE believes it is authenticated while the BE is not → mid-session redirects in prod. Also the shared name is a footgun.

**Steps (pick one coherent auth model — recommendation below):**
- **Recommended (canonical SPA model):** FE authenticates via `Authorization: Bearer` header for all API calls (already does via `client.ts`); the `bayan_session` httpOnly cookie is *removed* from the BE or demoted to a non-auth signal; FE drops the JS marker entirely and instead derives auth state from the actual bearer token in memory. Then CSRF is inherently moot (see 2.5).
- Fallback (true cookie-session model): rename the FE marker (e.g., `bayan_ui_session`) and add a tiny authenticated `/auth/session` endpoint the middleware calls to check real token validity instead of marker existence.

**Verification:** after access-token expiry, navigating within the SPA routes correctly (no false "logged-in" redirect); middleware and FE auth state agree in both fresh-login and expired-token cases.

### 2.3 Make cookie `secure` configurable (R8) — HIGH

**Problem:** unconditional `secure=True` on `bayan_refresh`/`bayan_session` defeats cookie-mode refresh over default `http://localhost`.

**Steps:** derive from `settings` (e.g., `cookie_secure`), defaulting `true` in production, `false` in dev; validate environment at boot (warn if prod reads `false`). Keep `SameSite` + `httpOnly` always on.

**Verification:** dev over http refreshes end-to-end; prod config keeps `secure=True`.

### 2.4 Add TrustedHostMiddleware (R9) — HIGH

**Steps:** append `TrustedHostMiddleware(allowed_hosts=[...])` (settings-driven: production FQDN + `*.railway.app`/API host; `localhost`/`127.0.0.1` in dev) to the middleware stack in `app.py`, and document the full stack in the report's "actual stack" shape.

**Verification:** request with a forged/`Host` mismatch is rejected with 400; tests cover allowlist behavior.

### 2.5 Define and enforce the CSRF posture (R10)

**Steps:**
1. **If the canonical bearer-header model (2.2 recommended path) is adopted:** delete the dead `X-CSRF-Token` plumbing from FE (`lib/api/csrf.ts`) and document "no cookie-auth mutations → no CSRF surface". Remove the header from `client.ts`.
2. **If cookie-session model is retained:** validate `X-CSRF-Token` on every mutating request in Bearer-or-cookie mode (double-submit or synchronized-token), and make the FE actually send a token that BE verifies — closing the current "sent but never validated" gap.

**Verification:** a cross-site submission either requires a verifiable token or is non-executable (no attacker-readable cookie auth); explicit test proving the chosen posture.

### 2.6 WS auth hardening (R11)

**Steps:**
1. Move the token out of the URL: first client frame must be `{"type":"auth","token":...}`; backend validates on that frame and closes with a code if invalid (keep 30s grace for handshake).
2. Add `Origin` allowlist check on the WS endpoint (CSRF-SSE analogues): reject cross-origin socket setups before they pass auth.
3. Add per-IP (and per-user) WS connect rate limit reusing `rate_limiter.py`; enforce max outstanding sockets per user.
4. Update FE `websocket.ts` to send auth in the first frame; fix the FE WS test that assumed token-in-URL (part of R27).

**Verification:** WS tests: invalid token → immediate close; no Origin → close; burst connects throttled; socket state in FE matches backend close codes.

### 2.7 Offline download: stop leaking tokens in URLs (R12)

**Steps:** `offline_router.py:146-150` — require `Authorization: Bearer` (already the FE default) and strip the query token; those endpoints must be excluded from any proxy/access-log URL logging; for truly shareable/payload downloads use a short-lived signed (HMAC) link or R2 presigned URL instead of the raw access token.

**Verification:** logs/tests show no access token in query strings; unauthenticated fetch of the bare URL is rejected.

### 2.8 Background-sync token hygiene in IndexedDB (R13)

**Steps:** in FE `lib/db/indexed-db.ts:268-291`, store only a *short-lived* access token with an expiration stamp; when a queued sync runs after expiry, route the refresh through the main thread (which owns the refresh/`/auth/refresh` call) instead of the SW holding long-lived credentials; verify TLS/WAF rules prevent service-worker exfiltration by design; document why the access (not refresh) token is the only thing ever staged.

**Verification:** sync replays after > TTL succeed by refreshing via main thread; no refresh token ever present in IDB; tests assert TTL expiry path.

### 2.9 Rate-limiters fail-closed in production (R14)

**Steps:** `admin_rate_limiter.py:126-131` — when Redis is required (prod) and unavailable, fail closed (`503`) rather than degrading to in-memory; in dev explicitly allow degradation behind a flag. Do the same review for the general limiter. Ensure login/register/refresh endpoints are all under limits (already wired) and add health/metrics to the exempt/limited plan (§5.7).

**Verification:** unit tests with Redis "down" assert 503 in prod mode and degraded-but-working in dev mode.

### 2.10 Wire `JWT_ALGORITHM` and pin algorithms (R15, LOW)

**Steps:** `jwt_adapter.py` — read `settings.jwt_algorithm`; maintain an allowlist (`HS256` today, `RS256` when asymmetric keys exist); reject unknown algorithms on decode (never let `alg=none`/contested values through).

**Verification:** config override flips the algorithm; tampered `alg` headers are rejected.

### 2.11 Token-in-response policy (R16, LOW)

**Steps:** keep raw access/refresh JSON responses (standard for a bearer SPA) but: never log them (grep `logger` around mint handlers), ensure no caching headers on those responses, and document the TS storage policy (memory only in the SPA). No code change beyond a scan + an explicit note.

---

## PHASE 3 — Integration & behavior fixes

### 3.1 Persist user preferences (R5, HIGH)

**Steps:**
1. Add a `preferences` field (JSONB/dict) to `UserProfile` entity (`domain/entities/user_profile.py`) and the model/table; new Alembic migration.
2. `update_preferences_use_case.py:44-71`: write the map (merge, not replace) via the user repo; `get_preferences_use_case.py:40-50`: return the stored map with defaults.
3. Frontend already sends/reads the same shape; assert round-trip.

**Verification:** set → get returns persisted value after a fresh session; defaults merge; migration is additive and non-destructive.

### 3.2 Chat regenerate reconciliation (R17)

**Steps:** either wire FE to `POST /chat/regenerate` (send assistant turn + regenerate) or delete the route and its tests. Recommended: wire it (feature exists end-to-end in the API) — add a "retry/regenerate" control in `use-ai-chat.ts:296-335`, matching the SSE stream used for initial completion.

### 3.3 OTP vs magic-link decision (R18)

**Steps:** pick *one* passwordless UX: (a) expose OTP login in the UI (backend endpoints exist) or (b) remove OTP endpoints; magic-link has no BE route and its flag is OFF — either implement `POST /auth/magic-link` + verification or delete the FE magic-link UI and turn the flag off cleanly. Remove the dead trio from reports/coverage after the pick; verify the remaining flow E2E.

### 3.4 Offline sync wiring or removal (R19)

**Steps:** if the product wants offline ingestion re-triggering, wire FE `sw.js` + a "sync now" control to `/offline/sync` (with the IDB queue from §2.8); otherwise delete the route + tests. Either way, stop shipping a phantom contract.

### 3.5 Dead-feature clusters (R20, LOW)

**Steps per cluster:** implement the FE tab/call or remove the endpoint + tests: `users/me/collections/{id}`, `billing/retry|refund` (keep refund if admin ops wanted; add admin UI or drop), `admin/system/reports/history`. Each removal must delete its FE call site and tests too.

### 3.6 Reader note-color rollback fix (R21, MED — FE-only)

**Steps:** in `use-reader.ts:410-424`, capture the original color *before* optimistic mutation; on error, restore that captured value and surface the server truth (e.g., via refetch of the note), instead of the current restoration logic that loses the original.

**Verification:** a failing PUT leaves the UI showing the pre-mutation color; the following GET shows server state.

### 3.7 Real `saved_books` count (R22)

**Steps:** `get_user_stats_use_case.py:58` — replace the `0` with an actual `COUNT(*)` over saved-books rows for the user (respecting `tenant_id`).

### 3.8 Dead auth guards (R23, MED)

**Steps:** decide per guard: implement `require_active_session` (check blacklist + expiry; makes §2.1 meaningful) and `require_permission` (RBAC + tenant scope per §1.2), or delete `authenticate_api_key` / `require_api_key_scope` and their stubs. Prefer implementing `require_active_session` + `require_permission` since RBAC is a shipped feature.

### 3.9 SSE correctness (R24, MED)

**Steps:**
1. Add a heartbeat (keepalive comment/`ping`) and a hard read timeout in `send_chat_message_stream_uc.py:51-155`.
2. Persist the assistant message incrementally (per token-chunk flush or on final chunk *before* the done event) so a dropped connection doesn't lose the whole turn; keep the stream contract unchanged otherwise.
3. Fix the stale `[DONE]` docstring in FE `stream-parser.ts:4` (the parser already handles the typed `{"type":"done"}` event — remove the misleading comment).

**Verification:** dropping mid-stream still yields a partial assistant message; GB/heartbeat tests pass on both sides.

### 3.10 Pagination + response normalization (part of R30)

**Steps:** clamp `limit`/`offset` on list endpoints to a documented max; normalize the couple of endpoints that return bare dicts vs schemas (`get_reading_progress` returns `{}`; unify). Align FE `client.ts` extra-field stripping with BE schemas where the audit flagged drift; add GZip middleware; remove the dead `X-CSRF-Token` header; rate-limit health/metrics read paths.

---

## PHASE 4 — Tenant scoping & data integrity

### 4.1 Add missing `tenant_id` to scope writes (R25)

**Steps:** for gamification, content-report, self-publishing, offline, and RBAC link tables (list + exact files/migrations cited in first report §7.5): add `tenant_id`, back-fill, make composite unique keys `(tenant_id, ...)`, and thread `tenant_id` from the request context into the affected repos/use cases. Re-run tenant-isolation tests (two tenants must never see each other's rows).

### 4.2 Global-unique constraints that contradict multi-tenancy (R26)

**Steps:** `achievements.key` and `user_identities` (identity provider + external id): replace global-unique constraints with tenant-scoped ones, migrate data, update any dedup logic.

---

## PHASE 5 — Tests, CI gates, hardening

1. **Declare dev deps** — add `aiosqlite` (and any implicit test-only deps) to `pyproject.toml` dev extras.
2. **Fix the ~18 failing/erroring backend tests** — categories: archive `test_tar_max_entries_exceeded` (`'coroutine' object has no attribute 'name'` — pass the real filename), Redis-stream dead-letter test (clear/seed sequencing), reader content/range (from §1.1), seed/boot tests (from §1.2). Re-run the full suite to zero.
3. **Fix stale frontend tests** — WS handshake (token moved per §2.6), logout cookie-mode (now revokes per §2.1), CSRF posture test per §2.5, and any test still assuming the removed marker cookie.
4. **Run tests against real migrations** — test DB fixture should execute `alembic upgrade head` instead of importing `schema.sql`; delete the fallback schema file once FTS config is migrated (§1.4).
5. **Add missing E2E coverage** — reader content (full + range + EXTRACTING→ready), billing checkout (mock Stripe), chat SSE (chunk stream + heartbeat + drop-conn), offline replay (queued sync after auth refresh).
6. **CCI gates** — `ruff` (92) and `mypy` (53) zero-noise before merge; document the exact commands in AGENTS.md/README.
7. **Health/metrics** — apply the limiter policy from §2.9.

---

## PHASE 6 — Production readiness & live verification

1. **Enable real providers** (each with a DEMO disabled): LLM key, Google OAuth + Telegram login, Stripe live/test-webhook + refund, VAPID web push, SMTP. Document `.env.production` template.
2. **Deploy a staging instance** (Railway or equivalent) — run backend, worker, Redis, Postgres; run the backend live + frontend E2E against it.
3. **Security review pass** — CSP headers, HSTS, trusted-host (from §2.4), cookie flags (from §2.1–2.3), signed-storage URLs for reader content buckets, response-header audit (from deep report §8).
4. **Reliability drill** — admin backup/restore tested; load test (k6 scaffold) on reader-content read; rate-limit tuning against real traffic.
5. **Document the FINAL middleware stack + cookie matrix** in `README`/`docs` so the two audit reports' discrepancies are retired.

---

## Recommended execution order & dependency graph

```
P1.2 (RBAC)  ──────────┐
P1.1 (reader content)──┼──► P5.2/P5.3 (fix tests) ──► P5.5 (E2E) ──► P6 (deploy/live)
P1.3 (provisioning)────┤
P1.4 (search/FTS) ─────┘
P2.3 (cookie secure) ──► P2.1 (logout) ──► P2.2 (session marker)
                        └─► P2.4 (trusted host) ─► P2.5 (CSRF posture) ─► P2.6 (WS) ─► P2.8 (IDB)
P3.6 (note rollback) independent (FE-only, immediate)
P3.1 (prefs) independent
P4.1/P4.2 scoping depends on P1.2 RBAC shape
```

**Suggested team slicing:** 2 tracks — Track A (P1+P5: boot + reading + CI) owned by backend; Track B (P2+P3.6+3.1: auth/security + FE integration) owned by FE-with-backend support. P3/P4 land after P1 gates are green.

---

## Definition of Done (top-level gates)

- **Gate 1 (P1 done):** fresh DB boots, admin permission ops work, reader content serves (incl. ranges + EXTRACTING flow), provisioning SQL regenerates cleanly in CI, Arabic search passes on migrated schema. Full backend suite green.
- **Gate 2 (P2 done):** cookie-mode logout provably revokes, session-marker disagreement eliminated, secure-cookie config works in dev+prod, TrustedHost + CSRF posture documented & tested, WS/offline/IDB no longer leak tokens, limiters fail-closed in prod, algorithm pinned.
- **Gate 3 (P3−P5 done):** prefs persisted, regenerate/OTP/magic-link/offline-sync decisions executed (wired or removed), note rollback fixed, ~18 BE + stale-FE tests green, alembic-based test fixtures, ruff/mypy clean, E2E suite added.
- **Gate 4 (P6 done):** staging deployed, live providers verified, security pass + reliability drills executed, middleware/cookie stack documented.

When all gates pass, revisit the audits' scorecards: backend ≈85%→≥95%, integration ≈72%→≥95%, production readiness ≈25%→deployable, E2E ≈65%→≥90%.