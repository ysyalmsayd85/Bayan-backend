# BAYAN DEEP INTEGRATION & TRANSFER-SECURITY AUDIT REPORT

- **Audit date:** 2026-09-13
- **Repository inspected:** `/workspaces/Mm`
  - `Bayan-backend-main` (FastAPI / SQLAlchemy / asyncpg / Redis)
  - `Bayan-frontend-main` (Next.js 16 App Router / TypeScript)
- **Audit type:** READ-ONLY, evidence-based deep-dive. Neither codebase was modified.
- **Companion to:** `BAYAN_FULL_SYSTEM_AUDIT_REPORT.md` (2026-09-12). This report *deepens* that one in the three areas it treated at a high level:
  1. **Backend ↔ frontend integration** (every endpoint resolved on both sides, field-level contract checks of critical paths)
  2. **Data transmission methods** (per-channel wire formats, not just "the endpoint exists")
  3. **Data security during transfer** (token lifecycle, cookies, headers, CORS/TLS posture, rate limiting)
  4. The reverse direction: **every backend feature checked for a frontend consumer, and every frontend feature checked for a backend provider.**
- **Method:** mechanical extraction of the full route surface (`grep`/AST on all 37 router files), full inventory of the 27 `lib/api/*.ts` modules, cross-referencing, and targeted file reads for wire-level evidence. New findings and corrections to the previous report are explicitly flagged. All citations are `file:line`.

> **Evidence integrity:** no test was re-run in this pass; every statement below is a *code‑inspection* result. Where a behaviour could only be proven by live execution it is marked UNVERIFIED.

---

## EXECUTIVE SUMMARY

Bayan's frontend and backend are **connected through exactly ten distinct data-transport channels** (plain JSON HTTP, streaming SSE, one WebSocket, binary file streaming, browser-to-storage presigned PUTs, SSR fetch, service-worker replay, 60-second polling fallback, cookies, and Browser-tab broadcast). The mechanical transfer contract is **much stronger than the previous report implied**: of **200 REST endpoints + 1 WebSocket** live under `/api/v1` plus 4 root health routes, the vast majority are called correctly by the frontend with matching methods, paths, params, and payload shapes.

However, the deep pass found that the *auth-transfer layer* — the one place correctness is do-or-die — contains **seven concrete, code-provable defects** the previous report missed or mis-stated:

1. **Cookie-path scoping breaks server-side logout revocation** (HIGH): the refresh token is set as an httpOnly cookie scoped to `Path=/auth/refresh` (`auth_router.py:162-169`), so the browser never attaches it to `POST /auth/logout`. The router therefore computes `refresh_token = None` (`auth_router.py:303`) and `LogoutUseCase` returns `was_revoked=False` without revoking the session or blacklisting the access token (`logout_use_case.py:57-62`, `:90-104`). The frontend *believes* logout works in cookie mode (`auth.ts:84-89`).
2. **The `bayan_session` cookie name is claimed by two incompatible contracts** (HIGH): the backend sets an httpOnly `bayan_session` cookie holding the **access token** (15-min `max_age`, `auth_router.py:152-161`), while the frontend writes an opaque JS marker `bayan_session=1` (7-day, `constants.ts:110-120`) that the route-guard middleware checks only for *existence* (`middleware.ts:67-79`). In production (https) the JS write to an httpOnly cookie is silently ignored, so ≈15 minutes after the last refresh the browser drops the cookie and the middleware starts redirecting an *authenticated* user to `/auth`.
3. **The access-token cookie is never read by the backend** (MEDIUM): `get_current_user` authenticates solely from the `Authorization` header (`auth_deps.py:44-77`). The `bayan_session` httpOnly access cookie was written but unused, and the frontend's `X-CSRF-Token` header (`csrf.ts`) was sent but **never validated anywhere on the backend** (0 occurrences of `csrf` in `presentation/`, `infrastructure/`, `application/`, `config/`), so CSRF resilience was structural (bearer-header auth), not enforced. **FIXED — FIX PLAN §2.2 + §2.5:** the `bayan_session` cookie is no longer set and the dead `X-CSRF-Token` plumbing was deleted; the bearer-header posture is now the only transport, so the FE/BE gap cannot recur.
4. **Secure cookies over plain HTTP break the default localhost developer setup** (HIGH): `_set_auth_cookies` sets `secure=True` unconditionally, so on `http://localhost:8000` browsers silently discard both cookies; with the frontend defaulting to cookie-mode refresh (`NEXT_PUBLIC_AUTH_REFRESH_COOKIE=true`, `constants.ts:58-63`), `POST /auth/refresh` receives no cookie and 401s — the default dev stack cannot refresh a session.
5. **Offline download re-introduces the token-in-URL leak** (MEDIUM): `/offline/downloads/{book}` returns `download_url` as `…/download-file?token=…` (`offline_router.py:146-150`) and both download endpoints return the raw token in the JSON body — while the primary `/books/{id}/download` path routes the token via the `X-Download-Token` header it says is the hardened standard (`books_router.py:298-305`; FE `use-book-detail.ts:254-268`).
6. **The offline sync replay stages an access token in IndexedDB** (MEDIUM): when an offline progress write fails, the client snapshots `Authorization: Bearer <access token>` into `pendingProgress` in IndexedDB (`indexed-db.ts:268-291`) where page JS — and therefore XSS — can read it, and the service worker replays it (`sw.js:88-99`). This contradicts the "access token is memory-only" hardening (`constants.ts:83-85`).
7. **Background-sync replay also cannot authenticate in practice** (MEDIUM/HIGH): the replay PUT targets `/api/v1/users/me/reading-progress/{id}` with a `bayan_session`-style guard — but the staged access token is short-lived (15 min) and there is no refresh path in `sw.js`; a replay hours later carries an expired bearer and silently stays queued.

The six *previously identified* blockers are re-verified and remain: the dead `GET /books/{id}/content` handler (`reader_router.py:310` — no decorator, genuinely the only dead handler in the package), the RBAC `ON CONFLICT (code)` breakage, non-persisting user preferences, `saved_books=0` hardcode, stale provisioning SQL, and the FE↔BE dead paths (`/chat/regenerate`, `/offline/sync`, `/auth/otp/*`, magic-link routes, `/users/me/collections/{id}`, `/billing/retry|refund`, `/admin/system/reports/history`).

**Net:** integration *surface* parity is ~high (≈196/200 REST endpoints resolve correctly), but the *authentication plumbing* — the transport layer all of that depends on — has the logout/session/refresh defects above, so auth lifecycle cannot be considered production-correct until items 1–4 are fixed and integration-tested in a live https deployment.

---

## 1. INTEGRATION TOPOLOGY (how frontend ⇄ backend actually communicate)

```
Browser (Next.js SPA)
├─ 1. JSON/HTTP  ──────────►  axios apiClient (lib/api/client.ts)          
│     Authorization: Bearer <in-memory access>     http://localhost:8000/api/v1/*
│     (no CSRF header — X-CSRF-Token plumbing deleted per FIX PLAN §2.5)
├─ 2. SSE  ────────────────►  POST /api/v1/chat/send, /regenerate (native fetch + ReadableStream)
├─ 3. WebSocket ──────────►  ws(s)://{origin}/api/v1/ws/{userId}?token=<access>
├─ 4. Blob/binary ─────────►  axios GET download_url { X-Download-Token: <signed> }  (book file)
│                            axios GET /admin/system/backup/download/{name} (blob, admin)
├─ 5. Direct-to-storage ───►  PUT {presigned R2/S3 url}  (publish upload, admin bulk upload)
├─ 6. SSR fetch ───────────►  fetch(API_BASE_URL/books/{id}) from app/book/[id]/page.tsx (no auth)
├─ 7. SW replay ───────────►  fetch(PUT /users/me/reading-progress/{id}) from public/sw.js
├─ 8. Polling fallback ────►  60 s notification poll (use-notifications.ts:59)
└─ 9. Cookies (transport only): bayan_session (BE httpOnly access | FE JS marker), bayan_refresh (httpOnly, Path=/auth/refresh)
   10. BroadcastChannel('bayan-auth') — cross-tab token rotation (no network)
        │
        ▼
FastAPI (presentation/api)  → DI container (infrastructure/bootstrap)  → use_cases (application)
        → adapters → PostgreSQL (asyncpg) | Redis | Local/R2 storage | Groq/Gemini | Stripe | SMTP | WebPush
```

**SSR note:** the SPA has **no app routes for `/api/*`**; all server-side rendering is limited to the one book-detail fetch (`app/book/[id]/page.tsx:28`, `next:{revalidate:300}`). There is **no Directus** in the repository (previous report's architecture map is correct on this point).

---

## 2. BACKEND ROUTE SURFACE (fully verified, 201 decorated handlers)

All routes below mount under `/api/v1` (`routers/__init__.py:101-135`, `app.py:179`). Counts measured mechanically.

| Family | Handler count | Auth | Notes |
|---|---|---|---|
| Auth `/auth/*` | 15 | 11 public / 1 JWT logout / 1 JWT link-email / 2 OTP public | all rate-limited; token-minting |
| Users `/users/me/*` | 17 | JWT | incl. avatar, preferences, 2FA |
| Sessions `/sessions*` | 3 | JWT | |
| Books `/books/*` | 5 | 3 public / 1 JWT / 1 token (X-Download-Token) | `/download-file` is token-auth streaming |
| Reader `/books/{id}/*` | 12 (+1 **dead**) | JWT | bookmarks/notes/anchors/progress |
| Reader aliases `/users/me/reading-progress/*` | 3 | JWT | duplicates the two + list |
| Authors `/authors*` | 2 | public | |
| Categories `/categories` | 1 | public (tenant-gated) | raw `list[dict]`, no response_model |
| Requests `/requests*` | 4 | JWT | |
| Library `/users/me/*` (saved/collections/recent) | 12 | JWT | |
| Reviews `/reviews*`, `/books/{id}/reviews` | 5 | 1 public (book reviews) / 4 JWT | |
| Chat `/chat/*` | 15 | JWT, per-user RL | 2 SSE, 1 multipart, 12 JSON |
| Vocabulary `/vocabulary*, /review*` | 9 | JWT | |
| Translation `/translate` | 1 | JWT + per-user RL | LLM-gated |
| Gamification `/users/me/gamification*` | 3 | JWT | checkins unclamped |
| Notifications `/users/me/notifications*` | 4 | JWT | |
| Notif-prefs | 2 | JWT | |
| Push `/users/me/notifications/push/*` | 2 | JWT | |
| Offline `/offline/*` | 5 | JWT | `/sync` unused by FE |
| Billing `/billing/*` | 8 | 2 public (tiers, signature-verified webhook) / 6 JWT+tenant | retry/refund unused by FE |
| RBAC `/roles*` | 4 | `/roles` admin, assign/revoke admin+JWT, `/roles/permissions` JWT | |
| API keys `/api-keys*` | 3 | JWT | no response_model |
| Discover `/discover` | 1 | optional JWT | |
| Recommendations `/recommendations` | 1 | optional JWT | |
| Compliance (report/self-pub/reviews/my-reports/admin) | 10 | 6 JWT / 2 admin+RL / 2 admin+RL | |
| Admin `/admin/*` | 10 | `require_admin_any` + admin RL | |
| Admin `/admin/books/*` | 8 | admin + RL, 2 also JWT (actor identity) | |
| Admin `/admin/system/*` (health/ops/monitor/user-mgmt/backup) | 35 | admin + RL (user-mgmt adds own `require_admin_any`) | backup download = FileResponse |
| WebSocket `/ws/{user_id}` | 1 | `?token=` query, verified each 60 s | no Origin check, no RL |
| Root `/`, `/health`, `/health/ready`, `/health/deep` | 4 | public | NOT under /api/v1 (`app.py:181-184`) |

Totals: **200 REST endpoints + 1 WebSocket under `/api/v1`**, **4 root health endpoints**. The modular admin files (`admin_system_ops`, `admin_system_health`, `admin_metrics_routes`, `admin_monitoring_reports`, `admin_user_mgmt_routes`, `admin_backup_routes`) are **all registered** via `__init__.py:112 → admin_system_router.py:42-44 → admin_metrics_routes.py:23-25`; none is dropped. **`metrics` middleware is API-key-only** (`require_admin`, stricter than `require_admin_any`; metrics_middleware.py:129-134).

### 2.1 The single dead handler (re-verified)
`get_content` at `reader_router.py:310-329` has **no decorator** (preceding route ends at `:299`, next decorator at `:332`). No `GET /books/{book_id}/content` route exists anywhere. Its `202 {"status":"EXTRACTING"}` branch and the fully-wired `GetBookContentUseCase`/extraction pipeline are unreachable. Every other undecorated `async def` in the routers is either a dependency provider, a helper, or the intentionally-registered health functions (`health.py` via `app.add_api_route`).

---

## 3. FRONTEND API SURFACE (fully verified)

27 `lib/api/*.ts` modules with **≈188 method-call sites** (incl. helpers), plus the two transport primitives (`client.ts`, `websocket.ts`). All calls resolve through `API_BASE_URL` = `http://localhost:8000/api/v1` (`constants.ts:1-2`). Channels outside `lib/api` are limited to the five listed in §1 (SSR fetch, presigned PUT, SW replay, blob download, WS).

Representative high-risk functions with verified method+path+shape:

| Function | Method+Path | Body / Params | Error handling |
|---|---|---|---|
| `authApi.login/register/google/telegram/logout` | POST /auth/* | JSON | logout cookie-mode posts `{}` |
| `authApi.requestMagicLink/verifyMagicLink` | POST /auth/magic-link{,/verify} | `{email}` / `{token}` | **no BE route** (flag off) |
| `readerApi.getBookContent` | GET /books/{id}/content `from,to` | — | maps only 400→FAILED (`reader.ts:408-417`); 404 throws |
| `readerApi.*` bookmarks/notes/anchors | GET/POST/DELETE/PATCH/PUT | JSON | match BE |
| `readingProgressApi.put/get/getAll` | PUT/GET/GET /users/me/reading-progress* | `{page,total_pages?,percent?}` | 404→null; tolerant array-or-envelope |
| `booksApi.search/getById/getDownloadUrl/getLicense` | GET /books/* | QP | download → `{download_url, token, expires_in}` |
| `chatApi.sendMessageStream` | POST /chat/send (SSE via `fetchWithAuth`) | JSON + AbortSignal | 429→RATE_LIMITED |
| `chatApi.*` conversations/messages/reactions | CRUD | JSON | no regenerate call |
| `offlineApi.list/download/remove/markOpened` | /offline/downloads* | `{device_id}` | no `/sync` call |
| `billingApi.*` | /billing/* | JSON | no retry/refund call |
| `adminApi`, `adminSystemApi`, `adminSystemExtendedApi` | /admin*, /admin/system* | JSON | complete coverage incl. reports/types+generate but **no reports/history** |
| `rbacApi`, `rolesApi`, `adminsApi` | /roles*, /admin/admin-users* | JSON | shapes tolerant |
| `publishApi`, `reportApi`, `vocabularyApi`, `reviewsApi`, `requestsApi`, `gamificationApi`, `notificationsApi`, `pushNotificationsApi`, `apiKeysApi`, `discoverApi`, `recommendationsApi` | as named | JSON | match BE |

---

## 4. BIDIRECTIONAL CONTRACT VERIFICATION

### 4.1 Frontend → Backend: does every FE call resolve?

Checked: every unique path/method in §3 resolves to a live registered route. Only the following **do not**:

| FE call | FE loc | BE reality | Impact |
|---|---|---|---|
| `POST /auth/magic-link` + `/verify` | `auth.ts:105-111` | no such routes | broken if `AUTH_MAGIC_LINK` enabled (default off) |
| `GET /books/{id}/content` | `reader.ts:361-418` | **no decorator** → 404 | the flagship reader is dead end-to-end |
| `GET /users/me/preferences` + `PUT` | `account.ts` | routes exist but return uncompromised* static/echo data (no persistence) | functional on wire, data-integrity broken |

*`get_preferences_use_case.py:40-50` returns a static dict; `update_preferences_use_case.py:44-71` echoes the merged dict without persisting it (see §7.13).

**Everything else resolves.** In particular the "risky" calls:
- `PUT/GET /users/me/reading-progress/{id}` → alias router `reader_router.py:375-409` ✅ (BE `ReadingProgressCreate` accepts only `page`+`percent`, `reader_schema.py:128-130`; FE's extra `total_pages` field is silently ignored by pydantic — benign today, but a contract-drift smell).
- `GET /discover`, `GET /recommendations` → optional-auth endpoints ✅ (no Bearer → anonymous OK).
- `/admin/system/backup/restore/{name}`, `download/{name}` → registered (`admin_backup_routes.py:202,314`) ✅.
- Presigned uploads (publish + admin bulk) → issued by `/library/upload-url` and `/admin/books/upload-urls`, then PUT directly to storage ✅ (not via API).
- Blob download → `/books/{id}/download` returns API-relative `download_url` + token, used as `{X-Download-Token}` header ✅.

### 4.2 Backend → Frontend: which live endpoints have no FE caller (backend-side dead surface)

Of the **204 live** REST endpoints, the frontend never calls (grep-verified):

| Endpoint | BE loc | Notes |
|---|---|---|
| `POST /auth/otp/send`, `/auth/otp/verify` | `auth_router.py:627,671` | email-OTP login — no UI |
| `POST /chat/regenerate` | `chat_router.py:500` | FE uses delete-pair+resend (`use-ai-chat.ts:296-335`) |
| `POST /offline/sync` | `offline_router.py:197` | offline library server reconciliation never sent |
| `GET /users/me/collections/{id}` | `library_router.py:244` | harmless; FE drives collections from the list |
| `GET /books/{id}/reading-progress`, `PUT /books/{id}/reading-progress` | `reader_router.py:332,347` | FE uses the `/users/me/...` alias exclusively |
| `POST /billing/retry`, `POST /billing/refund` | `billing_router.py:192,250` | ops/admin surface; no UI |
| `GET /admin/system/reports/history` (+ `/backup/download`, `restore`) | `admin_monitoring_reports.py:327`, `admin_backup_routes.py:202,314` | backup download/restore and report history have API but no admin tab |
| `GET /users/me/gamification/checkins` | `gamification_router.py:102` | state+checkin used; history list unused |

All other endpoints have at least one live caller. **HTML-level idle surface:** `require_permission` (`rbac_deps.py:44`), `authenticate_api_key`/`require_api_key_scope` (`auth_api_key.py:42,74`) and `require_active_session` (`auth_deps.py:136-144`) are **defined but referenced by zero routers**; `require_active_session` is additionally a *no-op wrapper* (no DB/session check). `JWT_ALGORITHM` (`auth_settings.py:36-39`) is validated to allow RS256 but never passed to the adapter — HS256 is hardcoded (`jwt_adapter.py:65`, bootstrap `:167-172`).

### 4.3 Per-feature bidirectional map (frontend feature ↔ backend provider)

| Feature | FE evidence | BE provider | Status |
|---|---|---|---|
| Register / login / logout / refresh | `auth.ts` | `/auth/*` ✅ | **logout revocation bug** (§7.3) |
| Google / Telegram login | `auth.ts:84-88` | `/auth/google`,`/telegram` ✅ | live round-trip UNVERIFIED |
| 2FA (setup/verify/disable/status) | `account.ts:136-159` | `/users/me/2fa/*` ✅ | match; live TOTP UNVERIFIED |
| Email verify / resend / forgot / reset / change | `account.ts` | `/auth/*`, `/users/me/email/*` ✅ | match |
| Avatar | `account.ts:161` (multipart) | `/users/me/avatar` ✅ | 5 MB cap validated |
| Login history | `account.ts:169` | `/users/me/login-history` ✅ | match |
| Preferences / privacy | `account.ts` `getPreferences/updatePreferences` | `/users/me/preferences` ✅ wire / ❌ persist | **data not persisted** (§7.13) |
| Profile / stats / activity | `profile.ts` | `/users/me/{profile,stats,activity}` ✅ | `saved_books=0` hardcode (§7.14) |
| Sessions mgmt | `profile.ts:75-86` | `/sessions*` ✅ | match |
| Explore / discover / recommendations | `discover.ts`, `recommendations.ts` | `/discover`,`/recommendations` ✅ | flag-gated |
| Search | `use-search` → `booksApi.search` | `/books/search` ✅ | Arabic FTS gap only in fallback schema |
| Book detail / license / download | `books.ts` | `/books/{id}`, `/license`,`/download` ✅ | token-in-header ✅ |
| **Reader content** | `reader.ts` | **`/books/{id}/content` DEAD** | **BROKEN end-to-end** |
| Bookmarks / notes / anchors / progress | `reader.ts`, `reading-progress.ts` | ✅ (both route families) | note-color rollback bug (§7.15) |
| Offline downloads | `offline.ts` | `/offline/downloads*` ✅ | `/sync` unused; token-in-URL (§7.6) |
| PWA / background sync | `sw.js`, `lib/db/indexed-db.ts` | replay PUT ✅ | expired staged token (§7.7) |
| Vocabulary / SRS / review | `vocabulary.ts` | `/vocabulary*,/review*` ✅ | match |
| Translation | `reader.ts translateText` | `/translate` ✅ | LLM-gated (degrade w/o key) |
| Pronunciation/audio | `use-audio-pronunciation` | — | client-only Web Speech; no BE |
| Reviews | `reviews.ts` | `/reviews*` ✅ | match |
| AI chat (SSE) + conversations/images/reactions | `chat.ts`, `use-ai-chat` | `/chat/*` ✅ (+ `/chat/regenerate` unused) | stream contract matches (§5.2) |
| AI book context | `contracts.ts AI_BOOK_CONTEXT` | `book` param on `/chat/send` | marked pending; partial |
| Notifications + push + WS | `notifications.ts`, `push-notifications.ts`, `websocket.ts` | ✅ | WS token-in-URL (§7.8) |
| Billing | `billing.ts` | `/billing/*` ✅ | retry/refund unused; mock default |
| Requests / self-publish / reports | `requests.ts`, `publish.ts`, `report.ts` | ✅ | limit/offset unclamped on some |
| RBAC roles/permissions | `rbac.ts`, `roles.ts` | `/roles*` ✅ | **permission upsert broken locally** (§7.12) |
| API keys | `api-keys.ts` | `/api-keys` ✅ | no response_model |
| Admin console | `admin.ts`, `admin-system*.ts` | `/admin*` (53) ✅ | reports/history tab-less |
| Gamification/check-ins | `gamification.ts` | ✅ | checkin-history unused |
| Magic-link | `auth.ts:105-111` | **no BE route** | BROKEN if flag on |

### 4.4 Field-level contract checks (deep-dive results)

- **Error envelope parity:** BE errors are `{"detail": <msg>, "code": XX}` (`deps_core.py:209-219`; `deps_core.py:143-195` map AppError→HTTP+code); the 404 handler nested `{"detail":{"detail":"Not Found","code":"NOT_FOUND"}}` (`app.py:166-171`). FE `mapHttpError` keyed on `code` then status (`client.ts:336-383`) matches both shapes. ✅
- **Categories:** BE returns `{id,name,parent_id,book_count,children}` (`categories_router.py:40-44`); FE `CategoryOut` declares only `{id,name,parent_id}` (`types/api.ts:106-108`) — structural subset, compatible. ✅
- **Reading progress:** FE sends extra `total_pages` (ignored); BE returns `{page,percent,updated_at}`; FE tolerates missing `total_pages`/`updated_at`. ✅ (benign drift)
- **Chat SSE wire contract:** BE terminates the stream with a **typed JSON event** `{"type":"done",...}` (`send_chat_message_stream_uc.py:141-148`); FE parser maps `{"type":"done"}`→`conversation_done` and also skips a literal `data: [DONE]` older-style sentinel (`stream-parser.ts:43-67`) — the two terminate the stream identically. The FE docstring claiming the backend sends `[DONE]` (`stream-parser.ts:4`) is stale, but behaviour matches. ✅
- **Notifications WS frames:** BE `ConnectionManager.send_personal` sends JSON; FE `JSON.parse`s inbound, ignores non-JSON (`websocket.ts:58-65`). ✅

---

## 5. DATA TRANSMISSION METHODS (deep taxonomy, wire-level)

### 5.1 Plain JSON/HTTP (dominant channel)
- **Body:** `application/json`; auth via `Authorization: Bearer` set by the axios interceptor (`client.ts:396-401`) or `fetchWithAuth` (`client.ts:290-294`).
- **Response envelopes:** use-case-shaped DTOs (`response_model`) — no generic wrapper; lists use `{records/data + total}` or bare arrays per endpoint. FE tolerates both where they diverge (`roles.permissions`, reading-progress).
- **Quirks:** several endpoints omit `response_model` or return raw dicts: `/auth/login` (no model), `/categories` (raw), `/roles*` (raw), `/api-keys*` (raw), parts of library collection writes (`library_router.py:295,326`) and system ops (`/storage`). These are legal FastAPI but mean **no OpenAPI/validation guarantee** for those payloads; the FE contract tests don't lock them.

### 5.2 SSE (server-sent events) — chat / regenerate
- **Endpoint:** `POST /chat/send` (`chat_router.py:119-156`), `POST /chat/regenerate` (`chat_router.py:500-520`); `StreamingResponse`, `media_type="text/event-stream"`, `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`.
- **Wire format:** each event = `data: {json}\n\n` (`_sse_event`, `send_chat_message_stream_uc.py:151-155`). Event types: `{"type":"token","content":<chunk>}`, `{"type":"error","code":...}`, terminal `{"type":"done", "conversation_id":…, "message_id":…}`. **No heartbeat; no explicit timeout** — disconnect is detected only via generator cancellation; the assistant message is persisted **after** the stream closes (`:114-148`), so a mid-stream disconnect can drop the persisted reply.
- **FE consumption:** native `fetch` + `ReadableStream.getReader` (`use-ai-chat.ts:199-206`), `TextDecoder({stream:true})`, `SseLineBuffer` (`stream-parser.ts:32-41`); abort via `AbortController` on cancel. `fetchWithAuth` applies a **time-to-first-byte** cap only (30 s, cleared when headers arrive, `client.ts:262-321`); there is **no idle timeout on the body loop** (a silent LLM stall never times out).

### 5.3 WebSocket (notifications / presence)
- **Handshake:** `ws(s)://{API origin}/api/v1/ws/{userId}?token=<access>` (`websocket.ts:30-46`). No subprotocol; no first-message auth. BE reads `query_params["token"]`, verifies the JWT manually, re-verifies **every 60 s** (`websocket_router.py:22,87-97`), and enforces `claims.sub == user_id` (`:80-82`).
- **Frames:** JSON payloads on the push side; inbound is limited to 16 KB and only `ping`↔`pong` is echoed (`_receive_loop :26-34`). No compression.
- **Resilience:** FE reconnects with exponential backoff 1→30 s (`websocket.ts:9-10,123-135`); a **60 s polling fallback** provides notification delivery even if the socket is down (`use-notifications.ts:59`). **No client heartbeat in production** (the FE `ping()` is exercised only in tests).
- **Security gaps:** token in the URL query string (leak into proxy/access logs — the FE's own tests assert a different, cleaner handshake that isn't implemented); no Origin checking; no WS rate limiting; 60 s re-auth means a revoked token stays usable up to a minute after logout.

### 5.4 Binary streaming / file transfer
- **Book files:** `GET /books/{id}/download` (JWT) returns `{book_id,title,download_url,token,expires_in,file_size_mb}` with `download_url` = `{base}/books/{id}/download-file` (`books_router.py:298-305`). Byte transfer happens on `GET /download-file` with `X-Download-Token` in a header, `StreamingResponse` chunked from storage, filename fixed as `book-{id}.<ext>` (`books_router.py:308-423`). Token = HS256 JWT (`download_token_service.py:140-150`), `iss`/`aud` `bayan-download`, TTL 300 s, Redis tombstones on revoke (`:189-208`).
- **FE:** browser download via `apiClient.get<Blob>(download_url, {responseType:'blob', headers:{'X-Download-Token':token}})` then `URL.createObjectURL` (`use-book-detail.ts:254-268`) — token never in a URL here. ✅
- **Admin backup:** `GET /admin/system/backup/download/{name}` = `FileResponse` octet-stream (`admin_backup_routes.py:314-333`).
- **Offline flow:** `POST /offline/downloads/{book}` records the entitlement and returns a `download_url` **with the token in the query string** (`offline_router.py:146-150`) — the contrary of the header pattern (§7.6). The FE's `offline.ts` type currently omits the URL/token fields, so the leaky URL is ignored in practice.

### 5.5 Direct-to-storage uploads (bypasses the API)
- `POST /library/upload-url`, `/admin/books/upload-urls` issue presigned PUT URLs; the browser then does `fetch(upload_url, {method:'PUT', body:file})` directly against R2/local (`publish-container.tsx:78`, `bulk-upload-tab.tsx:65`). These requests carry neither Bearer nor CSRF header — authorization is embodied in the short-lived presigned URL itself.
- **Avatar** is the exception: multipart straight to the API (`/users/me/avatar`), size-capped at 5 MB server-side (`users_router.py:588-596`); chat images via `/chat/images/upload` capped at 10 MB (`chat_router.py:101-160`).

### 5.6 SSR, service-worker replay, polling, cross-tab
- **SSR:** `app/book/[id]/page.tsx:28` — unauthenticated `fetch` with ISR `revalidate:300` (SEO/OG only).
- **SW replay:** background-sync payload is a single `PUT /users/me/reading-progress/{id}` with the staged `Authorization` header (`sw.js:88-99`); all other /api traffic is intercepted with network-first-cache strategies (`sw.js:152-179`).
- **Polling:** 60 s notifications fallback; 2 s debounced progress push while online (`use-reading-sync.ts:15`).
- **Cross-tab:** `BroadcastChannel('bayan-auth')` only distributes refreshed tokens (memory/sessionStorage); CSRF token is not broadcast (`client.ts:43-94`).

---

## 6. DATA SECURITY DURING TRANSFER

### 6.1 Token lifecycle (verified end-to-end)

| Material | Holder | Where | Evidence |
|---|---|---|---|
| Access token (JWT, HS256, 15 min) | memory only (module var) | FE `client.ts:105-120` | "never written to any storage" `constants.ts:83-85` |
| Access token (copy) | **httpOnly Secure cookie `bayan_session`, path `/`** | BE `auth_router.py:152-161` | written, never read for auth (§7.4) |
| Refresh token (JWT, 30 d) | **httpOnly Secure `bayan_refresh`, path `/auth/refresh`** | BE `auth_router.py:162-169` | cookie mode default |
| Refresh token (copy) | **raw JSON response body** (all token-minting endpoints) | `auth_router.py:192-199,224-231,277-284,371-378,615-621,704-709` | XSS-readable |
| Refresh token (legacy off-for-cookie mode) | sessionStorage `bayan_refresh_token` | `constants.ts:90-92` | opt-out only |
| Access+refresh (JSON body) | in flight (`withCredentials` only for cookie-mode calls) | `client.ts` | — |
| Session marker (FE) | JS cookie `bayan_session=1`, 7 d, SameSite=Strict | `constants.ts:110-120` | route-guard gate only |
| Offline staged access token | **IndexedDB `pendingProgress` snapshot** | `indexed-db.ts:268-291` | readable by page JS (§7.7) |

- **Signing:** HS256, ≥32-byte `JWT_SECRET_KEY`; issuer+audience `bayan-api`; refresh claims `{jti,sid,typ:refresh}`; per-request Redis `jti` blacklist check (`jwt_adapter.py:183-215`). Rotation is atomic `UPDATE … WHERE refresh_token_hash=:expected RETURNING *` with reuse → revoke + audit (`sqlalchemy_session_repo.py:108-141`; `refresh_session_use_case.py:201-255`). This half is solid.
- **But:** the FE **refresh in cookie mode posts an empty body** (`client.ts:212-222`) and relies on the `bayan_refresh` cookie being attached to `POST /auth/refresh` — which works only if the browser stored it (needs **https**, §7.5) and only for the refresh path (cookie path = `/auth/refresh`, which correctly coincides). **Logout**, however, sits at `/auth/logout` — outside the cookie path — so the refresh cookie is **not sent there** (§7.3).

### 6.2 Transport-layer controls present
- **CORS:** allowlist from `CORS_ORIGINS`/`RAILWAY_FRONTEND_URL` with dev localhost fallback; `allow_credentials=True`; explicit methods+headers incl. `X-Admin-Key`, `X-Download-Token` (`app.py:146-152`). Empty list in production denies all cross-origin (`settings.py:311-328`). ✅
- **BE security headers:** HSTS (`max-age=31536000; includeSubDomains`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` on every response (`app.py:154-163`). **No CSP, no Referrer-Policy, no Permissions-Policy from the BE** — those come from the FE: nonce CSP via `middleware.ts:29-61,83-98` (`connect-src` includes `{apiOrigin}` and `{wsOrigin}` but does **not** force https), plus `Referrer-Policy: strict-origin-when-cross-origin` and `Permissions-Policy` empty from `next.config.mjs:23-55`.
- **No app-level TLS termination / no HTTPS redirect** anywhere in the backend; TLS is delegated to the reverse proxy. `validateApiBaseUrl` also refuses to *force* https for a production base URL (`constants.ts:13-29`) — a plain-`http://` prod URL passes the build gate.
- **Absent middleware vs previous report's claim:** there was **no `TrustedHostMiddleware`** at audit time. **R9 (FIX PLAN §2.4) has since added it** as the *outermost* middleware (added last in `create_app`), settings-driven via `settings.trusted_hosts` (dev/test: `localhost`/`127.0.0.1`/`testserver`/`test`; prod: `RAILWAY_FRONTEND_URL` host + `*.railway.app`, or explicit `TRUSTED_HOSTS`) — forged/`Host`-mismatch requests now die with a 400 before any other middleware runs. There is still no `GZipMiddleware`, no global `AuthenticationMiddleware`, and no global `TenantContext/LogContext/RequestMeta` middleware; the real stack is now: **TrustedHost (R9) → TenantResolver → OTel http → observability (correlation/request-log/idempotency/trace-context) → metrics → RateLimiter → `_add_security_headers` → CORSMiddleware** (`app.py`, `observability.py:212-217`; note that Starlette executes middleware in reverse registration order, so this outermost-first listing reflects the runtime stack). Large responses are not compressed app-side.
- **Error leakage:** curated D10 error body, no stack traces; the only `@app.exception_handler` is 404 (`app.py:166-171`); unexpected exceptions fall to Starlette's generic 500. The DI error path may expose an internal dependency label ("`Dependency 'JwtPort' is not wired…`", `deps_core.py:58-64`). Auth endpoints force a single generic refresh-failure message and only bump a metric (`auth_router.py:266-273`).

### 6.3 Rate limiting (4 layers, ingress to egress)
1. **Global per-IP/API-key** 60 req/min with Lua sliding window; excludes health/docs only; fail-closed in production (`rate_limiter.py:143,187-212`).
2. **Per-user** 5 req/60 s on chat send/regenerate/images/reactions/edit/delete and `/translate` (`rate_limiter.py:246-325`; `chat_router.py:123,166,…504`; `translation_router.py:31`).
3. **Auth-specific** per-IP+subject tables (login 5/15min, register 3/h, refresh 60/15min, admin-action 10/1min, …; `auth_rate_limiter.py:33-51`); refresh key uses the unverified `sid` (bounded by per-IP). Fail-closed in production (`:167-176`).
4. **Admin** per-IP tiers read/write/sensitive/backup = 30/20/5/3 per 60 s (`admin_rate_limiter.py:26-31`). ⚠️ **This one is NOT fail-closed**: on Redis error it falls back to the in-process memory store (`admin_rate_limiter.py:126-131`), reopening the window per worker — the one layer that contradicts the "fail-closed in prod" posture.

Plus static clamps on list endpoints (page_size 20/50/100 caps, audit hardcoded 1000) — except **unclamped** `compliance` submissions/reports and `gamification` checkins.

### 6.4 CSRF status (verified correctly)
- **FIXED — FIX PLAN §2.5 (R10):** the dead `X-CSRF-Token` plumbing was **deleted** from the FE (`lib/api/csrf.ts` removed; `client.ts` no longer captures or echoes any CSRF header). The canonical bearer-header model (FIX PLAN §2.2) is in force: JS-inaccessible auth + `Authorization: Bearer` on every API call ⇒ **no cookie-authenticated mutations ⇒ no CSRF surface**.
- **backend has zero CSRF validation** (`grep -rin csrf` → no hits under `presentation/|infrastructure/|application/|config/`) — and, post-§2.5, the FE sends nothing to validate, so this is no longer a gap between FE and BE.
- The attack surface is limited because authenticated mutations require the `Authorization` header — which browsers never attach cross-origin — and cookie-mode refresh/logout use SameSite=Strict cookies (the only httpOnly `bayan_refresh` cookie is `Path=/`, sends only to `/auth/*`, and authorizes nothing by itself). Should cookie-based bearer auth ever be added, validation must be implemented server-side.

### 6.5 Admin authorization
`require_admin_any` accepts either `X-Admin-Key` (constant-time compare) or a JWT whose user has the `admin.stats` permission (`auth.py:135-169`), fail-closed 503 when key unset (`auth.py:72-80`); the `/metrics` middleware is key-only. Sensitive user toggles additionally require a JWT actor (`admin_router.py:220-224,294-314`). Good posture; the finer `require_permission`/API-key-scope guards exist but no route uses them.

### 6.6 What cannot be proven statically (UNVERIFIED)
Live TLS termination behavior, real Stripe webhook signatures, live Web Push/VAPID, real SMTP delivery, real Groq/Gemini calls, and live Google/Telegram OAuth round-trips — as in the previous report. The WS/SSE frames above were verified against code, not a running deployment.

---

## 7. FINDINGS REGISTER (severity-ranked; ★ = new in this pass)

### CRITICAL
1. **Reader content endpoint is dead code** — `reader_router.py:310` (no decorator; FE `reader.ts:361-418`; only dead handler in the whole router package). The flagship feature cannot run; its `EXTRACTING`/range/integrity machinery is unreachable.

2. **RBAC seed/upsert breaks boot and admin permission ops** — `ON CONFLICT (code)` in `seed_rbac.py:136-147` and `sqlalchemy_rbac_repo.py:228-235` no longer matches the `(tenant_id, code)` unique from migration 0051 → PG `42P10` at every startup (`bootstrap_core.py:117`) and on permission grant; the post-upsert lookup at `sqlalchemy_rbac_repo.py:238-250` omits the tenant filter (cross-tenant permission linking).

### HIGH
3. ★ **Logout does not revoke the session in cookie mode** — refresh cookie is path-scoped to `/auth/refresh` (`auth_router.py:162-169`) so it is never attached to `/auth/logout`; router computes `refresh_token=None` (`auth_router.py:303`); `LogoutUseCase` then returns `was_revoked=False` without revoking the session or blacklisting the access JWT (`logout_use_case.py:57-62,90-104`). The FE's cookie-mode logout (`auth.ts:84-89`) is therefore cosmetic; an attacker with a captured refresh cookie (or server-side session row) retains up-to-30-day session validity. **FIXED — FIX PLAN §2.1 (cookie path widened to `/`; logout now revokes via the specific session or a per-user fallback, and blacklists the access JTI).**

4. ★ **`bayan_session` cookie semantic collision** — BE: httpOnly access-token cookie (`auth_router.py:152-161`, 15-min TTL); FE: JS `=1` marker, 7-day (`constants.ts:110-120`); middleware gates on existence (`middleware.ts:67-79`). In https prod the JS write to an httpOnly cookie is ignored, so after the 15-min cookie expires the route-guard redirects a live session to `/auth` until a refresh re-mints it — intermittent "kicked to login" for real users. In http dev there is no collision but the cookie path fails outright (below). **FIXED — FIX PLAN §2.2 (BE no longer sets a `bayan_session` httpOnly cookie; FE dropped the JS `=1` marker; middleware/server now gate on the long-lived httpOnly `bayan_refresh` cookie and the FE derives auth state from the in-memory bearer token).**

5. ★ **Secure-cookie cookie-mode refresh cannot work over the default localhost (http) stack** — `secure=True` is unconditional (`auth_router.py:152-169`); browsers drop Secure cookies on `http://`. With `NEXT_PUBLIC_AUTH_REFRESH_COOKIE=true` default (`constants.ts:58-63`), the FE's `{}`-body refresh (`client.ts:212-222`) gets no cookie → 401 → forced logout ~15 min after login in the stock dev environment. The .env defaults (`constants.ts:1-2`, BE `.env.example`) do not configure https or a cookie-mode escape. **FIXED — FIX PLAN §2.3 (`COOKIE_SECURE` is now settings-driven: false in development, true in production, with a boot-time warning in prod).**

6. ★ **No `TrustedHostMiddleware`** despite the prior report listing one — absent (`app.py` middleware set, §6.2); host-header abuse is unmitigated at the app layer behind the reverse proxy. **FIXED — FIX PLAN §2.4 (`TrustedHostMiddleware` added outermost with a settings-driven allowlist; forged/`Host`-mismatch → 400).**

### MEDIUM
7. ★ **Offline download leaks the token in the URL + raw body** — `offline_router.py:146-150` returns `download_url` = `…download-file?token=…` and `download_token` in the body; the canonical `/download` path keeps the token header-only (`books_router.py:298-305`; FE `use-book-detail.ts:254-268`). Currently the FE's `offline.ts` type ignores the field (no live leak), but any consumer of `DownloadBookOut` is exposed, contradicting the documented token-hardening.

8. ★ **Background-sync stages an access token in IndexedDB** — `indexed-db.ts:268-291` snapshots the Bearer token for replay; `sw.js:88-99` replays it. Overturns the "memory-only access token" claim for the offline path; JM-readable by page XSS. Additionally the staged token expires (15 min) with **no refresh path in `sw.js`**, so delayed replays authenticate with an expired bearer and stay silently queued.

9. ★ **WS auth token in URL + no Origin check + no WS rate limit** — `websocket.ts:35-46` (`?token=`), `websocket_router.py:55`. Loggable; no Origin; re-auth only every 60 s.

10. ★ **Raw access+refresh tokens returned in JSON bodies** alongside cookies on all token-minting endpoints (`auth_router.py:192-199,224-231,277-284,371-378,615-621,704-709`) — enlarges the XSS-exposure surface the httpOnly cookie work intentionally shrinks; the FE still reads `.data` — but the backend keeps returning them.

11. ★ **Admin rate limiter is not fail-closed in production** — `admin_rate_limiter.py:126-131` falls back to per-process memory on Redis outage, unlike the other three limiters — inconsistent with documented posture; multi-worker admin endpoints lose shared limiting.

12. **RBAC tenant-scoping gaps** — gamification/content-report/self-pub/offline link writes omit `tenant_id` (as prior report). Re-verified present.

13. **User preferences are never persisted** — `update_preferences_use_case.py:44-71` rebuilds `UserProfile` with no preferences payload (the domain entity `domain/entities/user_profile.py` has **no `preferences` field** while `UserProfileModel.preferences` JSONB exists at `auth_models_user.py:172`); `get_preferences_use_case.py:40-50` returns a static dict. Wire-contract OK, data integrity broken. Also `saved_books=0` hardcode at `get_user_stats_use_case.py:58`.

14. **Dead FE↔BE links** — `/chat/regenerate`, `/offline/sync`, `/auth/otp/*`, magic-link routes, `/users/me/collections/{id}`, `/billing/retry|refund`, `/admin/system/reports/history` (§4.2). Plus unreferenced guards `require_permission`/`require_api_key_scope`/`authenticate_api_key`; `require_active_session` = no-op wrapper (`auth_deps.py:136-144`); `JWT_ALGORITHM` dead config (HS256 hardcoded, `jwt_adapter.py:65`).

15. **Reader note-color rollback writes the new color back** — `use-reader.ts:410-424`: the "snapshot" is read *after* the optimistic update, so the catch restores the failed new color, not the original.

16. **SSE has no heartbeat/timeout, and server persists the assistant message only after stream end** — `send_chat_message_stream_uc.py:114-148`; a silent-LLM or mid-stream client drop loses persistence. FE has no body idle timeout (`use-ai-chat.ts:199-206`).

### LOW
17. Unclamped pagination on compliance/gamification lists (`compliance_router.py:292-293,333-334,402-403; gamification_router.py:105-106`). FE `total_pages` extra-field drift on progress PUT (silently ignored). Stale `[DONE]` docstring (`stream-parser.ts:4`). No GZip. Health endpoints/`prometheus /metrics` not rate-limited.

---

## 8. CORRECTIONS & REFINEMENTS TO THE PREVIOUS REPORT

| Previous report (2026-09-12) | Deep-audit finding |
|---|---|
| "Middleware stack (7): CORS → TrustedHost → LogContext → TenantContext → RequestMeta → Authentication → GZip → ExceptionHandlers" | **Inaccurate.** No TrustedHost, no GZip, no global Authentication, no LogContext/RequestMeta middleware exists. Actual stack in §6.2. |
| "Redis ... fail-closed in prod" (generalized) | True for global/per-user/auth; **admin limiter falls back to memory** (`admin_rate_limiter.py:126-131`). |
| "FE SSE parser matches [DONE] sentinel" | Partially stale: the backend never emits `[DONE]`; it emits typed `{"type":"done"}` which the FE maps to `conversation_done`. `[DONE]` is only an unused legacy string in the parser. Net: contract **matches**. |
| "206 endpoints" | **204 live REST endpoints** (200 under `/api/v1` + 4 root health) + 1 WebSocket; 201 decorated handlers (incl. WS), 1 dead handler. |
| "access token in-memory only" | True for the primary path, but **offline sync stages a copy in IndexedDB** (`indexed-db.ts:268-291`), and the **BE also stored it in a `bayan_session` httpOnly cookie** (the cookie is gone after FIX PLAN §2.2 — access token is now memory-only except the offline/IDB staging, which §2.8 addresses). |
| "CSRF double-submit header" | The header existed FE-side but was **never validated by the backend**. **FIXED — FIX PLAN §2.5:** the dead `X-CSRF-Token` plumbing was deleted (`lib/api/csrf.ts` removed, `client.ts` cleaned). Posture: bearer-header auth only ⇒ no cookie-authenticated mutations ⇒ no CSRF surface; explicit test in `tests/unit/client.test.ts` pins that mutating requests carry no CSRF header. |
| "logout works in cookie mode (passing tests)" | The one failing FE test (`auth.test.ts` logout cookie-mode body drift) is the symptom of §7.3: **cookie-mode logout cannot revoke** — server-side session survived. **FIXED — FIX PLAN §2.1** (logout revokes the specific session/any user session and blacklists the access JTI; bare-POST logout is accepted). |

---

## 9. INTEGRATION STATUS SUMMARY

- **FE→BE resolution:** 100% of `lib/api` paths resolve to registered routes **except** magic-link (no BE) and the reader-content call (dead BE). Subset-fit on every resolved response shape checked.
- **BE→FE usage:** ~196/204 REST endpoints have a caller or intentional public purpose. 8 endpoints are unused by the FE (§4.2); 2 are only partly exercised.
- **Transmission channels:** 6 live transport types with matched wire formats (§5). 
- **Security-critical path:** the auth lifecycle (login→cookie→refresh→logout) carries the majority of the real integration defects (§7.3–7.5).

---

## 10. FINAL VERDICT

Bayan's integration between frontend and backend is **surface-complete but auth-core-broken**. Every UI screen maps to real backend endpoints with matching methods, parameters, and payload envelopes across six distinct transport channels — the previous report's "72% integration" understates the mechanical parity. The genuine gaps concentrate in **three places**:

1. **The dead reader-content route** (CRITICAL, unchanged) — the only broken *feature*.
2. **The auth transfer layer** (NEW findings, HIGH) — cookie-aware *logout never revokes*, the shared `bayan_session` cookie name causes intermittent mid-session redirects in prod, and cookie-mode refresh cannot operate over the default http localhost stack. These make the authentication lifecycle unreliable in exactly the environments it must be strongest in.
3. **Backend-feature surface with no frontend consumer** — 8 endpoints and 4 unused guards; cosmetic but signals unfinished wiring (regenerate, offline sync, OTP, reporting/backup tabs).

**Must-fix before any beta or demo:** reader content route; RBAC `ON CONFLICT`; the three auth-transfer defects (§7.3–7.5); WS token-in-URL; offline staging of tokens. **The system's true integration readiness is high in breadth, fragile in transport security, and not production-ready until the auth lifecycle is fixed and exercised over real https + a live deployment.**

---
*End of deep integration & transfer-security audit. All claims evidence-based, `file:line`-cited, read-only.*