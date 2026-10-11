# Bayan Library — Mobile & Web Development Report

> Comprehensive guide to building Android, iOS, and web clients for the Bayan Core System (formerly Zamzam Library Bot).

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [API Reference](#2-api-reference)
3. [Authentication & Authorization](#3-authentication--authorization)
4. [Data Models & DTOs](#4-data-models--dtos)
5. [Mobile App Architecture (Android & iOS)](#5-mobile-app-architecture)
6. [Web App Architecture](#6-web-app-architecture)
7. [Design System](#7-design-system)
8. [Push Notifications](#8-push-notifications)
9. [Offline & Caching Strategy](#9-offline--caching-strategy)
10. [Implementation Roadmap](#10-implementation-roadmap)
11. [Security Checklist](#11-security-checklist)
12. [Deployment & Environment](#12-deployment--environment)

---

## 1. System Overview

**Bayan Library** is a production-grade Arabic digital library platform with:

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **REST API** | FastAPI (Python 3.12) | Central backend — all clients consume this |
| **Telegram Bot** | Aiogram (Python) | Telegram-based book discovery & download |
| **Harvest Worker** | Python asyncio | Background book harvesting from 5 external sources |
| **Database** | PostgreSQL 15+ (async via asyncpg) | Books, users, tenants, auth, audit |
| **Cache/Queue** | Redis 7.4 | Rate limiting, tokens, notifications, FSM |
| **LLM** | Groq (primary) → Gemini (fallback) | Chat, search intent, auto-categorization |
| **File Storage** | Cloudflare R2 (prod) / Local (dev) | Book file storage |
| **Auth** | JWT (HS256) + OAuth (Google/Telegram) + API Keys | Multi-mechanism auth |
| **Existing Web UI** | SvelteKit 2 + Tailwind CSS v4 | Reference client implementation |

### API Base URL

```
Production: https://api.bayanlibrary.com/api/v1
Development: http://localhost:8000/api/v1
```

### Key Capabilities

- Multi-tenant (FREE / BASIC / PRO / ENTERPRISE tiers)
- Full-text Arabic book search (PostgreSQL `plainto_tsquery`)
- 48-category hierarchical classification
- AI-powered chat & search intent detection
- Automatic book harvesting from 5 external sources
- RBAC with 10 permission codes
- HMAC-signed audit trail
- Rate limiting (per-IP, per-user, per-API-key)
- Email verification flow
- Dual-write notification system (Redis Stream + Postgres outbox)

---

## 2. API Reference

### 2.1 Authentication Endpoints

#### `POST /auth/register`
Register a new user + create tenant.

```json
// Request
{
  "email": "user@example.com",
  "password": "secure_password",
  "name": "User Name",
  "tenant_name": "My Library"
}

// Response 201
{
  "user_id": "usr_abc123",
  "tenant_id": "ten_xyz789",
  "message": "Registration successful. Please check your email to verify."
}
```

#### `POST /auth/verify-email`
Verify email with code.

```json
// Request
{
  "email": "user@example.com",
  "code": "123456"
}

// Response 200
{
  "verified": true
}
```

#### `POST /auth/resend-verification`
Resend verification email (rate-limited).

```json
// Request
{
  "email": "user@example.com"
}

// Response 200
{
  "message": "Verification email sent."
}
```

#### `POST /auth/telegram`
Login with Telegram login widget.

```json
// Request
{
  "id": 123456789,
  "first_name": "User",
  "username": "username",
  "photo_url": "https://...",
  "auth_date": 1700000000,
  "hash": "telegram_signature_hash"
}

// Response 200
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": "usr_abc123",
  "tenant_id": "ten_xyz789"
}
```

#### `POST /auth/google`
Login with Google OAuth.

```json
// Request
{
  "id_token": "google_id_token_string"
}

// Response 200
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": "usr_abc123",
  "tenant_id": "ten_xyz789"
}
```

#### `POST /auth/refresh`
Refresh JWT tokens.

```json
// Request
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIs..."
}

// Response 200
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900
}
```

#### `POST /auth/logout`
Revoke current session.

```json
// Request
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIs..."
}

// Response 200
{
  "message": "Logged out successfully."
}
```

### 2.2 Book Endpoints

#### `GET /books/search`
Search books with full-text search.

```
GET /books/search?q=الكتاب&page=1&page_size=25
Authorization: Bearer <token>  // optional for public search
```

```json
// Response 200
{
  "results": [
    {
      "id": 1,
      "title": "الكتاب",
      "author": "المؤلف",
      "description": "وصف الكتاب",
      "tags": ["tag1", "tag2"],
      "pub_year": 2020,
      "category_id": 5,
      "file_url": "https://storage.bayanlibrary.com/books/...",
      "file_size_mb": 2.5,
      "views": 150,
      "downloads": 42,
      "tenant_id": "ten_xyz789"
    }
  ],
  "total": 100,
  "page": 1,
  "page_size": 25,
  "has_next": true,
  "from_scraper": false
}
```

#### `GET /books/{id}`
Get book details.

```json
// Response 200
{
  "id": 1,
  "title": "الكتاب",
  "author": "المؤلف",
  "description": "وصف الكتاب",
  "tags": ["tag1", "tag2"],
  "pub_year": 2020,
  "category_id": 5,
  "category_name": "علوم إسلامية",
  "file_url": "https://...",
  "file_size_mb": 2.5,
  "views": 150,
  "downloads": 42
}
```

#### `GET /books/{id}/download`
Get download URL for a book.

```json
// Response 200
{
  "download_url": "https://storage.bayanlibrary.com/books/...",
  "expires_in": 3600
}
```

#### `POST /books/{id}/request`
Request a book (triggers harvest pipeline).

```json
// Request
{
  "user_id": "usr_abc123",
  "title": "كتاب مطلوب",
  "author": "المؤلف"
}

// Response 201
{
  "request_id": "req_abc123",
  "status": "PENDING",
  "is_new": true
}
```

### 2.3 Request Endpoints

#### `POST /requests`
Create a book request.

```json
// Request
{
  "book_id": 1,
  "user_id": "usr_abc123",
  "title": "كتاب مطلوب",
  "author": "المؤلف"
}
```

#### `GET /requests`
List user's requests.

#### `GET /requests/{id}`
Get request status.

### 2.4 Session Management

#### `GET /sessions`
List active sessions for authenticated user.

```json
// Response 200
{
  "sessions": [
    {
      "id": "ses_abc123",
      "user_id": "usr_abc123",
      "issued_at": "2026-01-01T00:00:00Z",
      "expires_at": "2026-01-02T00:00:00Z",
      "is_active": true
    }
  ]
}
```

### 2.5 RBAC / Roles

#### `GET /roles`
List all roles.

#### `POST /roles/assign`
Assign role to user.

```json
// Request
{
  "user_id": "usr_abc123",
  "role_id": 1
}
```

#### `POST /roles/revoke`
Revoke role from user.

#### `GET /roles/permissions`
Get current user's permissions.

### 2.6 Admin Endpoints

*Requires Admin API Key or admin JWT.*

#### `GET /admin/stats`
Get system statistics.

#### `GET /admin/audit-log`
Get HMAC-signed audit log entries.

### 2.7 Billing Endpoints

#### `GET /billing/tiers`
List available subscription tiers.

```json
// Response 200
[
  {
    "tier": "FREE",
    "max_books": 100,
    "max_users": 5,
    "api_rate_per_minute": 30,
    "harvester_priority": 0
  },
  {
    "tier": "BASIC",
    "max_books": 1000,
    "max_users": 50,
    "api_rate_per_minute": 120,
    "harvester_priority": 1
  },
  {
    "tier": "PRO",
    "max_books": 10000,
    "max_users": 500,
    "api_rate_per_minute": 600,
    "harvester_priority": 2
  },
  {
    "tier": "ENTERPRISE",
    "max_books": 100000,
    "max_users": 10000,
    "api_rate_per_minute": 3000,
    "harvester_priority": 3
  }
]
```

#### `POST /billing/select`
Select/upgrade tier.

```json
// Request
{
  "tier": "PRO"
}
```

#### `GET /billing/current`
Get current plan with limits.

### 2.8 API Key Endpoints

#### `GET /api-keys`
List API keys for current tenant.

#### `POST /api-keys`
Create new API key.

```json
// Request
{
  "name": "My Mobile App Key",
  "scopes": ["BOOKS_READ", "SEARCH"]
}

// Response 201
{
  "id": "ak_abc123",
  "name": "My Mobile App Key",
  "key": "bayan_sk_a1b2c3d4e5f6...",  // shown ONCE
  "scopes": ["BOOKS_READ", "SEARCH"],
  "is_active": true,
  "expires_at": "2027-01-01T00:00:00Z",
  "created_at": "2026-01-01T00:00:00Z"
}
```

#### `DELETE /api-keys/{key_id}`
Revoke an API key.

### 2.9 Health Endpoints (No Auth)

| Endpoint | Purpose |
|----------|---------|
| `GET /` | API root info |
| `GET /health` | Liveness check |
| `GET /health/ready` | Readiness check (DB + Redis) |
| `GET /health/deep` | Deep health of all dependencies |

### 2.10 Metrics (Prometheus)

`GET /metrics` — Prometheus-format metrics on port 8000 (API) and 8080 (Bot).

---

## 3. Authentication & Authorization

### 3.1 Auth Mechanisms (by client type)

| Client | Mechanism | Token Source |
|--------|-----------|-------------|
| **Mobile App (user)** | JWT Bearer token | `POST /auth/register` or social login |
| **Mobile App (self)** | API Key (scoped) | Pre-provisioned via admin dashboard |
| **Web App (user)** | JWT Bearer token | Same as mobile |
| **Admin panel** | Admin API Key (`X-Admin-Key` header) | Environment-configured |

### 3.2 JWT Token Lifecycle

```
Access Token:  15 min expiry, stored in memory
Refresh Token: 7 day expiry, stored in secure storage (Keychain/Keystore)
```

**Refresh flow:**
1. Client detects 401 from API
2. Call `POST /auth/refresh` with refresh token
3. Store new access token
4. Retry original request
5. If refresh fails → redirect to login

### 3.3 API Key Auth (for server-to-server / app self-calls)

```
Authorization: Bearer bayan_sk_a1b2c3d4e5f6...
```

**Scopes:**
| Scope | Permissions |
|-------|-------------|
| `BOOKS_READ` | Search, view book details |
| `BOOKS_WRITE` | Upload, update books |
| `SEARCH` | Search endpoint only |
| `REQUESTS` | Request books, view request status |
| `ADMIN` | Admin endpoints, audit log |

### 3.4 Tenant Context

Every API call is scoped to a tenant. The tenant is determined by:
1. JWT `tenant` claim (from user auth)
2. API key's associated tenant
3. `X-Tenant-ID` header (optional override)

All data access is automatically filtered by `tenant_id`.

---

## 4. Data Models & DTOs

### 4.1 Core Entity Models

#### Book

| Field | Type | Description |
|-------|------|-------------|
| `id` | int | Primary key |
| `title` | string | Book title (Arabic) |
| `author` | string | Author name |
| `description` | string | Book description |
| `tags` | string[] | Search tags |
| `pub_year` | int | Publication year |
| `category_id` | int | FK to 48-category tree |
| `file_url` | string | Download URL |
| `file_size_mb` | float | File size |
| `book_hash` | string | SHA-256 (title+author) |
| `views` | int | View count |
| `downloads` | int | Download count |

#### Category (48-category tree)

| Field | Type | Description |
|-------|------|-------------|
| `id` | int | Primary key |
| `name` | string | Category name (Arabic) |
| `parent_id` | int? | Self-referencing parent |

#### Tenant

| Field | Type | Description |
|-------|------|-------------|
| `id` | string (UUID) | Primary key |
| `name` | string | Tenant display name |
| `slug` | string | Unique URL slug |
| `tier` | enum | FREE/BASIC/PRO/ENTERPRISE |
| `status` | enum | ACTIVE/SUSPENDED/TRIAL_EXPIRED |
| `settings` | JSON | Tenant-specific settings |

#### User (authenticated)

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | User ID |
| `email` | string | Email address |
| `display_name` | string | Display name |
| `avatar_url` | string | Avatar URL |
| `language` | string | Preferred language |
| `status` | enum | ACTIVE/BANNED/PENDING_DELETION |
| `tenant_id` | string | Associated tenant |

### 4.2 API DTOs

#### SearchResultsPageDTO

```json
{
  "results": [BookOut],
  "total": int,
  "page": int,
  "page_size": int,
  "has_next": bool,
  "from_scraper": bool
}
```

#### TokenOut

```json
{
  "access_token": string,
  "refresh_token": string,
  "token_type": "bearer",
  "expires_in": 900,
  "user_id": string,
  "tenant_id": string
}
```

---

## 5. Mobile App Architecture

### 5.1 Recommended Approach

| Platform | Recommended Framework | Rationale |
|----------|---------------------|-----------|
| **Android + iOS** | **Flutter** (cross-platform) | Single codebase, excellent RTL support, native performance |
| **Android only** | Kotlin + Jetpack Compose | Best native Android experience |
| **iOS only** | Swift + SwiftUI | Best native iOS experience |
| **Alternative** | React Native | If web team is JS-heavy, share types with web |

> **Strongest recommendation: Flutter** — The app is content-heavy (lists, search, books), and Flutter's built-in RTL and Material 3 support align perfectly with the Arabic-first audience.

### 5.2 High-Level Architecture

```
┌────────────────────────────────────────────────┐
│              Presentation Layer                 │
│  ┌──────────┐ ┌──────────┐ ┌────────────────┐  │
│  │  Screens  │ │  Widgets │ │  Navigation    │  │
│  │ (Pages)   │ │ (Common) │ │  (GoRouter)    │  │
│  └────┬─────┘ └────┬─────┘ └────────────────┘  │
├───────┴─────────────┴──────────────────────────┤
│              State Management                   │
│  ┌──────────────────────────────────────────┐   │
│  │  BLoC / Riverpod / Provider              │   │
│  └────────────┬─────────────────────────────┘   │
├───────────────┴─────────────────────────────────┤
│              Data Layer                          │
│  ┌──────────┐ ┌──────────┐ ┌────────────────┐  │
│  │  API     │ │  Local   │ │  Repositories  │  │
│  │  Client  │ │  Cache   │ │  (Abstraction) │  │
│  └──────────┘ └──────────┘ └────────────────┘  │
│  ┌──────────────────────────────────────────┐   │
│  │  Models / DTOs                           │   │
│  └──────────────────────────────────────────┘   │
└────────────────────────────────────────────────┘
```

### 5.3 Key Screens

| Screen | Route | Priority | Description |
|--------|-------|----------|-------------|
| **Splash / Onboarding** | `/splash` | P0 | App intro, language selection, tenant setup |
| **Home / Landing** | `/` | P0 | Featured books, search bar, category quick links |
| **Search** | `/search` | P0 | Full-text search with filters, paginated results |
| **Book Detail** | `/books/:id` | P0 | Cover, metadata, download button, similar books |
| **Categories** | `/categories` | P0 | 48-category tree browser |
| **Downloads** | `/downloads` | P0 | Downloaded books for offline reading |
| **Auth (Login)** | `/auth/login` | P0 | Email/password + Google OAuth + Telegram |
| **Auth (Register)** | `/auth/register` | P0 | Registration + tenant creation |
| **Auth (Verify)** | `/auth/verify` | P0 | Email verification code entry |
| **Settings** | `/settings` | P1 | Language, theme, notifications, account |
| **Bookmarks** | `/bookmarks` | P1 | Saved/favorite books |
| **Request Book** | `/request` | P1 | Form to request unavailable books |
| **Billing / Plan** | `/billing` | P1 | Current plan, upgrade tiers |
| **Admin Panel** | `/admin` | P2 | Usage stats, user management, audit log |
| **Profile** | `/profile` | P1 | Edit profile, manage sessions |

### 5.4 API Client Layer

```
lib/
├── api/
│   ├── client.dart          # Dio HTTP client with interceptors
│   ├── auth_interceptor.dart # JWT refresh logic
│   ├── endpoints/
│   │   ├── auth_api.dart
│   │   ├── books_api.dart
│   │   ├── categories_api.dart
│   │   ├── requests_api.dart
│   │   ├── billing_api.dart
│   │   └── admin_api.dart
│   └── exceptions.dart
├── models/
│   ├── book.dart
│   ├── category.dart
│   ├── user.dart
│   ├── auth_tokens.dart
│   ├── paginated_response.dart
│   └── tier.dart
├── repositories/
│   ├── auth_repository.dart
│   ├── book_repository.dart
│   ├── category_repository.dart
│   └── ...
├── providers/
│   ├── auth_provider.dart
│   ├── book_provider.dart
│   └── ...
└── storage/
    ├── secure_storage.dart   # flutter_secure_storage for tokens
    └── local_db.dart         # SQLite for offline cache
```

### 5.5 Dependency Table

| Package | Purpose |
|---------|---------|
| `dio` | HTTP client with interceptors |
| `flutter_secure_storage` | Secure token storage |
| `go_router` | Declarative navigation/routing |
| `riverpod` / `flutter_bloc` | State management |
| `freezed` | Immutable model classes |
| `json_serializable` | JSON serialization |
| `cached_network_image` | Book cover caching |
| `open_file` / `path_provider` | File download & open |
| `shared_preferences` | Simple key-value storage |
| `flutter_local_notifications` | Push notification display |
| `firebase_messaging` | FCM push notifications |
| `flutter_pdfview` / `webview` | In-app book reading |

### 5.6 Android-Specific

- **Min SDK:** 26 (Android 8.0)
- **Target SDK:** 35 (Android 15)
- **Architecture:** Clean Architecture with MVVM
- **DI:** Hilt / Dagger
- **Networking:** Retrofit + OkHttp + Moshi
- **Local Storage:** Room database for offline cache
- **Auth:** Credential Manager (Google Sign-In)
- **Downloads:** DownloadManager with Notification

### 5.7 iOS-Specific

- **Min Version:** iOS 16.0
- **Architecture:** Clean Architecture with MVVM
- **DI:** Swinject / Needle
- **Networking:** Alamofire + Codable
- **Local Storage:** CoreData / SwiftData
- **Auth:** AuthenticationServices (ASAuthorization)
- **File Handling:** UIDocumentInteractionController

---

## 6. Web App Architecture

### 6.1 Current State (Existing)

The existing `bayan-web/` is a SvelteKit 2 + Tailwind CSS v4 application with:

| Aspect | Detail |
|--------|--------|
| **Framework** | SvelteKit 2 (Svelte 5 runes) |
| **Language** | TypeScript |
| **Styling** | Tailwind CSS v4 + `@tailwindcss/typography` |
| **Adapter** | `@sveltejs/adapter-auto` |
| **Direction** | Full RTL Arabic (`lang="ar" dir="rtl"`) |
| **State** | Svelte 5 runes (`$state`, `$derived`, `$effect`) |
| **API Client** | Custom `src/lib/api.ts` using `fetch()` |
| **Auth** | Token in `localStorage`, Bearer header |

**Existing Routes:**
`/` (landing), `/search`, `/books`, `/books/[id]`, `/categories`, `/pricing`, `/auth/login`, `/auth/register`, `/auth/verify`, `/billing`, `/onboard`

### 6.2 Upgrade Recommendations

| Area | Recommendation |
|------|---------------|
| **Component Library** | Extract shared components into `src/lib/components/` (BookCard, SearchBar, CategoryTree, Navbar, Footer, Pagination, LoadingSpinner, ErrorBoundary, AuthGuard) |
| **Stores** | Migrate to Svelte 5 runes with `$state` — define reusable store modules in `src/lib/stores/` (authStore, bookStore, categoryStore, uiStore) |
| **API Client** | Split `api.ts` into modular endpoint files under `src/lib/api/` with proper error handling and JWT refresh interceptor |
| **SSR / SEO** | Use SvelteKit `+page.server.ts` load functions for SSR of book detail and category pages |
| **PWA** | Add service worker via `@sveltejs/kit` service worker module for offline capability |
| **i18n** | Add i18n library (e.g. `typesafe-i18n`) for future English support |
| **Testing** | Add Vitest + `@testing-library/svelte` for component tests |

### 6.3 New Routes to Add

| Route | Purpose |
|-------|---------|
| `/books/[id]/read` | In-browser PDF reader |
| `/profile` | User profile & settings |
| `/bookmarks` | Saved books |
| `/requests` | Book request history & status |
| `/sessions` | Manage active sessions |
| `/admin/books` | Admin book management |
| `/admin/users` | Admin user management |
| `/admin/audit` | Audit log viewer |

---

## 7. Design System

### 7.1 Brand Identity

| Asset | Value |
|-------|-------|
| **App Name (Arabic)** | مكتبة بيان |
| **App Name (English)** | Bayan Library |
| **App Slug** | bayan |
| **Bot/Persona Name** | زمزم (Zamzam) — AI librarian |
| **Primary Audience** | Arabic-speaking readers |

### 7.2 Color Palette (from existing `app.css`)

| Token | Color | Hex | Usage |
|-------|-------|-----|-------|
| `--color-primary` | Blue | `#1D4ED8` | Primary actions, links, active states |
| `--color-secondary` | Emerald | `#059669` | Success states, confirmations |
| `--color-accent` | Amber | `#D97706` | Highlights, badges, warnings |
| `--color-neutral` | Slate | `#475569` | Text, borders, secondary elements |
| `--color-bg` | White | `#FFFFFF` | Page backgrounds |
| `--color-surface` | Gray 50 | `#F9FAFB` | Card/surface backgrounds |
| `--color-error` | Red | `#DC2626` | Errors, destructive actions |

### 7.3 Typography

| Property | Value |
|----------|-------|
| **Font Family** | Noto Sans Arabic (Google Fonts) |
| **Weights** | 300 (Light), 400 (Regular), 500 (Medium), 600 (SemiBold), 700 (Bold) |
| **Direction** | RTL (right-to-left) |
| **Base Size** | 16px |

### 7.4 Component Library (To Build)

| Component | Description |
|-----------|-------------|
| `BookCard` | Book cover thumbnail + title + author + download button |
| `SearchBar` | Text input with autocomplete suggestions |
| `CategoryTree` | Expandable tree of 48 categories |
| `Pagination` | Page navigation for search results |
| `BookDetailSheet` | Full book detail with metadata + download + similar |
| `LoadingSkeleton` | Shimmer loading states for content |
| `ErrorState` | Error display with retry option |
| `EmptyState` | "No results" illustration with suggestions |
| `SnackBar` | Toast notifications for actions |
| `BottomNavBar` | App navigation (Home, Search, Categories, Downloads, Profile) |

### 7.5 Platform-Specific UI Guidelines

| Aspect | Android (Material 3) | iOS (Human Interface) |
|--------|---------------------|----------------------|
| **Navigation** | Bottom Navigation Bar + Drawer | Tab Bar + Navigation Stack |
| **Search** | SearchView in App Bar | UISearchController |
| **Dialogs** | Material AlertDialog | UIAlertController |
| **Book Detail** | Bottom Sheet + Collapsing Toolbar | Modal presentation |
| **Download** | DownloadManager with Notification | URLSessionDownloadTask |
| **Back gesture** | System back + AppBar back | Swipe back gesture |

---

## 8. Push Notifications

### 8.1 Architecture

```
[Notification Event] → [Bayan Worker]
                            ↓
                  [Redis Stream / Postgres Outbox]
                            ↓
                   [Bot Delivery Consumer]
                            ↓
                  ┌─────────────────────┐
                  │  Telegram Bot       │ (currently)
                  │  (aiogram)          │
                  └────────┬────────────┘
                           │
              ┌────────────┴────────────┐
              ↓                         ↓
        [Telegram User]         [FCM / APNs Gateway] 🔜 FUTURE
```

### 8.2 Notification Events

| Event Type | Trigger | Description |
|------------|---------|-------------|
| `BOOK_AVAILABLE` | Harvest complete | A requested book is now available |
| `BOOK_REQUEST_STATUS` | Status change | Request went from PENDING → FULFILLED |
| `DAILY_DISCOVERY` | Daily job | New books discovered in your categories |
| `ACCOUNT_VERIFIED` | Email confirm | Account verification successful |
| `WELCOME` | Registration | Welcome to Bayan Library |

### 8.3 Mobile Push Integration Roadmap

1. **FCM (Firebase Cloud Messaging)** for Android
2. **APNs (Apple Push Notification Service)** for iOS
3. **Backend:** Add new consumer in `infrastructure/consumers/` that reads notification stream and sends to FCM/APNs
4. **Client:** Register device token at login, handle display via `flutter_local_notifications`

---

## 9. Offline & Caching Strategy

### 9.1 What to Cache

| Data | Strategy | TTL | Storage |
|------|----------|-----|---------|
| **Categories** | Cache on first load, refresh on app open | 24h | SQLite + Redis |
| **Search results** | Recent search queries | 1h | SQLite (mobile) / Session (web) |
| **Book metadata** | Viewed book details | 7 days | SQLite |
| **Auth tokens** | Encrypted persistent storage | Until expiry | Keychain/Keystore |
| **Downloaded books** | Full file download | Forever (user-managed) | App storage |
| **User profile** | Cache on login | Until logout | SharedPreferences |
| **Tier/plan info** | Cache on billing screen view | 1h | SQLite |

### 9.2 Offline Mode

- **Read downloaded books** without internet
- **View cached search results**
- **Browse categories** (cached)
- **Queue book requests** when offline → sync on reconnect
- **Graceful degradation:** Show cached data with "last updated" timestamp

### 9.3 API Rate Limit Awareness

All API clients must respect `429 Too Many Requests` responses. The response includes a `Retry-After` header.

```
Headers on 429:
  X-RateLimit-Limit: 30
  X-RateLimit-Remaining: 0
  X-RateLimit-Reset: 1700000100
  Retry-After: 60
```

---

## 10. Implementation Roadmap

### Phase 1: Foundation (Week 1-2)

| Task | Deliverable |
|------|-------------|
| Set up project scaffolding | Flutter/Kotlin/Swift project with folder structure |
| Implement API client | Dio/Alamofire/Retrofit client with auth interceptor |
| Implement auth flows | Login, register, verify email, Google OAuth, Telegram auth |
| Secure token storage | Keychain/Keystore for refresh tokens |
| Home screen | Featured books, search bar |
| Search screen | Full-text search with paginated results |

### Phase 2: Core Features (Week 3-4)

| Task | Deliverable |
|------|-------------|
| Book detail screen | Full metadata, download button |
| Category browser | 48-category tree navigation |
| Book download | Download with progress, notification |
| Offline reading | View downloaded books |
| Bookmarks | Save/favorite books |

### Phase 3: User Experience (Week 5-6)

| Task | Deliverable |
|------|-------------|
| User profile & settings | Edit profile, language, theme |
| Book request | Request unavailable books |
| Session management | View and revoke sessions |
| Billing integration | View plan, upgrade tier |
| Push notifications | FCM/APNs integration |

### Phase 4: Polish (Week 7-8)

| Task | Deliverable |
|------|-------------|
| Dark mode | Theme support |
| Animations & transitions | Smooth page transitions |
| Performance optimization | Lazy loading, image caching, pagination |
| Accessibility | Screen reader support, font scaling |
| Error handling & retry | Graceful error states everywhere |

---

## 11. Security Checklist

| # | Item | Status |
|---|------|--------|
| 1 | Access token stored in memory only (not persisted) | ☐ |
| 2 | Refresh token stored in encrypted device storage (Keychain/Keystore) | ☐ |
| 3 | HTTPS enforced for all API calls | ☐ |
| 4 | Certificate pinning for production API | ☐ |
| 5 | App transport security (iOS ATS) configured | ☐ |
| 6 | ProGuard/R8 rules for Android release | ☐ |
| 7 | No sensitive data in logs | ☐ |
| 8 | Biometric auth for app lock (optional) | ☐ |
| 9 | Input validation on all user inputs (even though server validates) | ☐ |
| 10 | OAuth redirect URI validation | ☐ |
| 11 | Local file storage scoped to app sandbox | ☐ |
| 12 | Clear app data on logout (cache, files, session) | ☐ |
| 13 | API key not hardcoded — fetched from server at runtime | ☐ |
| 14 | Rate limit awareness — respect 429 responses with backoff | ☐ |

---

## 12. Deployment & Environment

### 12.1 API Environment Variables

See full list in `docs/deployment_guide.md`. Key ones:

| Variable | Client Impact |
|----------|---------------|
| `VITE_API_BASE` (web) / `API_BASE_URL` (mobile) | Points to API server |
| `GOOGLE_OAUTH_CLIENT_ID` | Google Sign-In (needs matching client ID in mobile app) |
| `BOT_TOKEN` | Telegram widget integration (web login) |

### 12.2 Mobile App Configuration

| Config | Android | iOS |
|--------|---------|-----|
| **API Base URL** | BuildConfig field | Info.plist / xcconfig |
| **Google OAuth Client ID** | `strings.xml` | `GoogleService-Info.plist` |
| **Firebase config** | `google-services.json` | `GoogleService-Info.plist` |
| **Deep Link Scheme** | `bayan://` | `bayan://` |
| **App Group (iOS)** | N/A | `group.com.bayanlibrary.app` |

### 12.3 CI/CD

```
Main Branch
  ├── GitHub Actions (backend): ruff → mypy → pytest → build Docker image → deploy
  ├── Fastlane (iOS): build → test → deploy to TestFlight
  └── Fastlane (Android): build → test → deploy to Play Console (internal track)
```

### 12.4 Monitoring

| Tool | What to Monitor |
|------|----------------|
| **Firebase Crashlytics** | All unhandled exceptions |
| **Sentry** (alternative) | Error tracking with breadcrumbs |
| **Posthog / Mixpanel** | User analytics (optional) |
| **API Prometheus metrics** | `/metrics` for client-side performance monitoring |

---

## Appendix A: Existing Web UI Reference

The existing `bayan-web/` SvelteKit app serves as the **canonical reference implementation** for API consumption. Key files to study:

| File | What to Learn |
|------|---------------|
| `src/lib/api.ts` | Complete API client pattern (auth, error handling, endpoints) |
| `src/routes/search/+page.svelte` | Search UI pattern (query + filters + paginated results) |
| `src/routes/books/[id]/+page.svelte` | Book detail with download |
| `src/routes/categories/+page.svelte` | Category tree browser |
| `src/routes/auth/login/+page.svelte` | Auth flow pattern |
| `src/routes/+layout.svelte` | App shell with navbar/footer |

## Appendix B: Key Backend Repos & Ports

These repository interfaces define what data is available. Study the method signatures in `application/ports/repositories/` and `application/ports/external/` for the complete data contract.

## Appendix C: Error Codes

| Code | Meaning | HTTP Status |
|------|---------|-------------|
| `UNAUTHENTICATED` | Missing or invalid auth | 401 |
| `PERMISSION_DENIED` | Authenticated but not authorized | 403 |
| `NOT_FOUND` | Resource not found | 404 |
| `QUOTA_EXCEEDED` | Tier limit reached | 429 |
| `TOKEN_EXPIRED` | JWT expired | 401 |
| `VERIFICATION_REQUIRED` | Email not verified | 403 |
| `VALIDATION_ERROR` | Invalid input | 422 |
| `RATE_LIMITED` | Too many requests | 429 |
| `CONFLICT` | Duplicate resource | 409 |

---

> *This report was generated from the Bayan Core System source at `/workspaces/zamzam-bot/`. For the most up-to-date API surface, run the API server and visit `/docs` for Swagger UI, or consult the OpenAPI schema at `/openapi.json`.*

---

## Appendix D: AI-Assisted Staged Implementation Plan

> This appendix defines a granular, stage-by-stage plan designed for AI-assisted front-end development. Each stage is self-contained: it specifies exactly what to build, which API endpoints to call, what files to create, and how to verify the result. Stages build on each other and should be executed in order.

### How to Use This Plan

Each stage below is formatted as a complete **AI prompt template** you can feed directly into an AI coding tool. Every stage includes:
- **Objective** — What the stage delivers
- **Files to create** — Exact file paths
- **API contract** — Which endpoints, request/response shapes
- **Verification** — How to confirm it works
- **Dependency** — Which prior stages must be complete

Platform-neutral by design — adapt the file extensions and package manager to your chosen framework:

| Platform | Extension | Package Manager | UI Framework |
|----------|-----------|----------------|--------------|
| Flutter | `.dart` | `pubspec.yaml` | Material 3 / Cupertino |
| React Native | `.tsx` | `package.json` | React Native Paper |
| Android (Kotlin) | `.kt` | `build.gradle.kts` | Jetpack Compose |
| iOS (Swift) | `.swift` | `Package.swift` | SwiftUI |
| Web (SvelteKit) | `.svelte` | `package.json` | Tailwind CSS |

---

### Stage 0: Project Scaffolding & API Client

**Objective:** Create the project skeleton and a fully functional API client with auth interceptor.

**Files to create:**

```
# Flutter example — adapt to your platform:
lib/
├── main.dart
├── app.dart
├── api/
│   ├── client.dart
│   ├── auth_interceptor.dart
│   ├── endpoints/
│   │   ├── auth_api.dart
│   │   ├── books_api.dart
│   │   ├── categories_api.dart
│   │   ├── requests_api.dart
│   │   ├── billing_api.dart
│   │   └── admin_api.dart
│   └── exceptions.dart
├── models/
│   ├── book.dart
│   ├── category.dart
│   ├── user.dart
│   ├── auth_tokens.dart
│   ├── paginated_response.dart
│   └── tier.dart
├── storage/
│   ├── secure_storage.dart
│   └── local_db.dart
└── errors/
    └── app_error.dart
```

**API Client Requirements:**
- HTTP client with base URL configurable via env/build config
- `Authorization: Bearer <token>` header on all authenticated requests
- Auto-refresh interceptor: on 401 → call `/auth/refresh` → retry original request
- If refresh fails → emit logout event
- Global error handler mapping HTTP status codes to typed errors (see Appendix C)
- Request/response logging in debug mode
- `CancelToken` support for request cancellation

**Models to implement:**
- `Book` (id, title, author, description, tags, pub_year, category_id, file_url, file_size_mb, views, downloads)
- `Category` (id, name, parent_id)
- `AuthTokens` (access_token, refresh_token, token_type, expires_in, user_id, tenant_id)
- `PaginatedResponse<T>` (results, total, page, page_size, has_next)
- `Tier` (tier, max_books, max_users, api_rate_per_minute, harvester_priority)
- `User` (id, display_name, email, avatar_url, language, status)

**Verification:**
- `GET /api/v1/health` returns 200
- Creating a client instance does not crash
- Auth interceptor logic handles 401 gracefully (test with mock)

---

### Stage 1: Auth Screens (Login, Register, Verify)

**Objective:** Full authentication flow — register, email verification, login, token persistence, auto-login.

**Files to create:**

```
screens/
├── auth/
│   ├── login_screen.{dart/tsx/kt/swift}
│   ├── register_screen.{dart/tsx/kt/swift}
│   └── verify_email_screen.{dart/tsx/kt/swift}
├── splash_screen.{dart/tsx/kt/swift}
└── providers/
    └── auth_provider.{dart/tsx/kt/swift}
```

**Screen Specifications:**

**Login Screen:**
- Email + password form with validation
- "تسجيل الدخول" (Login) submit button
- Link to Register: "ليس لديك حساب؟ إنشاء حساب"
- Loading state on submit, error display (wrong credentials, unverified email)
- On success → store tokens in secure storage → navigate to Home
- Google OAuth button (calls `POST /auth/google`)
- Telegram login button (calls `POST /auth/telegram`)

**Register Screen:**
- Name + Email + Password + Confirm Password + Tenant Name fields
- "إنشاء حساب" (Create Account) submit button
- Link to Login: "لديك حساب؟ تسجيل الدخول"
- On success → navigate to Verify Email screen

**Verify Email Screen:**
- Enter verification code (6 digits, OTP-style input)
- "تأكيد البريد الإلكتروني" (Verify Email) button
- Link to resend code: "إعادة إرسال الرمز"
- On success → navigate to Login screen with success message

**Splash Screen:**
- Check secure storage for existing refresh token
- If valid → call `/auth/refresh` → navigate to Home
- If invalid/expired → navigate to Login
- Animated app logo "مكتبة بيان" with loading indicator

**Auth Provider:**
- `login(email, password)` → `POST /auth/telegram` or `POST /auth/google`
- `register(name, email, password, tenant_name)` → `POST /auth/register`
- `verifyEmail(email, code)` → `POST /auth/verify-email`
- `resendVerification(email)` → `POST /auth/resend-verification`
- `checkAuthState()` → check secure storage, refresh if needed
- `logout()` → clear secure storage, navigate to Login

**Verification:**
- Register a new account → see verification prompt
- Verify via API → login succeeds
- Login with bad credentials → error message shown
- Token refresh works (force token expiry in dev)
- Closing and reopening app auto-logs in

---

### Stage 2: Home Screen & Search

**Objective:** Main landing screen with featured content + full-text search with paginated results.

**Files to create:**

```
screens/
├── home_screen.{dart/tsx/kt/swift}
├── search_screen.{dart/tsx/kt/swift}
└── widgets/
    ├── book_card.{dart/tsx/kt/swift}
    ├── search_bar.{dart/tsx/kt/swift}
    ├── pagination_bar.{dart/tsx/kt/swift}
    └── loading_skeleton.{dart/tsx/kt/swift}
```

**Home Screen:**
- App bar with app name "مكتبة بيان" and profile avatar
- Search bar (pinned at top, navigates to Search screen on tap)
- "📚 تصنيفات الكتب" (Book Categories) shortcut section (grid of 4-6 category chips)
- "📖 أحدث الكتب" (Recent Books) horizontal scrollable list using `BookCard`
- Pull-to-refresh
- Bottom navigation bar with icons (Home, Search, Categories, Downloads, Profile)

**Search Screen:**
- Search text field with debounced input (300ms)
- Category filter chips (horizontal scroll)
- Paginated results as vertical list of `BookCard`
- Pagination controls (Previous/Next or page numbers) at bottom
- Loading skeleton during fetch
- Empty state: "لا توجد نتائج" with illustration
- Error state: "حدث خطأ" with retry button

**BookCard Widget:**
- Book cover thumbnail (placeholder if no image)
- Title (Arabic, bold)
- Author (subtitle)
- Download count badge
- On tap → navigate to Book Detail screen

**API Calls:**
- `GET /books/search?q={query}&category_id={id}&page={n}&page_size=25`
- `GET /books/search?page=1&page_size=20` (for recent books on home)

**Verification:**
- Search for "الكتاب" → results appear
- Filter by category → results narrow
- Pagination works (next/prev pages)
- Pull-to-refresh reloads content
- Empty search shows recent books

---

### Stage 3: Book Detail & Download

**Objective:** Full book detail view with download capability and local file management.

**Files to create:**

```
screens/
├── book_detail_screen.{dart/tsx/kt/swift}
├── download_screen.{dart/tsx/kt/swift}
└── widgets/
    ├── book_info_section.{dart/tsx/kt/swift}
    ├── download_button.{dart/tsx/kt/swift}
    └── progress_indicator.{dart/tsx/kt/swift}
```

**Book Detail Screen:**
- Back navigation
- Book title (large, bold)
- Author name
- Category badge
- Publication year
- Description (expandable text)
- Tags (horizontal scrollable chips)
- Views & downloads count
- **Download button** — primary CTA
- "📖 كتب مشابهة" (Similar Books) section at bottom

**Download Flow:**
1. User taps "تحميل" (Download)
2. Call `GET /books/{id}/download` → get download URL
3. Start file download with progress indicator
4. Show notification with download progress
5. On complete → store reference in local DB
6. Button changes to "📂 فتح" (Open) after download

**Download Screen (optional, or bottom sheet):**
- List of downloaded books with file sizes
- Swipe to delete
- Open file (in-app reader or external PDF viewer)
- Storage usage info

**API Calls:**
- `GET /books/{id}`
- `GET /books/{id}/download`
- `GET /books/search?q=&category_id={categoryId}&page=1&page_size=5` (similar books)

**Verification:**
- Book detail loads with all metadata
- Download button triggers file download
- Downloaded file opens
- Similar books section shows related books

---

### Stage 4: Category Tree Browser

**Objective:** Browse the full 48-category hierarchical tree and view books by category.

**Files to create:**

```
screens/
└── categories_screen.{dart/tsx/kt/swift}
widgets/
└── category_tree_node.{dart/tsx/kt/swift}
```

**Categories Screen:**
- Root categories as expandable cards
- Tap a root category → expand to show sub-categories
- Tap a sub-category → navigate to Search results filtered by that category
- Each category card shows: name (Arabic) + book count
- Pull-to-refresh
- Search bar at top to filter categories by name

**CategoryTreeNode Widget:**
- Expandable/collapsible with animated chevron
- Indentation for hierarchy level
- On tap leaf node → navigate to search with selected category
- Loading state while fetching

**API Calls:**
- `GET /books/search?category_id={id}&page=1&page_size=25`

**Note:** The categories endpoint is consumed client-side. If no dedicated `/categories` API exists yet in the web UI reference, the mobile app should request one: `GET /categories` returning the full flat list with `parent_id` for client-side tree reconstruction.

**Verification:**
- All 48 categories load
- Root categories expand/collapse
- Selecting a sub-category navigates to filtered search
- Search within categories filters list

---

### Stage 5: User Profile, Settings & Sessions

**Objective:** User profile management, app settings, and session management.

**Files to create:**

```
screens/
├── profile_screen.{dart/tsx/kt/swift}
├── settings_screen.{dart/tsx/kt/swift}
└── sessions_screen.{dart/tsx/kt/swift}
```

**Profile Screen:**
- User avatar (editable)
- Display name
- Email (verified badge)
- Language preference
- Tenant name & plan tier
- "إدارة الجلسات" (Manage Sessions) link
- "الإعدادات" (Settings) link
- "تسجيل الخروج" (Logout) button with confirmation dialog

**Settings Screen:**
- Dark mode toggle (with system default option)
- Language selector (Arabic / English — future)
- Notification preferences toggle
- "حول التطبيق" (About) section with version number
- "سياسة الخصوصية" link
- "حذف الحساب" (Delete Account) with confirmation flow

**Sessions Screen:**
- List of active sessions with:
  - Device/platform info (from user-agent)
  - Created date
  - Last active date
  - Current session badge
- Swipe to revoke session
- "تسجيل الخروج من جميع الأجهزة" (Logout from all devices) button

**API Calls:**
- `GET /sessions`
- `POST /auth/logout` (single session)
- Account deletion (via `POST /auth/delete-account` if available)

**Verification:**
- Profile displays correct user info
- Dark mode toggles correctly
- Sessions list shows active sessions
- Revoking a session logs out that device

---

### Stage 6: Book Requests

**Objective:** Allow users to request books not in the library and track request status.

**Files to create:**

```
screens/
├── request_book_screen.{dart/tsx/kt/swift}
└── my_requests_screen.{dart/tsx/kt/swift}
```

**Request Book Screen:**
- Title field (required, Arabic)
- Author field (optional)
- Description/Notes field (optional)
- "إرسال الطلب" (Submit Request) button
- On success → confirmation with request ID
- Integration: "طلب كتاب" button on search screen when results are empty

**My Requests Screen:**
- List of user's book requests
- Each item shows: title, author, status badge, date requested
- Status badges with colors:
  - PENDING → yellow
  - QUEUED → blue
  - PROCESSING → purple
  - FULFILLED → green (tappable → navigate to book)
  - FAILED → red
  - REJECTED → gray
- Pull-to-refresh to check status updates

**API Calls:**
- `POST /books/{id}/request` (if book exists in system but unfulfilled)
- `POST /requests` (general request)
- `GET /requests` (list user's requests)
- `GET /requests/{id}` (single request status)

**Verification:**
- Submit a book request → success response
- Request appears in "My Requests" list
- Status badge updates after harvest cycle

---

### Stage 7: Billing & Plan Management

**Objective:** Display current plan, available tiers, and allow plan upgrades.

**Files to create:**

```
screens/
└── billing_screen.{dart/tsx/kt/swift}
```

**Billing Screen:**
- Current plan card at top (tier name, status, key limits)
- Available tiers displayed as feature comparison cards:
  - FREE / BASIC / PRO / ENTERPRISE
  - Each card shows: max books, max users, API rate, harvester priority
  - Current plan is highlighted
  - "تحديث الخطة" (Upgrade Plan) button on higher tiers
- Feature comparison table view (toggle)
- "تمتلك بالفعل خطة {name}" badge on current plan

**API Calls:**
- `GET /billing/current`
- `GET /billing/tiers`
- `POST /billing/select` (with `{tier: "PRO"}`)

**Verification:**
- Current plan displays correctly
- All 4 tiers shown with correct limits
- Switching tiers updates the display

---

### Stage 8: Bookmarks & Favorites

**Objective:** Allow users to save favorite books for quick access.

**Files to create:**

```
screens/
└── bookmarks_screen.{dart/tsx/kt/swift}
```

**Bookmarks are client-side only** — stored in local SQLite database.

**Bookmarks Screen:**
- Grid/list of saved books
- Each card: thumbnail, title, author, date saved
- Tap → navigate to Book Detail
- Swipe to remove bookmark
- Empty state: "لا توجد كتب محفوظة" with "تصفح الكتب" CTA
- Pull-to-refresh (re-fetches book metadata to update any changes)

**Integration:**
- Bookmark icon (heart/star) on BookCard and Book Detail screen
- Toggle bookmark state with animation
- Bookmark icon filled when book is saved, outline when not

**Local Storage Schema:**

```sql
CREATE TABLE bookmarks (
  book_id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  author TEXT,
  cover_url TEXT,
  saved_at TEXT NOT NULL
);
```

**Verification:**
- Bookmark a book → icon fills
- Bookmark appears in Bookmarks screen
- Remove bookmark → icon unfills, removed from list
- Bookmarks persist after app restart

---

### Stage 9: In-App Book Reader (WebView/PDF)

**Objective:** Read downloaded books directly within the app.

**Files to create:**

```
screens/
└── reader_screen.{dart/tsx/kt/swift}
```

**Reader Screen:**
- Open PDF files in-app (or via platform PDF renderer)
- For Flutter: `flutter_pdfview` package
- For web: built-in PDF.js or browser PDF viewer
- Features:
  - Page navigation (swipe or tap edges)
  - Page number indicator
  - Zoom in/out
  - Bookmark page (remember last page read)
  - Brightness control (night mode)
  - "Go to page" input
- Landscape support
- Remembers last reading position per book (stored in local DB)

**Last Read Position Schema:**

```sql
CREATE TABLE reading_progress (
  book_id INTEGER PRIMARY KEY,
  page INTEGER DEFAULT 1,
  total_pages INTEGER DEFAULT 0,
  last_read_at TEXT NOT NULL
);
```

**Verification:**
- PDF opens in reader
- Page navigation works
- Last page position is remembered
- Night mode toggles correctly

---

### Stage 10: Push Notifications

**Objective:** Receive push notifications for book availability and account events.

**Files to create:**

```
services/
└── notification_service.{dart/tsx/kt/swift}
```

**Implementation:**
1. Add FCM dependency (Flutter: `firebase_messaging`)
2. Request notification permissions on first launch
3. Register device token with backend (call `POST /devices` or similar)
4. Handle incoming notifications:
   - Foreground: show in-app banner
   - Background: system notification
   - Tap notification → deep link to relevant screen
5. Notification channels:
   - `book_available` — book request fulfilled
   - `daily_discovery` — new books discovered
   - `account` — account-related (verification, etc.)

**Deep Linking:**

| Notification Type | Deep Link |
|-------------------|-----------|
| `BOOK_AVAILABLE` | `bayan://books/{book_id}` |
| `BOOK_REQUEST_STATUS` | `bayan://requests` |
| `DAILY_DISCOVERY` | `bayan://search` |
| `ACCOUNT_VERIFIED` | `bayan://profile` |

**Verification:**
- Register for notifications → token generated
- Send test notification → appears on device
- Tapping notification navigates to correct screen

---

### Stage 11: Admin Panel (Optional, P2)

**Objective:** Admin dashboard for tenant management — stats, audit log, user management.

**Files to create:**

```
screens/
├── admin_dashboard_screen.{dart/tsx/kt/swift}
├── admin_users_screen.{dart/tsx/kt/swift}
├── admin_books_screen.{dart/tsx/kt/swift}
└── admin_audit_log_screen.{dart/tsx/kt/swift}
```

**Admin Dashboard:**
- Stats cards: total books, total users, total requests, queue depth
- Recent audit log entries (last 10)
- Quick action buttons: "إدارة المستخدمين", "إدارة الكتب", "سجل التدقيق"

**Admin Users Screen:**
- List of users with search/filter
- Ban/unban user
- Grant/revoke admin role
- View user details and activity

**Admin Books Screen:**
- List of all books with search
- Add/remove books
- Upload book file
- View book stats

**Admin Audit Log Screen:**
- Table of audit events with HMAC signature display
- Filter by action type, user, date range

**API Calls:**
- `GET /admin/stats`
- `GET /admin/audit-log`
- Role management endpoints

**Verification:**
- Admin screens accessible only with admin privileges
- Stats display correct data
- Audit log shows entries with HMAC signatures

---

### Stage 12: Dark Mode, Animations, Polish (P3)

**Objective:** Final polish — dark mode, smooth transitions, accessibility.

**Files to modify/update:**

```
# No new files — updates across all existing screens
```

**Dark Mode:**
- Theme provider that responds to system setting + manual override
- All colors have dark variants
- Smooth theme transition animation
- Persist preference in secure storage

**Animations:**
- Hero animation from BookCard to Book Detail
- Page transitions (slide left/right for navigation)
- Search bar expand animation
- Pull-to-refresh spring animation
- Skeleton loading shimmer
- Bookmark toggle scale animation
- Download progress radial animation

**Accessibility:**
- Screen reader labels on all interactive elements (Arabic & English)
- Minimum touch target 48x48dp
- Sufficient color contrast (WCAG AA)
- Font scaling support
- Focus indicators for keyboard navigation (web)

**Performance:**
- Image lazy loading with placeholder
- List view recycling (ListView.builder in Flutter, FlatList in RN)
- Debounced search input
- Pagination pre-fetch (next page loads before user scrolls to bottom)
- Memory-efficient PDF rendering

**Verification:**
- Dark mode toggles everywhere
- Animations are smooth (60fps)
- Screen reader reads all elements correctly
- No memory leaks on rapid navigation

---

### Stage Dependency Graph

```
Stage 0 (Scaffolding)
  └── Stage 1 (Auth)
        ├── Stage 2 (Home + Search)
        │     ├── Stage 3 (Book Detail + Download)
        │     │     └── Stage 9 (In-App Reader)
        │     └── Stage 4 (Categories)
        ├── Stage 5 (Profile & Settings)
        ├── Stage 6 (Book Requests)
        ├── Stage 7 (Billing)
        └── Stage 8 (Bookmarks)
              └── Stage 11 (Admin, optional)
Stage 10 (Push Notifications) ── can start after Stage 1
Stage 12 (Polish) ── final pass over all screens
```

**Parallel tracks (independent stages):**

| Track | Stages | Can Start After |
|-------|--------|-----------------|
| Core browsing | 2 → 3 → 4 | Stage 1 |
| Account | 5 → 7 | Stage 1 |
| Social | 6 → 8 | Stage 1 |
| Notifications | 10 | Stage 1 |
| Reading | 9 | Stage 3 |
| Admin | 11 | Stage 1 |

---

### AI Prompt Template for Each Stage

When feeding a stage to an AI coding tool, use this structure:

```
[CONTEXT]
I am building a [Flutter/React Native/Kotlin/Swift] mobile app for "مكتبة بيان" (Bayan Library),
an Arabic digital library. The backend is a FastAPI REST API at {API_BASE_URL}.

Design system:
- Primary: #1D4ED8 (blue), Secondary: #059669 (emerald), Accent: #D97706 (amber)
- Font: Noto Sans Arabic, RTL layout
- App name: مكتبة بيان

[STAGE {N}: {NAME}]
Objective: {one-line description}

API Endpoints to use:
- {method} {path} → {purpose}
- Request body: {json}
- Response body: {json}

Files to create:
- {file_path_1}: {purpose}
- {file_path_2}: {purpose}

Dependencies from prior stages:
- {stage_X} provides: {classes/utilities}

Requirements:
1. {specific requirement}
2. {specific requirement}
3. {specific requirement}

Verification:
- {test case 1}
- {test case 2}
```

**Note:** When using AI tools, always include:
1. The complete API response shape for each endpoint used
2. The model classes from Stage 0 that this stage imports
3. Specific Arabic text strings for all UI labels
4. Platform-specific requirements (e.g., "Use Material 3" for Android)

---

### Quick Reference: Arabic UI Labels

| English | Arabic |
|---------|--------|
| Login | تسجيل الدخول |
| Register | إنشاء حساب |
| Logout | تسجيل الخروج |
| Search | بحث |
| Categories | التصنيفات |
| Home | الرئيسية |
| Profile | الملف الشخصي |
| Settings | الإعدادات |
| Downloads | التحميلات |
| Bookmarks | المفضلة |
| Book Detail | تفاصيل الكتاب |
| Download | تحميل |
| Open | فتح |
| Read | قراءة |
| Share | مشاركة |
| Cancel | إلغاء |
| Save | حفظ |
| Delete | حذف |
| Confirm | تأكيد |
| Back | رجوع |
| Next | التالي |
| Previous | السابق |
| Loading | جاري التحميل |
| Error | خطأ |
| Retry | إعادة المحاولة |
| No Results | لا توجد نتائج |
| Dark Mode | الوضع الليلي |
| Language | اللغة |
| About | حول التطبيق |
| Version | الإصدار |
| Plan | الخطة |
| Upgrade | ترقية |
| Request Book | طلب كتاب |
| My Requests | طلباتي |
| Submit | إرسال |
| Verify | تأكيد |
| Resend Code | إعادة إرسال الرمز |
| Email | البريد الإلكتروني |
| Password | كلمة المرور |
| Name | الاسم |
| Tenant Name | اسم المؤسسة |
| Search for books | ابحث عن كتاب |
| All rights reserved | جميع الحقوق محفوظة |
