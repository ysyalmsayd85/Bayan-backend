# API CONTRACT — Bayan Library Core

> **Version:** 2.8
> **Status:** COMPLETE (Phase 4 — GATE-3 Closure: 137/137 contract tests pass, SMTP non-blocking fix, health/deep not_wired fix)
> **Repository:** Backend (zamzam-bot)
> **Base URL (local):** `http://localhost:8000`
> **Base URL (live):** `https://bayan-backend-production-d073.up.railway.app`
> **API Prefix:** `/api/v1` (D11 — all routes mounted under this prefix; health probes `/health*`, `/`, `/metrics` remain at root)
> **Auth:** JWT Bearer token (`Authorization: Bearer <access_token>`) for user endpoints; Admin API Key / admin JWT for admin endpoints
> **Auth Settings:** Access token TTL = configurable via `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (default 15 min), Refresh token TTL = configurable via `JWT_REFRESH_TOKEN_EXPIRE_DAYS` (default 30 days), Refresh token rotation = ENABLED (D3)
> **Verification:** `scripts/verify_contract.py` (137 tests, 137 passing)
> **Live Examples:** `docs/handoff/examples/` — one JSON file per endpoint (directory not yet committed; see contract test output for sample responses) (200/201/202 responses captured from live verification run)
> **Handoff Report:** `docs/handoff/PHASE3_REPORT.md`

---

## BINDING DECISIONS (D1–D16)

| # | Disputed Point | FINAL DECISION |
|---|---|---|
| D1 | Password login | ADDED. Email + password (Argon2) registration/login, alongside Google and Telegram. |
| D2 | Name field on register | Public API field is `name`. Backend maps it internally to `display_name`. |
| D3 | Refresh token rotation | ENABLED. Every refresh returns a NEW `access_token` + NEW `refresh_token`; the old refresh token is invalidated. Reuse of a consumed refresh token invalidates the whole session and is audit-logged. |
| D4 | `session_id` on refresh/logout | Client NEVER sends it. Backend extracts it from a `sid` claim inside the refresh token. |
| D5 | Unified TokenOut | `{access_token, refresh_token, token_type: "bearer", expires_in, user_id, tenant_id, is_new_user}` — identical across `/auth/login`, `/auth/google`, `/auth/telegram`, `/auth/refresh`. |
| D6 | Search | Params: `q` (optional), `category_id`, `page` (default 1), `page_size` (default 20, max 50), `sort` ∈ {`relevance`,`newest`,`views`,`downloads`}. Response: `{results, total, page, page_size, has_next, from_scraper}`. Empty `q` + `category_id` = browse mode. Both empty → 422. |
| D7 | Request philosophy | Free-form requests allowed: `book_id` is OPTIONAL. Body: `{book_id?, title, author?, notes?}`. `isbn` is dropped. |
| D8 | Request list shape | Wrapped object `{requests: [...], total}` — never a bare list. |
| D9 | Request deletion | `DELETE /requests/{id}` added. Owner only, `PENDING` status only. |
| D10 | Unified error body | `{detail: string, code: string}` where `code` ∈ {UNAUTHENTICATED, TOKEN_EXPIRED, VERIFICATION_REQUIRED, PERMISSION_DENIED, NOT_FOUND, CONFLICT, VALIDATION_ERROR, RATE_LIMITED, QUOTA_EXCEEDED, INVALID_INPUT, UNAVAILABLE, INTERNAL}. |
| D11 | Prefix | ALL API routes mounted under `/api/v1`. `/health*`, `/`, `/metrics` stay at root. |
| D12 | Admin auth from browser | JWT of a user holding the `admin` role via existing RBAC. Admin API Key remains as a machine-only alternative. One dependency `require_admin_any` accepts both. |
| D13 | Sessions paths | Stay under `/sessions`. Add `DELETE /sessions/{id}` and `DELETE /sessions` (all except current). Frontend corrects its paths. |
| D14 | Silent failure in frontend | FORBIDDEN. All API functions throw `ApiError`; hooks render real error/empty states. |
| D15 | Chat over HTTP | Added: `POST /chat/send` (SSE streaming), `GET /chat/history`, `DELETE /chat/history` on top of the existing `ChatUseCase`. |
| D16 | Request-from-book-page | `POST /books/{id}/request` body is `{book_title?, book_author?}` only; user comes from JWT. Frontend removes `user_id` and `title` from the body. |
| D17 | Chat message reactions | Added: `POST /chat/messages/{id}/react` + `DELETE /chat/messages/{id}/react?type=` persist per-user like/dislike/bookmark on assistant messages. `like`/`dislike` are mutually exclusive; `bookmark` is independent. Response always returns the full authoritative state `{message_id, reaction, bookmarked}`. Status: PLANNED (see Known Contract Gaps). |
| D18 | Billing checkout + history | Added: `POST /billing/checkout` creates a hosted Stripe Checkout session and returns `{session_id, checkout_url, provider, tier, expires_at?}`; the tier change is webhook-confirmed only (this endpoint must NOT mutate the tier). `GET /billing/history` returns `{invoices: [{id, number?, amount_due (minor units), currency, status ∈ paid|open|failed|void, period_start?, period_end?, created_at, hosted_invoice_url?, invoice_pdf?}], next_renewal?}`. Success/cancel return URLs are `<app-origin>/billing?checkout=success\|cancelled`. FREE-tier switches keep using `POST /billing/select` directly. Status: PLANNED (see Known Contract Gaps). |

---

## UNIFIED ERROR BODY (D10)

Every error response from the API follows this structure:

```json
{
  "detail": "Human-readable error description",
  "code": "ERROR_CODE"
}
```

### Error Codes & HTTP Status

| Code | HTTP Status | Description |
|------|-------------|-------------|
| `UNAUTHENTICATED` | 401 | No credentials or invalid credentials |
| `TOKEN_EXPIRED` | 401 | Access/refresh token has expired |
| `PERMISSION_DENIED` | 403 | Authenticated but lacks required permission |
| `VERIFICATION_REQUIRED` | 403 | Email not verified |
| `NOT_FOUND` | 404 | Resource does not exist |
| `CONFLICT` | 409 | Resource already exists or state conflict |
| `VALIDATION_ERROR` | 422 | Request body/params failed validation |
| `RATE_LIMITED` | 429 | Too many requests |
| `QUOTA_EXCEEDED` | 429 | Tenant tier resource limit exceeded |
| `INVALID_INPUT` | 400 | Invalid input data |
| `UNAVAILABLE` | 503 | Service temporarily unavailable |
| `INTERNAL` | 500 | Unexpected internal error |

---

## ENDPOINT CATALOG

### Legend
- **IMPLEMENTED** = endpoint exists in the current codebase
- **PLANNED** = endpoint is documented but not yet implemented (Phase 1/2)
- Auth column: `JWT` = requires `Authorization: Bearer <token>`; `None` = no auth; `Admin` = admin JWT or API key
- Live request/response examples for every endpoint are in `docs/handoff/examples/` (generated by `verify_contract.py --dump-examples`)

---

## SYSTEM (root — no `/api/v1` prefix)

### `GET /`

**Status:** IMPLEMENTED
**Auth:** None

**Response `200`:**
```json
{
  "service": "bayan-api",
  "docs": "/docs",
  "health": "/health",
  "ready": "/health/ready",
  "deep": "/health/deep"
}
```

### `GET /health`

**Status:** IMPLEMENTED
**Auth:** None

**Response `200`:**
```json
{
  "status": "ok",
  "service": "bayan-api"
}
```

### `GET /health/ready`

**Status:** IMPLEMENTED
**Auth:** None

**Response `200`:**
```json
{
  "status": "ok",
  "service": "bayan-api",
  "checks": {
    "database": "ok",
    "redis": "ok",
    "queue_depth": "42"
  }
}
```

**Response `503`:** When database or redis is unreachable.

### `GET /health/deep`

**Status:** IMPLEMENTED
**Auth:** None

**Response `200`:**
```json
{
  "status": "ok",
  "service": "bayan-api",
  "checks": {
    "database": { "status": "ok", "latency_ms": 3 },
    "redis": { "status": "ok", "latency_ms": 1 },
    "llm": { "status": "ok" },
    "disk": { "status": "ok", "free_bytes": 53687091200 }
  }
}
```

**Error codes:** `UNAVAILABLE` (503) if any critical check fails.

### `GET /metrics`

**Status:** IMPLEMENTED
**Auth:** Admin (API key or JWT with admin role)

**Response `200`:** Prometheus text format metrics output.

**Error codes:** `PERMISSION_DENIED` (403).

---

## AUTH — `/api/v1/auth`

### `POST /api/v1/auth/register`

**Status:** IMPLEMENTED (needs D2: accept `name`, map to `display_name`)
**Auth:** None

**Request:**
```json
{
  "email": "user@example.com",
  "password": "securepassword123",
  "name": "Ahmed Ali",
  "tenant_name": "My Library",
  "language": "ar"
}
```

**Response `201`:**
```json
{
  "user_id": "usr_abc123",
  "tenant_id": "tnt_def456",
  "message": "Verification code sent to user@example.com"
}
```

**Notes:** `password` is hashed via Argon2 and stored in `user_accounts.password_hash`. `name` is mapped to `display_name` at the router layer. Min password length: 8 characters.

**Error codes:** `INVALID_INPUT` (400), `CONFLICT` (409).

### `POST /api/v1/auth/verify-email`

**Status:** IMPLEMENTED
**Auth:** None

**Request:**
```json
{
  "email": "user@example.com",
  "code": "482193"
}
```

**Response `200`:**
```json
{
  "verified": true,
  "user_id": "usr_abc123"
}
```

**Error codes:** `INVALID_INPUT` (400), `NOT_FOUND` (404).

### `POST /api/v1/auth/resend-verification`

**Status:** IMPLEMENTED
**Auth:** None

**Request:**
```json
{
  "email": "user@example.com"
}
```

**Response `200`:**
```json
{
  "message": "Verification code sent to user@example.com"
}
```

**Error codes:** `NOT_FOUND` (404).

### `POST /api/v1/auth/login`

**Status:** IMPLEMENTED
**Auth:** None

**Request:**
```json
{
  "email": "user@example.com",
  "password": "securepassword123"
}
```

**Response `200` (TokenOut — D5):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": "usr_abc123",
  "tenant_id": "tnt_def456",
  "is_new_user": false
}
```

**Error codes:** `VERIFICATION_REQUIRED` (403), `INVALID_INPUT` (400), `RATE_LIMITED` (429). Generic "invalid credentials" — never distinguish "unknown email" vs "wrong password".

### `POST /api/v1/auth/telegram`

**Status:** IMPLEMENTED
**Auth:** None

**Request:**
```json
{
  "auth_data": {
    "id": "123456789",
    "first_name": "Ahmed",
    "username": "ahmed_dev",
    "auth_date": "1700000000",
    "hash": "abc123def456..."
  },
  "ip_address": "192.168.1.1"
}
```

**Response `200` (TokenOut — D5):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": "usr_abc123",
  "tenant_id": "tnt_def456",
  "is_new_user": false
}
```

**Error codes:** `INVALID_INPUT` (400), `UNAUTHENTICATED` (401).

### `POST /api/v1/auth/google`

**Status:** IMPLEMENTED
**Auth:** None

**Request:**
```json
{
  "id_token": "eyJhbGciOiJSUzI1NiIs...",
  "ip_address": "192.168.1.1"
}
```

**Response `200` (TokenOut — D5):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": "usr_abc123",
  "tenant_id": "tnt_def456",
  "is_new_user": false
}
```

**Error codes:** `INVALID_INPUT` (400), `UNAUTHENTICATED` (401).

### `POST /api/v1/auth/refresh`

**Status:** FULLY IMPLEMENTED (D3 rotation, D4 `sid` extraction, D5 unified shape)
**Auth:** None (uses refresh token)

**Request:**
```json
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIs..."
}
```

**Response `200` (TokenOut — D5):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": "usr_abc123",
  "tenant_id": "tnt_def456",
  "is_new_user": false
}
```

**Error codes:** `TOKEN_EXPIRED` (401), `UNAUTHENTICATED` (401).

### `POST /api/v1/auth/logout`

**Status:** FULLY IMPLEMENTED (D4: `sid` extracted from refresh token JWT)
**Auth:** JWT

**Request:**
```json
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIs..."
}
```

**Response `200`:**
```json
{
  "was_revoked": true
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/auth/export-data`

**Status:** IMPLEMENTED (needs 2.9 fix: populate real data)
**Auth:** JWT

**Request:** (empty body)

**Response `200`:**
```json
{
  "user_id": "usr_abc123",
  "email": "user@example.com",
  "display_name": "Ahmed Ali",
  "language": "ar",
  "created_at": "2025-01-15T10:30:00",
  "tenant_id": "tnt_def456",
  "sessions": [
    {
      "session_id": "sess_abc",
      "issued_at": "2025-01-15T10:30:00",
      "expires_at": "2025-02-14T10:30:00",
      "ip_address": "192.168.1.1",
      "user_agent": "Mozilla/5.0..."
    }
  ],
  "roles": [
    { "name": "Admin", "slug": "admin" }
  ],
  "requests": [
    {
      "request_id": "req_abc",
      "status": "fulfilled",
      "created_at": "2025-01-16T10:00:00"
    }
  ],
  "audit_events": [
    {
      "id": "evt_abc",
      "action": "user.login",
      "timestamp": "2025-01-15T10:30:00"
    }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `INTERNAL` (500).

---

## USERS — `/api/v1/users`

### `GET /api/v1/users/me`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "id": "usr_abc123",
  "email": "user@example.com",
  "display_name": "Ahmed Ali",
  "avatar_url": "https://example.com/avatar.png",
  "language": "ar",
  "status": "active",
  "tenant_id": "tnt_def456",
  "email_verified": true,
  "created_at": "2025-01-15T10:30:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `GET /api/v1/users/me/profile`

**Status:** IMPLEMENTED (Phase 2.1)
**Auth:** JWT

**Response `200`:**
```json
{
  "name": "Ahmed Ali",
  "email": "user@example.com",
  "email_verified": true,
  "avatar_url": "https://example.com/avatar.png",
  "join_date": "2025-01-15T10:30:00",
  "membership": {
    "tenant_id": "tnt_def456",
    "tier": "free",
    "limits": {
      "tier": "free",
      "max_books": 100,
      "max_users": 5,
      "api_rate_per_minute": 10,
      "harvester_priority": 0
    }
  }
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `PUT /api/v1/users/me/profile`

**Status:** IMPLEMENTED (Phase 2.1)
**Auth:** JWT

**Request:**
```json
{
  "name": "Ahmed Ali Updated",
  "avatar_url": "https://example.com/new-avatar.png",
  "bio": "Book lover and software engineer"
}
```

**Response `200`:**
```json
{
  "name": "Ahmed Ali Updated",
  "avatar_url": "https://example.com/new-avatar.png",
  "bio": "Book lover and software engineer"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `INVALID_INPUT` (400).

### `GET /api/v1/users/me/stats`

**Status:** IMPLEMENTED (Phase 2.1)
**Auth:** JWT

**Response `200`:**
```json
{
  "stats": [
    { "key": "downloads", "label": "Downloads", "value": 42 },
    { "key": "requests", "label": "Requests", "value": 7 },
    { "key": "saved_books", "label": "Saved Books", "value": 15 }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `GET /api/v1/users/me/activity`

**Status:** IMPLEMENTED (Phase 2.1)
**Auth:** JWT

**Query params:** `page` (default 1), `page_size` (default 20, max 50).

**Response `200`:**
```json
{
  "activities": [
    {
      "id": "evt_001",
      "action": "user.login",
      "metadata": {},
      "timestamp": "2025-01-15T10:30:00"
    }
  ],
  "total": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `DELETE /api/v1/users/me`

**Status:** IMPLEMENTED (Phase 2.1)
**Auth:** JWT

**Response `200`:**
```json
{
  "scheduled": true,
  "purge_at": "2025-02-14T10:30:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `GET /api/v1/users/me/saved-books`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Query params:** `page` (default 1), `page_size` (default 20, max 50).

**Response `200`:**
```json
{
  "books": [
    {
      "id": 1,
      "title": "كتاب العربية",
      "author": "د. أحمد",
      "description": "",
      "category_id": null,
      "tags": [],
      "pub_year": null,
      "file_url": null,
      "has_file": false,
      "file_size_mb": 0,
      "views": 0,
      "downloads": 0,
      "source_url": null,
      "added_at": null
    }
  ],
  "total": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/users/me/saved-books/{book_id}`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Response `201`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `CONFLICT` (409, already saved).

### `DELETE /api/v1/users/me/saved-books/{book_id}`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Response `200`:** (empty, idempotent)

**Error codes:** `UNAUTHENTICATED` (401).

### `GET /api/v1/users/me/collections`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Response `200`:**
```json
{
  "collections": [
    {
      "id": "col_001",
      "name": "علوم الحاسوب",
      "description": "كتب برمجة وتقنية",
      "book_count": 5,
      "created_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/users/me/collections`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Request:**
```json
{
  "name": "علوم الحاسوب",
  "description": "كتب برمجة وتقنية"
}
```

**Response `201`:**
```json
{
  "id": "col_001",
  "name": "علوم الحاسوب",
  "description": "كتب برمجة وتقنية",
  "book_count": 0,
  "created_at": "2025-01-20T10:00:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `INVALID_INPUT` (400), `QUOTA_EXCEEDED` (429).

### `PUT /api/v1/users/me/collections/{id}`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Request:**
```json
{
  "name": "علوم الحاسوب محدث",
  "description": "وصف محدث"
}
```

**Response `200`:**
```json
{
  "id": "col_001",
  "name": "علوم الحاسوب محدث",
  "description": "وصف محدث",
  "book_count": 5,
  "created_at": "2025-01-20T10:00:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403, not owner).

### `DELETE /api/v1/users/me/collections/{id}`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Response `200`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403, not owner).

### `POST /api/v1/users/me/collections/{id}/books`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Request:**
```json
{
  "book_id": 1
}
```

**Response `201`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403), `CONFLICT` (409).

### `DELETE /api/v1/users/me/collections/{id}/books/{book_id}`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Response `200`:** (empty, idempotent)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403).

### `GET /api/v1/users/me/recently-viewed`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Response `200`:**
```json
{
  "books": [
    {
      "id": 1,
      "title": "كتاب العربية",
      "author": "د. أحمد",
      "description": "",
      "category_id": null,
      "tags": [],
      "pub_year": null,
      "file_url": null,
      "has_file": false,
      "file_size_mb": 0,
      "views": 10,
      "downloads": 2,
      "source_url": null,
      "added_at": null
    }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/users/me/recently-viewed`

**Status:** IMPLEMENTED (Phase 2.2)
**Auth:** JWT

**Request:**
```json
{
  "book_id": 1
}
```

**Response `201`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

---

## BOOKS — `/api/v1/books`

### `GET /api/v1/books/search`

**Status:** FULLY IMPLEMENTED (D6, Phase 1.3)
**Auth:** None

**Query params:** `q` (optional), `category_id` (optional), `page` (default 1), `page_size` (default 20, max 50), `sort` ∈ {`relevance`,`newest`,`views`,`downloads`} (default `relevance`).

**Response `200`:**
```json
{
  "results": [
    {
      "id": 1,
      "title": "كتاب العربية",
      "author": "د. أحمد",
      "description": "كتاب تعليم اللغة العربية",
      "category_id": 5,
      "tags": ["لغة", "عربية"],
      "pub_year": 2020,
      "file_url": "https://files.bayan.app/books/abc.pdf",
      "has_file": true,
      "file_size_mb": 2.5,
      "views": 150,
      "downloads": 42,
      "source_url": "https://archive.org/details/example",
      "added_at": "2025-01-10T08:00:00"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20,
  "has_next": false,
  "from_scraper": false
}
```

**Error codes:** `VALIDATION_ERROR` (422, both `q` and `category_id` empty; invalid `sort`), `INVALID_INPUT` (400).

### `GET /api/v1/books/{book_id}`

**Status:** IMPLEMENTED
**Auth:** None (optional JWT)

**Response `200`:** Same shape as a single `results` entry above.

**Error codes:** `NOT_FOUND` (404).

### `GET /api/v1/books/{book_id}/download`

**Status:** IMPLEMENTED
**Auth:** None (optional JWT)

**Response `200`:**
```json
{
  "book_id": 1,
  "title": "كتاب العربية",
  "download_url": "https://files.bayan.app/books/abc.pdf?presigned=...",
  "file_size_mb": 2.5
}
```

**Error codes:** `NOT_FOUND` (404 — book not found or no file).

### `POST /api/v1/books/{book_id}/request`

**Status:** IMPLEMENTED (per D16)
**Auth:** JWT

**Request:**
```json
{
  "book_title": "كتاب العربية",
  "book_author": "د. أحمد"
}
```

**Response `201`:**
```json
{
  "book_id": 1,
  "request_id": "req_abc123",
  "status": "pending",
  "is_new": true
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `CONFLICT` (409), `RATE_LIMITED` (429).

### `GET /api/v1/books/{book_id}/content`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Query params:** `page` (default 1), `page_size` (default 50, max 200).

**Response `200`:**
```json
{
  "paragraphs": [
    { "index": 0, "text": "بسم الله الرحمن الرحيم", "page": 1 },
    { "index": 1, "text": "الحمد لله رب العالمين", "page": 1 }
  ],
  "total_paragraphs": 2,
  "chapters": [
    { "title": "المقدمة", "start_index": 0 }
  ]
}
```

**Response `202`:**
```json
{
  "status": "EXTRACTING"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `GET /api/v1/books/{book_id}/bookmarks`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Response `200`:**
```json
{
  "bookmarks": [
    {
      "id": "bm_001",
      "page": 42,
      "label": "مهم",
      "created_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `POST /api/v1/books/{book_id}/bookmarks`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Request:**
```json
{
  "page": 42,
  "label": "مهم"
}
```

**Response `201`:**
```json
{
  "id": "bm_001",
  "page": 42,
  "label": "مهم",
  "created_at": "2025-01-20T10:00:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `INVALID_INPUT` (400).

### `DELETE /api/v1/books/{book_id}/bookmarks/{bookmark_id}`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Response `200`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403).

### `GET /api/v1/books/{book_id}/notes`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Response `200`:**
```json
{
  "notes": [
    {
      "id": "nt_001",
      "page": 10,
      "quote": "نص مهم",
      "note": "هذا مهم جداً",
      "color": "yellow",
      "created_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `POST /api/v1/books/{book_id}/notes`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Request:**
```json
{
  "page": 10,
  "quote": "نص مهم",
  "note": "هذا مهم جداً",
  "color": "yellow"
}
```

**Response `201`:**
```json
{
  "id": "nt_001",
  "page": 10,
  "quote": "نص مهم",
  "note": "هذا مهم جداً",
  "color": "yellow",
  "created_at": "2025-01-20T10:00:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `INVALID_INPUT` (400).

### `DELETE /api/v1/books/{book_id}/notes/{note_id}`

**Status:** IMPLEMENTED (Phase 2.3)
**Auth:** JWT

**Response `200`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403).

### `GET /api/v1/books/{book_id}/reviews`

**Status:** IMPLEMENTED (Phase 2.4)
**Auth:** None (optional JWT)

**Query params:** `page` (default 1), `page_size` (default 20, max 50).

**Response `200`:**
```json
{
  "reviews": [
    {
      "id": "rev_001",
      "user_id": "usr_abc",
      "rating": 5,
      "text": "كتاب رائع",
      "helpful_count": 3,
      "created_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1,
  "average_rating": 4.5
}
```

**Error codes:** `NOT_FOUND` (404).

---

## REQUESTS — `/api/v1/requests`

### `POST /api/v1/requests`

**Status:** IMPLEMENTED
**Auth:** JWT

**Request:**
```json
{
  "book_id": 1,
  "title": "كتاب العربية",
  "author": "د. أحمد",
  "notes": "أحتاج هذا الكتاب للبحث"
}
```
Or free-form (no `book_id`):
```json
{
  "title": "كتاب غير موجود",
  "author": "د. أحمد",
  "notes": "أبحث عن هذا الكتاب"
}
```

**Response `201`:**
```json
{
  "request_id": "req_abc123",
  "book_id": 1,
  "title": "كتاب العربية",
  "author": "د. أحمد",
  "notes": "أحتاج هذا الكتاب للبحث",
  "status": "pending",
  "is_new": true,
  "requested_at": "2025-01-20T10:00:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `INVALID_INPUT` (400), `RATE_LIMITED` (429).

### `GET /api/v1/requests`

**Status:** IMPLEMENTED
**Auth:** JWT

**Query params:** `status` (optional), `page` (default 1), `page_size` (default 20, max 50).

**Response `200`:**
```json
{
  "requests": [
    {
      "request_id": "req_abc123",
      "book_id": 1,
      "title": "كتاب العربية",
      "author": "د. أحمد",
      "notes": "ملاحظات",
      "status": "pending",
      "is_new": null,
      "requested_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `GET /api/v1/requests/{request_id}`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:** Same shape as a single request entry above.

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403 — non-owner).

### `DELETE /api/v1/requests/{request_id}`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `204`:** No content

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403 — non-owner), `INVALID_INPUT` (400 — not PENDING).

---

## SESSIONS — `/api/v1/sessions`

### `GET /api/v1/sessions`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "sessions": [
    {
      "session_id": "sess_abc",
      "issued_at": "2025-01-15T10:30:00",
      "expires_at": "2025-02-14T10:30:00",
      "ip_address": "192.168.1.1",
      "user_agent": "Mozilla/5.0..."
    }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `DELETE /api/v1/sessions/{session_id}`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "was_revoked": true
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403 — not owner).

### `DELETE /api/v1/sessions`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "revoked_count": 3
}
```

**Error codes:** `UNAUTHENTICATED` (401).

---

## CATEGORIES — `/api/v1/categories`

### `GET /api/v1/categories`

**Status:** FULLY IMPLEMENTED (Phase 1.3.3)
**Auth:** None

**Response `200`:**
```json
[
  {
    "id": 1,
    "name": "علوم الحاسوب",
    "parent_id": null
  },
  {
    "id": 2,
    "name": "برمجة",
    "parent_id": 1
  }
]
```

---

## ROLES — `/api/v1/roles`

### `GET /api/v1/roles`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "roles": [
    {
      "id": 1,
      "name": "Admin",
      "slug": "admin",
      "description": "Full system access"
    }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/roles/assign`

**Status:** IMPLEMENTED
**Auth:** JWT + admin permission

**Request:**
```json
{
  "user_id": "usr_abc",
  "role_id": 1
}
```

**Response `200`:**
```json
{
  "was_assigned": true
}
```

**Error codes:** `UNAUTHENTICATED` (401), `PERMISSION_DENIED` (403), `NOT_FOUND` (404), `CONFLICT` (409).

### `POST /api/v1/roles/revoke`

**Status:** IMPLEMENTED
**Auth:** JWT + admin permission

**Request:**
```json
{
  "user_id": "usr_abc",
  "role_id": 1
}
```

**Response `200`:**
```json
{
  "was_revoked": true
}
```

**Error codes:** `UNAUTHENTICATED` (401), `PERMISSION_DENIED` (403), `NOT_FOUND` (404).

### `GET /api/v1/roles/permissions`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "permissions": ["CAN_MANAGE_BOOKS", "CAN_VIEW_STATS"]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

---

## NOTIFICATIONS — `/api/v1/users/me/notifications`

### `GET /api/v1/users/me/notifications`

**Status:** IMPLEMENTED (Phase 2.5)
**Auth:** JWT

**Query params:** `limit` (default 50, max 100), `offset` (default 0).

**Response `200`:**
```json
{
  "notifications": [
    {
      "id": "notif_001",
      "type": "book_available",
      "title": "كتاب العربية متوفر الآن",
      "body": "تم توفير الكتاب الذي طلبته",
      "is_read": false,
      "created_at": "2025-01-20T10:00:00",
      "payload": { "book_id": "1" }
    }
  ],
  "total": 1,
  "unread": 1
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/users/me/notifications/{id}/read`

**Status:** IMPLEMENTED (Phase 2.5)
**Auth:** JWT

**Response `200`:**
```json
{
  "read": true
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `POST /api/v1/users/me/notifications/read-all`

**Status:** IMPLEMENTED (Phase 2.5)
**Auth:** JWT

**Response `200`:**
```json
{
  "updated": 5
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `DELETE /api/v1/users/me/notifications/{id}`

**Status:** IMPLEMENTED (Phase 2.5)
**Auth:** JWT

**Response `200`:**
```json
{}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `GET /api/v1/users/me/notification-preferences`

**Status:** IMPLEMENTED (Phase 2.5)
**Auth:** JWT

**Response `200`:**
```json
{
  "preferences": [
    { "type": "book_available", "enabled": true }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `PUT /api/v1/users/me/notification-preferences`

**Status:** IMPLEMENTED (Phase 2.5)
**Auth:** JWT

**Request:**
```json
{
  "type": "book_available",
  "enabled": false
}
```

**Response `200`:**
```json
{
  "type": "book_available",
  "enabled": false
}
```

**Error codes:** `UNAUTHENTICATED` (401).

---

## DISCOVER — `/api/v1/discover`

### `GET /api/v1/discover`

**Status:** IMPLEMENTED (Phase 2.6)
**Auth:** None (optional JWT for personalized results)

**Response `200`:**
```json
{
  "trending": [
    {
      "id": 1,
      "title": "كتاب العربية",
      "author": "د. أحمد",
      "category": "علوم",
      "views": 500,
      "cover_color": { "from": "#667eea", "to": "#764ba2" }
    }
  ],
  "new_arrivals": [],
  "personalized": [
    {
      "id": 5,
      "title": "مقدمة في البرمجة",
      "author": "م. سارة",
      "category": "برمجة",
      "views": 320,
      "cover_color": { "from": "#f093fb", "to": "#f5576c" }
    }
  ],
  "genres": [
    { "id": 1, "name": "علوم الحاسوب", "count": 150, "cover_color": { "from": "#667eea", "to": "#764ba2" } }
  ],
  "authors": [
    { "name": "د. أحمد", "book_count": 10 }
  ],
  "seasonal": [
    { "id": 1, "title": "اختر الشهر", "books": [
      {
        "id": 10,
        "title": "كتاب الموسم",
        "author": "د. خالد",
        "category": "أدب",
        "views": 200,
        "cover_color": { "from": "#f5576c", "to": "#ff6f00" }
      }
    ]}
  ]
}
```

**Notes (Phase 3.5):**
- `personalized`: For authenticated users, populated from their most-viewed category (determined via recently viewed history). For anonymous users, falls back to `trending[:3]`.
- `seasonal[].books`: Populated from the `book_ids` field of each seasonal section via `BookRepo.get_by_ids()`.
- **Redis caching:** The feed is cached per-user (key: `discover_feed:{user_id}`) for 10 minutes. Subsequent requests within the TTL return the cached response without DB queries.

---

## CHAT — `/api/v1/chat`

### `POST /api/v1/chat/send`

**Status:** IMPLEMENTED (Phase 2.7, D15)
**Auth:** JWT
**Response Type:** Server-Sent Events (SSE) stream

**Request:**
```json
{
  "message": "ابحث عن كتب برمجة",
  "history": [
    { "role": "user", "content": "مرحباً" },
    { "role": "assistant", "content": "أهلاً بك" }
  ]
}
```

**Response `200` (SSE stream):**
```
data: {"type": "token", "content": "أهلاً"}
data: {"type": "token", "content": " بك"}
data: {"type": "token", "content": " في"}
data: {"type": "token", "content": " ب"))
data: {"type": "done", "content": ""}
```

**Error codes:** `UNAUTHENTICATED` (401), `RATE_LIMITED` (429).

### `GET /api/v1/chat/history`

**Status:** IMPLEMENTED (Phase 2.7)
**Auth:** JWT

**Query params:** `page` (default 1), `page_size` (default 50, max 100).

**Response `200`:**
```json
{
  "messages": [
    { "role": "user", "content": "مرحباً", "created_at": "2025-01-20T10:00:00" },
    { "role": "assistant", "content": "أهلاً بك", "created_at": "2025-01-20T10:00:01" }
  ],
  "total": 2
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `DELETE /api/v1/chat/history`

**Status:** IMPLEMENTED (Phase 2.7)
**Auth:** JWT

**Response `200`:**
```json
{
  "deleted_count": 10
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/chat/messages/{message_id}/react`

**Status:** PLANNED (D17 — frontend shipped against this shape; see Known Contract Gaps)
**Auth:** JWT

Sets the calling user's reaction on a chat message. `type` ∈ {`like`, `dislike`, `bookmark`}. Setting `like` clears an existing `dislike` and vice versa; `bookmark` is stored independently.

**Request:**
```json
{
  "type": "like"
}
```

**Response `201`:**
```json
{
  "message_id": "msg_001",
  "reaction": "like",
  "bookmarked": false
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `INVALID_INPUT` (400 — invalid `type`).

### `DELETE /api/v1/chat/messages/{message_id}/react?type={type}`

**Status:** PLANNED (D17 — frontend shipped against this shape; see Known Contract Gaps)
**Auth:** JWT

Removes the calling user's reaction (`type` ∈ {`like`, `dislike`, `bookmark`}) from a chat message. Idempotent.

**Response `200`:**
```json
{
  "message_id": "msg_001",
  "reaction": null,
  "bookmarked": false
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `INVALID_INPUT` (400).

**Note:** `GET /chat/history` entries should carry the caller's state as optional fields once implemented: `"reaction": "like" | "dislike" | null` and `"bookmarked": boolean`. The frontend already hydrates its UI from these fields when present.

---

## REVIEWS — `/api/v1/reviews`

### `GET /api/v1/reviews`

**Status:** IMPLEMENTED (Phase 2.4)
**Auth:** JWT

**Query params:** `user` (optional, value `me` for current user's reviews), `page` (default 1), `page_size` (default 20, max 50).

**Response `200`:**
```json
{
  "reviews": [
    {
      "id": "rev_001",
      "book_id": 1,
      "rating": 4,
      "text": "كتاب ممتاز",
      "helpful_count": 2,
      "created_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1,
  "average_rating": 4.0
}
```

**Error codes:** `UNAUTHENTICATED` (401) when filtering by `me`.

### `POST /api/v1/reviews`

**Status:** IMPLEMENTED (Phase 2.4)
**Auth:** JWT

**Request:**
```json
{
  "book_id": 1,
  "rating": 5,
  "text": "كتاب رائع جداً"
}
```

**Response `201`:**
```json
{
  "id": "rev_001",
  "book_id": 1,
  "rating": 5,
  "text": "كتاب رائع جداً",
  "helpful_count": 0,
  "created_at": "2025-01-20T10:00:00"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `CONFLICT` (409 — duplicate review), `INVALID_INPUT` (400 — invalid rating).

### `POST /api/v1/reviews/{id}/helpful`

**Status:** IMPLEMENTED (Phase 2.4)
**Auth:** JWT

**Response `200`:**
```json
{
  "helpful_count": 3
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `DELETE /api/v1/reviews/{id}`

**Status:** IMPLEMENTED (Phase 2.4)
**Auth:** JWT

**Response `200`:** (empty)

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404), `PERMISSION_DENIED` (403 — not owner).

---

## ADMIN — `/api/v1/admin`

### `GET /api/v1/admin/stats`

**Status:** IMPLEMENTED (needs 2.8: extend with additional fields)
**Auth:** Admin (via `require_admin_any` — JWT or API key)

**Response `200`:**
```json
{
  "total_users": 1000,
  "total_books": 5000,
  "banned_users": 10,
  "active_requests": 25,
  "pending_requests": 15,
  "total_active_admins": 5,
  "active_user_count": 800,
  "is_partial": false,
  "snapshot_at": "2025-01-20T10:00:00",
  "warnings": [],
  "recent_audit_events": [],
  "total_reviews": 200,
  "books_by_category": { "1": 150, "2": 300 },
  "requests_by_status": { "pending": 15, "fulfilled": 100 },
  "new_users_today": 12,
  "books_added_today": 5
}
```

**Error codes:** `PERMISSION_DENIED` (403), `UNAVAILABLE` (503 when not configured).

### `GET /api/v1/admin/audit-log`

**Status:** IMPLEMENTED
**Auth:** Admin

**Query params:** `limit` (default 100, max 1000).

**Response `200`:**
```json
[
  {
    "id": "evt_001",
    "action": "admin.user.ban",
    "actor_id": "usr_adm1",
    "timestamp": "2025-01-20T10:00:00",
    "metadata": { "target_user": "usr_abc" },
    "hmac_signature": "abc123..."
  }
]
```

**Error codes:** `PERMISSION_DENIED` (403).

### `GET /api/v1/admin/users`

**Status:** IMPLEMENTED (Phase 2.8)
**Auth:** Admin

**Query params:** `page` (default 1), `page_size` (default 20, max 50).

**Response `200`:**
```json
{
  "users": [
    {
      "id": "usr_abc",
      "name": "Ahmed Ali",
      "email": "user@example.com",
      "is_active": true,
      "is_admin": false,
      "created_at": "2025-01-15T10:30:00",
      "books_count": 3
    }
  ],
  "total": 1
}
```

**Error codes:** `PERMISSION_DENIED` (403).

### `POST /api/v1/admin/users/{id}/toggle-status`

**Status:** IMPLEMENTED (Phase 2.8)
**Auth:** Admin

**Response `200`:**
```json
{
  "user_id": "usr_abc",
  "is_active": false
}
```

**Error codes:** `PERMISSION_DENIED` (403), `NOT_FOUND` (404).

### `POST /api/v1/admin/users/{id}/toggle-admin`

**Status:** IMPLEMENTED (Phase 2.8)
**Auth:** Admin

**Response `200`:**
```json
{
  "user_id": "usr_abc",
  "is_admin": true
}
```

**Error codes:** `PERMISSION_DENIED` (403), `NOT_FOUND` (404).

### `GET /api/v1/admin/requests`

**Status:** IMPLEMENTED (Phase 2.8)
**Auth:** Admin

**Query params:** `page` (default 1), `page_size` (default 20, max 50), `status` (optional).

**Response `200`:**
```json
{
  "requests": [
    {
      "request_id": "req_abc",
      "user_id": "usr_abc",
      "book_id": 1,
      "status": "pending",
      "created_at": "2025-01-20T10:00:00"
    }
  ],
  "total": 1
}
```

**Error codes:** `PERMISSION_DENIED` (403).

### `PUT /api/v1/admin/requests/{id}`

**Status:** IMPLEMENTED (Phase 2.8)
**Auth:** Admin

**Request:**
```json
{
  "status": "fulfilled"
}
```

**Response `200`:**
```json
{
  "request_id": "req_abc",
  "status": "fulfilled"
}
```

**Error codes:** `PERMISSION_DENIED` (403), `NOT_FOUND` (404), `INVALID_INPUT` (400 — invalid state transition).

---

## BILLING — `/api/v1/billing`

### `GET /api/v1/billing/tiers`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
[
  {
    "tier": "free",
    "max_books": 100,
    "max_users": 5,
    "api_rate_per_minute": 10,
    "harvester_priority": 0
  },
  {
    "tier": "basic",
    "max_books": 500,
    "max_users": 20,
    "api_rate_per_minute": 60,
    "harvester_priority": 1
  },
  {
    "tier": "pro",
    "max_books": 5000,
    "max_users": 100,
    "api_rate_per_minute": 300,
    "harvester_priority": 2
  },
  {
    "tier": "enterprise",
    "max_books": 50000,
    "max_users": 1000,
    "api_rate_per_minute": 1000,
    "harvester_priority": 3
  }
]
```

**Error codes:** `UNAUTHENTICATED` (401), `UNAVAILABLE` (503).

### `POST /api/v1/billing/select`

**Status:** IMPLEMENTED
**Auth:** JWT

**Request:**
```json
{
  "tier": "pro"
}
```

**Response `200`:**
```json
{
  "tenant_id": "tnt_def456",
  "tier": "pro"
}
```

**Error codes:** `UNAUTHENTICATED` (401), `INVALID_INPUT` (400), `QUOTA_EXCEEDED` (429).

### `GET /api/v1/billing/current`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "tenant_id": "tnt_def456",
  "tier": "free",
  "limits": {
    "tier": "free",
    "max_books": 100,
    "max_users": 5,
    "api_rate_per_minute": 10,
    "harvester_priority": 0
  }
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

### `POST /api/v1/billing/checkout`

**Status:** PLANNED (D18 — frontend shipped against this shape; see Known Contract Gaps)
**Auth:** JWT

Creates a hosted payment-provider checkout session (Stripe Checkout) for a paid tier upgrade. The tenant tier is NOT changed by this call — it changes only after the provider webhook confirms payment (backend responsibility). The frontend redirects the browser to `checkout_url`.

**Request:**
```json
{
  "tier": "pro"
}
```

**Response `200`:**
```json
{
  "session_id": "cs_test_a1b2c3",
  "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_a1b2c3",
  "provider": "stripe",
  "tier": "pro",
  "expires_at": "2026-08-21T13:00:00Z"
}
```

The backend must configure the Stripe session's `success_url` as `<app-origin>/billing?checkout=success` and `cancel_url` as `<app-origin>/billing?checkout=cancelled`.

**Error codes:** `UNAUTHENTICATED` (401), `INVALID_INPUT` (400 — unknown/free tier), `UNAVAILABLE` (503 — payments not configured).

### `GET /api/v1/billing/history`

**Status:** PLANNED (D18 — frontend shipped against this shape; see Known Contract Gaps)
**Auth:** JWT

**Response `200`:**
```json
{
  "invoices": [
    {
      "id": "in_1234",
      "number": "INV-2026-0007",
      "amount_due": 2900,
      "currency": "usd",
      "status": "paid",
      "period_start": "2026-08-01T00:00:00Z",
      "period_end": "2026-09-01T00:00:00Z",
      "created_at": "2026-08-01T12:30:00Z",
      "hosted_invoice_url": "https://invoice.stripe.com/i/acct_1/in_1234",
      "invoice_pdf": "https://invoice.stripe.com/i/acct_1/in_1234/pdf"
    }
  ],
  "next_renewal": "2026-09-01T00:00:00Z"
}
```

`amount_due` is in minor units (cents). `status` ∈ `paid | open | failed | void`. `next_renewal` is null on free plans.

**Error codes:** `UNAUTHENTICATED` (401), `UNAVAILABLE` (503).

---

## API KEYS — `/api/v1/api-keys`

### `GET /api/v1/api-keys`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "keys": [
    {
      "id": "key_001",
      "name": "My App Key",
      "key_prefix": "bayan_sk_a1b2",
      "scopes": ["books:read", "search"],
      "is_active": true,
      "created_at": "2025-01-15T10:30:00",
      "last_used_at": "2025-01-20T10:00:00"
    }
  ]
}
```

**Error codes:** `UNAUTHENTICATED` (401).

### `POST /api/v1/api-keys`

**Status:** IMPLEMENTED
**Auth:** JWT

**Request:**
```json
{
  "name": "My App Key",
  "scopes": ["books:read", "search"]
}
```

**Response `201`:**
```json
{
  "key_id": "key_001",
  "plaintext_key": "bayan_sk_a1b2c3d4e5f6...",
  "key_prefix": "bayan_sk_a1b2",
  "name": "My App Key",
  "scopes": ["books:read", "search"]
}
```

**Error codes:** `UNAUTHENTICATED` (401), `INVALID_INPUT` (400).

### `DELETE /api/v1/api-keys/{key_id}`

**Status:** IMPLEMENTED
**Auth:** JWT

**Response `200`:**
```json
{
  "key_id": "key_001",
  "was_revoked": true
}
```

**Error codes:** `UNAUTHENTICATED` (401), `NOT_FOUND` (404).

---

## ENDPOINT SUMMARY TABLE

| # | Method | Path | Status | Phase | Auth |
|---|--------|------|--------|-------|------|
| 1 | GET | `/` | IMPLEMENTED | — | None |
| 2 | GET | `/health` | IMPLEMENTED | — | None |
| 3 | GET | `/health/ready` | IMPLEMENTED | — | None |
| 4 | GET | `/health/deep` | IMPLEMENTED | — | None |
| 5 | GET | `/metrics` | IMPLEMENTED | — | Admin |
| 6 | POST | `/api/v1/auth/register` | IMPLEMENTED | 1.1 | None |
| 7 | POST | `/api/v1/auth/verify-email` | IMPLEMENTED | — | None |
| 8 | POST | `/api/v1/auth/resend-verification` | IMPLEMENTED | — | None |
| 9 | POST | `/api/v1/auth/login` | IMPLEMENTED | 1.1 | None |
| 10 | POST | `/api/v1/auth/telegram` | IMPLEMENTED | — | None |
| 11 | POST | `/api/v1/auth/google` | IMPLEMENTED | — | None |
| 12 | POST | `/api/v1/auth/refresh` | IMPLEMENTED | 1.2 | None |
| 13 | POST | `/api/v1/auth/logout` | IMPLEMENTED | 1.2 | JWT |
| 14 | POST | `/api/v1/auth/export-data` | IMPLEMENTED | 2.9 | JWT |
| 15 | GET | `/api/v1/users/me` | IMPLEMENTED | 1.5 | JWT |
| 16 | GET | `/api/v1/users/me/profile` | IMPLEMENTED | 2.1 | JWT |
| 17 | PUT | `/api/v1/users/me/profile` | IMPLEMENTED | 2.1 | JWT |
| 18 | GET | `/api/v1/users/me/stats` | IMPLEMENTED | 2.1 | JWT |
| 19 | GET | `/api/v1/users/me/activity` | IMPLEMENTED | 2.1 | JWT |
| 20 | DELETE | `/api/v1/users/me` | IMPLEMENTED | 2.1 | JWT |
| 21 | GET | `/api/v1/users/me/saved-books` | IMPLEMENTED | 2.2 | JWT |
| 22 | POST | `/api/v1/users/me/saved-books/{book_id}` | IMPLEMENTED | 2.2 | JWT |
| 23 | DELETE | `/api/v1/users/me/saved-books/{book_id}` | IMPLEMENTED | 2.2 | JWT |
| 24 | GET | `/api/v1/users/me/collections` | IMPLEMENTED | 2.2 | JWT |
| 25 | POST | `/api/v1/users/me/collections` | IMPLEMENTED | 2.2 | JWT |
| 26 | PUT | `/api/v1/users/me/collections/{id}` | IMPLEMENTED | 2.2 | JWT |
| 27 | DELETE | `/api/v1/users/me/collections/{id}` | IMPLEMENTED | 2.2 | JWT |
| 28 | POST | `/api/v1/users/me/collections/{id}/books` | IMPLEMENTED | 2.2 | JWT |
| 29 | DELETE | `/api/v1/users/me/collections/{id}/books/{book_id}` | IMPLEMENTED | 2.2 | JWT |
| 30 | GET | `/api/v1/users/me/recently-viewed` | IMPLEMENTED | 2.2 | JWT |
| 31 | POST | `/api/v1/users/me/recently-viewed` | IMPLEMENTED | 2.2 | JWT |
| 32 | GET | `/api/v1/books/search` | IMPLEMENTED | 1.3 (D6) | None |
| 33 | GET | `/api/v1/books/{book_id}` | IMPLEMENTED | — | None |
| 34 | GET | `/api/v1/books/{book_id}/download` | IMPLEMENTED | — | None |
| 35 | POST | `/api/v1/books/{book_id}/request` | IMPLEMENTED | — | JWT |
| 36 | GET | `/api/v1/books/{book_id}/content` | IMPLEMENTED | 2.3 | JWT |
| 37 | GET | `/api/v1/books/{book_id}/bookmarks` | IMPLEMENTED | 2.3 | JWT |
| 38 | POST | `/api/v1/books/{book_id}/bookmarks` | IMPLEMENTED | 2.3 | JWT |
| 39 | DELETE | `/api/v1/books/{book_id}/bookmarks/{id}` | IMPLEMENTED | 2.3 | JWT |
| 40 | GET | `/api/v1/books/{book_id}/notes` | IMPLEMENTED | 2.3 | JWT |
| 41 | POST | `/api/v1/books/{book_id}/notes` | IMPLEMENTED | 2.3 | JWT |
| 42 | DELETE | `/api/v1/books/{book_id}/notes/{id}` | IMPLEMENTED | 2.3 | JWT |
| 43 | GET | `/api/v1/books/{book_id}/reviews` | IMPLEMENTED | 2.4 | None |
| 44 | POST | `/api/v1/requests` | IMPLEMENTED | 1.4 | JWT |
| 45 | GET | `/api/v1/requests` | IMPLEMENTED | 1.4 | JWT |
| 46 | GET | `/api/v1/requests/{request_id}` | IMPLEMENTED | 1.4 | JWT |
| 47 | DELETE | `/api/v1/requests/{request_id}` | IMPLEMENTED | 1.4 | JWT |
| 48 | GET | `/api/v1/sessions` | IMPLEMENTED | — | JWT |
| 49 | DELETE | `/api/v1/sessions/{session_id}` | IMPLEMENTED | 1.5 | JWT |
| 50 | DELETE | `/api/v1/sessions` | IMPLEMENTED | 1.5 | JWT |
| 51 | GET | `/api/v1/categories` | IMPLEMENTED | 1.3 | None |
| 52 | GET | `/api/v1/roles` | IMPLEMENTED | — | JWT |
| 53 | POST | `/api/v1/roles/assign` | IMPLEMENTED | — | JWT |
| 54 | POST | `/api/v1/roles/revoke` | IMPLEMENTED | — | JWT |
| 55 | GET | `/api/v1/roles/permissions` | IMPLEMENTED | — | JWT |
| 56 | GET | `/api/v1/users/me/notifications` | IMPLEMENTED | 2.5 | JWT |
| 57 | POST | `/api/v1/users/me/notifications/{id}/read` | IMPLEMENTED | 2.5 | JWT |
| 58 | POST | `/api/v1/users/me/notifications/read-all` | IMPLEMENTED | 2.5 | JWT |
| 59 | DELETE | `/api/v1/users/me/notifications/{id}` | IMPLEMENTED | 2.5 | JWT |
| 60 | GET | `/api/v1/users/me/notification-preferences` | IMPLEMENTED | 2.5 | JWT |
| 61 | PUT | `/api/v1/users/me/notification-preferences` | IMPLEMENTED | 2.5 | JWT |
| 62 | GET | `/api/v1/discover` | IMPLEMENTED (Phase 3.5: personalization fixed, seasonal books enriched, Redis caching) | 2.6 | None |
| 63 | POST | `/api/v1/chat/send` | IMPLEMENTED | 2.7 | JWT |
| 64 | GET | `/api/v1/chat/history` | IMPLEMENTED | 2.7 | JWT |
| 65 | DELETE | `/api/v1/chat/history` | IMPLEMENTED | 2.7 | JWT |
| 66 | GET | `/api/v1/reviews` | IMPLEMENTED | 2.4 | JWT |
| 67 | POST | `/api/v1/reviews` | IMPLEMENTED | 2.4 | JWT |
| 68 | POST | `/api/v1/reviews/{id}/helpful` | IMPLEMENTED | 2.4 | JWT |
| 69 | DELETE | `/api/v1/reviews/{id}` | IMPLEMENTED | 2.4 | JWT |
| 70 | GET | `/api/v1/admin/stats` | IMPLEMENTED | 2.8 | Admin |
| 71 | GET | `/api/v1/admin/audit-log` | IMPLEMENTED | — | Admin |
| 72 | GET | `/api/v1/admin/users` | IMPLEMENTED | 2.8 | Admin |
| 73 | POST | `/api/v1/admin/users/{id}/toggle-status` | IMPLEMENTED | 2.8 | Admin |
| 74 | POST | `/api/v1/admin/users/{id}/toggle-admin` | IMPLEMENTED | 2.8 | Admin |
| 75 | GET | `/api/v1/admin/requests` | IMPLEMENTED | 2.8 | Admin |
| 76 | PUT | `/api/v1/admin/requests/{id}` | IMPLEMENTED | 2.8 | Admin |
| 77 | GET | `/api/v1/billing/tiers` | IMPLEMENTED | — | JWT |
| 78 | POST | `/api/v1/billing/select` | IMPLEMENTED | — | JWT |
| 79 | GET | `/api/v1/billing/current` | IMPLEMENTED | — | JWT |
| 80 | GET | `/api/v1/api-keys` | IMPLEMENTED | — | JWT |
| 81 | POST | `/api/v1/api-keys` | IMPLEMENTED | — | JWT |
| 82 | DELETE | `/api/v1/api-keys/{key_id}` | IMPLEMENTED | — | JWT |
| 83 | POST | `/api/v1/chat/messages/{message_id}/react` | PLANNED (D17) | — | JWT |
| 84 | DELETE | `/api/v1/chat/messages/{message_id}/react` | PLANNED (D17) | — | JWT |
| 85 | POST | `/api/v1/billing/checkout` | PLANNED (D18) | `{tier}` | JWT |
| 86 | GET | `/api/v1/billing/history` | PLANNED (D18) | — | JWT |

---

## KNOWN CONTRACT GAPS (frontend ↔ backend)

### `downloaded` field missing on saved-books / recently-viewed responses

- **Affected endpoints:** `GET /api/v1/users/me/saved-books`, `GET /api/v1/users/me/recently-viewed`
- **Gap:** Neither response carries a `downloaded` indicator for a book. The frontend historically hardcoded `downloaded: false`, leaving the library "Downloads" (التحميلات) tab permanently empty.
- **Frontend mitigation (shipped):** Downloads are tracked client-side in IndexedDB (`bayan-library` → `downloadedBooks` store) via `markDownloaded`, written when the user completes a download from the book detail page. The Downloads tab is derived from IndexedDB and merged with the saved-books list, with graceful fallback when IndexedDB is unavailable. This works offline but is per-device/per-browser only.
- **Required backend change:** Add `downloaded: boolean` to each entry of the saved-books/recently-viewed responses (or expose `GET /users/me/downloads`) so downloads can sync across devices. Once shipped, the frontend should prefer the API field over the IndexedDB derivation.

### No search-suggestions endpoint

- **Affected area:** Explore screen type-ahead (`SmartSearchBar` suggestions dropdown)
- **Gap:** The contract has no `GET /api/v1/books/suggestions?q=...` style endpoint, so the frontend cannot produce server-backed prefix completions. It previously fell back to static dev fixtures.
- **Frontend mitigation (shipped):** Suggestions are derived live from trending books (`GET /api/v1/discover` → titles + authors, deduplicated, capped at 8) and from the user's recent searches; dev fixtures remain only as a last-resort fallback when no live data is available.
- **Proposed backend change:** `GET /api/v1/books/suggestions?q=<prefix>&limit=8` returning `{ data: [{ id: number, label: string, type: 'book' | 'author' | 'category' }] }` backed by a prefix index over titles/authors. Once shipped, the frontend should call it debounced (~300 ms) from the search bar instead of deriving from trending books.

### No chat message-reaction endpoints

- **Affected area:** Bayan AI chat — like/dislike/bookmark actions on assistant messages (`PremiumMessageBubble`)
- **Gap:** The contract has no `POST|DELETE /api/v1/chat/messages/{id}/react` endpoints (D17), so reactions could not survive reloads; they were previously component-local `useState` only. `GET /chat/history` also carries no per-user reaction fields yet.
- **Frontend mitigation (shipped):** Reactions hydrate from optional `reaction`/`bookmarked` fields on history messages (present once the backend ships them). Toggling fires the D17 endpoints optimistically; on failure the UI rolls back to the last known server state, so nothing breaks against today's backend (404 → silent rollback). Local-only messages keep working purely client-side.
- **Required backend change:** Implement the two D17 endpoints exactly as specified above and add `reaction` + `bookmarked` to `GET /chat/history` entries. No frontend change needed afterwards.

### No billing checkout / history endpoints

- **Affected area:** Billing page (`/billing`) — paid tier upgrades and invoice history
- **Gap:** The only plan-change endpoint is `POST /billing/select`, which switches tiers directly with no payment step — monetization cannot work. There is no `POST /billing/checkout` (D18) and no `GET /billing/history`, so no payment collection and no invoices.
- **Frontend mitigation (shipped):** Upgrades to paid tiers attempt `POST /billing/checkout` first; when the endpoint is absent (404/error), the frontend transparently falls back to legacy `POST /billing/select` so tier switching keeps functioning against today's backend. FREE-tier selection never touches checkout. Return URLs (`/billing?checkout=success|cancelled`) show confirmation banners. The new Billing History tab lazily loads `GET /billing/history`; until it exists it shows an "unavailable" notice instead of failing, and renders invoices once live.
- **Required backend change:** Implement both D18 endpoints exactly as specified (checkout must create the Stripe session with success/cancel URLs pointing at `<app-origin>/billing?checkout=...`; tier changes only via webhook). Once shipped, remove nothing on the frontend — the fallback simply stops triggering because checkout succeeds.

---

## CHANGE LOG

| Date | Change | Author |
|------|--------|--------|
| 2026-07-03 | Phase 3: login status → IMPLEMENTED; contract verified (49/49 endpoints pass) | Phase 3 |
| 2026-07-02 | Phase 0 audit: added /metrics, fixed error codes to D10 set, renumbered table | Phase 0 |
| 2026-07-02 | Phase 1.3: books/search (D6) fully implemented with pagination, sort, category filter, wrapped response; categories endpoint implemented | Phase 1.3 |
| 2026-07-03 | Phase 1.4: Requests D7-D9 — free-form requests (book_id nullable), paginated wrapped response {requests, total}, DELETE /requests/{id}, ownership check (IDOR fix) | Phase 1.4 |
| 2026-07-03 | Phase 1.5: Current user & sessions D13 — GET /users/me, DELETE /sessions/{id} (ownership), DELETE /sessions (revoke all) | Phase 1.5 |
| 2026-07-03 | Phase 2.3: Reader feature — GET /books/{id}/content (extraction with 202), bookmarks CRUD, notes CRUD | Phase 2.3 |
| 2026-07-03 | Phase 2.4: Reviews feature — GET/POST/DELETE /reviews, POST /reviews/{id}/helpful, GET /books/{id}/reviews | Phase 2.4 |
| 2026-07-03 | Phase 2.5: Notifications HTTP API — notifications + preferences CRUD, dual-write integration with harvester dispatch | Phase 2.5 |
| 2026-07-03 | Phase 3.5: Library enrichment (full book objects in saved-books/recently-viewed), discover feed fix (personalization, seasonal books, Redis caching), TTL injection (JwtAdapter uses settings) | Phase 3.5 |
| 2026-07-04 | Phase 4 (GATE-3 Closure): Refresh-token reuse vulnerability fixed (jti + unique per token, not second-granularity iat); BookId(0) fallback replaced with Err(INVALID_INPUT); IDOR + idempotent delete in CancelRequestUseCase; tz-aware→naive datetime; rate-limit disabled for local dev. **133/133 contract tests pass.** | Phase 4 |
| 2026-07-05 | Phase 4.1 (final): SMTP adapter non-blocking fix (asyncio.to_thread + 10s timeout), /health/deep not_wired fix; Railway deployment verified (67/67 openapi paths match); **137/137 contract tests pass.** Added live Railway URL and real request/response examples in `docs/handoff/examples/`. | Phase 4.1 |
| 2026-08-21 | Documented contract gap: `downloaded` field missing from saved-books/recently-viewed responses (frontend derives the Downloads tab from IndexedDB until the backend ships the field) | Frontend Phase 2 repair |
| 2026-08-21 | Documented contract gap: no search-suggestions endpoint (frontend derives suggestions from trending books + recent searches until backend ships `GET /books/suggestions`) | Frontend Phase 4 repair |
| 2026-08-21 | D17 added: chat message reactions (`POST|DELETE /chat/messages/{id}/react`, PLANNED) + history `reaction`/`bookmarked` fields; documented as contract gap with optimistic-UI frontend mitigation | Frontend Phase 5 repair |
| 2026-08-21 | D18 added: billing checkout (`POST /billing/checkout`, hosted Stripe session, PLANNED) + `GET /billing/history`; frontend uses checkout-first with graceful fallback to `/billing/select`, adds Billing History tab; documented as contract gap | Frontend Phase 6 repair |
