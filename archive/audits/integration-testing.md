# Integration Testing Report — Bayan Frontend

**Date:** August 26, 2026
**Phase:** 10 — Live Backend Integration Testing
**Status:** API client audit + E2E coverage audit complete. Live backend testing requires Docker + running API.

---

## 1. Environment Setup

### Prerequisites

```bash
# Start backend
docker compose up -d

# Set environment variables
export NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
export NEXT_PUBLIC_ENV=development

# Install frontend dependencies
npm install --legacy-peer-deps

# Start frontend
npm run dev
```

### Test Configuration

- **E2E framework:** Playwright (`@playwright/test`)
- **Test runner:** `npx playwright test`
- **Config file:** `playwright.config.ts`
- **Test user:** `test-user@example.com` / `TestPassword123!`
- **Environment variables:** `E2E_EMAIL`, `E2E_PASSWORD`, `E2E_API_BASE_URL`

---

## 2. API Client Architecture

### Endpoint Coverage (120+ endpoints across 22 API modules)

| Module | File | Endpoints | Auth Required |
|--------|------|-----------|---------------|
| Auth | `lib/api/auth.ts` | 8 | Mixed |
| Account | `lib/api/account.ts` | 15 | Mostly yes |
| Books | `lib/api/books.ts` | 6 | Mixed |
| Chat | `lib/api/chat.ts` | 12 | Yes |
| Library | `lib/api/library.ts` | 11 | Yes |
| Reader | `lib/api/reader.ts` | 9 | Yes |
| Reviews | `lib/api/reviews.ts` | 5 | Mixed |
| Billing | `lib/api/billing.ts` | 5 | Yes |
| Notifications | `lib/api/notifications.ts` | 6 | Yes |
| Profile | `lib/api/profile.ts` | 8 | Yes |
| Admin | `lib/api/admin.ts` | 17 | Yes |
| Admin Users | `lib/api/admins.ts` | 3 | Yes |
| Admin System | `lib/api/admin-system.ts` | 14 | Yes |
| Admin Extended | `lib/api/admin-system-extended.ts` | 20 | Yes |
| WebSocket | `lib/api/websocket.ts` | 1 | Yes |
| Requests | `lib/api/requests.ts` | 3 | Yes |
| Reports | `lib/api/report.ts` | 3 | Yes |
| Discover | `lib/api/discover.ts` | 1 | No |
| Publish | `lib/api/publish.ts` | 3 | Yes |
| API Keys | `lib/api/api-keys.ts` | 3 | Yes |
| Gamification | `lib/api/gamification.ts` | 3 | Yes |
| Roles | `lib/api/roles.ts` | 1 | Yes |

### Error Handling

- **Centralized Axios interceptor** handles 401 (auto-refresh + retry), 429 (exponential backoff, max 3 retries), and TOKEN_INVALID (immediate logout)
- **`fetchWithAuth()`** mirrors the same 401 refresh logic for streaming endpoints; now also includes 429 retry with exponential backoff
- **Error types:** `ApiError` with typed `ErrorCode` enum (14 codes) used consistently across all API modules
- **Cross-tab coordination:** BroadcastChannel broadcasts token rotation to sibling tabs

### Token Flow

| Token | Storage | Lifetime |
|-------|---------|----------|
| Access token | In-memory only (`client.ts` module scope) | Short (refreshed automatically) |
| Refresh token | `sessionStorage` (interim; httpOnly cookie planned) | 7 days |
| Session cookie | `document.cookie` (SameSite=Strict, opaque `=1` marker) | 7 days |

---

## 3. E2E Test Suite Coverage

### Test Files (21 spec files, ~130 test cases)

| Spec File | Tests | Coverage Area |
|-----------|-------|---------------|
| `auth.spec.ts` | 13 | Login, register, logout, protected routes |
| `two-fa.spec.ts` | 11 | 2FA setup, verify, disable, login challenge |
| `books.spec.ts` | 5 | Explore, discover, search navigation |
| `chat.spec.ts` | 2 | Chat page loads |
| `chat-flow.spec.ts` | 12 | Send, stream, stop, regenerate, sidebar, new chat |
| `reader.spec.ts` | 1 | Reader redirect to auth |
| `search.spec.ts` | 3 | Search input, URL change, filters |
| `search-flow.spec.ts` | 15 | Full search + book detail + reviews + collections |
| `library.spec.ts` | 3 | Library redirect to auth |
| `profile.spec.ts` | 2 | Profile redirect to auth |
| `admin.spec.ts` | 3 | Admin redirect, feature flag |
| `reviews.spec.ts` | 3 | Reviews redirect to auth |
| `billing-flow.spec.ts` | 10 | Plan display, tiers, checkout, Stripe, history |
| `flows.spec.ts` | 12 | Full user flow: login → book → reader → bookmark → library → logout |
| `report-flow.spec.ts` | 8 | Report dialog, form, API |
| `gamification-flow.spec.ts` | 6 | Streak, check-in, achievements, API |
| `publish-flow.spec.ts` | 7 | Publish form, submissions, API |
| `contract-verify.spec.ts` | 47 | Direct API calls to 47 endpoints (contract testing) |
| `pwa.spec.ts` | 7 | Service worker, manifest, offline page |
| `rtl.spec.ts` | 3 | RTL direction, language switcher |
| `a11y.spec.ts` | 28 | axe scans, keyboard nav, responsive, ARIA |

### Support Files

| File | Purpose |
|------|---------|
| `helpers.ts` | `loginUser()`, `registerUser()`, `injectAuthState()`, `getFirstBookId()`, `searchBooks()`, `saveBook()`, `createCollection()`, `createReview()` |
| `fixtures.ts` | Custom Playwright fixtures: `authenticatedPage`, `testUser`, `secondUser`, `bookId` |
| `global-setup.ts` | Staging frontend reachability check, API health check, test user seeding |
| `totp.ts` | RFC 6238 TOTP implementation for 2FA testing |

---

## 4. Endpoint Coverage Matrix

### Plan Endpoints (from Phase 10.2)

| # | Endpoint | API Client | E2E Test | Contract Test | Status |
|---|----------|-----------|----------|---------------|--------|
| 1 | POST /auth/login | `auth.ts:65` | `auth.spec.ts` (UI + API) | `contract-verify.spec.ts:96` | **FULL** |
| 2 | POST /auth/register + verify | `auth.ts:61,69,73` | `auth.spec.ts` (UI) | `contract-verify.spec.ts:88,104,109` | **STRONG** |
| 3 | POST /auth/google | `auth.ts:77` | — | `contract-verify.spec.ts:114` | **CONTRACT** |
| 4 | GET /books/search | `books.ts:23` | `search-flow.spec.ts` (UI) | `contract-verify.spec.ts:167` | **FULL** |
| 5 | GET /books/{id} | `books.ts:27` | `flows.spec.ts` (UI) | `contract-verify.spec.ts:171` | **GOOD** |
| 6 | GET /books/{id}/content | `reader.ts:121` | `flows.spec.ts` (indirect) | `contract-verify.spec.ts:179` | **PARTIAL** |
| 7 | POST /chat/send (SSE) | `chat.ts:103` | `chat-flow.spec.ts` (UI) | — | **GOOD** |
| 8 | GET/POST /chat/conversations | `chat.ts:166,171` | `chat-flow.spec.ts` (UI) | `contract-verify.spec.ts:208,209` | **GOOD** |
| 9 | PUT /users/me/reading-progress/{bookId} | `reading-progress.ts:39` | `flows.spec.ts` (indirect) | `contract-verify.spec.ts:238` (GET only) | **WEAK** |
| 10 | POST/DELETE /users/me/saved-books/{id} | `library.ts:65,69` | `flows.spec.ts` (POST UI) | `contract-verify.spec.ts:196` (GET) | **PARTIAL** (DELETE untested) |
| 11 | POST/DELETE /users/me/collections | `library.ts:78,88` | `search-flow.spec.ts` (POST UI) | `contract-verify.spec.ts:197,200` | **PARTIAL** (DELETE untested) |
| 12 | POST /reviews | `reviews.ts:26` | `search-flow.spec.ts` (UI form) | `contract-verify.spec.ts:188` | **GOOD** |
| 13 | GET /billing/tiers | `billing.ts:49` | `billing-flow.spec.ts` (UI) | `contract-verify.spec.ts:225` | **GOOD** |
| 14 | POST /billing/checkout | `billing.ts:64` | `billing-flow.spec.ts` (UI + Stripe) | — | **PARTIAL** |
| 15 | GET /users/me/notifications | `notifications.ts:58` | — | `contract-verify.spec.ts:214` | **CONTRACT** |
| 16 | WebSocket /ws/{userId} | `websocket.ts:34` | — | — | **NONE** |
| 17 | GET/POST /admin/* | `admin.ts` (17) + `admins.ts` (3) + `admin-system.ts` (14) + `admin-system-extended.ts` (20) | `admin.spec.ts` (redirect only) | `contract-verify.spec.ts:253-259` (403) | **WEAK** |

### Coverage Summary

| Metric | Count |
|--------|-------|
| Plan endpoints with full/strong coverage | 4 (login, register, search, books/{id}) |
| Plan endpoints with good coverage | 5 (chat, conversations, reviews, tiers, books/{id}) |
| Plan endpoints with partial/weak coverage | 6 |
| Plan endpoints with no coverage | 1 (WebSocket) |
| Contract-verified endpoints | 47 |

---

## 5. Gaps and Recommendations

### Critical Gaps (No Coverage)

| Gap | Recommendation |
|-----|---------------|
| **WebSocket /ws/{userId}** | Create `tests/e2e/websocket.spec.ts` — test connection, auth handshake, message reception, reconnection |
| **DELETE /users/me/saved-books/{id}** | Add `deleteSavedBook()` helper + test: save → verify in library → delete → verify removed |
| **DELETE /users/me/collections/{id}** | Add `deleteCollection()` helper + test: create → verify → delete → verify removed |
| **PUT /users/me/reading-progress/{bookId}** | Add API helper + test: open book → update progress → verify GET returns updated progress |
| **Authenticated admin CRUD** | Create admin user fixture + test: login as admin → GET users → GET stats → manage requests |

### Weak Gaps (Superficial Coverage)

| Gap | Recommendation |
|-----|---------------|
| **POST /billing/checkout** | Add API-level test for checkout session creation (mock Stripe if needed) |
| **GET /users/me/notifications** | Add test: fetch notifications → mark as read → verify read status |
| **GET /books/{id}/content** | Add test: fetch content → verify paragraph structure → test EXTRACTING polling |
| **Email verification flow** | Add test: register → check verification email → verify account |
| **Token refresh** | Add test: wait for token expiry (or mock) → verify `POST /auth/refresh` succeeds |

### Missing Scenarios in Covered Endpoints

| Endpoint | Missing Scenario |
|----------|-----------------|
| POST /auth/login | Concurrent login from multiple tabs |
| POST /chat/send | Rate limiting (429) handling, empty response, long conversation |
| GET /books/search | Pagination edge cases, empty results, special characters |
| POST /reviews | Review edit/delete after creation |
| WebSocket | Connection loss, reconnection, message ordering |

---

## 6. Fixes Applied

| # | File | Change |
|---|------|--------|
| 1 | `lib/api/client.ts` | Added 429 exponential backoff retry to `fetchWithAuth()` (matching Axios interceptor pattern) |
| 2 | `lib/api/chat.ts` | Replaced `throw new Error(...)` with `throw new ApiError(...)` for proper error code display in UI |

---

## 7. Running Integration Tests

### Full E2E Suite

```bash
# Ensure backend is running
docker compose up -d

# Run all E2E tests
npx playwright test

# Run specific test file
npx playwright test tests/e2e/auth.spec.ts

# Run with headed browser (debugging)
npx playwright test --headed

# Run contract verification only
npx playwright test tests/e2e/contract-verify.spec.ts
```

### Unit Tests

```bash
npm test
```

### Type Checking

```bash
npx tsc --noEmit
npm run lint
```

### Performance Audit

```bash
ANALYZE=true npm run build
npx lighthouse http://localhost:3000
```
