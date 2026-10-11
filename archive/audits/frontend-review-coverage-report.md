# Frontend Review Coverage Report

Generated: 2026-08-26  
Codebase: Bayan Frontend (Next.js 16 + React 19)  
Total source files: 358  
Files modified across 10 phases: 67 (19%)  
Files untouched: 291 (81%)

---

## 1. Untouched Feature Domains

### 1.1 Profile & Settings — 22 files
- `components/profile/activity-timeline.tsx`
- `components/profile/api-keys-screen.tsx`
- `components/profile/login-history-screen.tsx`
- `components/profile/preferences-screen.tsx`
- `components/profile/profile-header.tsx`
- `components/profile/profile-screen.tsx`
- `components/profile/sessions-screen.tsx`
- `components/profile/settings-screen.tsx` — **flagged as 1,390-line monolith (H5)**
- `components/profile/stats-dashboard.tsx`
- `components/profile/settings/accessibility-section.tsx`
- `components/profile/settings/account-danger-zone.tsx`
- `components/profile/settings/data-permissions-modal.tsx`
- `components/profile/settings/email-password-modal.tsx`
- `components/profile/settings/fav-categories-modal.tsx`
- `components/profile/settings/language-section.tsx`
- `components/profile/settings/legal-modals.tsx`
- `components/profile/settings/notification-prefs.tsx`
- `components/profile/settings/profile-form-modal.tsx`
- `components/profile/settings/reading-history-modal.tsx`
- `components/profile/settings/shared.tsx`
- `components/profile/settings/theme-section.tsx`
- `components/profile/settings/two-factor-modal.tsx`

### 1.2 Library — 12 files
- `components/library/add-to-collection-modal.tsx`
- `components/library/book-card.tsx`
- `components/library/book-options-menu.tsx`
- `components/library/collection-card.tsx`
- `components/library/collection-detail-screen.tsx`
- `components/library/create-collection-modal.tsx`
- `components/library/library-grid.tsx`
- `components/library/library-list.tsx`
- `components/library/library-tabs.tsx`
- `components/library/my-library-screen.tsx`
- `components/library/remove-book-modal.tsx`
- `components/library/types.ts`

### 1.3 Explore — 15 files
- `components/explore/advanced-filter-drawer.tsx`
- `components/explore/book-card.tsx`
- `components/explore/book-detail-container.tsx`
- `components/explore/book-detail-screen.tsx`
- `components/explore/book-detail-skeleton.tsx`
- `components/explore/book-preview-sheet.tsx`
- `components/explore/category-browse-view.tsx`
- `components/explore/category-grid.tsx`
- `components/explore/category-results.tsx`
- `components/explore/hero-section.tsx`
- `components/explore/rating-display.tsx`
- `components/explore/search-results-screen.tsx`
- `components/explore/smart-search-bar.tsx`
- `components/explore/trending-carousel.tsx`
- `components/explore/year-range-slider.tsx`

### 1.4 Discover — 10 files
- `components/discover/author-spotlight.tsx`
- `components/discover/book-card.tsx`
- `components/discover/content-row.tsx`
- `components/discover/discover-screen.tsx`
- `components/discover/genre-mood-board.tsx`
- `components/discover/horizontal-scroller.tsx`
- `components/discover/personalized-row.tsx`
- `components/discover/reveal.tsx`
- `components/discover/seasonal-section.tsx`

### 1.5 Auth — 14 files
- `components/bayan/auth/auth-layout.tsx`
- `components/bayan/auth/challenge-2fa-screen.tsx`
- `components/bayan/auth/forgot-password-screen.tsx`
- `components/bayan/auth/google-icon.tsx`
- `components/bayan/auth/language-picker.tsx`
- `components/bayan/auth/login-screen.tsx`
- `components/bayan/auth/otp-input.tsx`
- `components/bayan/auth/password-strength.tsx`
- `components/bayan/auth/register-screen.tsx`
- `components/bayan/auth/reset-password-screen.tsx`
- `components/bayan/auth/telegram-icon.tsx`
- `components/bayan/auth/telegram-login-button.tsx`
- `components/bayan/auth/verify-email-screen.tsx`
- `components/bayan/auth/welcome-screen.tsx`

### 1.6 Requests — 7 files
- `components/requests/empty-state.tsx`
- `components/requests/new-request-form.tsx`
- `components/requests/request-card.tsx`
- `components/requests/request-progress.tsx`
- `components/requests/request-timeline.tsx`
- `components/requests/requests-container.tsx`
- `components/requests/requests-screen.tsx`

### 1.7 Notifications — 4 files
- `components/notifications/notification-badge.tsx`
- `components/notifications/notification-card.tsx`
- `components/notifications/notification-preferences.tsx`
- `components/notifications/notifications-screen.tsx`

### 1.8 Reviews — 4 files
- `components/reviews/review-card.tsx`
- `components/reviews/review-form.tsx`
- `components/reviews/review-list.tsx`
- `components/reviews/star-rating.tsx`

### 1.9 Publish — 3 files
- `components/publish/publish-container.tsx`
- `components/publish/submissions-list.tsx`
- `components/publish/submissions-screen.tsx`

### 1.10 Gamification — 5 files
- `components/gamification/achievement-card.tsx`
- `components/gamification/confetti-burst.tsx`
- `components/gamification/progress-ring.tsx`
- `components/gamification/reading-challenge-card.tsx`
- `components/gamification/streak-badge.tsx`

### 1.11 Challenges — 1 file
- `components/challenges/challenges-screen.tsx`

### 1.12 Bayan Chat — 10 files (8 untouched)
- `components/bayan/loading-spinner.tsx`
- `components/bayan/markdown-renderer.tsx`
- `components/bayan/premium/code-block.tsx`
- `components/bayan/premium/confirm-dialog.tsx`
- `components/bayan/premium/header.tsx`
- `components/bayan/premium/quick-actions.tsx`
- `components/bayan/premium/rename-conversation-modal.tsx`
- `components/bayan/premium/sidebar.tsx`
- `components/bayan/premium/welcome-screen.tsx`

### 1.13 Reader — 11 files (untouched)
- `components/reader/bookmark-list.tsx`
- `components/reader/highlight-actions.tsx`
- `components/reader/note-composer.tsx`
- `components/reader/notes-panel.tsx`
- `components/reader/reader-container.tsx`
- `components/reader/reader-settings.tsx`
- `components/reader/reader-toolbar.tsx`
- `components/reader/reading-progress.tsx`
- `components/reader/report-dialog.tsx`
- `components/reader/toc-drawer.tsx`
- `components/reader/virtualized-paragraph-list.tsx`

### 1.14 Admin — 11 files (untouched)
- `components/admin/bulk-upload-tab.tsx`
- `components/admin/dynamic-tabs.tsx`
- `components/admin/system-config-tab.tsx`
- `components/admin/system-control-tab.tsx`
- `components/admin/system-maintenance-tab.tsx`
- `components/admin/system-services-tab.tsx`
- `components/admin/tabs/admins-tab.tsx`
- `components/admin/tabs/audit-tab.tsx`
- `components/admin/tabs/overview-tab.tsx`
- `components/admin/tabs/requests-tab.tsx`
- `components/admin/tabs/users-tab.tsx`

---

## 2. Created But Untested (4 files)

New code introduced during the 10-phase implementation with no corresponding test files:

| File | Missing Test |
|------|-------------|
| `lib/hooks/use-translation.ts` | No `tests/hooks/use-translation.test.ts` |
| `lib/hooks/use-audio-pronunciation.ts` | No `tests/hooks/use-audio-pronunciation.test.ts` |
| `components/reader/audio-controls.tsx` | No `tests/components/audio-controls.test.tsx` |
| `components/reader/translation-panel.tsx` | No `tests/components/translation-panel.test.tsx` |

---

## 3. Core Infrastructure Never Reviewed

### 3.1 App Routing Pages (58 of 63 untouched)

Only 3 page files were modified across all phases. The remaining 58 are untouched:

- `app/layout.tsx` — root layout, metadata, theme provider, auth init, error boundary
- `app/page.tsx`, `app/loading.tsx`, `app/error.tsx`, `app/global-error.tsx`, `app/not-found.tsx`, `app/globals.css`
- `app/auth/` — 3 files (page, loading, error)
- `app/admin/` — 3 files (page, loading, error)
- `app/bayan/` — 3 files (page, loading, error)
- `app/book/[id]/` — 3 files (page, loading, error)
- `app/billing/` — 2 files (page, error)
- `app/design-system/` — 4 files
- `app/discover/` — 3 files
- `app/explore/` — 4 files
- `app/library/` — 6 files (including submissions)
- `app/offline/` — 1 file
- `app/profile/` — 4 files
- `app/publish/` — 4 files
- `app/reader/` — 4 files
- `app/requests/` — 3 files
- `app/reviews/` — 5 files (including layout)

### 3.2 API Layer (23 of 27 untouched)

Only 4 API files were touched (chat.ts, client.ts, constants.ts, reader.ts). The remaining 23 are untouched:

- `lib/api/account.ts` — 15 methods, zero test coverage (H7)
- `lib/api/admin-system.ts` — 17 methods, zero test coverage (H8)
- `lib/api/admin-system-extended.ts` — 17 methods, zero test coverage (H8)
- `lib/api/admin.ts`
- `lib/api/admins.ts`
- `lib/api/api-keys.ts`
- `lib/api/auth.ts`
- `lib/api/billing.ts`
- `lib/api/books.ts`
- `lib/api/discover.ts`
- `lib/api/gamification.ts`
- `lib/api/index.ts`
- `lib/api/library.ts`
- `lib/api/notifications.ts`
- `lib/api/profile.ts`
- `lib/api/publish.ts`
- `lib/api/reading-progress.ts`
- `lib/api/refresh-instrumentation.ts`
- `lib/api/report.ts`
- `lib/api/requests.ts`
- `lib/api/reviews.ts`
- `lib/api/roles.ts`
- `lib/api/websocket.ts` — zero test coverage (H9)

### 3.3 Zustand Stores (14 of 15 untouched)

Only `reader-store.ts` was modified. All others are untouched:

- `lib/stores/admin-store.ts`
- `lib/stores/auth-store.ts`
- `lib/stores/book-store.ts`
- `lib/stores/chat-store.ts`
- `lib/stores/discover-store.ts`
- `lib/stores/gamification-store.ts`
- `lib/stores/language-store.ts`
- `lib/stores/library-store.ts`
- `lib/stores/profile-store.ts`
- `lib/stores/request-store.ts`
- `lib/stores/review-store.ts`
- `lib/stores/search-store.ts`
- `lib/stores/subscription-store.ts`
- `lib/stores/ui-store.ts`

### 3.4 Hooks (28 of 31 untouched)

Only 3 hooks were created/modified. All others are untouched:

- `lib/hooks/use-admin.ts`
- `lib/hooks/use-api-error.ts`
- `lib/hooks/use-auth.ts`
- `lib/hooks/use-book-detail.ts`
- `lib/hooks/use-book-reviews.ts`
- `lib/hooks/use-books.ts`
- `lib/hooks/use-categories.ts`
- `lib/hooks/use-dev-analytics.ts`
- `lib/hooks/use-discover.ts`
- `lib/hooks/use-gamification.ts`
- `lib/hooks/use-google-signin.ts`
- `lib/hooks/use-infinite-scroll.ts`
- `lib/hooks/use-install-prompt.ts`
- `lib/hooks/use-is-admin.ts`
- `lib/hooks/use-language.ts`
- `lib/hooks/use-library.ts`
- `lib/hooks/use-notifications.ts`
- `lib/hooks/use-profile.ts`
- `lib/hooks/use-reader.ts`
- `lib/hooks/use-reading-sync.ts`
- `lib/hooks/use-reduced-data.ts`
- `lib/hooks/use-requests.ts`
- `lib/hooks/use-reviews.ts`
- `lib/hooks/use-rtl.ts`
- `lib/hooks/use-search.ts`
- `lib/hooks/use-subscription.ts`
- `lib/hooks/use-theme-color.ts`
- `lib/hooks/use-web-vitals.ts`

### 3.5 Utils, Types, i18n Infra (all untouched)

- `lib/utils.ts` (root util)
- `lib/utils/explore-url.ts`
- `lib/utils/highlights.ts`
- `lib/utils/jwt.ts`
- `lib/utils/load-dev.ts`
- `lib/utils/reader-pagination.ts`
- `lib/utils/request-timeline.ts`
- `lib/utils/search-suggestions.ts`
- `lib/chat/stream-parser.ts`
- `lib/motion.ts`
- `lib/db/indexed-db.ts`
- `lib/data/category-colors.ts`
- `lib/data/category-icon-map.ts`
- `lib/i18n/index.ts`
- `lib/i18n/route-metadata.ts`
- All 11 type files in `lib/types/`
- All 9 dev-fixtures files

### 3.6 Config & Build Files (all untouched)

- `tsconfig.json`
- `eslint.config.mjs`
- `postcss.config.mjs`
- `playwright.config.ts`
- `vitest.config.ts`
- `Dockerfile`
- `.lighthouserc.js` — no audit was ever run against it
- `instrumentation.ts` — Sentry instrumentation
- `sentry.client.config.ts`
- `sentry.server.config.ts`
- `sentry.edge.config.ts`
- `components.json` — shadcn/ui config
- `.env.example`
- `middleware.ts` — auth guard only

### 3.7 UI Primitives (12 files, all untouched)

- `components/ui/badge.tsx`
- `components/ui/button.tsx`
- `components/ui/card.tsx`
- `components/ui/dialog.tsx`
- `components/ui/dropdown-menu.tsx`
- `components/ui/empty-state.tsx`
- `components/ui/error-state.tsx`
- `components/ui/input.tsx`
- `components/ui/sheet.tsx`
- `components/ui/skeleton.tsx`
- `components/ui/sonner.tsx`
- `components/ui/toggle.tsx`

### 3.8 Root Components (18 files, all untouched)

- `components/adaptive-image.tsx`
- `components/analytics-wrapper.tsx`
- `components/auth-init.tsx`
- `components/bottom-nav.tsx`
- `components/content-error-boundary.tsx`
- `components/desktop-nav.tsx`
- `components/dev-analytics-toggle.tsx`
- `components/feature-disabled.tsx`
- `components/install-banner.tsx`
- `components/language-init.tsx`
- `components/offline-banner.tsx`
- `components/page-transition.tsx`
- `components/scroll-to-top.tsx`
- `components/segment-error.tsx`
- `components/service-worker-register.tsx`
- `components/skeletons.tsx`
- `components/subscription-expiry-banner.tsx`
- `components/theme-provider.tsx`
- `components/theme-toggle.tsx`
- `components/web-vitals-reporter.tsx`

---

## 4. Unresolved Audit Flags

These issues were identified in AUDIT_REPORT.md but never addressed in any phase:

| ID | Severity | Description |
|----|----------|-------------|
| H5 | High | `settings-screen.tsx` is a 1,390-line monolith that should be split into focused components |
| H6 | High | Missing `generateMetadata` for `/book/[id]` — SEO penalty |
| M1 | Medium | 14 page routes missing `metadata` exports (no title, description, OG tags) |
| M2 | Medium | `Set` in Zustand state causes referential inequality in `admin-store.ts` |
| M4 | Medium | Unused imports across multiple files |
| M5 | Medium | Inconsistent error handling patterns in API layer |
| M6 | Medium | Missing loading states in several page transitions |
| M7 | Medium | No debounce on search inputs in explore/library |
| M8 | Medium | Missing skeleton loaders in discover/personalized rows |
| M9 | Low | Console.log statements left in production code |
| M10 | Low | Inconsistent date formatting across components |

---

## 5. Phase-by-Phase Coverage Assessment

### Phase 1: Fix Tests
- **Covered:** Fixed 7 failing unit tests (use-reader, engagement-flow, use-google-signin, use-book-detail, redirect, error-state, bayan-error-state, chat-t31)
- **Not covered:** No coverage expansion; purely fix-only

### Phase 2: i18n
- **Covered:** Added missing keys to zh.json + all 9 locales
- **Not covered:** Did not audit key completeness in en.json; did not verify semantic correctness of translations

### Phase 3: Chat Images
- **Covered:** Created image-upload-button, image-preview, types, input-area integration, tests
- **Not covered:** Did not touch chat-store.ts, markdown-renderer.tsx, code-block.tsx, sidebar.tsx, header.tsx, rename-conversation-modal.tsx, confirm-dialog.tsx, quick-actions.tsx, welcome-screen.tsx

### Phase 4: Reader Translation
- **Covered:** Created translation-panel.tsx, use-translation.ts, reader-store TranslationState, highlight-overlay integration, reader-api translateText
- **Not covered:** 11 reader components untouched (reader-container, reader-settings, reader-toolbar, virtualized-paragraph-list, bookmark-list, notes-panel, note-composer, toc-drawer, reading-progress, report-dialog). Zero tests for new translation components.

### Phase 5: Audio Pronunciation
- **Covered:** Created audio-controls.tsx, use-audio-pronunciation.ts, reader-screen integration
- **Not covered:** Zero tests written for new audio components

### Phase 6: Feature Flags
- **Covered:** Flipped all 6 Tier 2 flags to enabled. Added E2E tests for gamification, publishing, reporting
- **Not covered:** Did not test content licensing, highlights, reading progress sync, self-publishing flows in E2E

### Phase 7: Performance
- **Covered:** Added startTransition to explore-screen and admin-container. Added AVIF/WebP image formats. Added performance budgets to next.config.mjs. Verified existing dynamic imports
- **Not covered:** Did not optimize bundle splitting (react-markdown not dynamically imported). Did not run actual Lighthouse. Did not add useMemo to explore-screen (documented as recommendation). Did not audit service worker.

### Phase 8: Accessibility
- **Covered:** Added aria-labels, scope=col, aria-live regions, progressbar roles across 12 admin tabs and explore-screen
- **Not covered:** Did not touch auth (14 files), library (12 files), profile (22 files), discover (10 files), reader (11 files), notifications (4 files), publish (3 files), reviews (4 files), requests (7 files), bottom-nav.tsx, desktop-nav.tsx, 12 UI primitives. No keyboard navigation audit. No screen reader testing. No color contrast verification.

### Phase 9: Security
- **Covered:** Hardened CSP, added URL scheme validation, removed rehype-raw, fixed auth redirect sanitization, removed token preview from console.error, moved profile/chat data to sessionStorage
- **Not covered:** Did not review all 23 API modules for input validation. Did not audit all localStorage/sessionStorage usage. Did not verify BroadcastChannel leak patterns. Did not run dependency audit fixes. Did not test XSS vectors. Did not review CSRF protection.

### Phase 10: Integration Testing
- **Covered:** Added 429 retry to fetchWithAuth, fixed chat ApiError, added endpoint-coverage.spec.ts with 5 new E2E helpers
- **Not covered:** Did not run tests against live backend. Did not test WebSocket connection. Did not test email verification flow. Did not test concurrent login. Did not test rate limiting. Did not test token refresh lifecycle. Did not test admin CRUD with authenticated user.

---

## 6. Summary: Highest-Priority Untouched Areas

### A. Zero-Test-Created Code (4 files)
New code introduced during implementation with no tests:
1. `lib/hooks/use-translation.ts`
2. `lib/hooks/use-audio-pronunciation.ts`
3. `components/reader/audio-controls.tsx`
4. `components/reader/translation-panel.tsx`

### B. Entire Feature Domains (101 component files)
All components, hooks, and stores for these features were never reviewed:
- Profile/Settings: 22 files
- Explore: 15 files
- Auth: 14 files
- Library: 12 files
- Discover: 10 files
- Requests: 7 files
- Gamification: 5 files
- Notifications: 4 files
- Reviews: 4 files
- Publish: 3 files
- Challenges: 1 file

### C. Core Infrastructure (75+ files)
- 23 API modules (including websocket.ts with zero test coverage)
- 14 Zustand stores
- 28 hooks
- 11 type definition files
- 12 UI primitives
- 18 root components
- Root layout and all page routes

### D. Unresolved Audit Flags (10 issues)
- 2 High: settings monolith, missing SEO metadata
- 4 Medium: Set in state, unused imports, inconsistent error handling, missing loading states
- 2 Low: console.log in production, inconsistent date formatting
