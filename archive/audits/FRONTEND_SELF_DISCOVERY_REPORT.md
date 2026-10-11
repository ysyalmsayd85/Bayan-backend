# Frontend Self-Discovery Report

**Generated:** August 26, 2026
**Codebase:** Bayan Library Frontend
**Method:** Complete codebase inspection — no assumptions, only evidence

---

## 1. Discovery Summary

| Metric | Count |
|--------|-------|
| App routes | 17 (16 pages + 1 dynamic) |
| Component files | ~182 |
| Hook files | 31 |
| Zustand stores | 15 |
| API modules | 27 |
| Type definition files | 10 |
| i18n locale files | 10 |
| Utility files | 9 |
| Dev fixture files | 9 |
| Database files | 1 (IndexedDB) |
| Chat system files | 1 (SSE parser) |
| Static data files | 2 |
| Test files | ~212 |
| E2E test files | 24 |
| CI workflows | 3 |
| Scripts | 6 |
| Root-level shared components | 20 |

**Key technologies confirmed via code inspection:**
- Next.js 16 (App Router, server/client components, `output: 'standalone'`)
- React 19
- TypeScript 5.7 (strict mode)
- Zustand 5 (state management)
- Tailwind CSS v4 (via `@tailwindcss/postcss`)
- Framer Motion 12 (animations)
- Axios (HTTP client with interceptors)
- Sentry (error tracking — client/server/edge)
- Vercel Analytics
- shadcn/ui (via `components.json`, `base-nova` style)
- Lucide React (icons)
- React Virtuoso (virtualized lists)
- React Markdown + remark-gfm + rehype-sanitize (chat rendering)
- QRCode.react (2FA QR codes)
- Sonner (toast notifications)
- IndexedDB (offline persistence)
- Service Worker (PWA)

---

## 2. Inspection Scope

Every file and directory was inspected recursively. For all `.ts`/`.tsx` files, at minimum the first 20-30 lines were read to identify exports and purpose. For key configuration files, the complete contents were read. The inspection covered:

- `/app/` — all 17 route directories (61 files)
- `/components/` — all 14 subdirectories + root files (~182 files)
- `/lib/` — all 10 subdirectories + root files (120 files)
- `/tests/` — all 9 subdirectories (~212 files)
- `/public/` — directory listing
- `/scripts/` — all 6 scripts
- `/docs/` — directory listing (19 documents)
- `/` — all root config files (14 files)
- `/.github/workflows/` — all 3 CI files
- `/.husky/` — pre-commit hook

---

## 3. Actual Project Structure

```
Bayan-frontend/
├── app/                          # Next.js App Router (17 routes)
│   ├── layout.tsx                # Root layout — providers, fonts, navigation
│   ├── page.tsx                  # Root / — home/explore page (client)
│   ├── globals.css               # Global Tailwind styles
│   ├── error.tsx                 # Root error boundary
│   ├── global-error.tsx          # Out-of-layout error boundary
│   ├── loading.tsx               # Root loading skeleton
│   ├── not-found.tsx             # 404 page
│   ├── admin/                    # Admin dashboard (22 tab components)
│   ├── auth/                     # Auth flow (login, register, 2FA, verify)
│   ├── bayan/                    # AI chat interface
│   ├── billing/                  # Subscription/billing management
│   ├── book/[id]/                # Book detail (dynamic route)
│   ├── design-system/            # Design system showcase
│   ├── discover/                 # Content discovery (feature-flagged)
│   ├── explore/                  # Search and browse books
│   ├── library/                  # User library + collections
│   │   └── submissions/          # User's publishing submissions
│   ├── offline/                  # Redirect to offline.html
│   ├── profile/                  # User profile + settings
│   ├── publish/                  # Self-publishing (feature-flagged)
│   ├── reader/                   # Book reader
│   ├── requests/                 # Book requests
│   └── reviews/                  # Reviews page (only sub-route with layout.tsx)
│
├── components/                   # React components (~182 files)
│   ├── ui/                       # shadcn/ui primitives (12 files)
│   ├── bayan/                    # Chat system (32 files)
│   │   ├── auth/                 # Auth screens (14 files)
│   │   └── premium/              # Premium chat UI (16 files)
│   ├── admin/                    # Admin dashboard (22 files)
│   │   └── tabs/                 # Core admin tabs (5 files)
│   ├── profile/                  # Profile (9 files)
│   │   └── settings/             # Settings modals & sections (13 files)
│   ├── reader/                   # Book reader (15 files)
│   ├── explore/                  # Explore/search (16 files)
│   ├── discover/                 # Discovery page (9 files)
│   ├── library/                  # Library management (12 files)
│   ├── requests/                 # Book requests (7 files)
│   ├── reviews/                  # Reviews (4 files)
│   ├── notifications/            # Notifications (4 files)
│   ├── publish/                  # Self-publishing (3 files)
│   ├── challenges/               # Challenges (1 file)
│   ├── gamification/             # Gamification widgets (5 files)
│   └── [20 root-level files]     # Shared: nav, theme, errors, PWA, etc.
│
├── lib/                          # Business logic, state, types (~120 files)
│   ├── api/                      # API client + 20+ domain modules (27 files)
│   ├── hooks/                    # React hooks (31 files)
│   ├── stores/                   # Zustand state stores (15 files)
│   ├── types/                    # TypeScript type definitions (10 files)
│   ├── i18n/                     # Internationalization (2 TS + 10 JSON locales)
│   ├── db/                       # IndexedDB offline storage (1 file)
│   ├── chat/                     # SSE stream parser (1 file)
│   ├── data/                     # Static category data (2 files)
│   ├── utils/                    # Utility functions (9 files)
│   ├── dev-fixtures/             # Development mock data (9 files)
│   ├── feature-flags.ts          # Runtime feature flags
│   ├── motion.ts                 # Framer Motion animation variants
│   └── utils.ts                  # cn() class merger
│
├── tests/                        # Test suites (~212 files)
│   ├── api/                      # API layer tests (25 files)
│   ├── components/               # Component tests (97 files)
│   ├── hooks/                    # Hook tests (25 files)
│   ├── stores/                   # Store tests (14 files)
│   ├── app/                      # Page tests (4 files)
│   ├── chat/                     # Chat parser test (1 file)
│   ├── db/                       # IndexedDB test (1 file)
│   ├── e2e/                      # Playwright E2E tests (24 files)
│   ├── system/                   # System integration tests (7 files)
│   ├── unit/                     # Unit tests (5 files)
│   └── utils/                    # Utility tests (7 files)
│
├── public/                       # Static assets
│   ├── sw.js                     # Service worker
│   ├── offline.html              # Offline fallback page
│   ├── manifest.json             # PWA manifest
│   └── [icons, avatars, covers, books, placeholders]
│
├── scripts/                      # Build & validation scripts (6 files)
├── docs/                         # Documentation (19 files)
├── .github/workflows/            # CI/CD (3 workflows)
├── .husky/                       # Git hooks (pre-commit)
│
├── middleware.ts                  # Route protection (auth check)
├── instrumentation.ts            # Sentry server-side init
├── sentry.client.config.ts       # Sentry client config
├── sentry.server.config.ts       # Sentry server config
├── sentry.edge.config.ts         # Sentry edge config
├── next.config.mjs               # Next.js config (CSP, Sentry, images, standalone)
├── vitest.config.ts              # Vitest unit test config
├── playwright.config.ts          # Playwright E2E config
├── tsconfig.json                 # TypeScript config (strict, bundler)
├── eslint.config.mjs             # ESLint flat config
├── postcss.config.mjs            # PostCSS (Tailwind v4)
├── components.json               # shadcn/ui config
├── .lighthouserc.js              # Lighthouse CI config
├── .env.example                  # Environment variables template
└── package.json                  # Dependencies & scripts
```

---

## 4. Detected Frontend Architecture

### Framework & Rendering
- **Next.js 16 App Router** with `output: 'standalone'`
- **Server/Client split:** Thin server `page.tsx` delegates to `page.client.tsx` (marked `'use client'`)
- **No route groups:** All routes are flat segments under `app/`
- **Single root layout:** All providers, navigation, and global UI live in `app/layout.tsx`
- **Only one sub-route layout:** `app/reviews/layout.tsx` adds a CSS class wrapper

### State Management
- **Zustand 5** with 15 domain-specific stores
- **No Redux, Context API for global state, or other state libraries**
- **Local state:** `useState`/`useReducer` within components for UI state
- **URL state:** Explore page syncs filters to URL search params

### Styling
- **Tailwind CSS v4** via `@tailwindcss/postcss`
- **shadcn/ui** (base-nova style, 12 UI primitives)
- **Framer Motion 12** for animations (shared variants in `lib/motion.ts`)
- **CSS variables** for theming (light/dark/system)

### Data Fetching
- **Axios** with auth interceptors, token refresh, retry queue (`lib/api/client.ts`)
- **React hooks** wrap API calls with loading/error state
- **No React Query, SWR, or other caching library** (manual caching in hooks)

### Offline Support
- **IndexedDB** via `lib/db/indexed-db.ts` for offline library data
- **Service Worker** (`public/sw.js`) for PWA caching
- **Offline fallback page** (`public/offline.html`)

### Error Handling
- **Class-based `ContentErrorBoundary`** wrapping main content
- **Per-route `error.tsx`** (11 routes re-export `SegmentError`, root has custom impl)
- **`global-error.tsx`** for out-of-layout errors
- **`useApiError` hook** for API error normalization

### Authentication
- **Server-side route protection** in middleware/server via the long-lived httpOnly `bayan_refresh` cookie (R7/§2.2 — replaces the former `SESSION_COOKIE` marker)
- **JWT tokens** (access + refresh) — access in memory only; refresh in httpOnly cookie by default
- **Google OAuth** and **Telegram login** integration
- **2FA** with TOTP (authenticator app)

### i18n
- **10 locales:** ar, en, zh, hi, bn, ru, pt, fr, es, ur
- **Cookie-based** language preference (`bayan_language`)
- **RTL support** via `dir` attribute on root layout
- **Dynamic translation loading** (JSON files loaded async)

### Feature Flags
- **15 runtime feature flags** controlled by `NEXT_PUBLIC_FEATURE_*` env vars
- **Feature-disabled components** render when flags are off

---

## 5. Complete Component Hierarchy

```
Root Layout (app/layout.tsx)
├── ThemeProvider
├── LanguageInit
├── AuthInit
├── ContentErrorBoundary
│   ├── DesktopNav
│   ├── SubscriptionExpiryBanner
│   └── PageTransition
│       └── [Route Pages]
├── InstallBanner
├── Toaster (Sonner)
├── ServiceWorkerRegister
├── BottomNav
├── OfflineBanner
└── ScrollToTop

[Route Pages] → page.tsx (server) → page.client.tsx (client)

├── / (Root/Home)
│   └── ExploreScreen
│       ├── HeroSection
│       ├── SmartSearchBar
│       ├── TrendingCarousel
│       └── CategoryGrid
│
├── /auth
│   ├── WelcomeScreen
│   ├── LoginScreen
│   ├── RegisterScreen
│   ├── VerifyEmailScreen
│   ├── ForgotPasswordScreen
│   ├── ResetPasswordScreen
│   └── Challenge2faScreen
│
├── /explore
│   ├── SmartSearchBar
│   ├── AdvancedFilterDrawer
│   ├── SearchResultsScreen
│   ├── CategoryBrowseView
│   ├── BookCard
│   └── BookPreviewSheet → BookDetailScreen → BookDetailContainer
│
├── /book/[id]
│   └── BookDetailContainer → BookDetailScreen
│
├── /discover
│   └── DiscoverScreen
│       ├── ContentRow
│       ├── PersonalizedRow
│       ├── SeasonalSection
│       ├── GenreMoodBoard
│       └── AuthorSpotlight
│
├── /library
│   ├── MyLibraryScreen
│   │   ├── LibraryTabs
│   │   ├── LibraryGrid / LibraryList
│   │   ├── CollectionCard
│   │   ├── CreateCollectionModal
│   │   └── AddToCollectionModal
│   └── CollectionDetailScreen
│
├── /library/submissions
│   └── SubmissionsScreen → SubmissionsList
│
├── /bayan (AI Chat)
│   └── BayanChat (Premium UI)
│       ├── PremiumHeader
│       ├── PremiumSidebar
│       ├── PremiumWelcomeScreen
│       ├── PremiumMessageBubble
│       ├── PremiumInputArea
│       ├── PremiumTypingIndicator
│       ├── ImageUploadButton → ImagePreview
│       ├── ConfirmDialog
│       ├── RenameConversationModal
│       ├── SearchBarRow
│       └── ErrorBanner
│
├── /reader
│   └── ReaderContainer → ReaderScreen
│       ├── ReaderToolbar
│       ├── ReaderSettings
│       ├── AudioControls
│       ├── VirtualizedParagraphList
│       ├── HighlightOverlay → HighlightActionsPopover
│       ├── TranslationPanel
│       ├── NotesPanel → NoteComposer
│       ├── BookmarkList
│       ├── TocDrawer
│       └── ReportDialog
│
├── /profile
│   ├── ProfileScreen
│   │   ├── ProfileHeader
│   │   ├── StatsDashboard
│   │   └── ActivityTimeline
│   ├── SettingsScreen
│   │   ├── ThemeSection
│   │   ├── LanguageSection
│   │   ├── NotificationPrefsSection
│   │   ├── AccessibilitySection
│   │   ├── ProfileFormModal
│   │   ├── EmailPasswordModal
│   │   ├── TwoFactorModal
│   │   ├── FavCategoriesModal
│   │   ├── ReadingHistoryModal
│   │   ├── DataPermissionsModal
│   │   ├── LegalModals (Terms, Privacy, Contact)
│   │   └── AccountDangerZone
│   ├── SessionsScreen
│   ├── ApiKeysScreen
│   ├── PreferencesScreen
│   └── LoginHistoryScreen
│
├── /billing
│   └── BillingPage (tier comparison, checkout, invoices)
│
├── /requests
│   └── RequestsContainer → RequestsScreen
│       ├── RequestCard
│       ├── RequestProgress
│       ├── RequestTimeline
│       ├── NewRequestForm
│       └── EmptyState
│
├── /reviews
│   └── ReviewsScreen
│       ├── ReviewList → ReviewCard → StarRating
│       └── ReviewForm
│
├── /notifications (in-profile sub-screen)
│   ├── NotificationsScreen
│   ├── NotificationCard
│   ├── NotificationBadge
│   └── NotificationPreferences
│
├── /publish
│   └── PublishContainer → PublishForm
│
├── /admin
│   └── AdminContainer (22 tabs)
│       ├── OverviewTab
│       ├── UsersTab
│       ├── RequestsTab
│       ├── AuditTab
│       ├── AdminsTab
│       ├── BulkUploadTab
│       ├── IngestJobsTab
│       ├── ContentReportsTab
│       ├── SubmissionsTab
│       ├── SystemHealthTab
│       ├── SystemServicesTab
│       ├── SystemCacheTab
│       ├── SystemConfigTab
│       ├── SystemMaintenanceTab
│       ├── SystemControlTab
│       ├── SystemUsersTab
│       ├── SystemQueueTab
│       ├── SystemAdminRoomTab
│       ├── SystemStatsEnhancedTab
│       ├── SystemMonitoringTab
│       ├── SystemReportsTab
│       └── SystemBackupTab
│
├── /design-system
│   └── ShowcasePage (design system components demo)
│
└── /offline → redirect to offline.html
```

---

## 6. Discovered Features

### 6.1 Authentication & Account Management
- **Status:** Implemented
- **Location:** `app/auth/`, `components/bayan/auth/`, `lib/api/auth.ts`, `lib/api/account.ts`, `lib/stores/auth-store.ts`, `lib/hooks/use-auth.ts`
- **Sub-features:** Email/password login, registration, Google OAuth, Telegram login, email verification, forgot/reset password, 2FA (TOTP), session management
- **Route:** `/auth`

### 6.2 Book Exploration & Search
- **Status:** Implemented
- **Location:** `app/explore/`, `components/explore/`, `lib/api/books.ts`, `lib/hooks/use-search.ts`, `lib/stores/search-store.ts`
- **Sub-features:** Smart search bar, category browsing, advanced filters (year, language, sort), search results, book preview sheet, book detail
- **Routes:** `/`, `/explore`, `/book/[id]`

### 6.3 AI Chat (Bayan)
- **Status:** Implemented (feature-flagged via `CHAT`)
- **Location:** `app/bayan/`, `components/bayan/premium/`, `lib/api/chat.ts`, `lib/hooks/use-ai-chat.ts`, `lib/stores/chat-store.ts`, `lib/chat/stream-parser.ts`
- **Sub-features:** SSE streaming, conversation management, image upload, reactions, search, voice input, premium upsell, draft persistence
- **Route:** `/bayan`

### 6.4 Book Reader
- **Status:** Implemented (feature-flagged via `READER`)
- **Location:** `app/reader/`, `components/reader/`, `lib/api/reader.ts`, `lib/hooks/use-reader.ts`, `lib/stores/reader-store.ts`
- **Sub-features:** Content rendering, bookmarks, notes, highlights (5 colors), translation, table of contents, reading progress, virtualized list, audio pronunciation, reader themes (day/night/warm/cool), content reporting
- **Route:** `/reader`

### 6.5 User Library
- **Status:** Implemented (feature-flagged via `LIBRARY`)
- **Location:** `app/library/`, `components/library/`, `lib/api/library.ts`, `lib/hooks/use-library.ts`, `lib/stores/library-store.ts`
- **Sub-features:** Saved books, collections (CRUD), grid/list views, sorting, search, add-to-collection modal, remove book modal
- **Routes:** `/library`, `/library/submissions`

### 6.6 Book Requests
- **Status:** Implemented
- **Location:** `app/requests/`, `components/requests/`, `lib/api/requests.ts`, `lib/hooks/use-requests.ts`, `lib/stores/request-store.ts`
- **Sub-features:** Request list, create request, request timeline with status tracking, empty states
- **Route:** `/requests`

### 6.7 Content Discovery
- **Status:** Implemented (feature-flagged via `DISCOVER_API`)
- **Location:** `app/discover/`, `components/discover/`, `lib/api/discover.ts`, `lib/hooks/use-discover.ts`, `lib/stores/discover-store.ts`
- **Sub-features:** Trending, new arrivals, personalized recommendations, genre mood boards, author spotlight, seasonal content
- **Route:** `/discover`

### 6.8 Reviews & Ratings
- **Status:** Implemented (feature-flagged via `REVIEWS`)
- **Location:** `app/reviews/`, `components/reviews/`, `lib/api/reviews.ts`, `lib/hooks/use-reviews.ts`, `lib/stores/review-store.ts`
- **Sub-features:** Review list, star ratings, rating distribution, helpful voting, review form, delete review
- **Route:** `/reviews`

### 6.9 Notifications
- **Status:** Implemented (feature-flagged via `NOTIFICATIONS`)
- **Location:** `components/notifications/`, `lib/api/notifications.ts`, `lib/hooks/use-notifications.ts`
- **Sub-features:** Notification list, grouped by date, notification badge, preferences, polling + WebSocket updates
- **Accessed via:** Profile sub-screen

### 6.10 User Profile & Settings
- **Status:** Implemented (feature-flagged via `PROFILE_EXTENDED`)
- **Location:** `app/profile/`, `components/profile/`, `lib/api/profile.ts`, `lib/api/account.ts`, `lib/hooks/use-profile.ts`, `lib/stores/profile-store.ts`
- **Sub-features:** Profile view, stats dashboard, activity timeline, sessions management, API keys, login history, preferences, theme/language/accessibility settings, notification prefs, email/password management, 2FA, favorite categories, data permissions, reading history, legal modals, account deletion
- **Route:** `/profile`

### 6.11 Billing & Subscriptions
- **Status:** Implemented (feature-flagged via `BILLING`)
- **Location:** `app/billing/`, `lib/api/billing.ts`, `lib/hooks/use-subscription.ts`, `lib/stores/subscription-store.ts`
- **Sub-features:** Tier comparison (FREE/BASIC/PREMIUM), current plan, invoice history, Stripe checkout, subscription expiry banner
- **Route:** `/billing`

### 6.12 Admin Dashboard
- **Status:** Implemented (feature-flagged via `ADMIN_EXTENDED`)
- **Location:** `app/admin/`, `components/admin/`, `lib/api/admin.ts`, `lib/api/admins.ts`, `lib/api/admin-system.ts`, `lib/api/admin-system-extended.ts`, `lib/hooks/use-admin.ts`, `lib/stores/admin-store.ts`
- **Sub-features:** 22 tab components — overview stats, user management, request management, audit log, admin management, bulk upload, ingest jobs, content reports, submissions, system health, services, cache, config, maintenance, system control, user presence, queue, admin room, stats enhanced, monitoring, reports, backups
- **Route:** `/admin`

### 6.13 Self-Publishing
- **Status:** Implemented (feature-flagged via `SELF_PUBLISHING`)
- **Location:** `app/publish/`, `components/publish/`, `lib/api/publish.ts`
- **Sub-features:** Book submission form, submissions list, upload URL generation
- **Routes:** `/publish`, `/library/submissions`

### 6.14 Gamification
- **Status:** Implemented (feature-flagged via `GAMIFICATION`)
- **Location:** `components/gamification/`, `components/challenges/`, `lib/api/gamification.ts`, `lib/hooks/use-gamification.ts`, `lib/stores/gamification-store.ts`
- **Sub-features:** Reading streaks, achievements, daily check-in, confetti, progress rings, reading challenges
- **Accessed via:** Profile page

### 6.15 Content Reporting
- **Status:** Implemented (feature-flagged via `CONTENT_REPORTING`)
- **Location:** `lib/api/report.ts`, `components/reader/report-dialog.tsx`
- **Sub-features:** Report books and reviews with reason selection

### 6.16 Reading Progress Sync
- **Status:** Partially Implemented (feature-flagged via `READING_PROGRESS_SYNC`, OFF by default)
- **Location:** `lib/api/reading-progress.ts`, `lib/hooks/use-reading-sync.ts`
- **Evidence:** Feature flag is OFF by default with comment "OFF until backend ships PUT/GET reading-progress"

### 6.17 Highlights
- **Status:** Partially Implemented (feature-flagged via `HIGHLIGHTS`, OFF by default)
- **Location:** `components/reader/highlight-overlay.tsx`, `components/reader/highlight-actions.tsx`, `lib/utils/highlights.ts`
- **Evidence:** Feature flag is OFF by default with comment "OFF until backend notes schema supports anchors"

### 6.18 PWA / Offline Support
- **Status:** Implemented
- **Location:** `public/sw.js`, `public/offline.html`, `public/manifest.json`, `components/service-worker-register.tsx`, `components/install-banner.tsx`, `components/offline-banner.tsx`, `lib/db/indexed-db.ts`
- **Sub-features:** Service worker registration, install prompt, offline detection, IndexedDB for library data

### 6.19 Design System Showcase
- **Status:** Implemented
- **Location:** `app/design-system/`, `components/ui/`
- **Sub-features:** Button, Input, Card, Skeleton, LoadingSpinner, EmptyState, ErrorState demos
- **Route:** `/design-system`

### 6.20 Analytics & Monitoring
- **Status:** Implemented
- **Location:** `components/analytics-wrapper.tsx`, `components/web-vitals-reporter.tsx`, `components/dev-analytics-toggle.tsx`, `sentry.*.config.ts`, `instrumentation.ts`
- **Sub-features:** Vercel Analytics, Sentry error tracking, Web Vitals reporting, dev analytics toggle

---

## 7. Routes, Pages, and Entry Points

| Route | Server Page | Client Component | Loading | Error | Layout | Auth Required | Feature Flag |
|-------|-------------|------------------|:-------:|:-----:|:------:|:-------------:|:------------:|
| `/` | page.tsx (client) | — (inline) | Yes | Yes | Root | Yes | — |
| `/auth` | page.tsx | page.client.tsx | Yes | No | Root | No | — |
| `/admin` | page.tsx | admin-container.tsx | Yes | Yes | Root | Yes | `ADMIN_EXTENDED` |
| `/bayan` | page.tsx | page.client.tsx | Yes | Yes | Root | No | `CHAT` |
| `/billing` | page.tsx | page.client.tsx | **No** | Yes | Root | Yes | `BILLING` |
| `/book/[id]` | page.tsx (generates metadata) | BookDetailContainer | Yes | Yes | Root | No | — |
| `/design-system` | page.tsx | page.client.tsx | Yes | Yes | Root | No | — |
| `/discover` | page.tsx | DiscoverScreen | Yes | Yes | Root | No | `DISCOVER_API` |
| `/explore` | page.tsx | page.client.tsx | Yes | Yes | Root | Yes | — |
| `/library` | page.tsx | page.client.tsx | Yes | Yes | Root | Yes | `LIBRARY` |
| `/library/submissions` | page.tsx | page.client.tsx | **No** | **No** | Root | Yes | `SELF_PUBLISHING` |
| `/offline` | redirect to /offline.html | — | **No** | **No** | Root | No | — |
| `/profile` | page.tsx | page.client.tsx | Yes | Yes | Root | Yes | `PROFILE_EXTENDED` |
| `/publish` | page.tsx | page.client.tsx | Yes | Yes | Root | Yes | `SELF_PUBLISHING` |
| `/reader` | page.tsx | page.client.tsx | Yes | Yes | Root | Yes | `READER` |
| `/requests` | page.tsx | RequestsContainer | Yes | Yes | Root | Yes | — |
| `/reviews` | page.tsx | page.client.tsx | Yes | Yes | **Yes** | Yes | `REVIEWS` |

**Middleware** (`middleware.ts`): Protects `/`, `/explore`, `/billing`, `/library`, `/profile`, `/requests`, `/reviews`, `/admin`. Public: `/auth`, `/bayan`, `/discover`, `/design-system`, `/publish`, `/book/*`, `/reader/*`.

---

## 8. UI and Shared Components

### 8.1 shadcn/ui Primitives (12 files)
| Component | File |
|-----------|------|
| Button | `components/ui/button.tsx` |
| Card | `components/ui/card.tsx` |
| Badge | `components/ui/badge.tsx` |
| Input | `components/ui/input.tsx` |
| Dialog | `components/ui/dialog.tsx` |
| Sheet | `components/ui/sheet.tsx` |
| DropdownMenu | `components/ui/dropdown-menu.tsx` |
| Skeleton | `components/ui/skeleton.tsx` |
| Toaster | `components/ui/sonner.tsx` |
| Toggle | `components/ui/toggle.tsx` |
| ErrorState | `components/ui/error-state.tsx` |
| EmptyState | `components/ui/empty-state.tsx` |

### 8.2 Root-Level Shared Components (20 files)
| Component | Purpose |
|-----------|---------|
| `AdaptiveImage` | Image with fallback handling |
| `AnalyticsWrapper` | Vercel Analytics integration |
| `AuthInit` | Auth initialization on mount |
| `BottomNav` | Mobile bottom navigation |
| `ContentErrorBoundary` | Class-based error boundary |
| `DesktopNav` | Desktop sidebar navigation |
| `DevAnalyticsToggle` | Dev-only analytics toggle |
| `FeatureDisabled` | Feature flag off state |
| `InstallBanner` | PWA install prompt |
| `LanguageInit` | Language/cookie initialization |
| `OfflineBanner` | Offline status banner |
| `PageTransition` | Framer Motion page transitions |
| `ScrollToTop` | Scroll-to-top button |
| `SegmentError` | Shared error UI for routes |
| `ServiceWorkerRegister` | SW registration |
| `Skeletons` | `BookCardSkeleton`, `BookGridSkeleton`, `BookDetailSkeleton` |
| `SubscriptionExpiryBanner` | Subscription expiry warning |
| `ThemeProvider` | next-themes provider |
| `ThemeToggle` | Light/dark toggle |
| `WebVitalsReporter` | Web Vitals tracking |

### 8.3 Shared UI Utilities
| Utility | File | Purpose |
|---------|------|---------|
| `cn()` | `lib/utils.ts` | Tailwind class merging |
| Animation variants | `lib/motion.ts` | Shared Framer Motion configs |
| `SettingsSection`, `Row`, `NavRow`, `BackButton`, `Modal` | `components/profile/settings/shared.tsx` | Profile settings shared components |

---

## 9. State and Data Systems

### 9.1 Zustand Stores (15 stores)
| Store | File | Domain |
|-------|------|--------|
| `useAuthStore` | `lib/stores/auth-store.ts` | Authentication, tokens, user |
| `useBookStore` | `lib/stores/book-store.ts` | Categories, trending, search |
| `useLibraryStore` | `lib/stores/library-store.ts` | Library books, collections |
| `useReaderStore` | `lib/stores/reader-store.ts` | Reader content, bookmarks, notes |
| `useRequestStore` | `lib/stores/request-store.ts` | Book requests |
| `useChatStore` | `lib/stores/chat-store.ts` | Chat messages, conversations |
| `useDiscoverStore` | `lib/stores/discover-store.ts` | Discovery content |
| `useReviewStore` | `lib/stores/review-store.ts` | Reviews, ratings |
| `useProfileStore` | `lib/stores/profile-store.ts` | User profile, stats, sessions |
| `useGamificationStore` | `lib/stores/gamification-store.ts` | Streaks, achievements |
| `useAdminStore` | `lib/stores/admin-store.ts` | Admin dashboard data |
| `useLanguageStore` | `lib/stores/language-store.ts` | Language, direction |
| `useUiStore` | `lib/stores/ui-store.ts` | Sidebar, modals, search overlay |
| `useSearchStore` | `lib/stores/search-store.ts` | Search query, filters, results |
| `useSubscriptionStore` | `lib/stores/subscription-store.ts` | Billing tiers, plan status |

### 9.2 React Hooks (31 hooks)
Each major feature domain has a dedicated hook that wraps API calls, store access, and component logic. See Section 6 for per-feature hook listings.

### 9.3 IndexedDB (Offline Persistence)
- **Database:** `bayan-library` (v2)
- **Stores:** savedBooks, collections, collectionBooks, recentBooks, downloadedBooks, downloadedContent, categoryColors
- **File:** `lib/db/indexed-db.ts` (252 lines)

### 9.4 Static Data
- **Category Colors:** `lib/data/category-colors.ts` — maps 40+ Arabic category names to colors/gradients
- **Category Icons:** `lib/data/category-icon-map.ts` — maps icon name strings to Lucide icons

### 9.5 Development Fixtures (9 files)
Mock data for development: books, categories, explore data, reader data, notifications, requests, reviews, profile, discover data, gamification. Loaded dynamically in dev only via `lib/utils/load-dev.ts`.

---

## 10. Frontend Services and Integrations

### 10.1 API Client Layer
- **Axios instance** (`lib/api/client.ts`) with:
  - Auth interceptors (attach Bearer token)
  - Token refresh with retry queue
  - Request/response transformation
  - Error normalization via `ApiError` class
- **20+ domain API modules** in `lib/api/`

### 10.2 WebSocket Client
- **File:** `lib/api/websocket.ts` (153 lines)
- **Purpose:** Real-time events (notifications, presence)
- **Features:** Auto-reconnect, singleton pattern, message handlers

---

## 11. External Services Used by the Frontend

| Service | Purpose | Configuration | Integration Files |
|---------|---------|---------------|-------------------|
| **Backend API** | Core data API | `NEXT_PUBLIC_API_BASE_URL` | `lib/api/client.ts` + all API modules |
| **Sentry** | Error tracking & monitoring | `NEXT_PUBLIC_SENTRY_DSN` | `sentry.client.config.ts`, `sentry.server.config.ts`, `sentry.edge.config.ts`, `instrumentation.ts` |
| **Vercel Analytics** | Web analytics | `@vercel/analytics` package | `components/analytics-wrapper.tsx` |
| **Google OAuth** | Social login | `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | `lib/hooks/use-google-signin.ts`, `components/bayan/auth/google-icon.tsx` |
| **Telegram Bot** | Social login | `NEXT_PUBLIC_TELEGRAM_BOT_USERNAME` | `lib/api/auth.ts`, `components/bayan/auth/telegram-login-button.tsx` |
| **Stripe** | Payment processing | Backend integration | `lib/api/billing.ts` |
| **OpenLibrary** | Book cover images | Image domain in next.config | `next.config.mjs` image patterns |
| **Archive.org** | Book content | Image domain in next.config | `next.config.mjs` image patterns |
| **Cloudflare R2** | Book storage | Image domain in next.config | `next.config.mjs` image patterns |
| **Anna's Archive** | Book metadata | Image domain in next.config | `next.config.mjs` image patterns |

---

## 12. Component Connections and Dependencies

### 12.1 Core Data Flow
```
API Layer (lib/api/*.ts)
    ↓ Axios interceptors (auth, refresh)
    ↓
Hooks (lib/hooks/*.ts) → Zustand Stores (lib/stores/*.ts)
    ↓
Components (components/*.tsx)
    ↓
UI Primitives (components/ui/*.tsx)
```

### 12.2 Authentication Flow
```
middleware.ts → checks the long-lived httpOnly bayan_refresh cookie (R7)
    ↓
AuthInit → loads user from tokens → useAuthStore
    ↓
useAuth hook → authApi.* → useAuthStore actions
    ↓
Auth screens (components/bayan/auth/*.tsx)
```

### 12.3 Navigation Flow
```
DesktopNav (sidebar) → route links
BottomNav (mobile) → route links
    ↓
app/layout.tsx → wraps all pages
    ↓
PageTransition (Framer Motion) → page animations
```

### 12.4 Theme & Language Flow
```
ThemeProvider (next-themes) → CSS variables
LanguageInit → sets dir, loads translations
    ↓
useLanguage() → t() function, direction
    ↓
All components consume via useLanguage()
```

### 12.5 Chat Data Flow
```
chatApi.sendMessage() → SSE stream
    ↓
lib/chat/stream-parser.ts → parseChatStreamEvent()
    ↓
useAIChat() hook → useChatStore
    ↓
PremiumMessageBubble, PremiumInputArea, etc.
```

### 12.6 Reader Data Flow
```
readerApi.getContent() → book paragraphs
    ↓
useReader() hook → useReaderStore
    ↓
VirtualizedParagraphList → HighlightOverlay → HighlightActionsPopover
    ↓
BookmarkList, NotesPanel, TranslationPanel, TocDrawer
```

---

## 13. Major Data Flows

### 13.1 Book Exploration
```
User search → useSearch() → booksApi.search() → useSearchStore → SearchResultsScreen
User category click → URL /explore?category=X → CategoryBrowseView → booksApi.search()
Book click → /book/[id] → BookDetailContainer → useBookDetail() → booksApi.getById()
```

### 13.2 Library Management
```
Page load → useLibrary() → libraryApi.getSavedBooks() → useLibraryStore → MyLibraryScreen
Save book → libraryApi.saveBook() → IndexedDB + store update
Collection CRUD → libraryApi.* → useLibraryStore → CollectionCard / CreateCollectionModal
```

### 13.3 Profile & Settings
```
Page load → useProfile() → profileApi.* → useProfileStore → ProfileScreen
Settings changes → accountApi.* → showToast/showError → ProfileFormModal, EmailPasswordModal, etc.
```

### 13.4 Admin Dashboard
```
Page load → useAdmin() → adminApi.*, adminSystemApi.*, adminSystemExtApi.* → useAdminStore → AdminContainer → 22 tab components
```

---

## 14. Hidden, Disabled, Legacy, Experimental, or Unused Components

### 14.1 Disabled Feature Flags (OFF by default)
| Feature | Flag | Reason |
|---------|------|--------|
| Highlights | `NEXT_PUBLIC_FEATURE_HIGHLIGHTS` | "OFF until backend notes schema supports anchors" |
| Reading Progress Sync | `NEXT_PUBLIC_FEATURE_READING_PROGRESS_SYNC` | "OFF until backend ships PUT/GET reading-progress" |

### 14.2 Feature-Flagged Features (ON by default)
All other features are ON by default but can be disabled via env vars: LIBRARY, READER, REVIEWS, NOTIFICATIONS, DISCOVER_API, PROFILE_EXTENDED, ADMIN_EXTENDED, CHAT, BILLING, GAMIFICATION, CONTENT_LICENSING, CONTENT_REPORTING, SELF_PUBLISHING.

### 14.3 Dev-Only Components
| Component | File | Purpose |
|-----------|------|---------|
| `DevAnalyticsToggle` | `components/dev-analytics-toggle.tsx` | Toggle analytics visibility (dev only) |

### 14.4 Dev Fixture System
- **9 mock data files** in `lib/dev-fixtures/`
- **Loaded dynamically** via `lib/utils/load-dev.ts` using `eval`-gated dynamic require
- **Used as fallback** in hooks when API calls fail in development
- **Files:** mock-data.ts, books.ts, discover.ts, explore-data.ts, reader-data.ts, notifications-data.ts, requests.ts, reviews-data.ts, profile-data.ts

### 14.5 Scripts (Build/Dev Tools)
| Script | Purpose |
|--------|---------|
| `validate-i18n-keys.mjs` | Validates i18n key consistency |
| `sync-i18n-locales.mjs` | Syncs locale files |
| `prune-i18n-dead-keys.mjs` | Removes unused i18n keys |
| `generate-sw-version.mjs` | Generates SW version hash |
| `e2e-test.sh` | E2E test runner script |
| `verify_live_backend.py` | Backend health check |

### 14.6 Documentation (Not Code, but Present)
19 documentation files in `/docs/` plus 7 audit/report markdown files in root. These are reference documents, not executable code.

### 14.7 No Confirmed Legacy Code
No evidence of deprecated components, old implementations, or intentionally dead code was found. The codebase appears to be actively maintained.

### 14.8 No Confirmed Orphaned Files
All component files are imported by at least one other file. No orphaned components were identified.

---

## 15. Complete Component Inventory

### Root-Level Components

**Component: AdaptiveImage**
- Category: Shared UI
- Purpose: Image component with fallback handling
- Location: `components/adaptive-image.tsx`
- Status: Implemented
- Evidence: Imported and used across explore and library components

**Component: AnalyticsWrapper**
- Category: Infrastructure
- Purpose: Vercel Analytics integration
- Location: `components/analytics-wrapper.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: AuthInit**
- Category: Infrastructure
- Purpose: Initializes auth state from tokens on mount
- Location: `components/auth-init.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: BottomNav**
- Category: Navigation
- Purpose: Mobile bottom navigation bar
- Location: `components/bottom-nav.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx, 7 route tabs

**Component: ContentErrorBoundary**
- Category: Error Handling
- Purpose: Class-based error boundary wrapping main content
- Location: `components/content-error-boundary.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx, wraps DesktopNav + PageTransition

**Component: DesktopNav**
- Category: Navigation
- Purpose: Desktop sidebar navigation
- Location: `components/desktop-nav.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: FeatureDisabled**
- Category: UI
- Purpose: Shown when a feature is disabled via feature flag
- Location: `components/feature-disabled.tsx`
- Status: Implemented
- Evidence: Used in admin, discover, library, publish, reader, reviews pages

**Component: InstallBanner**
- Category: PWA
- Purpose: PWA install prompt banner
- Location: `components/install-banner.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: LanguageInit**
- Category: Infrastructure
- Purpose: Sets language cookie, dir attribute, loads translations
- Location: `components/language-init.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: OfflineBanner**
- Category: PWA
- Purpose: Shows offline status
- Location: `components/offline-banner.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: PageTransition**
- Category: UI
- Purpose: Framer Motion page enter/exit animations
- Location: `components/page-transition.tsx`
- Status: Implemented
- Evidence: Wraps children in root layout.tsx

**Component: ScrollToTop**
- Category: UI
- Purpose: Scroll-to-top button
- Location: `components/scroll-to-top.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: SegmentError**
- Category: Error Handling
- Purpose: Shared error UI for route-level error.tsx files
- Location: `components/segment-error.tsx`
- Status: Implemented
- Evidence: Re-exported by 11 route error.tsx files

**Component: ServiceWorkerRegister**
- Category: PWA
- Purpose: Registers service worker
- Location: `components/service-worker-register.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: SubscriptionExpiryBanner**
- Category: UI
- Purpose: Warns about expiring subscription
- Location: `components/subscription-expiry-banner.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: ThemeProvider**
- Category: Infrastructure
- Purpose: next-themes provider wrapper
- Location: `components/theme-provider.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

**Component: ThemeToggle**
- Category: UI
- Purpose: Light/dark/system theme toggle
- Location: `components/theme-toggle.tsx`
- Status: Implemented
- Evidence: Used in profile settings

**Component: WebVitalsReporter**
- Category: Monitoring
- Purpose: Reports Core Web Vitals
- Location: `components/web-vitals-reporter.tsx`
- Status: Implemented
- Evidence: Referenced in root layout.tsx

### UI Primitives (shadcn/ui)

**Component: Button, Card, Badge, Input, Dialog, Sheet, DropdownMenu, Skeleton, Toaster, Toggle, ErrorState, EmptyState**
- Category: UI Primitives
- Purpose: Base UI building blocks from shadcn/ui
- Location: `components/ui/`
- Status: Implemented
- Evidence: All 12 files confirmed with exports

### Explore Feature

**Component: ExploreScreen, HeroSection, SmartSearchBar, TrendingCarousel, CategoryGrid, CategoryCard, CategoryResults, CategoryBrowseView, BookCard, BookPreviewSheet, BookDetailScreen, BookDetailContainer, BookDetailSkeleton, AdvancedFilterDrawer, RatingDisplay, YearRangeSlider, SearchResultsScreen**
- Category: Feature Component
- Purpose: Book exploration, search, and browsing
- Location: `components/explore/` (16 files)
- Status: Implemented
- Evidence: All components imported and used in explore page flow

### Discover Feature

**Component: DiscoverScreen, ContentRow, PersonalizedRow, SeasonalSection, GenreMoodBoard, AuthorSpotlight, BookCard, HorizontalScroller, Reveal**
- Category: Feature Component
- Purpose: Content discovery and recommendations
- Location: `components/discover/` (9 files)
- Status: Implemented
- Evidence: All components imported and used in discover page

### Library Feature

**Component: MyLibraryScreen, LibraryTabs, LibraryGrid, LibraryList, BookCard, BookOptionsMenu, CollectionCard, CollectionDetailScreen, CreateCollectionModal, AddToCollectionModal, RemoveBookModal**
- Category: Feature Component
- Purpose: User library and collection management
- Location: `components/library/` (12 files)
- Status: Implemented
- Evidence: All components imported and used in library page flow

### Reader Feature

**Component: ReaderContainer, ReaderScreen, ReaderToolbar, ReaderSettings, AudioControls, ReadingProgress, VirtualizedParagraphList, HighlightOverlay, HighlightActionsPopover, TranslationPanel, NotesPanel, NoteComposer, BookmarkList, TocDrawer, ReportDialog**
- Category: Feature Component
- Purpose: Book reading with annotations, translation, and TTS
- Location: `components/reader/` (15 files)
- Status: Implemented (highlights partially implemented, OFF by default)
- Evidence: All components imported and used in reader page flow

### Profile Feature

**Component: ProfileScreen, ProfileHeader, StatsDashboard, SettingsScreen, ActivityTimeline, SessionsScreen, ApiKeysScreen, PreferencesScreen, LoginHistoryScreen**
- Category: Feature Component
- Purpose: User profile and settings management
- Location: `components/profile/` (9 files)
- Status: Implemented
- Evidence: All components imported and used in profile page

**Component: SettingsSection, Row, NavRow, BackButton, Modal, ThemeSection, LanguageSection, NotificationPrefsSection, AccessibilitySection, EmailPasswordModal, TwoFactorModal, ProfileFormModal, FavCategoriesModal, ReadingHistoryModal, DataPermissionsModal, LegalModals, AccountDangerZone**
- Category: Feature Component
- Purpose: Settings modals and sections
- Location: `components/profile/settings/` (13 files)
- Status: Implemented
- Evidence: All components imported and used in settings screen

### Requests Feature

**Component: RequestsContainer, RequestsScreen, RequestCard, RequestProgress, RequestTimeline, NewRequestForm, EmptyState**
- Category: Feature Component
- Purpose: Book request management
- Location: `components/requests/` (7 files)
- Status: Implemented
- Evidence: All components imported and used in requests page

### Reviews Feature

**Component: ReviewForm, ReviewCard, ReviewList, StarRating**
- Category: Feature Component
- Purpose: Book reviews and ratings
- Location: `components/reviews/` (4 files)
- Status: Implemented
- Evidence: All components imported and used in reviews page

### Notifications Feature

**Component: NotificationsScreen, NotificationCard, NotificationBadge, NotificationPreferences**
- Category: Feature Component
- Purpose: User notifications
- Location: `components/notifications/` (4 files)
- Status: Implemented
- Evidence: All components imported and used in profile sub-screen

### Publish Feature

**Component: PublishContainer, SubmissionsScreen, SubmissionsList**
- Category: Feature Component
- Purpose: Self-publishing flow
- Location: `components/publish/` (3 files)
- Status: Implemented
- Evidence: All components imported and used in publish page

### Challenges Feature

**Component: ChallengesScreen**
- Category: Feature Component
- Purpose: Reading challenges
- Location: `components/challenges/challenges-screen.tsx`
- Status: Implemented
- Evidence: Component exists with full implementation

### Gamification Feature

**Component: AchievementCard, StreakBadge, ReadingChallengeCard, ConfettiBurst, ProgressRing**
- Category: Feature Component
- Purpose: Gamification widgets
- Location: `components/gamification/` (5 files)
- Status: Implemented
- Evidence: All components imported and used in profile page

### Chat Feature (Bayan AI)

**Component: LoadingSpinner, MarkdownRenderer**
- Category: Shared
- Purpose: Chat UI utilities
- Location: `components/bayan/` (root)
- Status: Implemented
- Evidence: Used across chat components

**Component: LoginScreen, RegisterScreen, WelcomeScreen, AuthLayout, VerifyEmailScreen, ForgotPasswordScreen, ResetPasswordScreen, Challenge2faScreen, OtpInput, PasswordStrength, LanguagePicker, TelegramIcon, TelegramLoginButton, GoogleIcon**
- Category: Feature Component
- Purpose: Authentication UI
- Location: `components/bayan/auth/` (14 files)
- Status: Implemented
- Evidence: All components imported and used in auth page flow

**Component: BayanPremiumScreen, PremiumMessageBubble, PremiumInputArea, PremiumSidebar, PremiumHeader, PremiumWelcomeScreen, PremiumTypingIndicator, PremiumQuickActions, PremiumCodeBlock, ConfirmDialog, ImagePreview, ErrorBanner, RenameConversationModal, SearchBarRow, ImageUploadButton**
- Category: Feature Component
- Purpose: AI chat premium UI
- Location: `components/bayan/premium/` (16 files)
- Status: Implemented
- Evidence: All components imported and used in bayan page

### Admin Feature

**Component: AdminContainer**
- Category: Feature Component
- Purpose: Admin dashboard container
- Location: `app/admin/admin-container.tsx`
- Status: Implemented
- Evidence: Full 397-line implementation with 22 tabs

**Component: OverviewTab, UsersTab, RequestsTab, AuditTab, AdminsTab**
- Category: Feature Component
- Purpose: Core admin tabs
- Location: `components/admin/tabs/` (5 files)
- Status: Implemented
- Evidence: All components imported and used in admin container

**Component: BulkUploadTab, IngestJobsTab, ContentReportsTab, SubmissionsTab, SystemHealthTab, SystemCacheTab, SystemConfigTab, SystemMonitorTab, SystemMaintenanceTab, SystemBackupTab, SystemServicesTab, SystemReportsTab, SystemControlTab, SystemStatsEnhancedTab, SystemQueueTab, SystemUsersTab, SystemAdminRoomTab**
- Category: Feature Component
- Purpose: Extended admin tabs (lazy-loaded)
- Location: `components/admin/` (17 files)
- Status: Implemented
- Evidence: All components imported via dynamic-tabs.tsx with React.lazy

---

## 16. Recommended Audit Units

### Unit 1: Authentication & Account Management
- **Components:** `components/bayan/auth/*`, `lib/api/auth.ts`, `lib/api/account.ts`, `lib/stores/auth-store.ts`, `lib/hooks/use-auth.ts`, `lib/hooks/use-google-signin.ts`, `app/auth/`, `middleware.ts`
- **Why together:** Authentication is a self-contained vertical — login flow, token management, session persistence, OAuth integrations, 2FA, and route protection all connect tightly
- **Dependencies:** `lib/api/client.ts` (token refresh), `lib/api/constants.ts` (storage keys), `lib/i18n/`
- **Related services:** Backend auth API, Google OAuth, Telegram Bot
- **Recommended scope:** Login/register flows, token refresh, session persistence, 2FA setup/verify/disable, email verification, password reset, OAuth flows, middleware auth check, error handling

### Unit 2: Book Exploration & Search
- **Components:** `components/explore/*`, `lib/api/books.ts`, `lib/hooks/use-search.ts`, `lib/hooks/use-categories.ts`, `lib/hooks/use-book-detail.ts`, `lib/stores/search-store.ts`, `lib/stores/book-store.ts`, `app/explore/`, `app/book/[id]/`
- **Why together:** Search, filtering, category browsing, and book detail are all part of the book discovery journey
- **Dependencies:** `lib/data/category-colors.ts`, `lib/data/category-icon-map.ts`, `lib/utils/explore-url.ts`, `lib/utils/search-suggestions.ts`, `lib/types/explore.ts`, `lib/types/books.ts`
- **Related services:** Backend books API, image CDNs (OpenLibrary, Archive.org, R2)
- **Recommended scope:** Search functionality, filter state management, URL sync, category navigation, book detail rendering, image handling, responsive layout

### Unit 3: AI Chat (Bayan)
- **Components:** `components/bayan/premium/*`, `components/bayan/loading-spinner.tsx`, `components/bayan/markdown-renderer.tsx`, `lib/api/chat.ts`, `lib/hooks/use-ai-chat.ts`, `lib/stores/chat-store.ts`, `lib/chat/stream-parser.ts`, `app/bayan/`
- **Why together:** The chat system is a self-contained vertical with its own streaming protocol, conversation management, and premium UI
- **Dependencies:** `lib/api/client.ts`, `lib/types/` (chat types inline in api/chat.ts)
- **Related services:** Backend chat API (SSE), image upload endpoint
- **Recommended scope:** SSE streaming, conversation CRUD, message reactions, image upload, voice input, markdown rendering, draft persistence, error handling, premium upsell

### Unit 4: Book Reader
- **Components:** `components/reader/*`, `lib/api/reader.ts`, `lib/hooks/use-reader.ts`, `lib/hooks/use-reading-sync.ts`, `lib/hooks/use-translation.ts`, `lib/hooks/use-audio-pronunciation.ts`, `lib/stores/reader-store.ts`, `lib/utils/reader-pagination.ts`, `lib/utils/highlights.ts`, `lib/types/reader.ts`, `app/reader/`
- **Why together:** The reader is the most complex single feature — content rendering, virtualization, bookmarks, notes, highlights, translation, TTS, and progress sync
- **Dependencies:** `lib/api/reader.ts`, `lib/api/reading-progress.ts`, react-virtuoso
- **Related services:** Backend reader API, reading progress API, translation endpoint
- **Recommended scope:** Content loading, paragraph rendering, virtualization, bookmark/note CRUD, highlight system, translation panel, audio controls, reader themes, progress tracking, offline content

### Unit 5: User Library & Collections
- **Components:** `components/library/*`, `lib/api/library.ts`, `lib/hooks/use-library.ts`, `lib/stores/library-store.ts`, `lib/db/indexed-db.ts`, `app/library/`
- **Why together:** Library management combines API data with offline IndexedDB persistence, collection CRUD, and multiple view modes
- **Dependencies:** `lib/db/indexed-db.ts` (offline), `lib/types/library.ts`
- **Related services:** Backend library API, IndexedDB
- **Recommended scope:** Save/unsave books, collection CRUD, grid/list views, sorting, search, offline sync, IndexedDB operations, add-to-collection flow

### Unit 6: Profile & Settings
- **Components:** `components/profile/*`, `components/profile/settings/*`, `lib/api/profile.ts`, `lib/api/account.ts`, `lib/hooks/use-profile.ts`, `lib/stores/profile-store.ts`, `app/profile/`
- **Why together:** Profile is a multi-screen hub with settings, sessions, API keys, notifications, and account management
- **Dependencies:** `lib/api/notifications.ts`, `lib/api/api-keys.ts`, `lib/i18n/`
- **Related services:** Backend profile API, account API, notifications API
- **Recommended scope:** Profile display, stats, activity timeline, session management, API keys, login history, theme/language settings, notification preferences, accessibility, email/password management, 2FA, favorite categories, legal modals, account deletion

### Unit 7: Admin Dashboard
- **Components:** `components/admin/*`, `components/admin/tabs/*`, `lib/api/admin.ts`, `lib/api/admins.ts`, `lib/api/admin-system.ts`, `lib/api/admin-system-extended.ts`, `lib/api/roles.ts`, `lib/hooks/use-admin.ts`, `lib/hooks/use-is-admin.ts`, `lib/stores/admin-store.ts`, `app/admin/`
- **Why together:** Admin is the largest single feature with 22 tabs, covering users, content, system health, and operations
- **Dependencies:** All admin API modules, role/permission checks
- **Related services:** All backend admin endpoints
- **Recommended scope:** Tab navigation, data fetching, user management, request management, audit log, system health, cache management, config, maintenance, monitoring, reports, backups

### Unit 8: Billing & Subscriptions
- **Components:** `app/billing/`, `lib/api/billing.ts`, `lib/hooks/use-subscription.ts`, `lib/stores/subscription-store.ts`, `components/subscription-expiry-banner.tsx`
- **Why together:** Billing is a self-contained feature with tier comparison, checkout, and invoice management
- **Dependencies:** `lib/api/billing.ts`
- **Related services:** Backend billing API, Stripe
- **Recommended scope:** Tier display, plan management, checkout flow, invoice history, subscription status, expiry handling

### Unit 9: Content Discovery & Requests
- **Components:** `components/discover/*`, `components/requests/*`, `lib/api/discover.ts`, `lib/api/requests.ts`, `lib/hooks/use-discover.ts`, `lib/hooks/use-requests.ts`, `lib/stores/discover-store.ts`, `lib/stores/request-store.ts`, `app/discover/`, `app/requests/`
- **Why together:** Both features focus on content acquisition — discovery for browsing new content, requests for asking for specific books
- **Dependencies:** `lib/types/discover.ts`, `lib/types/requests.ts`, `lib/utils/request-timeline.ts`
- **Related services:** Backend discover API, requests API
- **Recommended scope:** Discover data fetching, content rows, genre boards, request CRUD, timeline tracking

### Unit 10: Reviews & Gamification
- **Components:** `components/reviews/*`, `components/gamification/*`, `components/challenges/*`, `lib/api/reviews.ts`, `lib/api/gamification.ts`, `lib/api/report.ts`, `lib/hooks/use-reviews.ts`, `lib/hooks/use-book-reviews.ts`, `lib/hooks/use-gamification.ts`, `lib/stores/review-store.ts`, `lib/stores/gamification-store.ts`, `app/reviews/`
- **Why together:** Both features drive user engagement — reviews for community interaction, gamification for retention
- **Dependencies:** `lib/types/reviews.ts`, `lib/data/mock-data.ts`
- **Related services:** Backend reviews API, gamification API, report API
- **Recommended scope:** Review CRUD, rating distribution, helpful voting, streak tracking, achievements, daily check-in, challenges, confetti, progress rings

### Unit 11: Notifications
- **Components:** `components/notifications/*`, `lib/api/notifications.ts`, `lib/hooks/use-notifications.ts`
- **Why together:** Notifications are accessed from multiple screens but form a cohesive system
- **Dependencies:** `lib/api/websocket.ts`, `lib/types/notifications.ts`
- **Related services:** Backend notifications API, WebSocket
- **Recommended scope:** Notification list, grouping, badge, preferences, polling, WebSocket updates

### Unit 12: Publish (Self-Publishing)
- **Components:** `components/publish/*`, `lib/api/publish.ts`, `app/publish/`, `app/library/submissions/`
- **Why together:** Self-publishing is a small but distinct feature with its own API and flow
- **Dependencies:** `lib/api/publish.ts`
- **Related services:** Backend publish API
- **Recommended scope:** Submission form, file upload, submissions list

### Unit 13: Infrastructure & Cross-Cutting
- **Components:** All root-level shared components, `lib/utils.ts`, `lib/motion.ts`, `lib/feature-flags.ts`, `lib/i18n/`, `lib/types/api.ts`, `lib/api/client.ts`, `lib/api/constants.ts`, `lib/api/websocket.ts`, `middleware.ts`, `app/layout.tsx`, `components/ui/*`
- **Why together:** These are the foundational systems used by all features — API client, auth interceptors, i18n, theme, error handling, navigation, feature flags
- **Dependencies:** All features depend on these
- **Related services:** Sentry, Vercel Analytics, Google OAuth config
- **Recommended scope:** API client interceptors, token refresh, error normalization, i18n system, feature flags, theme system, navigation, error boundaries, PWA setup, security headers

### Unit 14: Testing Infrastructure
- **Components:** `tests/`, `vitest.config.ts`, `playwright.config.ts`, `tests/setup.ts`
- **Why together:** Understanding test coverage, patterns, and gaps is essential before individual feature audits
- **Dependencies:** All features are tested here
- **Recommended scope:** Test coverage analysis, test patterns, E2E coverage, mock strategies, setup configuration, coverage thresholds

---

## 17. Suggested Audit Order

1. **Unit 13: Infrastructure & Cross-Cutting** — Foundation for everything else
2. **Unit 1: Authentication & Account Management** — Security-critical, used by all protected routes
3. **Unit 2: Book Exploration & Search** — Core user-facing feature
4. **Unit 5: User Library & Collections** — Core user-facing feature with offline support
5. **Unit 4: Book Reader** — Most complex single feature
6. **Unit 6: Profile & Settings** — Multi-screen hub with many sub-features
7. **Unit 3: AI Chat** — Complex streaming feature
8. **Unit 8: Billing & Subscriptions** — Financial feature
9. **Unit 7: Admin Dashboard** — Largest single feature by component count
10. **Unit 9: Content Discovery & Requests** — Secondary features
11. **Unit 10: Reviews & Gamification** — Engagement features
12. **Unit 11: Notifications** — Cross-cutting feature
13. **Unit 12: Publish** — Smallest feature
14. **Unit 14: Testing Infrastructure** — Validate test coverage after all feature audits

---

## 18. Unknown or Unclear Areas

| Area | Status | Notes |
|------|--------|-------|
| Backend API contract completeness | Requires Further Inspection | Frontend types may not fully match backend responses |
| Service Worker caching strategy | Requires Further Inspection | `public/sw.js` was listed but not fully inspected |
| Lighthouse CI effectiveness | Requires Further Inspection | `.lighthouserc.js` configured but actual run results unknown |
| E2E test coverage gaps | Requires Further Inspection | 24 E2E files exist but coverage breadth unclear |
| Dev fixture usage boundaries | Requires Further Inspection | 9 fixture files exist; exact fallback behavior in production unknown |
| `pwa.spec.ts` and `rtl.spec.ts` coverage | Requires Further Inspection | E2E tests for PWA and RTL exist but scope unclear |
| `lib/data/category-colors.ts` completeness | Requires Further Inspection | Maps 40+ Arabic categories but may not cover all backend categories |

---

## 19. Final Complete Frontend Map

```
┌─────────────────────────────────────────────────────────────────┐
│                      BAYAN FRONTEND                             │
│                  Next.js 16 + React 19                          │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─── INFRASTRUCTURE ──────────────────────────────────────┐   │
│  │ App Router (17 routes)                                  │   │
│  │ Root Layout (providers, nav, error boundaries)          │   │
│  │ API Client (Axios + interceptors + token refresh)       │   │
│  │ Auth Middleware (cookie check)                          │   │
│  │ i18n System (10 locales, RTL support)                   │   │
│  │ Feature Flags (15 runtime flags)                        │   │
│  │ Theme System (next-themes + Tailwind CSS v4)            │   │
│  │ PWA (Service Worker + IndexedDB + offline)              │   │
│  │ Error Handling (boundaries + ApiError + SegmentError)   │   │
│  │ Animations (Framer Motion 12)                           │   │
│  │ Monitoring (Sentry + Vercel Analytics + Web Vitals)     │   │
│  │ UI Primitives (shadcn/ui 12 components)                 │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─── FEATURES ────────────────────────────────────────────┐   │
│  │                                                         │   │
│  │  Auth (14 components)                                   │   │
│  │  Explore (16 components)                                │   │
│  │  Discover (9 components)                                │   │
│  │  Library (12 components)                                │   │
│  │  Reader (15 components)                                 │   │
│  │  Chat/Bayan (18 components)                             │   │
│  │  Profile/Settings (22 components)                       │   │
│  │  Requests (7 components)                                │   │
│  │  Reviews (4 components)                                 │   │
│  │  Notifications (4 components)                           │   │
│  │  Publish (3 components)                                 │   │
│  │  Billing (inline in page)                               │   │
│  │  Admin (22 components)                                  │   │
│  │  Gamification (5 components)                            │   │
│  │  Challenges (1 component)                               │   │
│  │  Design System (12 UI components)                       │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─── STATE & DATA ────────────────────────────────────────┐   │
│  │ 15 Zustand Stores                                       │   │
│  │ 31 React Hooks                                          │   │
│  │ 27 API Modules                                          │   │
│  │ 10 Type Definition Files                                │   │
│  │ 9 Utility Functions                                     │   │
│  │ 9 Dev Fixture Files                                     │   │
│  │ 2 Static Data Files                                     │   │
│  │ 1 IndexedDB Layer                                       │   │
│  │ 1 SSE Stream Parser                                     │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─── TESTING ─────────────────────────────────────────────┐   │
│  │ ~212 Test Files                                         │   │
│  │ 25 API Tests | 97 Component Tests                       │   │
│  │ 25 Hook Tests | 14 Store Tests                          │   │
│  │ 4 Page Tests | 7 Unit Tests                             │   │
│  │ 7 Utility Tests | 1 Chat Test | 1 DB Test               │   │
│  │ 24 E2E Tests (Playwright)                               │   │
│  │ 7 System Integration Tests                              │   │
│  │ Coverage Thresholds: 59% stmt | 47% branch | 55% fn     │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─── EXTERNAL SERVICES ───────────────────────────────────┐   │
│  │ Backend API (NEXT_PUBLIC_API_BASE_URL)                  │   │
│  │ Google OAuth | Telegram Bot                             │   │
│  │ Stripe (billing)                                        │   │
│  │ Sentry (error tracking)                                 │   │
│  │ Vercel Analytics                                        │   │
│  │ OpenLibrary | Archive.org | Cloudflare R2 | Anna's      │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

**Report generated entirely from codebase inspection. No assumptions were made about features, components, or integrations without verified evidence from the actual code.**
