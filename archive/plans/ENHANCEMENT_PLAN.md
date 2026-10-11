# Enhancement Implementation Plan — Bayan Library Platform

> **Date:** July 2026
> **Version:** v1.0
> **Scope:** 6 strategic features to advance the platform from pre-SaaS to production-ready
> **Structure:** Each feature split into Frontend (FE) and Backend (BE) work packages

---

## Table of Contents

1. [Comprehensive System Testing](#1-comprehensive-system-testing)
2. [Manual Publishing System](#2-manual-publishing-system)
3. [Error Monitoring](#3-error-monitoring)
4. [User Behavior Analytics](#4-user-behavior-analytics)
5. [Book Scanning & Identification from Images](#5-book-scanning--identification-from-images)
6. [User-Uploaded Books with Duplicate Detection](#6-user-uploaded-books-with-duplicate-detection)
7. [Implementation Timeline & Phasing](#7-implementation-timeline--phasing)
8. [Cost Estimate](#8-cost-estimate)

---

## 1. Comprehensive System Testing

### 1.1 Testing Strategy Overview

The project currently has **zero automated tests** — no unit, integration, or E2E coverage. This is the highest-priority enhancement. The strategy follows the **Testing Trophy** model (more integration tests than unit or E2E, since integration tests provide the best ROI for a data-heavy application).

### 1.2 Frontend Test Plan

#### 1.2.1 Infrastructure Setup

| Task | Details | Effort |
|------|---------|--------|
| Install Vitest | `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event`, `jsdom` | 1 hr |
| Configure Vitest | `vitest.config.ts` with React, jsdom, path aliases, coverage (v8/istanbul) | 2 hr |
| Install Playwright | `@playwright/test`, browser binaries | 1 hr |
| Configure Playwright | `playwright.config.ts` with CI mode, parallel workers, retries | 2 hr |
| Add test scripts | `test`, `test:watch`, `test:coverage`, `test:e2e`, `test:e2e:ui` to package.json | 1 hr |
| GitHub Actions workflow | `.github/workflows/test.yml` — lint → unit → build → e2e | 4 hr |
| **Subtotal** | | **11 hr** |

#### 1.2.2 Unit Tests — API Modules

Each of the 14 API modules needs:
- **Request format test** — verifies correct HTTP method, URL, headers, body shape
- **Success response test** — verifies correct data transformation/return on HTTP 200
- **Error response test** — verifies `ApiError` is thrown with correct code for HTTP 4xx/5xx
- **Edge case test** — empty response, null fields, partial data

| Module | Test File | Tests | Notes |
|--------|-----------|-------|-------|
| `lib/api/client.ts` | `lib/api/__tests__/client.test.ts` | 8 | Axios interceptor, token injection, refresh flow, queue management, error mapping |
| `lib/api/constants.ts` | `lib/api/__tests__/constants.test.ts` | 3 | Base URL defaults, storage keys |
| `lib/api/auth.ts` | `lib/api/__tests__/auth.test.ts` | 12 | 9 endpoints × 1 success + 3 error/edge |
| `lib/api/books.ts` | `lib/api/__tests__/books.test.ts` | 8 | 4 endpoints × 2 tests |
| `lib/api/admin.ts` | `lib/api/__tests__/admin.test.ts` | 10 | 6 endpoints × 1–2 tests + transformation layer tests |
| `lib/api/discover.ts` | `lib/api/__tests__/discover.test.ts` | 4 | 1 endpoint + transformation |
| `lib/api/library.ts` | `lib/api/__tests__/library.test.ts` | 10 | 7 endpoints |
| `lib/api/notifications.ts` | `lib/api/__tests__/notifications.test.ts` | 8 | 6 endpoints |
| `lib/api/profile.ts` | `lib/api/__tests__/profile.test.ts` | 10 | 7 endpoints |
| `lib/api/reader.ts` | `lib/api/__tests__/reader.test.ts` | 10 | 7 endpoints + content transformation |
| `lib/api/requests.ts` | `lib/api/__tests__/requests.test.ts` | 6 | 3 endpoints |
| `lib/api/reviews.ts` | `lib/api/__tests__/reviews.test.ts` | 8 | 5 endpoints + transformation |
| `lib/api/chat.ts` | `lib/api/__tests__/chat.test.ts` | 6 | 3 endpoints (SSE streaming mock) |
| **Subtotal** | | **103** | |

#### 1.2.3 Unit Tests — Zustand Stores

Each of the 14 stores needs:
- **Initial state test** — verifies all default values
- **Each action test** — verifies setter/action mutates state correctly
- **Error state test** — error is set/cleared correctly
- **Complex action test** — async actions, computed state (e.g., `computeDistribution`)

| Store | Tests | Notes |
|-------|-------|-------|
| `auth-store.ts` | 10 | Login/register/logout/refresh/verify actions, isLoading, error |
| `book-store.ts` | 8 | fetchCategories, fetchTrendingBooks, search, error states |
| `chat-store.ts` | 6 | Add message, clear history, loading state |
| `discover-store.ts` | 6 | fetchAll, transformation, error state |
| `language-store.ts` | 4 | Set language, persistence, direction |
| `library-store.ts` | 10 | Saved books CRUD, collections CRUD, recently viewed |
| `profile-store.ts` | 8 | User, stats, activities, sessions, notification CRUD, error |
| `reader-store.ts` | 8 | Content, bookmarks, notes CRUD, reading progress |
| `request-store.ts` | 6 | CRUD requests, loading states |
| `review-store.ts` | 6 | Reviews, distribution, helpful count, error |
| `search-store.ts` | 6 | Query, results, pagination, filters |
| `ui-store.ts` | 4 | Theme, sidebar, mobile states |
| `admin-store.ts` | 6 | Stats, users CRUD, requests management, error |
| `search-store.ts` (duplicate?) | — | — |
| **Subtotal** | **88** | |

#### 1.2.4 Unit Tests — Hooks

Each of the 16 hooks needs:
- **Initial state test** — returns correct defaults
- **Data fetching test** — mock API, verify state updates
- **Error handling test** — API failure → error state set
- **Empty state test** — empty API response → empty arrays/null
- **Edge cases** — duplicate calls, component unmount during fetch, re-fetch

| Hook | Tests | Notes |
|------|-------|-------|
| `use-auth.ts` | 10 | Login, register, verify, resend, google, telegram, logout, each with success/failure |
| `use-books.ts` | 6 | Categories + trending loading, error, retry |
| `use-categories.ts` | 4 | Category tree, languages, year bounds |
| `use-search.ts` | 6 | Submit search, pagination, recent searches, errors |
| `use-requests.ts` | 6 | CRUD, loading states |
| `use-api-error.ts` | 8 | All 12 error codes mapped to Arabic, network failure detection |
| `use-book-detail.ts` | 8 | Book fetch, similar/related books, download, share, error states |
| `use-ai-chat.ts` | 6 | SSE message send, history, clear, errors |
| `use-profile.ts` | 8 | Profile, stats, activity, sessions, notifications, error |
| `use-reviews.ts` | 6 | Load reviews, submit, mark helpful, distribution, error |
| `use-library.ts` | 8 | Saved books, collections CRUD, recently viewed |
| `use-reader.ts` | 8 | Content, bookmarks, notes CRUD, reading progress |
| `use-discover.ts` | 4 | Trending, new, personalized, seasonal, error |
| `use-language.ts` | 3 | Translation lookup, parameter interpolation, direction |
| `use-rtl.ts` | 2 | Direction detection |
| `use-admin.ts` | 4 | Stats loading, error, refresh |
| **Subtotal** | **97** | |

#### 1.2.5 Component Tests — UI Primitives

| Component | Tests | What to test |
|-----------|-------|-------------|
| `components/ui/button.tsx` | 6 | Variants, sizes, disabled, loading, click handler, accessibility |
| `components/ui/input.tsx` | 6 | Value, onChange, placeholder, disabled, error state, label |
| `components/ui/card.tsx` | 3 | Default render, with header, with footer |
| `components/ui/badge.tsx` | 4 | Variants, children, icon |
| `components/ui/dialog.tsx` | 4 | Open/close, content, accessibility |
| `components/ui/sheet.tsx` | 4 | Open/close, position, content |
| `components/ui/dropdown-menu.tsx` | 4 | Open/close, item selection, keyboard nav |
| `components/ui/skeleton.tsx` | 3 | Variants (text, image, circle), animation |
| `components/skeletons.tsx` | 3 | Each skeleton type renders correctly |
| `components/error-state.tsx` | 4 | Title, message, retry button, animation |
| `components/empty-state.tsx` | 3 | Icon, title, description, action |
| **Subtotal** | **44** | |

#### 1.2.6 Component Tests — Feature Components

| Component | Tests | What to test |
|-----------|-------|-------------|
| **Auth** | | |
| `login-screen.tsx` | 6 | Form fields, validation, submit, error display, loading state |
| `register-screen.tsx` | 6 | Form fields, password strength, validation, error display |
| `verify-email-screen.tsx` | 4 | OTP input, submit, resend, error |
| `welcome-screen.tsx` | 3 | Language selection, auth method buttons |
| **Explore** | | |
| `explore-screen.tsx` | 6 | Categories grid, trending carousel, search bar, filters, error banner |
| `smart-search-bar.tsx` | 4 | Input, suggestions, recent searches, submit |
| `category-grid.tsx` | 3 | Grid render, click handler, empty state |
| `trending-carousel.tsx` | 4 | Books display, scroll, save toggle, book click |
| `hero-section.tsx` | 3 | Stats display, username, responsive |
| `advanced-filter-drawer.tsx` | 4 | Category filter, language filter, year range, reset, apply |
| `book-detail-container.tsx` | 5 | Loading skeleton, error state, book data render |
| `book-detail-screen.tsx` | 6 | Book info, download, save, share, similar books, related books |
| `book-detail-skeleton.tsx` | 2 | Render, animation |
| **Discover** | | |
| `discover-screen.tsx` | 6 | Loading spinner, error state, all sections render |
| `content-row.tsx` | 3 | Books horizontal scroll, title, empty |
| `personalized-row.tsx` | 3 | Based-on text, books, empty |
| `genre-mood-board.tsx` | 3 | Genres grid, click handler, empty |
| `author-spotlight.tsx` | 3 | Authors display, click, empty |
| `seasonal-section.tsx` | 3 | Seasonal content, books, empty |
| **Library** | | |
| `my-library-screen.tsx` | 6 | Tabs (all/saved/collections/downloads), empty states, book lists |
| `collection-detail-screen.tsx` | 4 | Collection info, book list, empty, remove book |
| **Reader** | | |
| (reader components) | 8 | Content display, bookmarks, notes, settings, themes, progress |
| **Profile** | | |
| `profile-screen.tsx` | 6 | User info, stats, activity timeline, settings button |
| `settings-screen.tsx` | 4 | Form fields, save, cancel |
| `sessions-screen.tsx` | 4 | Sessions list, revoke, revoke all, empty |
| `notifications-screen.tsx` | 4 | Notifications list, read, dismiss, empty |
| **Reviews** | | |
| `review-list.tsx` | 4 | Reviews display, distribution, empty |
| `review-form.tsx` | 4 | Star rating, text input, submit, validation |
| `review-card.tsx` | 3 | Rating, text, helpful button, date |
| **Requests** | | |
| `request-list.tsx` | 4 | Requests display, status badges, delete, empty |
| **Notifications** | | |
| `notification-card.tsx` | 3 | Read/unread, dismiss, click |
| `notification-badge.tsx` | 2 | Count display, zero state |
| **AI Chat** | | |
| `chat-screen.tsx` | 4 | Messages, input, send, history |
| **Admin** | | |
| `admin-container.tsx` | 6 | Stats cards, charts, users list, requests list, loading, error |
| **Shared** | | |
| `install-banner.tsx` | 3 | Display, dismiss, install trigger |
| `service-worker-register.tsx` | 2 | Registration, offline detection |
| `theme-toggle.tsx` | 2 | Toggle light/dark |
| **Subtotal** | **144** | |

#### 1.2.7 E2E Tests — Critical User Flows

Using Playwright, covering the most important end-to-end journeys:

| Flow | Tests | Description |
|------|-------|-------------|
| **Auth flow** | 3 | Register → verify → login → redirect to `/` |
| | | Login with invalid credentials → error shown |
| | | Login → refresh token → continue session |
| **Browse & Discover** | 3 | Homepage → browse categories → view book detail |
| | | Search → filter → view results → clear filters |
| | | Discover page → explore sections → open book |
| **Book interaction** | 3 | View book → download → save to library |
| | | View book → request similar book |
| | | Open reader → read content → add bookmark → add note |
| **Library management** | 2 | Save book → view library → create collection → add book |
| | | View reading history → resume reading |
| **Reviews** | 2 | View reviews → submit review → mark helpful |
| | | View reviews tab → view achievements tab |
| **Profile** | 2 | View profile → update settings → save |
| | | View sessions → revoke session |
| **Admin** | 2 | View dashboard → stats display |
| | | View requests → update status |
| **AI Chat** | 2 | Send message → receive streaming response |
| | | View chat history → clear history |
| **Requests** | 2 | Create request → verify in list → delete |
| **Error states** | 3 | Offline → see error states across pages |
| | | Invalid book ID → error UI |
| | | Unauthenticated → redirect to `/auth` |
| **PWA** | 2 | Service worker registration → offline fallback |
| | | Install banner display → dismiss |
| **Subtotal** | **29** | |

#### 1.2.8 Visual Regression Tests

Use Playwright's screenshot testing for critical pages:

| Page | Tests | Notes |
|------|-------|-------|
| `/` (home) | 2 | Light + dark theme |
| `/auth` | 2 | Light + dark |
| `/explore` | 2 | Light + dark |
| `/discover` | 2 | Light + dark |
| `/book/[id]` | 2 | Light + dark |
| `/profile` | 2 | Light + dark |
| `/library` | 2 | Light + dark |
| `/reviews` | 2 | Light + dark |
| `/reader` | 2 | Light + dark |
| `/admin` | 2 | Light + dark |
| `/bayan` | 2 | Light + dark |
| **Subtotal** | **22** | |

### 1.3 Backend Test Plan

The backend already has **137 contract tests** in `scripts/verify_contract.py`. These test that the API contract is fulfilled (status codes, response shapes, error formats). The following gaps remain:

#### 1.3.1 Backend Unit Tests (Python/pytest)

| Area | Tests | What to test |
|------|-------|-------------|
| Auth service | 20 | Registration, login, verification, token generation, token rotation, session management, OAuth validation |
| User service | 10 | Profile CRUD, stats computation, activity tracking |
| Books service | 15 | Search (text, category, pagination, sort), CRUD, download URL generation |
| Reader service | 10 | Content delivery, bookmarks CRUD, notes CRUD |
| Library service | 10 | Saved books, collections CRUD, recently viewed |
| Requests service | 8 | Request CRUD, ownership validation, status transitions |
| Reviews service | 8 | Reviews CRUD, helpful marking, distribution computation |
| Chat service | 8 | SSE streaming, history CRUD, LLM integration |
| Notifications service | 10 | Notification CRUD, preferences, push delivery |
| Admin service | 12 | Stats aggregation, user management, request management, audit log |
| Billing service | 10 | Tier selection, quota enforcement, plan limits |
| Session service | 6 | Session CRUD, revocation, audit |
| Roles service | 8 | Role assignment, permission checks, API key validation |
| **Subtotal** | **135** | |

#### 1.3.2 Backend Integration Tests

| Area | Tests | What to test |
|------|-------|-------------|
| Auth flow | 5 | Full register → verify → login → refresh → logout cycle |
| Search flow | 3 | Text search → category filter → sort → pagination |
| Library flow | 3 | Save → collection → recently viewed chain |
| Request flow | 2 | Create → admin approve → user notified |
| Admin flow | 3 | Stats aggregation across users/books/requests |
| Error cases | 10 | Duplicate registration, invalid tokens, expired tokens, permission denied, rate limiting, quota exceeded |
| **Subtotal** | **26** | |

#### 1.3.3 Backend Security Tests

| Area | Tests | What to test |
|------|-------|-------------|
| Authentication bypass | 5 | No token, expired token, malformed token, wrong signature |
| Authorization (IDOR) | 8 | User A cannot access User B's data across all endpoints |
| Admin escalation | 4 | Non-admin cannot access admin endpoints, different admin levels |
| Rate limiting | 3 | Login rate limit, API rate limit, burst handling |
| Validation bypass | 5 | XSS injection, SQL injection, path traversal, oversized payloads |
| **Subtotal** | **25** | |

### 1.4 Total Test Count Summary

| Category | Frontend | Backend | Total |
|----------|----------|---------|-------|
| Setup & infrastructure | 11 hr | 8 hr | 19 hr |
| Unit — API modules | 103 | — | 103 |
| Unit — Stores | 88 | — | 88 |
| Unit — Hooks | 97 | — | 97 |
| Unit — Services | — | 135 | 135 |
| Component — UI | 44 | — | 44 |
| Component — Feature | 144 | — | 144 |
| Integration | — | 26 | 26 |
| E2E (Playwright) | 29 | — | 29 |
| Visual Regression | 22 | — | 22 |
| Security | — | 25 | 25 |
| **Total tests** | **527** | **186** | **713** |
| **Est. implementation hours** | **220 hr** | **120 hr** | **340 hr** |

### 1.5 Coverage Target

| Metric | Target | Measurement |
|--------|--------|-------------|
| Lines (frontend) | ≥80% | Vitest + v8 coverage |
| Lines (backend) | ≥85% | pytest-cov |
| Branches (frontend) | ≥75% | Vitest branch coverage |
| E2E critical flows | 100% | All 16 flows pass |
| API contract tests | 100% | 137/137 existing + new publishing/book upload endpoints |

---

## 2. Manual Publishing System

### 2.1 Overview

A CMS-style publishing workflow allowing administrators and authorized publishers to manually add, edit, and manage books in the library — enabling rapid catalog growth without developer intervention.

### 2.2 Backend

#### 2.2.1 Data Model — Book Publishing

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `id` | UUID | Auto | |
| `title` | string | Yes | |
| `author` | string | Yes | |
| `description` | text | Yes | Full book description/synopsis |
| `category_id` | UUID | Yes | FK to categories |
| `tags` | string[] | No | |
| `isbn` | string | No | For dedup cross-reference |
| `publisher` | string | No | |
| `pub_year` | integer | No | |
| `language` | string | Yes | Default: "ar" |
| `page_count` | integer | No | |
| `cover_url` | string | No | Uploaded cover image URL |
| `file_url` | string | Conditional | Required if file uploaded |
| `file_size_mb` | float | No | |
| `file_format` | string | No | "pdf", "epub", "mobi" |
| `status` | enum | Yes | `draft` → `review` → `published` / `rejected` |
| `created_by` | UUID | Yes | FK to users (publisher/admin) |
| `reviewed_by` | UUID | No | FK to users (admin reviewer) |
| `review_notes` | text | No | Rejection reason or edit notes |
| `created_at` | datetime | Auto | |
| `updated_at` | datetime | Auto | |
| `published_at` | datetime | No | Set when status→published |
| `version` | integer | Auto | Optimistic locking for concurrent edits |

#### 2.2.2 New API Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| **Publisher Endpoints** | | | |
| `POST` | `/api/v1/publishing/books` | JWT (publisher/admin) | Create a new book record (draft) |
| `GET` | `/api/v1/publishing/books` | JWT (publisher/admin) | List publisher's books with filters (status, page, search) |
| `GET` | `/api/v1/publishing/books/{id}` | JWT (publisher/admin) | Get a single publishing record with full metadata |
| `PUT` | `/api/v1/publishing/books/{id}` | JWT (publisher/admin) | Update book metadata (only if draft/review) |
| `DELETE` | `/api/v1/publishing/books/{id}` | JWT (publisher/admin) | Soft-delete a draft |
| `POST` | `/api/v1/publishing/books/{id}/submit` | JWT (publisher) | Submit draft for review (draft→review) |
| `POST` | `/api/v1/publishing/books/{id}/cover` | JWT (publisher/admin) | Upload cover image (multipart) |
| `POST` | `/api/v1/publishing/books/{id}/file` | JWT (publisher/admin) | Upload book file (multipart, chunked) |
| `GET` | `/api/v1/publishing/books/{id}/preview` | JWT (publisher/admin) | Preview book as it will appear to readers |
| **Reviewer Endpoints** | | | |
| `GET` | `/api/v1/publishing/reviews` | JWT (admin) | List all books pending review |
| `POST` | `/api/v1/publishing/reviews/{id}/approve` | JWT (admin) | Approve and publish |
| `POST` | `/api/v1/publishing/reviews/{id}/reject` | JWT (admin) | Reject with notes |
| `POST` | `/api/v1/publishing/reviews/{id}/request-changes` | JWT (admin) | Send back to publisher with edit notes |
| **Analytics** | | | |
| `GET` | `/api/v1/publishing/stats` | JWT (admin) | Publishing pipeline stats (drafts, pending review, published today, etc.) |

#### 2.2.3 Publishing Workflow State Machine

```
                  ┌─────────┐
                  │  DRAFT  │
                  └────┬────┘
                       │ submit
                       ▼
                  ┌──────────┐
             ┌────│  REVIEW  │────┐
             │    └──────────┘    │
             │ request_changes    │ approve
             ▼                    ▼
     ┌──────────────┐     ┌───────────┐
     │ DRAFT (edit) │     │ PUBLISHED │
     └──────────────┘     └───────────┘
                                  │ reject
                                  ▼
                            ┌──────────┐
                            │ REJECTED │
                            └──────────┘
```

#### 2.2.4 File Upload Service

| Component | Details |
|-----------|---------|
| Storage backend | Local filesystem (dev) → Cloud storage (production: S3-compatible, e.g., DigitalOcean Spaces) |
| Chunked upload | Support for large files (100MB+ ebooks with embedded fonts/images) |
| Format validation | Accept: `application/pdf`, `application/epub+zip`, `application/x-mobipocket-ebook` |
| Cover image | Accept: `image/jpeg`, `image/png`, `image/webp`; max 5MB; auto-resize to 600×900px |
| Security | File type verification (magic bytes, not just extension), malware scanning (ClamAV), file size limits |
| Processing queue | Async: metadata extraction (epub→title/author, PDF→metadata), format conversion, thumbnail generation |

#### 2.2.5 Metadata Extraction

When a book file is uploaded, automatically extract:

| Format | Extracted Metadata |
|--------|-------------------|
| ePub | Title, author, publisher, description, ISBN, language, cover image, page count |
| PDF | Title, author, subject, page count, embedded fonts |
| MOBI | Title, author, publisher, ISBN |

Uses existing libraries: `python-epub`/`ebooklib`, `PyPDF2`/`pypdf`, `mobi-python`/`mobipocket`.

### 2.3 Frontend

#### 2.3.1 Publishing Dashboard Page

**Route:** `/admin/publishing`

**Components to create:**

| Component | Purpose |
|-----------|---------|
| `PublishingDashboard` | Main layout with stats bar + tabs (My Books, Pending Review, Published) |
| `PublisherStatsBar` | Cards: Drafts, In Review, Published Today, Total Published |
| `PublishingTable` | Filterable, sortable table of publishing records |
| `PublishingFilters` | Status filter, date range, search by title/author |

**Wireframe (text):**
```
┌─────────────────────────────────────────────────────────┐
│  [Publishing Dashboard]          [New Book] [+ Add]     │
├─────────────────────────────────────────────────────────┤
│  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐                   │
│  │Drafts│ │Review│ │Published│ │Total │                   │
│  │  12  │ │   5  │ │   234  │ │ 251  │                   │
│  └──────┘ └──────┘ └──────┘ └──────┘                   │
├─────────────────────────────────────────────────────────┤
│  [My Books] [Pending Review] [Published] [Rejected]     │
├─────────────────────────────────────────────────────────┤
│  Search: [____________] Status: [All ▾] Sort: [New ▾]  │
├─────────────────────────────────────────────────────────┤
│  ┌──────────────────────────────────────────────────┐   │
│  │ Title         │ Author   │ Status   │ Submitted │   │
│  ├──────────────────────────────────────────────────┤   │
│  │ رواية الأندلس │ خالد ... │ Draft    │ 2026-07-01│   │
│  │                  [Edit] [Submit] [Delete]        │   │
│  ├──────────────────────────────────────────────────┤   │
│  │ ...                                              │   │
│  └──────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
```

#### 2.3.2 Book Editor Page

**Route:** `/admin/publishing/[id]/edit` (or `/admin/publishing/new`)

**Form Sections:**

| Section | Fields | Input Type |
|---------|--------|------------|
| **Basic Info** | Title, Author, Description | Text, Text, Textarea (rich) |
| **Classification** | Category, Tags, Language | Select (tree), Tag input, Select |
| **Publication** | Publisher, Year, ISBN, Page Count | Text, Number, Text, Number |
| **Media** | Cover image, Book file | File upload with preview (drag & drop) |
| **Metadata (auto)** | Extracted metadata preview | Read-only after upload |
| **Publishing** | Status, Submit button, Save Draft | Controls |

#### 2.3.3 Review Queue Page

**Route:** `/admin/publishing/reviews`

| Component | Purpose |
|-----------|---------|
| `ReviewQueue` | List of books awaiting review |
| `ReviewCard` | Expanded card with book info, cover, metadata, file preview |
| `ReviewActions` | Approve / Request Changes / Reject with notes textarea |
| `DiffView` | Show what changed since last review cycle |

#### 2.3.4 Store, Hook, API Module

| Layer | File | Purpose |
|-------|------|---------|
| API | `lib/api/publishing.ts` | All publishing API calls |
| Types | `lib/types/publishing.ts` | PublishingRecord, PublishingForm, PublishingStatus enum |
| Store | `lib/stores/publishing-store.ts` | Zustand store for publishing state |
| Hook | `lib/hooks/use-publishing.ts` | Hook with CRUD, form state, validation |

#### 2.3.5 Validation Rules

| Field | Rule | Message |
|-------|------|---------|
| title | Required, 1–500 chars | "العنوان مطلوب" |
| author | Required, 1–300 chars | "المؤلف مطلوب" |
| description | Required, 10–5000 chars | "الوصف مطلوب (10 أحرف على الأقل)" |
| category_id | Required, valid UUID | "التصنيف مطلوب" |
| cover | Required, max 5MB, image/* | "صورة الغلاف مطلوبة (بحد أقصى 5 ميجابايت)" |
| file | Required for publish, max 200MB | "ملف الكتاب مطلوب للنشر" |
| isbn | Optional, 10 or 13 digits | "رقم ISBN غير صالح" |
| language | Required | "اللغة مطلوبة" |

### 2.4 Effort Summary

| Layer | Hours |
|-------|-------|
| Backend — Data model + migrations | 12 |
| Backend — API endpoints (13) | 40 |
| Backend — File upload service | 16 |
| Backend — Metadata extraction | 12 |
| Backend — Publishing workflow (state machine) | 8 |
| Backend — Authorization (publisher vs admin) | 6 |
| Backend — Tests | 30 |
| Frontend — API module + types + store + hook | 12 |
| Frontend — Publishing dashboard | 16 |
| Frontend — Book editor form | 24 |
| Frontend — Review queue | 16 |
| Frontend — File upload components (drag & drop) | 12 |
| Frontend — Validation + error states | 8 |
| Frontend — Tests | 24 |
| **Total** | **236** |

---

## 3. Error Monitoring

### 3.1 Overview

Implement real-time error tracking and alerting for both frontend and backend. The current system catches errors locally but has no visibility into production failures.

### 3.2 Frontend — Sentry Integration

#### 3.2.1 Setup

| Task | Details | Effort |
|------|---------|--------|
| Install `@sentry/nextjs` | Latest version with Next.js 16 support | 1 hr |
| Configure `sentry.client.config.ts` | DSN, environment, release tracking, sample rate | 2 hr |
| Configure `sentry.server.config.ts` | For server-side errors in API routes | 1 hr |
| Configure `next.config.mjs` | Wrap with `withSentryConfig` | 1 hr |
| Create `sentry.edge.config.ts` | For edge runtime errors | 1 hr |

#### 3.2.2 Error Capture Points

| Location | What to capture | Level |
|----------|----------------|-------|
| `lib/api/client.ts` | All API errors (HTTP 4xx/5xx, network failures, timeout) — ***already caught and mapped, add Sentry reporting here*** | Error |
| Axios response interceptor | Unexpected response shapes | Warning |
| `lib/api/client.ts` — refresh flow | Token refresh failures | Error |
| React Error Boundary | Unhandled component errors | Fatal |
| `lib/hooks/*.ts` — catch blocks | API call failures (already handled, add Sentry.captureException) | Error |
| `app/layout.tsx` | Global unhandled rejections | Fatal |
| PWA service worker | SW registration failure, cache errors | Warning |
| IndexedDB | Database open/transaction errors | Warning |
| Performance | Core Web Vitals (LCP, CLS, INP) | Info |

#### 3.2.3 Integration with Existing Error Handling

The current pattern in hooks is:
```typescript
catch (e) {
  store.setError('فشل في تحميل البيانات')
}
```

Updated pattern:
```typescript
catch (e) {
  store.setError('فشل في تحميل البيانات')
  Sentry.captureException(e, {
    tags: { hook: 'use-books', action: 'fetchCategories' },
    contexts: { api: { endpoint: '/categories', method: 'GET' } }
  })
}
```

A utility wrapper can simplify this:
```typescript
// lib/monitoring.ts
import * as Sentry from '@sentry/nextjs'

export function captureApiError(error: unknown, context: {
  hook: string
  action: string
  endpoint?: string
  method?: string
  userId?: string
}) {
  Sentry.captureException(error, {
    tags: { hook: context.hook, action: context.action },
    contexts: { api: { endpoint: context.endpoint, method: context.method } },
    user: context.userId ? { id: context.userId } : undefined,
  })
}
```

#### 3.2.4 Error Boundary Component

```typescript
// components/error-boundary.tsx
'use client'
import { Component, type ReactNode } from 'react'
import * as Sentry from '@sentry/nextjs'
import { ErrorState } from '@/components/error-state'

interface Props { children: ReactNode; fallback?: ReactNode }
interface State { hasError: boolean }

export class ErrorBoundary extends Component<Props, State> {
  state = { hasError: false }

  static getDerivedStateFromError() { return { hasError: true } }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    Sentry.captureException(error, { contexts: { react: { componentStack: info.componentStack } } })
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback || <ErrorState title="حدث خطأ غير متوقع" onRetry={() => this.setState({ hasError: false })} />
    }
    return this.props.children
  }
}
```

#### 3.2.5 Performance Monitoring

| Metric | How to capture |
|--------|---------------|
| LCP (Largest Contentful Paint) | Sentry Performance — automatic with `@sentry/nextjs` |
| CLS (Cumulative Layout Shift) | Sentry Performance — automatic |
| INP (Interaction to Next Paint) | Sentry Performance — automatic |
| API call duration | Custom — instrument Axios request/response interceptors |
| Page load time | Sentry tracing — automatic with `browserTracingIntegration` |
| Navigation timing | Sentry tracing — automatic |

### 3.3 Backend — Sentry + Logging

#### 3.3.1 Sentry Setup

| Task | Details | Effort |
|------|---------|--------|
| Install `sentry-sdk` | `pip install sentry-sdk[fastapi]` | 1 hr |
| Configure in `main.py` | `Sentry.init(dsn=..., traces_sample_rate=0.2)` | 2 hr |
| Add FastAPI middleware | `SentryAsgiMiddleware` for automatic request tracing | 1 hr |

#### 3.3.2 Structured Logging

| Task | Details | Effort |
|------|---------|--------|
| Install `structlog` | Python structured logging library | 1 hr |
| Configure log format | JSON output for production, colored for dev | 2 hr |
| Add request context | request_id, user_id, ip, endpoint in every log line | 4 hr |
| Log levels | ERROR for failures, WARNING for rate limits/validation, INFO for auth events | 2 hr |

#### 3.3.3 Health Check Enhancement

The existing `/health`, `/health/ready`, `/health/deep` endpoints should be enhanced with:

| Check | What it verifies |
|-------|-----------------|
| Database connectivity | Actual DB query (SELECT 1) |
| Storage connectivity | Check cloud storage bucket is accessible |
| LLM API (for chat) | Ping AI model endpoint |
| Queue system | Check processing queue is responsive |
| Disk space | Available space for uploads |

#### 3.3.4 Alerting

| Event | Channel | Threshold |
|-------|---------|-----------|
| 5xx errors > 1% of requests | Slack + Email | 5-minute window |
| Auth failures spike | Slack | > 10 failures/min |
| Rate limit hits > threshold | Slack | > 100/min |
| Upload failures | Slack | Any failure |
| Database connection loss | PagerDuty/Slack | Immediate |
| Disk space < 10% | Slack | Check every hour |

### 3.4 Effort Summary

| Layer | Hours |
|-------|-------|
| Frontend — Sentry client setup | 8 |
| Frontend — Error capture in all hooks + API client | 16 |
| Frontend — Error Boundary component | 4 |
| Frontend — Performance monitoring setup | 4 |
| Backend — Sentry SDK setup | 4 |
| Backend — Structured logging | 8 |
| Backend — Health check enhancement | 6 |
| Backend — Alerting configuration | 4 |
| **Total** | **54** |

---

## 4. User Behavior Analytics

### 4.1 Overview

Implement product analytics to understand how users interact with the platform. Chose **PostHog** (self-hostable, privacy-compliant, no data leaving EU option) over Mixpanel/Amplitude for cost and data sovereignty.

### 4.2 Frontend — PostHog Integration

#### 4.2.1 Setup

| Task | Details | Effort |
|------|---------|--------|
| Install `posthog-js` + `posthog-node` | NPM packages | 1 hr |
| Configure PostHog client | `lib/analytics/posthog.ts` — init with API key, autocapture, session recording | 2 hr |
| Create Provider component | `components/posthog-provider.tsx` — integrates with Next.js App Router | 2 hr |
| Add to layout | Wrap root layout with PostHogProvider | 1 hr |
| Configure feature flags | PostHog can serve feature flags — integrate with existing `feature-flags.ts` | 4 hr |

#### 4.2.2 Custom Events to Track

| Event Category | Event Name | Properties | Purpose |
|----------------|-----------|------------|---------|
| **User** | `$identify` | user_id, tenant_id, role, signup_date | Automatic via PostHog |
| **Auth** | `user_registered` | auth_method (email/google/telegram) | Conversion funnel |
| | `user_logged_in` | auth_method | Retention analysis |
| | `user_verified_email` | — | Verification funnel |
| | `user_logged_out` | — | Session analytics |
| **Search** | `search_performed` | query, result_count, has_filters | Search effectiveness |
| | `filter_applied` | filter_type (category, language, year), values | Filter usage |
| | `search_result_clicked` | position, book_id, query | Search relevance |
| **Browse** | `page_viewed` | page (home, explore, discover, library, etc.) | Content engagement |
| | `category_clicked` | category_id, category_name | Category popularity |
| | `trending_clicked` | book_id, position | Trending effectiveness |
| **Books** | `book_viewed` | book_id, title, category, author | Popular content |
| | `book_downloaded` | book_id, format (pdf/epub) | Content value |
| | `book_saved` | book_id, source (detail/library/search) | Wishlist analysis |
| | `book_unsaved` | book_id | |
| | `book_read` | book_id, pages_read, duration | Reading engagement |
| | `book_requested` | book_id (optional), title, author | Demand signals |
| **Reader** | `reader_opened` | book_id, format | Reader adoption |
| | `bookmark_added` | book_id, page | Deep engagement |
| | `note_added` | book_id, note_length | Deep engagement |
| | `reader_closed` | book_id, pages_read, duration | Session length |
| **Reviews** | `review_submitted` | book_id, rating, has_text | Community health |
| | `review_helpful_marked` | review_id | Review quality |
| | `review_deleted` | book_id | |
| **AI Chat** | `chat_message_sent` | message_length, has_voice | AI adoption |
| | `chat_session_started` | — | |
| | `chat_session_ended` | message_count, duration | |
| **Library** | `collection_created` | collection_name | Organization |
| | `collection_book_added` | collection_id, book_id | |
| **Publishing** | `publishing_draft_created` | — | Publisher engagement |
| | `publishing_submitted` | — | |
| | `publishing_published` | book_id (admin side) | Pipeline velocity |
| **Upload** | `book_uploaded` | format, file_size, had_duplicate | Upload adoption |
| | `book_scan_attempted` | method (image/barcode/manual), success | Scan feature usage |
| | `book_scan_succeeded` | method, matched_book_id | |
| **Error** | `error_displayed` | error_code, page, component | Error frequency |
| | `error_retry_clicked` | error_code, page | Error recovery |

**Total custom events: ~40**

#### 4.2.3 Event Tracking Implementation

Create a typed event tracker:

```typescript
// lib/analytics/events.ts

export type EventPayloads = {
  search_performed: { query: string; result_count: number; has_filters: boolean }
  book_viewed: { book_id: string; title: string; category: string; author: string }
  book_downloaded: { book_id: string; format: 'pdf' | 'epub' }
  review_submitted: { book_id: string; rating: number; has_text: boolean }
  chat_message_sent: { message_length: number; has_voice: boolean }
  error_displayed: { error_code: string; page: string; component: string }
  // ... all 40 events typed
}

export function track<T extends keyof EventPayloads>(
  event: T,
  properties: EventPayloads[T]
) {
  if (typeof window === 'undefined') return
  const posthog = (window as any).posthog
  if (posthog) posthog.capture(event, properties)
}
```

#### 4.2.4 Session Recording

PostHog session recordings capture:
- User mouse movements, clicks, scrolls
- Page navigation paths
- Form interactions (field focus, typing, submission)
- Error states encountered

Configure with sampling: 10% of sessions for performance.

#### 4.2.5 Dashboards to Build

| Dashboard | Purpose | Key Metrics |
|-----------|---------|-------------|
| **Acquisition** | How users find and join | Signups/day, auth method breakdown, verification rate |
| **Engagement** | How users interact | DAU/WAU/MAU, sessions/user, pages/session, time-on-site |
| **Content** | What books are popular | Top viewed, top downloaded, top saved, category breakdown |
| **Retention** | Do users come back | Day-1/7/30 retention, cohort analysis |
| **Publishing** | How fast content is added | Drafts created, submitted, published, time-to-publish |
| **AI Chat** | AI feature adoption | Chat users, messages/user, session duration |
| **Search** | Search effectiveness | Search rate, zero-result rate, click-through rate |
| **Funnel** | Conversion funnels | Registration → Verification → Login → First Book View → First Save |

### 4.3 Backend — Analytics Data

#### 4.3.1 Server-side Event Tracking

| Event | Why server-side? |
|-------|-----------------|
| `file_downloaded` | Track actual downloads (not just button clicks) |
| `content_read` | Track pages read per session (from reader API) |
| `search_quality` | Track search result quality (clicks/impression ratio) |
| `upload_processed` | Track file processing pipeline |
| `duplicate_detected` | Track duplicate detection effectiveness |
| `quota_exceeded` | Track billing enforcement |
| `rate_limited` | Track abuse patterns |

#### 4.3.2 Analytics API Endpoint

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `POST` | `/api/v1/analytics/events` | JWT | Server-side event ingestion (batched) |
| `GET` | `/api/v1/analytics/dashboard/summary` | Admin | Dashboard aggregation (DAU, signups, etc.) |

### 4.4 Effort Summary

| Layer | Hours |
|-------|-------|
| Frontend — PostHog setup + provider | 6 |
| Frontend — Event tracker utility + typed events | 8 |
| Frontend — Instrument all hooks/pages with events | 40 |
| Frontend — Session recording config | 2 |
| Frontend — Feature flag integration | 4 |
| Backend — Server-side event ingestion endpoint | 6 |
| Backend — Background event processing pipeline | 12 |
| **Total** | **78** |

---

## 5. Book Scanning & Identification from Images

### 5.1 Overview

Enable users to identify books by taking a photo of the cover, barcode (ISBN), or text page. The system extracts metadata and looks up book details from internal database and external APIs.

### 5.2 Backend

#### 5.2.1 Image Processing Pipeline

```
User Image ──► Preprocessing ──► Parallel Analysis ──► Metadata Fusion ──► Response
                    │                    │
                    ▼                    ▼
           Enhancement         ┌──────────────────┐
           (rotation,          │ Barcode Detection │──► ISBN
            crop, contrast)    │ (ZBar)            │
                               ├──────────────────┤
                               │ Cover Matching    │──► Book ID
                               │ (CLIP/DINOv2)     │
                               ├──────────────────┤
                               │ OCR               │──► Title + Author
                               │ (Tesseract /      │    (text search)
                               │  Google Vision)   │
                               └──────────────────┘
```

#### 5.2.2 New API Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `POST` | `/api/v1/scan/identify` | JWT | Upload image, return identified book metadata |
| `POST` | `/api/v1/scan/barcode` | JWT | Dedicated barcode/ISBN scan endpoint (accepts image or raw ISBN string) |
| `GET` | `/api/v1/scan/lookup/{isbn}` | JWT | Lookup book by ISBN from external sources |

#### 5.2.3 Barcode/ISBN Detection

| Component | Library | Purpose |
|-----------|---------|---------|
| Barcode detection | `pyzbar` / `zbar` | Detect and decode 1D barcodes (ISBN-10, ISBN-13, EAN) |
| QR code detection | `pyzbar` | For any QR codes on book covers |
| Image preprocessing | `opencv-python` (cv2) | Rotation correction, contrast enhancement, perspective transform |

Implementation:
```python
from pyzbar.pyzbar import decode as decode_barcode
from PIL import Image

def extract_barcode(image_bytes: bytes) -> list[str]:
    img = Image.open(BytesIO(image_bytes))
    barcodes = decode_barcode(img)
    return [b.data.decode('utf-8') for b in barcodes]  # e.g., ["9789953265032"]
```

#### 5.2.4 OCR for Text Recognition

| Component | Library | Purpose |
|-----------|---------|---------|
| Arabic OCR | `tesseract` with Arabic language pack (`ara`) | Extract Arabic text from book covers |
| Enhanced OCR | Google Cloud Vision API (optional, paid) | Higher accuracy for Arabic script |

Implementation:
```python
import pytesseract
from PIL import Image

def extract_text(image_bytes: bytes) -> str:
    img = Image.open(BytesIO(image_bytes))
    # Arabic + English for bilingual covers
    text = pytesseract.image_to_string(img, lang='ara+eng')
    return text.strip()
```

#### 5.2.5 Cover Image Matching (Vector Search)

Match uploaded cover against known book covers using embeddings:

| Component | Approach | Details |
|-----------|----------|---------|
| Embedding model | CLIP (Contrastive Language-Image Pre-training) or DINOv2 | Generate 512-dim vector for each cover |
| Storage | Vector database (pgvector in PostgreSQL, or Qdrant) | Store + search embeddings |
| Similarity | Cosine similarity | Threshold: 0.85+ for match |

Implementation flow:
1. When a book is published (via publishing system), generate + store cover embedding
2. On scan request, generate embedding of uploaded image
3. Search nearest neighbors in vector DB
4. Return top match if similarity > threshold

#### 5.2.6 External Metadata Lookup

| Source | API | Data Retrieved |
|--------|-----|---------------|
| Open Library | `https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}` | Title, author, publisher, year, cover URL, page count |
| Google Books API | `https://www.googleapis.com/books/v1/volumes?q=isbn:{isbn}` | Full metadata, description, categories, cover |
| Internal DB | Search by ISBN, title+author fuzzy | Existing catalog match |

#### 5.2.7 Metadata Fusion Algorithm

```python
async def identify_book(image_bytes: bytes) -> ScanResult:
    # Phase 1: Extract identifiers
    barcodes = extract_barcode(image_bytes)
    text = extract_text(image_bytes)

    # Phase 2: Search internal DB
    if barcodes:
        for isbn in barcodes:
            book = await search_by_isbn(isbn)
            if book:
                return ScanResult(book=book, method='isbn', confidence=0.99)

    # Phase 3: Cover matching
    cover_match = await match_cover(image_bytes)
    if cover_match and cover_match.confidence > 0.85:
        return ScanResult(book=cover_match.book, method='cover', confidence=cover_match.confidence)

    # Phase 4: External lookup (by ISBN from barcode)
    if barcodes:
        for isbn in barcodes:
            external = await lookup_external(isbn)
            if external:
                return ScanResult(book=external, method='external', confidence=0.8)

    # Phase 5: Text-based search
    if text:
        title_author = parse_title_author_from_ocr(text)
        candidates = await search_books(title_author)
        if candidates:
            return ScanResult(book=candidates[0], method='ocr', confidence=0.5)

    # Phase 6: No match
    return ScanResult(book=None, method=None, confidence=0, suggestions=title_author)
```

### 5.3 Frontend

#### 5.3.1 Camera Integration

| Component | Purpose |
|-----------|---------|
| `BookScanner` | Main scan page — camera viewfinder or image upload |
| `CameraViewfinder` | Live camera feed with overlay (for ISBN framing) |
| `ImageCropper` | Manual crop/adjust after capture |
| `ScanResultCard` | Display identified book with metadata + "Add to Library" |

#### 5.3.2 Scan Page

**Route:** `/scan`

| UI Element | Behavior |
|------------|----------|
| Camera toggle | Switch between front/back camera |
| Upload fallback | "Upload from gallery" button |
| Manual entry | "Enter ISBN manually" text field |
| Viewport guide | Frame overlay showing where to position barcode |
| Auto-capture | Detect barcode in viewport → auto-capture |
| Scanning animation | Progress indicator during processing |
| Result display | Book cover, title, author, ISBN, publisher, year |
| Actions | "View Book", "Add to Library", "Search Again", "Manual Edit" |
| Confidence indicator | "High confidence match" (green) / "Possible match" (yellow) / "No match" (red) |

#### 5.3.3 Barcode Scanner Component

Uses the `html5-qrcode` or `@ericblade/quagga2` library for client-side barcode detection:

```typescript
// components/scan/barcode-scanner.tsx
'use client'

import { useEffect, useRef, useState } from 'react'
import Quagga from '@ericblade/quagga2'

export function BarcodeScanner({ onDetected }: { onDetected: (isbn: string) => void }) {
  const videoRef = useRef<HTMLDivElement>(null)
  const [scanning, setScanning] = useState(true)

  useEffect(() => {
    if (!videoRef.current) return
    Quagga.init({
      inputStream: { name: 'Live', type: 'LiveStream', target: videoRef.current },
      decoder: { readers: ['ean_reader', 'ean_13_reader', 'ean_8_reader', 'upc_reader'] },
    }, (err) => {
      if (!err) Quagga.start()
    })
    Quagga.onDetected((data) => {
      if (data.codeResult.code) {
        onDetected(data.codeResult.code)
        setScanning(false)
        Quagga.stop()
      }
    })
    return () => { Quagga.stop() }
  }, [onDetected])

  return (
    <div className="relative">
      <div ref={videoRef} className="aspect-[4/3] overflow-hidden rounded-2xl bg-black" />
      {!scanning && <div className="absolute inset-0 flex items-center justify-center bg-black/50 rounded-2xl"><Loader2 className="h-8 w-8 animate-spin text-white" /></div>}
    </div>
  )
}
```

#### 5.3.4 Store, Hook, API Module

| Layer | File | Purpose |
|-------|------|---------|
| API | `lib/api/scan.ts` | Scan API calls (identify, barcode, lookup) |
| Types | `lib/types/scan.ts` | ScanResult, ScanMethod, ScanStatus |
| Store | `lib/stores/scan-store.ts` | Zustand store for scan state |
| Hook | `lib/hooks/use-scan.ts` | Hook with scan flow, retry, history |

### 5.4 Effort Summary

| Layer | Hours |
|-------|-------|
| Backend — Barcode detection (ZBar) | 8 |
| Backend — OCR pipeline (Tesseract) | 12 |
| Backend — Cover matching / vector search | 20 |
| Backend — External lookup integration (Open Library, Google Books) | 12 |
| Backend — Metadata fusion engine | 8 |
| Backend — Scan API endpoints (3) | 10 |
| Backend — Tests | 20 |
| Frontend — Camera + barcode scanner component | 16 |
| Frontend — Scan page UI | 12 |
| Frontend — Result display + actions | 8 |
| Frontend — API module + store + hook | 8 |
| Frontend — Tests | 12 |
| **Total** | **146** |

---

## 6. User-Uploaded Books with Duplicate Detection

### 6.1 Overview

Allow authenticated users to upload book files (PDF, ePub) with metadata to grow the library. The system detects duplicates (exact match via file hash, near match via ISBN/title+author) and routes new books through a moderation workflow.

### 6.2 Backend

#### 6.2.1 Data Model — User Uploads

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `id` | UUID | Auto | |
| `user_id` | UUID | Yes | FK to users (uploader) |
| `title` | string | Yes | User-provided or extracted |
| `author` | string | Yes | User-provided or extracted |
| `description` | text | No | |
| `isbn` | string | No | |
| `language` | string | No | Default: "ar" |
| `file_hash` | string | Yes | SHA-256 of uploaded file |
| `file_format` | string | Yes | "pdf" or "epub" |
| `file_size` | bigint | Yes | Bytes |
| `file_path` | string | Yes | Storage path |
| `cover_path` | string | No | Extracted cover image path |
| `duplicate_status` | enum | Yes | `none` / `exact` / `near` / `potential` |
| `duplicate_of_id` | UUID | No | FK to existing book if duplicate found |
| `duplicate_confidence` | float | No | 0.0–1.0 |
| `status` | enum | Yes | `pending` → `approved` → `published` / `rejected` |
| `reviewed_by` | UUID | No | Admin who reviewed |
| `review_notes` | text | No | |
| `extracted_metadata` | jsonb | No | Full metadata extracted from file |
| `created_at` | datetime | Auto | |
| `updated_at` | datetime | Auto | |
| `reviewed_at` | datetime | No | |

#### 6.2.2 Duplicate Detection Pipeline

```python
async def detect_duplicate(upload: BookUpload) -> DuplicateResult:
    # Level 1: Exact file match
    existing = await BookFile.find_by_hash(upload.file_hash)
    if existing:
        return DuplicateResult(level='exact', existing_book=existing.book, confidence=1.0)

    # Level 2: ISBN match
    if upload.isbn:
        existing = await Book.find_by_isbn(upload.isbn)
        if existing:
            return DuplicateResult(level='near', existing_book=existing, confidence=0.95)

    # Level 3: Title + Author fuzzy match
    candidates = await Book.search(
        title=upload.title,
        author=upload.author,
        threshold=0.8  # trigram similarity
    )
    if candidates:
        return DuplicateResult(level='potential', existing_book=candidates[0], confidence=0.7)

    # Level 4: Title-only fuzzy (same book, different author spelling)
    if upload.title:
        candidates = await Book.search_by_title(upload.title, threshold=0.85)
        if candidates:
            return DuplicateResult(level='potential', existing_book=candidates[0], confidence=0.5)

    return DuplicateResult(level='none', existing_book=None, confidence=0)
```

#### 6.2.3 Duplicate Resolution

| Duplicate Level | Action |
|----------------|--------|
| `exact` (same file) | Auto-reject upload with message "هذا الكتاب موجود بالفعل في المكتبة" |
| `near` (same ISBN) | Auto-reject with message "يوجد كتاب بنفس الرقم التسلسلي ISBN" + link to existing |
| `potential` (similar title/author) | Flag for review; show uploader the existing book and ask "هل هذا الكتاب مكرر؟" |
| `none` | Queue for admin review |

#### 6.2.4 New API Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `POST` | `/api/v1/uploads/books` | JWT | Initiate a book upload (returns upload_id + presigned URL) |
| `POST` | `/api/v1/uploads/books/{id}/file` | JWT | Upload book file (multipart, chunked) |
| `POST` | `/api/v1/uploads/books/{id}/cover` | JWT | Upload cover image |
| `PUT` | `/api/v1/uploads/books/{id}/metadata` | JWT | Update metadata after initial upload |
| `POST` | `/api/v1/uploads/books/{id}/submit` | JWT | Submit for review (triggers duplicate check) |
| `POST` | `/api/v1/uploads/books/{id}/confirm-duplicate` | JWT | User confirms their upload is a duplicate |
| `GET` | `/api/v1/uploads/books/my` | JWT | List user's uploads |
| `GET` | `/api/v1/uploads/books/{id}` | JWT | Get upload status/details |
| `DELETE` | `/api/v1/uploads/books/{id}` | JWT | Delete own pending upload |
| **Admin endpoints** | | | |
| `GET` | `/api/v1/uploads/reviews` | Admin | List pending uploads for review |
| `POST` | `/api/v1/uploads/reviews/{id}/approve` | Admin | Approve upload (publishes as new book) |
| `POST` | `/api/v1/uploads/reviews/{id}/reject` | Admin | Reject upload with notes |
| `PUT` | `/api/v1/uploads/reviews/{id}/metadata` | Admin | Edit metadata before approving |

#### 6.2.5 File Processing Pipeline

```
Upload Complete ──► File Validation ──► Metadata Extraction ──► Duplicate Check ──► Notify
     │                    │                    │                       │
     ▼                    ▼                    ▼                       ▼
  presigned URL       Format check         Extract: title,        Check hash,
  or multipart        Virus scan           author, cover,         ISBN, title/
                      Integrity check      ISBN, pages,           author fuzzy
                                           language
```

| Step | Details |
|------|---------|
| File validation | Check mime type, magic bytes, file size (max 200MB) |
| Virus scan | ClamAV integration (if available) or at minimum file extension + magic byte check |
| Metadata extraction | Same as publishing system (Section 2.2.5) |
| Duplicate check | Pipeline described in Section 6.2.2 |
| Notification | Notify user of result; notify admin of new pending review |

#### 6.2.6 Storage & Quota

| User Tier | Max Uploads/Day | Max File Size | Storage Quota |
|-----------|----------------|---------------|--------------|
| Free | 3 | 20 MB | 100 MB |
| Basic | 10 | 50 MB | 500 MB |
| Pro | 50 | 200 MB | 5 GB |
| Enterprise | Unlimited | 500 MB | 50 GB |

Quota enforcement at upload initiation endpoint.

### 6.3 Frontend

#### 6.3.1 Upload Page

**Route:** `/upload`

**Multi-step Form:**

| Step | UI | Description |
|------|-----|-------------|
| **1. Upload File** | File dropzone + progress bar | Drag & drop PDF/ePub file |
| **2. Add Metadata** | Form with auto-filled fields | Title, author, description, ISBN, language, category, cover image |
| **3. Review & Submit** | Preview card + submit button | Show book preview, duplicate warning if detected, submit for review |
| **4. Confirmation** | Success message + upload status | "تم رفع الكتاب بنجاح. سيراجعه فريق الإدارة." |

#### 6.3.2 Upload Components

| Component | Purpose |
|-----------|---------|
| `UploadWizard` | Multi-step upload flow container with progress stepper |
| `FileDropzone` | Drag & drop zone with file type validation |
| `UploadProgress` | Progress bar with speed estimation |
| `MetadataForm` | Auto-populated form with manual edit capability |
| `DuplicateWarning` | Alert component showing potential duplicate with compare view |
| `UploadHistory` | List of user's previous uploads with status badges |
| `UploadCard` | Individual upload item in history list |

#### 6.3.3 Duplicate Warning UX

When a potential duplicate is detected, show a side-by-side comparison:

```
┌─────────────────────────────────────────────────────────┐
│ ⚠️ يوجد كتاب مشابه في المكتبة                            │
│                                                         │
│  ┌──────────────┐          ┌──────────────┐            │
│  │  Uploaded     │          │  Existing     │            │
│  │  Cover        │          │  Cover        │            │
│  ├──────────────┤          ├──────────────┤            │
│  │ رواية الأندلس │          │ تاريخ الأندلس │            │
│  │ خالد القاسم   │          │ د. خالد القاسم│            │
│  │ 9789953...    │          │ 9789953...    │            │
│  └──────────────┘          └──────────────┘            │
│                                                         │
│  [هذا ليس مكرراً، استمر]    [نعم، إنه مكرر]              │
│                                                         │
│  إذا كان مكرراً، سنربط ملفك بالكتاب الموجود.             │
└─────────────────────────────────────────────────────────┘
```

#### 6.3.4 Upload History Page

**Route:** `/uploads`

| Column | Display |
|--------|---------|
| Cover | Thumbnail (32×48px) |
| Title | Linked to upload detail |
| Author | Text |
| Status | Badge (Pending/Approved/Rejected/Duplicate) |
| Submitted | Relative date |
| Actions | View / Edit (if pending) / Delete (if pending) / Retry (if rejected) |

#### 6.3.5 Store, Hook, API Module

| Layer | File | Purpose |
|-------|------|---------|
| API | `lib/api/uploads.ts` | All upload API calls (initiate, upload file, submit, etc.) |
| Types | `lib/types/uploads.ts` | BookUpload, UploadStatus, DuplicateStatus, DuplicateResult |
| Store | `lib/stores/upload-store.ts` | Zustand store for upload state, history, progress |
| Hook | `lib/hooks/use-upload.ts` | Upload flow hook with validation, duplicate handling |

### 6.4 Effort Summary

| Layer | Hours |
|-------|-------|
| Backend — Data model + migrations | 12 |
| Backend — File upload + storage service | 16 |
| Backend — Duplicate detection pipeline (hash, ISBN, fuzzy title/author) | 20 |
| Backend — Metadata extraction (shared with publishing system) | 8 |
| Backend — Upload API endpoints (13) | 36 |
| Backend — Quota enforcement | 6 |
| Backend — Notification triggers (upload processed, reviewed) | 4 |
| Backend — Tests | 30 |
| Frontend — Upload wizard (multi-step) | 20 |
| Frontend — File dropzone + progress | 8 |
| Frontend — Metadata form (auto-fill from extraction) | 12 |
| Frontend — Duplicate warning + comparison | 10 |
| Frontend — Upload history page | 12 |
| Frontend — API module + store + hook | 10 |
| Frontend — Tests | 16 |
| **Total** | **220** |

---

## 7. Implementation Timeline & Phasing

### 7.1 Phase Prioritization

| Phase | Focus | Features | Duration | Team |
|-------|-------|----------|----------|------|
| **P0** | Foundation | Testing infrastructure + error monitoring | 4 weeks | 1 FE + 1 BE |
| **P1** | Core | Publishing system + analytics | 8 weeks | 2 FE + 1 BE |
| **P2** | Growth | User uploads + duplicate detection | 6 weeks | 2 FE + 2 BE |
| **P3** | Innovation | Book scanning from images | 6 weeks | 1 FE + 2 BE |

### 7.2 Detailed Timeline

#### Phase 0: Foundation (Weeks 1–4)

| Week | Frontend | Backend |
|------|----------|---------|
| 1 | Install Vitest + Playwright, configure, write first 50 tests (API modules + stores) | Install pytest, write first 50 service tests |
| 2 | Write hook tests (50) + UI primitive tests (44) | Write remaining service tests (85) |
| 3 | Write feature component tests (80) + E2E setup | Write integration tests (26) + security tests (25) |
| 4 | Install Sentry, instrument all hooks + API client, create ErrorBoundary | Install Sentry SDK, structured logging, health check enhancement, alerting |

**Deliverable:** CI pipeline with lint → test → build → deploy. Sentry dashboards. 527 FE tests + 186 BE tests passing.

#### Phase 1: Core (Weeks 5–12)

| Week | Frontend | Backend |
|------|----------|---------|
| 5 | Install PostHog, create event tracker, instrument auth + search flows | Publishing data model + migrations |
| 6 | Instrument browse + book + reader flows | Publishing file upload service + metadata extraction |
| 7 | Instrument reviews + chat + library flows + publishing frontend API module | Publishing API endpoints (part 1: create, edit, submit) |
| 8 | Publishing dashboard + book editor form | Publishing API endpoints (part 2: review, approve, reject) |
| 9 | Publishing review queue + UI polish | Publishing tests + backend analytics event ingestion |
| 10 | Analytics dashboards in PostHog (10 dashboards) | Server-side event processing pipeline |
| 11 | Frontend tests for publishing + analytics | Backend tests for analytics |
| 12 | Bug fixes + polish | Bug fixes + polish |

**Deliverable:** Publishing system live (admin CMS). Full analytics across all surfaces. 10 PostHog dashboards.

#### Phase 2: Growth (Weeks 13–18)

| Week | Frontend | Backend |
|------|----------|---------|
| 13 | Upload wizard — file dropzone + progress | Upload data model + file storage service |
| 14 | Upload wizard — metadata form + auto-fill | Upload API endpoints (initiate, upload, metadata) |
| 15 | Duplicate warning + comparison UI | Duplicate detection pipeline (hash + ISBN + fuzzy) |
| 16 | Upload history page + status tracking | Upload moderation API endpoints (admin side) |
| 17 | Admin upload review queue | Quota enforcement + notification triggers |
| 18 | Tests + polish | Tests + polish |

**Deliverable:** User book upload system with duplicate protection live. Upload moderation workflow.

#### Phase 3: Innovation (Weeks 19–24)

| Week | Frontend | Backend |
|------|----------|---------|
| 19 | Camera viewfinder + barcode scanner component | Barcode detection (ZBar) |
| 20 | Scan page UI + image upload/crop | OCR pipeline (Tesseract + Arabic) |
| 21 | Scan result display + actions | External lookup (Open Library, Google Books) |
| 22 | Scan store + hook + API module | Cover matching / vector search |
| 23 | Tests + edge cases | Metadata fusion engine + tests |
| 24 | Final integration + bug fixes | Deployment + monitoring setup |

**Deliverable:** Book scanning feature live — scan barcode, cover, or text to identify books.

### 7.3 Total Project Summary

| Phase | Duration | FE Hours | BE Hours | Total Hours |
|-------|----------|----------|----------|-------------|
| P0: Foundation | 4 weeks | 200 | 140 | 340 |
| P1: Core | 8 weeks | 340 | 300 | 640 |
| P2: Growth | 6 weeks | 260 | 280 | 540 |
| P3: Innovation | 6 weeks | 200 | 260 | 460 |
| **TOTAL** | **24 weeks (6 months)** | **1,000** | **980** | **1,980** |

---

## 8. Cost Estimate

### 8.1 Development Cost

| Role | Rate | Hours | Cost |
|------|------|-------|------|
| Senior Frontend Engineer | $85/hr | 1,000 | $85,000 |
| Senior Backend Engineer | $95/hr | 980 | $93,100 |
| **TOTAL** | | **1,980** | **$178,100** |

### 8.2 Third-Party Services (Monthly)

| Service | Purpose | Cost |
|---------|---------|------|
| Sentry (Team plan) | Error monitoring | $29/mo |
| PostHog (Cloud) | Product analytics | $0–$100/mo (free tier up to 1M events) |
| Google Cloud Vision API | OCR enhancement | $1.50/1,000 images (est. $15/mo) |
| Open Library API | External book lookup | Free |
| Google Books API | External book lookup | Free (1,000 queries/day free) |
| Cloud storage | Uploaded books + covers | $50–$200/mo (depends on upload volume) |
| **TOTAL MONTHLY** | | **~$100–$350/mo** |

### 8.3 One-Time Infrastructure

| Item | Cost |
|------|------|
| Sentry Setup | Free (self-service) |
| PostHog Setup | Free (self-service) |
| CI/CD minutes | Included in Vercel/GitHub free tier initially |
| **TOTAL ONE-TIME** | **~$0** |

### 8.4 Grand Total

| Category | Cost |
|----------|------|
| Development (6 months) | $178,100 |
| Third-party services (6 months) | $600–$2,100 |
| Contingency (15%) | $26,715 |
| **TOTAL** | **$205,415–$206,915** |

---

## Appendix A: Dependency Additions

### Frontend (npm)

| Package | Version | Feature |
|---------|---------|---------|
| `vitest` | latest | Test runner |
| `@testing-library/react` | latest | Component testing |
| `@testing-library/jest-dom` | latest | DOM matchers |
| `@testing-library/user-event` | latest | User interactions |
| `@playwright/test` | latest | E2E + visual testing |
| `@sentry/nextjs` | latest | Error monitoring |
| `posthog-js` | latest | Product analytics |
| `html5-qrcode` or `@ericblade/quagga2` | latest | Barcode scanning |

### Backend (pip)

| Package | Version | Feature |
|---------|---------|---------|
| `pytest` + `pytest-cov` | latest | Testing |
| `pytest-asyncio` | latest | Async test support |
| `sentry-sdk[fastapi]` | latest | Error monitoring |
| `structlog` | latest | Structured logging |
| `posthog` | latest | Server-side analytics |
| `pyzbar` | latest | Barcode decoding |
| `pytesseract` | latest | OCR |
| `opencv-python-headless` | latest | Image processing |
| `Pillow` | latest | Image handling |
| `sentence-transformers` | latest | Cover embedding (CLIP) |
| `pgvector` or `qdrant-client` | latest | Vector similarity search |
| `ebooklib` | latest | ePub parsing |
| `pypdf` | latest | PDF parsing |
| `httpx` | latest | External API calls (async) |
| `python-multipart` | latest | File upload handling |

---

## Appendix B: Test Files Inventory

### Frontend Test Files to Create

```
lib/api/__tests__/
  client.test.ts
  auth.test.ts
  books.test.ts
  admin.test.ts
  discover.test.ts
  library.test.ts
  notifications.test.ts
  profile.test.ts
  reader.test.ts
  requests.test.ts
  reviews.test.ts
  chat.test.ts

lib/stores/__tests__/
  auth-store.test.ts
  book-store.test.ts
  chat-store.test.ts
  discover-store.test.ts
  language-store.test.ts
  library-store.test.ts
  profile-store.test.ts
  reader-store.test.ts
  request-store.test.ts
  review-store.test.ts
  search-store.test.ts
  ui-store.test.ts
  admin-store.test.ts

lib/hooks/__tests__/
  use-auth.test.ts
  use-books.test.ts
  use-categories.test.ts
  use-search.test.ts
  use-requests.test.ts
  use-api-error.test.ts
  use-book-detail.test.ts
  use-ai-chat.test.ts
  use-profile.test.ts
  use-reviews.test.ts
  use-library.test.ts
  use-reader.test.ts
  use-discover.test.ts
  use-language.test.ts
  use-rtl.test.ts
  use-admin.test.ts

components/ui/__tests__/
  button.test.tsx
  input.test.tsx
  card.test.tsx
  badge.test.tsx
  dialog.test.tsx
  sheet.test.tsx
  dropdown-menu.test.tsx
  skeleton.test.tsx

components/__tests__/
  skeletons.test.tsx
  error-state.test.tsx
  empty-state.test.tsx

components/bayan/auth/__tests__/
  login-screen.test.tsx
  register-screen.test.tsx
  verify-email-screen.test.tsx
  welcome-screen.test.tsx

components/explore/__tests__/
  explore-screen.test.tsx
  smart-search-bar.test.tsx
  category-grid.test.tsx
  trending-carousel.test.tsx
  hero-section.test.tsx
  advanced-filter-drawer.test.tsx
  book-detail-container.test.tsx
  book-detail-screen.test.tsx
  book-detail-skeleton.test.tsx

components/discover/__tests__/
  discover-screen.test.tsx
  content-row.test.tsx
  personalized-row.test.tsx
  genre-mood-board.test.tsx
  author-spotlight.test.tsx
  seasonal-section.test.tsx

components/reviews/__tests__/
  review-list.test.tsx
  review-form.test.tsx
  review-card.test.tsx

components/profile/__tests__/
  profile-screen.test.tsx
  settings-screen.test.tsx
  sessions-screen.test.tsx
  notifications-screen.test.tsx

components/library/__tests__/
  my-library-screen.test.tsx
  collection-detail-screen.test.tsx

components/requests/__tests__/
  request-list.test.tsx

components/notifications/__tests__/
  notification-card.test.tsx
  notification-badge.test.tsx

components/bayan/__tests__/
  chat-screen.test.tsx

app/admin/__tests__/
  admin-container.test.tsx

e2e/
  auth.spec.ts
  browse.spec.ts
  book.spec.ts
  library.spec.ts
  reviews.spec.ts
  profile.spec.ts
  admin.spec.ts
  chat.spec.ts
  requests.spec.ts
  error-states.spec.ts
  pwa.spec.ts
  visual-regression.spec.ts
```

### Total: ~85 test files

---

## Appendix C: New Types to Create

### `lib/types/publishing.ts`
```typescript
export type PublishingStatus = 'draft' | 'review' | 'published' | 'rejected'

export interface PublishingRecord {
  id: string
  title: string
  author: string
  description: string
  category_id: string
  tags: string[]
  isbn?: string
  publisher?: string
  pub_year?: number
  language: string
  page_count?: number
  cover_url?: string
  file_url?: string
  file_size_mb?: number
  file_format?: string
  status: PublishingStatus
  created_by: string
  reviewed_by?: string
  review_notes?: string
  created_at: string
  updated_at: string
  published_at?: string
  version: number
}

export interface PublishingForm {
  title: string
  author: string
  description: string
  category_id: string
  tags: string[]
  isbn?: string
  publisher?: string
  pub_year?: number
  language: string
  page_count?: number
}
```

### `lib/types/uploads.ts`
```typescript
export type UploadStatus = 'uploading' | 'processing' | 'pending' | 'approved' | 'rejected' | 'duplicate'
export type DuplicateLevel = 'none' | 'exact' | 'near' | 'potential'

export interface BookUpload {
  id: string
  title: string
  author: string
  description?: string
  isbn?: string
  language: string
  file_format: string
  file_size: number
  file_hash: string
  duplicate_status: DuplicateLevel
  duplicate_of_id?: string
  duplicate_confidence?: number
  status: UploadStatus
  reviewed_by?: string
  review_notes?: string
  created_at: string
  updated_at: string
}

export interface DuplicateResult {
  level: DuplicateLevel
  existing_book?: {
    id: string
    title: string
    author: string
    cover?: string
  }
  confidence: number
}

export interface UploadProgress {
  loaded: number
  total: number
  percentage: number
  speed: string
  eta: string
}
```

### `lib/types/scan.ts`
```typescript
export type ScanMethod = 'barcode' | 'cover' | 'ocr' | 'external' | 'manual'

export interface ScanResult {
  book?: {
    id?: string
    title: string
    author: string
    isbn?: string
    publisher?: string
    pub_year?: number
    cover?: string
    description?: string
    page_count?: number
    language?: string
  }
  method?: ScanMethod
  confidence: number
  suggestions?: { title: string; author: string }
  raw_ocr?: string
}
```

### `lib/analytics/events.ts`
```typescript
// ~40 typed event definitions (see Section 4.2.2)
```

---

## Appendix D: New API Endpoints Summary

### Publishing (13 endpoints)
| Method | Path |
|--------|------|
| POST | `/api/v1/publishing/books` |
| GET | `/api/v1/publishing/books` |
| GET | `/api/v1/publishing/books/{id}` |
| PUT | `/api/v1/publishing/books/{id}` |
| DELETE | `/api/v1/publishing/books/{id}` |
| POST | `/api/v1/publishing/books/{id}/submit` |
| POST | `/api/v1/publishing/books/{id}/cover` |
| POST | `/api/v1/publishing/books/{id}/file` |
| GET | `/api/v1/publishing/books/{id}/preview` |
| GET | `/api/v1/publishing/reviews` |
| POST | `/api/v1/publishing/reviews/{id}/approve` |
| POST | `/api/v1/publishing/reviews/{id}/reject` |
| POST | `/api/v1/publishing/reviews/{id}/request-changes` |
| GET | `/api/v1/publishing/stats` |

### Uploads (13 endpoints)
| Method | Path |
|--------|------|
| POST | `/api/v1/uploads/books` |
| POST | `/api/v1/uploads/books/{id}/file` |
| POST | `/api/v1/uploads/books/{id}/cover` |
| PUT | `/api/v1/uploads/books/{id}/metadata` |
| POST | `/api/v1/uploads/books/{id}/submit` |
| POST | `/api/v1/uploads/books/{id}/confirm-duplicate` |
| GET | `/api/v1/uploads/books/my` |
| GET | `/api/v1/uploads/books/{id}` |
| DELETE | `/api/v1/uploads/books/{id}` |
| GET | `/api/v1/uploads/reviews` |
| POST | `/api/v1/uploads/reviews/{id}/approve` |
| POST | `/api/v1/uploads/reviews/{id}/reject` |
| PUT | `/api/v1/uploads/reviews/{id}/metadata` |

### Scanning (3 endpoints)
| Method | Path |
|--------|------|
| POST | `/api/v1/scan/identify` |
| POST | `/api/v1/scan/barcode` |
| GET | `/api/v1/scan/lookup/{isbn}` |

### Analytics (2 endpoints)
| Method | Path |
|--------|------|
| POST | `/api/v1/analytics/events` |
| GET | `/api/v1/analytics/dashboard/summary` |

**Total new endpoints: 31**

---

*End of Enhancement Implementation Plan*
