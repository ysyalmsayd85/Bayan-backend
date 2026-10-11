# Bayan Frontend — Full System Audit Report

Generated: 2026-07-14 | Source files: ~280 | Test files: 91 | Total tests: ~520

---

## Executive Summary

This audit examined the entire frontend codebase across 5 dimensions: **code quality**, **test coverage**, **security & type safety**, **architectural consistency**, and **app routing**. The codebase is functional with good patterns in the admin panel and API layer, but has notable gaps in test coverage, error boundary handling, and some stale/misconfigured code.

**Overall health**: Moderate — stable for current use, but risky for growth.

---

## HIGH Severity Issues

### H1. All 14 route segments missing segment-level `error.tsx`

Every route in `app/` (`/auth`, `/bayan`, `/explore`, `/discover`, `/billing`, `/library`, `/profile`, `/requests`, `/reviews`, `/publish`, `/design-system`, `/reader`, `/admin`, `/book/[id]`) lacks its own `error.tsx`. The sole root `app/error.tsx` catches all errors, which tears down the **entire layout tree** (BottomNav, ThemeProvider, Toaster, AuthInit) on any error in any segment instead of just that segment's children.

**Files affected**: All 14 route segments
**Fix**: Add `error.tsx` at each route segment with a self-contained error UI

### H2. `lib/hooks/use-google-signin.ts` — Stale closure on `onError` callback

The `onError` callback (line 72, 91) is used inside `useEffect` but is **not in the dependency array** and does NOT use the ref pattern that `onCredential` uses (lines 67-68). If the parent re-renders with a new `onError`, the old one is still called. Eslint rule is disabled at line 95.

**File**: `lib/hooks/use-google-signin.ts:72,91`
**Fix**: Apply the same `callbackRef` pattern used for `onCredential` (lines 63-68) to `onError`.

### H3. `lib/hooks/use-reviews.ts:76-78` — `onSubmit` never updates local store

After successfully creating a review via API, the returned data is **not added to the store**. The user must refresh the page to see their new review in the list.

**File**: `lib/hooks/use-reviews.ts:76-78`
**Fix**: After `reviewApi.create()` succeeds, add the returned review to the store via `setReviews()`.

### H4. `lib/api/chat.ts:80-86` — Duplicate token refresh logic via raw `fetch`

`sendMessageStream` uses raw `fetch` (not `apiClient`), completely bypassing the Axios interceptor. It manually implements 401 detection → `refreshTokens()` retry, creating **two independent code paths** for token refresh. Future changes to the interceptor's refresh logic will not apply here.

**File**: `lib/api/chat.ts:80-86`
**Fix**: Use `apiClient` with streaming support, or extract the refresh logic into a shared utility.

### H5. `components/profile/settings-screen.tsx` — 1,390-line monolith

This single file manages: profile editing, 2FA setup (QR/recovery/code verification), notification preferences, theme toggle, language picker, email change, password change, account deletion, and data export — approximately 30+ state variables and handlers.

**File**: `components/profile/settings-screen.tsx` (1,390 lines)
**Fix**: Split into 5-10 focused sub-components (e.g., `ProfileForm`, `TwoFactorSetup`, `NotificationPrefs`, `AccountDangerZone`, etc.)

### H6. Missing `generateMetadata` for `/book/[id]`

The book detail page cannot set dynamic `<title>`, `<meta>`, or Open Graph tags because it has no `generateMetadata` function. Every book page share the root layout's generic metadata.

**File**: `app/book/[id]/page.tsx`
**Fix**: Add `generateMetadata` that fetches book data and returns `{ title: book.title, description: book.description, openGraph: {...} }`.

### H7. `lib/api/account.ts` — 15 API methods fully untested

All account management endpoints (change password, forgot/reset password, change email, 2FA setup/verify/disable, avatar upload, login history, preferences, export data, link email) have **zero test coverage**.

**File**: `lib/api/account.ts`
**Fix**: Create `tests/api/account.test.ts` covering all 15 methods.

### H8. `lib/api/admin-system-extended.ts` + `lib/api/admin-system.ts` — 31 admin API methods untested

All system management endpoints (services, user presence, queue, permissions, monitoring, reports, backups, health, metrics, config, cache, jobs, storage, search index) have **zero test coverage**.

**Files**: `lib/api/admin-system.ts`, `lib/api/admin-system-extended.ts`
**Fix**: Create dedicated test files covering success and error paths.

### H9. `lib/api/websocket.ts` — Full WebSocket class untested

The `BayanWebSocket` class with connect, disconnect, send, ping, auto-reconnect, and message handling has **zero test coverage**. This is a complex state machine that's risky to leave untested.

**File**: `lib/api/websocket.ts` (143 lines)
**Fix**: Create `tests/api/websocket.test.ts` with connection lifecycle, reconnection, and message handling tests.

### H10. `lib/hooks/use-auth.test.ts` — All 4 2FA methods untested

`setup2fa`, `verify2fa`, `disable2fa`, and `challenge2fa` have **zero test coverage** despite being critical auth flows.

**File**: `tests/hooks/use-auth.test.ts`
**Fix**: Add tests for all 4 2FA methods covering success and error paths.

---

## MEDIUM Severity Issues

### M1. All app pages missing `metadata` exports

Every page file (14 total) lacks its own `metadata` export, meaning they all use the root layout's generic title and description. No per-page SEO optimization exists.

**Files**: All 14 `app/*/page.tsx` files
**Fix**: Add `metadata` (or `generateMetadata` for dynamic pages) to each route.

### M2. `lib/stores/admin-store.ts` — `Set` in Zustand state causes referential inequality

`_locks: new Set<string>()` is stored in Zustand state and recreated on every state update with the spread pattern `new Set([...get()._locks, lockKey])`. Any component selecting `_locks` would re-render on every state change. Mitigated because `_locks` is not exposed via `useAdmin()`, but it's still a land mine.

**File**: `lib/stores/admin-store.ts:10,50,107,130,153`
**Fix**: Replace `Set` with a plain `Record<string, boolean>` or extract locking out of Zustand.

### M3. `lib/stores/discover-store.ts:36-58` — Module-level fixture evaluation at import time

Fixture data expressions are evaluated at module import time (not lazily), even if the store is never mounted. Adds ~1KB of dead code execution on every load.

**File**: `lib/stores/discover-store.ts:36-58`
**Fix**: Wrap fixture evaluation in a lazy getter or move inside an action.

### M4. `lib/api/client.ts:206-221` — String literals instead of `ErrorCode` constants

`mapHttpError` uses raw string literals like `'TOKEN_EXPIRED'`, `'TOKEN_INVALID'` instead of referencing `ErrorCode.TOKEN_EXPIRED`, `ErrorCode.TOKEN_INVALID`. If the `ErrorCode` object is modified, the interceptor won't reflect changes.

**File**: `lib/api/client.ts:206-221`
**Fix**: Replace string literals with `ErrorCode.*` references.

### M5. `lib/hooks/use-ai-chat.ts:254-280` — `retryLastMessage` / `regenerateLastAssistant` stale closure

Both methods call `sendMessage` which depends on `activeConversationId`. If `activeConversationId` changes while the user has pending messages, retry uses the old conversation ID.

**File**: `lib/hooks/use-ai-chat.ts:254-280`
**Fix**: Add `activeConversationId` to the dependency array or use a ref to track it.

### M6. `lib/hooks/use-reader.ts:97` — `eslint-disable` on effect dependencies

Effect has `[bookId]` only but uses many store actions. Adding all would cause unnecessary re-runs, but the current setup is fragile if the effect's logic changes.

**File**: `lib/hooks/use-reader.ts:97`
**Fix**: Either use individual store selectors (stable references) or document why each action is safe to omit.

### M7. No client-side auth guard on multiple routes

`/library`, `/profile`, `/reviews`, `/publish`, `/reader`, `/bayan` either rely solely on middleware (which doesn't cover API failures) or are treated as public. A brief flash of unauthenticated content occurs before API calls reject.

**Files**: `app/library/page.tsx`, `app/profile/page.tsx`, `app/reviews/page.tsx`, `app/publish/page.tsx`, `app/reader/page.tsx`, `app/bayan/page.tsx`
**Fix**: Add client-side auth check (redirect to `/auth` if not authenticated) to all pages that require login.

### M8. Missing loading states on multiple routes

`/requests` uses `Suspense fallback={null}` — blank screen while loading. `/discover`, `/reviews`, `/publish` have no `loading.tsx`.

**Files**: `app/requests/page.tsx:6`, `app/discover/page.tsx`, `app/reviews/page.tsx`, `app/publish/page.tsx`
**Fix**: Add meaningful spinners/skeletons.

### M9. `lib/hooks/use-ai-chat.test.ts` — 12 of ~25 methods untested

Conversation management methods (createConversation, selectConversation, renameConversation, togglePinConversation, toggleArchiveConversation, deleteConversation, retryLastMessage, regenerateLastAssistant, toggleSelectionMode, copySelectedMessages, stopVoiceInput, clearError) have no tests.

**File**: `tests/hooks/use-ai-chat.test.ts`
**Fix**: Add tests for all untested methods.

### M10. Dead mock code in tests

- `tests/hooks/use-admin.test.ts:13-15` — Mocks `toggleUserStatusById`, `toggleAdminRoleById`, `updateRequestStatusById` which don't exist on the real `adminApi`
- `tests/hooks/use-search.test.ts:11-13` — Mocks `discoverApi.getAll` which is never called in any test
- `tests/hooks/use-profile-debug.test.ts` — A single test that logs to console without assertions
- `tests/hooks/use-books.test.ts:7` — Mocks `getTrendingBooks` which doesn't exist on `booksApi`

**Files**: Multiple test files
**Fix**: Remove dead mocks; convert `use-profile-debug.test.ts` to proper assertions or delete.

### M11. `tests/hooks/use-reviews.test.ts` — `onDelete` not tested

The delete review flow has zero test coverage.

**File**: `tests/hooks/use-reviews.test.ts`
**Fix**: Add `onDelete` test.

---

## LOW Severity Issues

### L1. Unused components (dead code)

- `components/book-license-badge.tsx` (40 lines) — not imported anywhere in the app
- `components/error-boundary.tsx` (72 lines) — not imported anywhere; defined but never mounted

**Fix**: Remove or wire into the app accordingly.

### L2. Parallel design systems cause confusion

Two sets of primitives exist: `components/ui/` (Radix-based via `@base-ui/react`) and `components/bayan/` (framer-motion styled). They have conceptual duplicates: button, input, card, skeleton, empty-state, error-state. Additionally, `book-card` exists in 3 locations (explore, discover, library) with incompatible interfaces, and `empty-state` exists in 4 variants.

**Fix**: Consolidate into a single design system.

### L3. `lib/db/indexed-db.ts` — `db.close()` called before transaction completion

`db.close()` is called immediately after initiating the request in multiple helper functions. If the transaction hasn't completed, this could cause issues on some browsers.

**File**: `lib/db/indexed-db.ts:48,58,69,79,89,131,154,187`
**Fix**: Ensure transactions complete before closing the database.

### L4. `lib/api/websocket.ts:30` — Fragile regex for WebSocket URL

`API_BASE_URL.replace(/^http/, 'ws').replace(/\/api\/v1$/, '')` assumes URL ends with `/api/v1`. Will silently produce a wrong URL if the base path changes.

**File**: `lib/api/websocket.ts:30`
**Fix**: Use a `URL` constructor or a more robust path transformation.

### L5. `lib/hooks/use-book-detail.ts:34` — Uses `file_url` instead of `cover_url` for cover images

The `bookOutToDetail` mapping uses `book.file_url || '/placeholder.svg'` for the cover field instead of `book.cover_url`. Results in missing cover images for books where `file_url` differs from `cover_url`.

**File**: `lib/hooks/use-book-detail.ts:34`
**Fix**: Use `cover_url` with appropriate fallback.

### L6. `lib/hooks/use-categories.ts:27-39` — Inconsistent promise chain style

Uses `.then().catch().finally()` instead of async/await like the rest of the codebase.

**File**: `lib/hooks/use-categories.ts:27-39`
**Fix**: Convert to async/await for consistency.

### L7. 17 near-identical admin component test files

All admin tab test files follow the exact same pattern (~80-100 lines each, testing loading state, data rendering, error toast). Could be consolidated into parameterized test suites.

**Files**: `tests/components/system-*-tab.test.tsx` (17 files)
**Fix**: Consolidate into a shared test factory.

### L8. 6 chat API methods untested in `tests/api/chat.test.ts`

`listConversations`, `createConversation`, `renameConversation`, `togglePinConversation`, `toggleArchiveConversation`, `deleteConversation` have no tests (only 3 of 9 are tested).

**File**: `tests/api/chat.test.ts`
**Fix**: Add tests for all 6 conversation management methods.

### L9. Coverage thresholds set too low

Current thresholds (40% stmts, 28% branches, 35% functions, 41% lines) are far below current actual coverage (~50% stmts) and well below industry norms.

**File**: `vitest.config.ts`
**Fix**: Raise thresholds progressively to at least 60% stmts, 45% branches.

---

## Architectural Observations

### Two Design Systems

The project has two parallel component libraries:
- `components/ui/` (10 files, Radix-style via `@base-ui/react`) — used by admin, explore, reader, profile
- `components/bayan/` (24 files, framer-motion styled) — used by auth screens and premium chat

These duplicate Button, Input, Card, Skeleton, EmptyState, and ErrorState with different APIs. Feature components mix both liberally. A consolidation would reduce maintenance burden.

### Consistent Patterns (Strengths)

- 17 admin tab files follow a nearly identical structure (`TFunction` prop pattern, `sonner` toast, `@/components/ui/*` primitives) — strong consistency
- API layer is well-typed with dedicated `lib/api/*.ts` files and matching test files
- Zustand stores follow a predictable pattern with `create<Store>((set, get) => ({...}))`
- Auth system has thorough interceptor coverage (401 retry, 429 backoff, cross-tab sync, JWT validation)

### Coverage by Layer

| Layer | Files | Test Coverage | Status |
|-------|-------|---------------|--------|
| `lib/api/` (client + 19 modules) | 20 | 17/20 have test files | **3 missing** (account, admin-system, admin-system-extended, websocket) |
| `lib/stores/` (14 stores) | 14 | 14/14 have test files | Complete |
| `lib/hooks/` (21 hooks) | 21 | 21/21 have test files | Complete |
| `lib/db/indexed-db.ts` | 1 | 1 test file | Complete |
| `lib/` helpers (i18n, types, utils, flags) | 4 | 4 test files | Complete |
| `components/` (172 files) | 172 | 37/172 have test files | **~80% untested** |
| `app/` (14 pages + layouts) | ~20 | 0 test files | **0% covered** |

---

## Recommendations (Prioritized)

### Immediate (next sprint)
1. Add `error.tsx` to `/auth`, `/bayan`, `/explore`, `/book/[id]`, `/admin` (highest traffic segments)
2. Write `tests/api/account.test.ts` (covers 15 critical account/2FA methods)
3. Fix stale closure in `use-google-signin.ts:72,91`
4. Fix `use-reviews.ts:76-78` — populate store after review creation
5. Remove dead mock code in `use-admin.test.ts` and `use-search.test.ts`

### Short-term (next 2 sprints)
6. Write tests for `admin-system.ts` and `admin-system-extended.ts` (31 admin methods)
7. Add 2FA tests (`setup2fa`, `verify2fa`, `disable2fa`, `challenge2fa`) to `use-auth.test.ts`
8. Add `loading.tsx` to `/discover`, `/reviews`, `/requests`, `/publish`
9. Add client-side auth guards to `/library`, `/profile`, `/bayan`, `/reader`, `/publish`
10. Write `tests/api/websocket.test.ts`

### Medium-term (next quarter)
11. Split `settings-screen.tsx` (1,390 lines) into focused sub-components
12. Consolidate two design systems (`components/ui/` vs `components/bayan/`)
13. Add `generateMetadata` to `/book/[id]/page.tsx` and `metadata` to all pages
14. Consolidate 17 admin component test files into parameterized suites
15. Raise coverage thresholds to 60% stmts / 45% branches

---

## File Counts

| Directory | Source Files | Test Files | Coverage |
|-----------|-------------|------------|----------|
| `lib/api/` | 22 | 17 | ~77% |
| `lib/stores/` | 14 | 14 | 100% |
| `lib/hooks/` | 21 | 21 | 100% |
| `lib/db/` | 1 | 1 | 100% |
| `lib/` (other) | 5 | 4 | 80% |
| `components/` | 172 | 37 | ~22% |
| `app/` | ~20 | 0 | 0% |
| **Total** | **~255** | **94** | **~37%** |
