# Frontend Audit Fixes Required (2026-12-20)

Frontend source code (`ysyalmsayd85/Bayan-frontend`) is **not present** in this workspace (`/workspaces` contains only `Bayan-backend`).  
Per instructions, this file provides the required frontend changes to apply manually.

## F-01 — Refresh token returned in JSON despite HttpOnly cookie mode
Backend fix applied: backend now omits `refresh_token` from JSON by default and only includes it when `AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY=true` (legacy explicit mode). Cookies remain httpOnly (`bayan_refresh`).

Frontend actions:
1. `lib/api/client.ts` and `lib/stores/auth-store.ts`
   - Ensure cookie-mode flow never reads/stores `refresh_token` from JSON.
   - Treat missing `refresh_token` as normal in cookie mode.
   - Refresh request should send empty body / no token body when cookie mode is active (cookie is sent by browser with `credentials: 'include'`).
2. Add tests (frontend):
   - login/refresh/2FA/OTP success responses in cookie mode contain no `refresh_token`; client still authenticates using access token + refresh cookie.
   - logout clears cookies/state; refresh after logout fails.

## F-02 — IndexedDB records not account-scoped; logout does not clear private data
Files (from audit): `lib/db/indexed-db.ts`, `lib/stores/auth-store.ts`.

Required changes:
1. Introduce account namespace for private stores.
   - Add `owner_user_id` (and `tenant_id` when available) to records in private stores: `savedBooks`, `collections`, `collectionBooks`, `recentBooks`, `categoryColors`, `pendingProgress` (and any other user-specific store).
   - Key records by composite key (e.g. `${tenantId}:${userId}:${bookId}`) or index by owner and filter all reads/writes by current authenticated identity.
2. Classify stores:
   - Private/user-owned: savedBooks, collections, collectionBooks, recentBooks, categoryColors, pendingProgress, local chat history metadata if stored in IDB.
   - Public/shared (policy decision): `downloadedBooks` / `downloadedContent` may remain device-shared ONLY if product allows offline content sharing; otherwise partition/clear. Do not delete shared offline content blindly on logout unless policy requires.
3. Logout/account-switch lifecycle (`lib/stores/auth-store.ts` logout + auth bootstrap):
   - On explicit logout: clear in-memory auth/user state, websocket, and clear private IndexedDB stores for current user (or all private stores if partitioning not yet migrated).
   - On account switch (different user id logs in): do not expose previous user's private records; migrate/namespace old records safely.
4. Migration:
   - Bump IndexedDB DB version; on upgrade migrate legacy unscoped records to a "legacy/unknown-owner" bucket or drop only if safe. Prefer quarantining over leaking.
5. Tests:
   - User A saves/collects/progress, logout, User B logs in => B sees none of A's private records.
   - Same-tab account switch.
   - Public downloaded content behavior matches product policy.

## F-03 — Pending reading progress not bound to originating user
Files: `lib/db/indexed-db.ts`, `lib/hooks/use-reading-sync.ts`, `public/sw.js`.

Required changes:
1. `PendingProgressRecord` must include immutable ownership metadata:
   - `owner_user_id`, `owner_tenant_id` (or tenant), `session_generation`/auth epoch, `created_at`, `updated_at`.
   - Key by `${owner_user_id}:${book_id}` (and tenant if needed), not just `book_id`.
2. `use-reading-sync.ts` flush logic:
   - Before sending any pending record, verify current authenticated user matches record owner.
   - On mismatch: do not send; keep quarantined or drop only with explicit policy; never replay under another account.
   - When enqueueing, always stamp current user identity.
3. `public/sw.js` background sync replay:
   - Do not accept a token from any arbitrary controlled client for a record owned by a different user.
   - Request token from a client whose authenticated identity matches record owner (message includes owner id / nonce binding), or defer replay.
   - Never delete valid pending record solely because identity/token is unavailable; retry later.
4. Tests:
   - Offline as A, switch to B, reconnect => A's record not sent with B credentials.
   - Same book for two users creates distinct records.
   - Expired token replay only uses matching owner's token.

## F-04 — Chat history survives logout / not account-scoped
Files: `lib/api/chat.ts`, `lib/stores/auth-store.ts`, `lib/hooks/use-ai-chat.ts`.

Required changes:
1. Namespace local chat history key by user+tenant, e.g. `bayan_chat_history:${tenantId}:${userId}`.
2. On logout/account switch clear in-memory chat state and local chat storage for previous identity (or prevent reads across identities).
3. `use-ai-chat.ts` must only load local history when stored owner identity matches current authenticated user.
4. Clear/partition attached book/persona/attachment cached state on account switch.
5. Tests:
   - A chats, logout, B logs in with empty API history => no A transcript shown.
   - API history fetch failure after B login must not fallback to A's local transcript.
   - A can recover own transcript only when identity matches.

## F-12 — Reader range response contract mismatch
Files: `lib/api/reader.ts`, `lib/hooks/use-reader.ts`.

Required backend/FE contract (apply on both sides):
- For range responses return/consume: `items`, `range_start`, `range_end`, `returned_count`, `total_count`, `has_more`, and source page metadata.
- Frontend must validate `returned_count` against the requested/clamped effective range, NOT against full-book total.
- Keep strict full-document invariants for full-book responses.

Frontend change:
- In `assertPageIntegrity()` / range handling, only enforce "total equals returned" when response is full-document (no range requested / range covers whole book). For partial ranges, validate range bounds and returned_count.

## F-13 — PDF first textual page incorrectly required to be page 1
Files: `lib/api/reader.ts`, `lib/hooks/use-reader.ts`.

Frontend change:
- Remove invariant "first page number must be 1".
- Allow first extracted textual page to be any positive source page number.
- Keep invariants: page numbers positive integers, monotonic/non-decreasing as required by rendering, no fabricated page 1, and validate against published/known page count when provided.
- Distinguish source PDF page number from reader-visible text page index.

## F-15 — Service worker drops queued progress when API base is relative
Files: `public/sw.js`, `lib/hooks/use-reading-sync.ts`, `lib/api/constants.ts`.

Required changes:
1. Accept relative same-origin API base (`/api/v1`) in SW replay.
   - Resolve with `new URL(apiBase, self.location.origin)` when value starts with `/`.
2. Only reject truly invalid/unsafe origins.
3. Do not delete valid pending records on config resolution errors; keep for retry and log/report.
4. Store normalized absolute URL when possible, but keep backward compatibility with existing relative values.

## F-16 — CSP/WebSocket origin divergence
Files: `middleware.ts`, `lib/api/constants.ts`, `lib/api/websocket.ts`.

Required changes:
- Derive CSP `connect-src` from the same validated origins used by API/WebSocket clients.
- Include configured backend WS/WSS origin when `NEXT_PUBLIC_BACKEND_ORIGIN` is set.
- Allow same-origin ws(s) when API is relative/same-origin.
- Reject unsafe schemes and do not add broad wildcards.

## F-17 — Production API URL validation permits plain HTTP external origins
Files: `lib/api/constants.ts` (and any env validation).

Required changes:
- In production: allow relative same-origin paths (`/...`) or absolute `https://` origins only.
- Reject absolute `http://` external origins in production (except explicit localhost-only dev/test path if already gated by NODE_ENV/test).
- Apply same validation to `NEXT_PUBLIC_BACKEND_ORIGIN` (must be https/wss-equivalent origin in production).
- Validate by parsing URL and checking protocol/hostname, not string prefix.

## Suggested frontend test additions
- Auth store/client: cookie-mode refresh/login omits refresh_token body/storage.
- IndexedDB partitioning + logout/account-switch tests.
- Pending progress replay ownership tests (unit for queue + SW behavior where feasible).
- Chat history namespace/logout tests.
- Reader range/page-integrity tests (image-only cover PDF; range response).
- SW replay accepts `/api/v1`.
- Env/CSP validation tests for prod http rejection and WS origin alignment.

## Minimal patch sketch (manual)
(Apply conceptually; exact line numbers may differ.)

### `lib/api/constants.ts`
- tighten `validateApiBaseUrl()`:
  - allow relative `/...`
  - allow `https://...` always
  - allow `http://localhost/127.0.0.1/[::1]` only in non-production/test
  - reject `http://` external in production
- add `validateBackendOrigin()` same policy for WS/HTTP backend origin.

### `public/sw.js`
- when reading `apiBase`:
  - if starts with `/`, `apiBase = new URL(apiBase, self.location.origin).toString()`
  - if invalid, keep record (do not delete) and return retryable failure.

### `lib/stores/auth-store.ts`
- on logout: call `chatApi.clearHistoryLocally()` / namespaced clear; clear private IndexedDB stores or current-user partition; reset chat/store state.
- on login/session hydrate: set active identity used by DB/chat namespacing.

### `lib/db/indexed-db.ts`
- add owner fields and owner indexes; require owner for private-store operations.
- add `clearPrivateDataForUser(userId, tenantId)`.

### `lib/hooks/use-reading-sync.ts`
- include owner identity in pending records; skip replay when owner mismatches current user.

### `lib/api/chat.ts` / `lib/hooks/use-ai-chat.ts`
- key local history by `${tenant}:${userId}`; guard reads by identity.

