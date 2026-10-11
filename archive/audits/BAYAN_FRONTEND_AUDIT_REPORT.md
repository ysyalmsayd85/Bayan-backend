Based on the report you created, give me a plan, divided into sections. Create a plan for the front-end and a separate section for the back-end so we can complete it during the linking phase between the two interfaces. Also, pay attention to the book scanning feature so the reader can type it correctly, and the book loading feature for offline reading. Other reader features include translation, the screen that appears when clicking on a word, audio for pronunciation, and other features.# Bayan Frontend — Complete Audit Report

**Audit Date: August 29, 2026**
**Repository: /workspaces/Bayan-frontend**
**Method: Read-only, evidence-based product-level frontend audit.** No project files were modified, deleted, or refactored. Every claim below is traced to repository source (file:line references). Items that could not be verified at runtime are explicitly marked **UNVERIFIED**. Test results were not invented — the test suite could not be executed because dependencies (`node_modules`) are not installed in this environment; exact failure output is reproduced in the Testing section.

---

## 1. Executive Summary

Bayan is an Arabic-first digital library platform. This repository is its **unified Next.js frontend** — a single application that merges what were originally eight independently-designed screens (library, explore, reader, discover, requests, AI assistant "Bayan", profile, admin) into one product. It connects to a real backend at `https://bayan-backend-production-d073.up.railway.app/api/v1` (default local: `http://localhost:8000/api/v1`).

**What it is:** a near-complete, polished app-shell + reader + AI-chat + admin console + library/discovery system, with 10-language i18n, PWA installability, offline reading, real API contracts (137 endpoints verified in `docs/handoff/verify_contract_report.txt`), and an unusually large test suite (~1,650 unit-test cases across 209 files plus 26 Playwright e2e specs).

**Headline verdict:** this is a *Production Candidate*, not a hobby prototype. The UI is ~90% complete, the wiring is real (not mock), but a small set of **backend-gated contracts remain pending** (highlight anchors, reading-progress sync, magic-link endpoints, 2FA status endpoint, chat message edit/delete, billing checkout/history, AI book-context fields), and the deployed offline-metadata cache has a cross-origin bug. Overall frontend completion ≈ **80%**.

---

## 2. System Overview

| Attribute | Value | Evidence |
|---|---|---|
| Product | Arabic digital library: explore, read, organize, AI-assist, admin | `README.md` |
| Framework | Next.js **16.2.6** (App Router), React **19**, TypeScript **5.7.3** | `package.json` |
| Rendering | Server Components (book detail SSR+ISR, admin shell) mixed with client components; `export const dynamic='force-dynamic'` where needed | `app/book/[id]/page.tsx`, `app/auth/page.tsx` |
| State | Zustand v5 (14 stores) + React hooks layer | `lib/stores/*`, `lib/hooks/*` |
| Styling | Tailwind CSS v4 + shadcn/ui primitives + custom design tokens (glass, shimmer, prose) in one `globals.css` | `app/globals.css`, `components.json` |
| UI components | shadcn/ui (`@base-ui/react`, cva, tailwind-merge), lucide-react icons, framer-motion | `package.json` |
| Data fetching | Axios client with auth interceptor + SSE streaming via `fetchWithAuth`; direct `fetch` for SSR book pages | `lib/api/client.ts`, `app/book/[id]/page.tsx` |
| Backend contract | OpenAPI 3.1 spec in-repo (`docs/handoff/openapi.json`, 16,453 lines) + `docs/handoff/API_CONTRACT.md` (2,174 lines) with a 137-endpoint verify report | `docs/handoff/*` |
| Auth | Email/password + OTP email verify, Google OAuth (implicit), Telegram widget, magic link (flag), 2FA (TOTP), email 2FA challenge, session refresh | `lib/api/auth.ts`, `components/bayan/auth/*` |
| Storage | sessionStorage (refresh token), in-memory (access token), IndexedDB (`bayan-library`, `downloadedContent`, translation cache), localStorage (reader settings, positions) | `lib/api/constants.ts`, `lib/db/indexed-db.ts` |
| i18n | 10 locales (ar, bn, en, es, fr, hi, pt, ru, ur, zh), ~1,555 keys each, RTL for ar/ur | `lib/i18n/*` |
| PWA | `public/manifest.json` + hand-written `public/sw.js` (precache, SWR API cache, offline page reading IndexedDB) | `public/manifest.json`, `public/sw.js`, `public/offline.html` |
| Error monitoring | Sentry (`@sentry/nextjs`, server/client/edge configs) | `sentry.*.config.ts` |
| Analytics | Vercel Analytics + custom `web-vitals-reporter` | `lib/hooks/use-web-vitals.ts` |
| Animations | framer-motion presets (`lib/motion.ts`) + CSS scroll animations + `AnimatePresence` with reduced-motion guard | `lib/motion.ts`, `components/page-transition.tsx` |
| Build/deploy | `next build` → `output:'standalone'`, `pnpm` workspaces, Dockerfile, automated bundle analyzer, postbuild SW version script | `next.config.mjs`, `Dockerfile`, `scripts/generate-sw-version.mjs` |
| CI | GitHub Actions: `ci.yml` (lint/tsc/coverage-gated vitest/build/audit), `e2e.yml` (staging-gated Playwright), `backend.yml` (Python backend) | `.github/workflows/*` |

---

## 3. Architecture

Layered architecture documented in `ARCHITECTURE.md`:

```
app/              Routes. Server shells + client page components, one folder per feature.
components/       Presentational + feature components grouped by domain
                  (ui/, bayan/, explore/, library/, discover/, reader/, admin/, profile/, …)
lib/
  api/            One typed API module per resource + shared axios client + contract registry
  hooks/          Stateful hooks (useReader, useDiscover, useProfile, useIsAdmin, useOnline, …)
  stores/         Zustand stores (reader, book, discover, admin, chat, …)
  i18n/           Locale dictionaries + RTL helpers + language detection
  security/       authz.ts — server-side admin-guard helpers (cosmetic client layer)
  types/          Shared domain types
  dev-fixtures/   Dev-only sample data (dead in production via eval('require') guard)
  utils/          Pure helpers (jwt, highlights, srs, reader-pagination, redirect sanitize, …)
tests/            Vitest unit/integration + Playwright e2e + system-flow suites
docs/handoff/     OpenAPI spec, API contract, verify report
```

**Key architectural decisions**
- **DRY API layer:** every backend call goes through one Axios instance (`lib/api/client.ts`) that owns the auth refresh funnel, 401 handling, in-flight dedupe, cross-tab token rotation (BroadcastChannel), and dev instrumentation. Streaming chat uses a separate `fetchWithAuth` path.
- **Contract registry:** `lib/api/contracts.ts` explicitly lists every feature whose behavior depends on a pending backend contract (`HIGHLIGHTS`, `READING_PROGRESS_SYNC`, `AUTH_REFRESH_COOKIE`, `AI_BOOK_CONTEXT`, `TWO_FA_STATUS`, `=verified` PRIVACY_PREFERENCES/ADMIN_RESTORE_BACKUP). It documents "blocked-on-backend" states honestly.
- **Dev fixtures are genuinely dev-only:** `lib/utils/load-dev.ts` checks `NODE_ENV !== 'development'` and uses `eval('require')` so fixtures never enter the production bundle. Production paths hit real APIs.
- **Code splitting:** 17+ admin tabs lazy-loaded via `next/dynamic` (`components/admin/dynamic-tabs.tsx`); reader sheets/panels are `ssr:false` dynamic imports; rich markdown lazy-loaded.
- **Client auth is a UX convenience, not security:** `lib/security/authz.ts`, `useIsAdmin`, and the `bayan_session` cookie check are cosmetic. Real authorization is documented as the backend's responsibility (T4.3).

---

## 4. Route Inventory

Route protection: `middleware.ts` redirects unauthenticated visitors (by opaque `bayan_session` cookie presence — existence check only) away from `/, /explore, /billing, /library, /profile, /requests, /reviews, /admin` to `/auth?redirect=...`. Public: `/auth, /bayan, /discover, /design-system, /publish`, plus `/book/*`, `/reader/*`, `/author/*`, `/vocabulary`.

| Route | Purpose | Auth | Implementation | API Integration | Status |
|---|---|---|---|---|---|
| `/` | Home/landing (categories, trending, search suggestions) | Protected (redirect /auth) | `app/page.tsx` client | `GET /categories`, `/discover` (trending) | ✅ Complete |
| `/auth` | Login/register/verify/reset/2FA/magic-link/Google — single client flow | Public | `app/auth/page.client.tsx` | `POST /auth/login`, `/register`, `/google`, `/telegram`, `/refresh`, `/verify-email`, `/forgot-password`, `/reset-password`, `/magic-link*` | ✅ Complete (magic-link contract ⚠️) |
| `/explore` | Book discovery: category tree, search, filters, sort | Protected | `app/explore/page.client.tsx` | `GET /categories`, `/books/search` | ✅ Complete |
| `/book/[id]` | Book detail (SSR + ISR), similar, reviews, download, report | Public | `app/book/[id]/page.tsx` + client container | `GET /books/{id}`, `/books/{id}/reviews`, `/books/search` | ✅ Complete |
| `/author/[name]` | Author page (search-by-name based) | Public | `app/author/[name]/page.tsx` → `AuthorScreen` | `GET /books/search?q={name}` | 🟡 Partial — functionally complete, but "author" is derived from search, not an author entity; no error/loading boundaries of its own |
| `/bayan` | AI assistant chat (SSE streaming, image upload, conversations) | Public (route), backend-authed | `app/bayan/page.client.tsx` | `POST /chat/send`, `/chat/images/upload`, `/chat/conversations`, `/chat/messages/{id}` etc. | ✅ Complete |
| `/library` | My library: saved/downloaded/recent tabs, collections | Protected | `app/library/page.client.tsx` | `GET/POST/DELETE /users/me/saved-books`, `/collections`, `/recently-viewed` (IndexedDB mirror) | ✅ Complete |
| `/library/submissions` | Standalone submissions list (self-publishing) | Protected | `app/library/submissions/page.client.tsx` | `GET /library/submissions` | ✅ Complete (flag-gated) |
| `/requests` | Book-request tracking with progress timeline | Protected | `app/requests/page.tsx` | `GET/POST/DELETE /requests` | ✅ Complete |
| `/discover` | Personalized discovery (trending, new arrivals, seasonal, genre moodboard) | Public | `app/discover/page.tsx` | `GET /discover` | ✅ Complete (personalization is genre-derived → 🟡) |
| `/reader` | In-book reader (virtualized paragraphs, settings, notes, translation, vocab) | Public (route), backend-authed | `app/reader/page.client.tsx` | `GET /books/{id}/content`, `/notes`, `/bookmarks`, `/translate`, `/vocabulary*`, `PUT/GET /users/me/reading-progress` | ✅ Complete |
| `/profile` | Profile, stats, activity, sessions, login history, settings, notifications, gamification | Protected | `app/profile/page.client.tsx` | `GET /users/me`, `/users/me/stats`, `/users/me/activity`, `/sessions`, `/api-keys`, `/users/me/notifications`, `/users/me/gamification` | ✅ Complete |
| `/reviews` | My reviews list/delete | Protected | `app/reviews/page.client.tsx` | `GET /reviews?user=me`, `DELETE /reviews/{id}` | ✅ Complete |
| `/design-system` | Internal component gallery | Public | `app/design-system/page.client.tsx` | none (static) | ✅ Complete |
| `/billing` | Subscription tiers, checkout, invoice history | Protected | `app/billing/page.client.tsx` | `GET /billing/tiers`, `/current`, `POST /billing/select`, `/billing/checkout`, `GET /billing/history` | ✅ Complete (D18 checkout/history ℹ️ PLANNED on backend) |
| `/admin` | Admin console — 22 tabs | Protected (flag + cookie; role gating cosmetic) | `app/admin/page.tsx`, dynamic tabs | ~45 admin endpoints under `/admin/*` | ✅ Complete (runtime contracts ⚠️ unverified) |
| `/publish` | Self-publishing submissions flow | Public (route), flag-gated, authed API | `app/publish/page.client.tsx` | `POST /library/upload-url`, `/library/submit` | ✅ Complete (flag-gated) |
| `/vocabulary` | SRS vocabulary review page | **No middleware gate** (backend 401s enforce auth) | `app/vocabulary/page.client.tsx` | `/vocabulary*` CRUD + review | 🟡 Partial — functional but unprotected route with no loading/error boundaries of its own |
| `/not-found`, `/error`, `/global-error` | 404 + page/global error boundaries | Public | `app/not-found.tsx`, `app/error.tsx`, `app/global-error.tsx` | — | ✅ Complete |

**Route-boundary coverage:** nearly every route has its own `loading.tsx`/`error.tsx` (Suspense skeletons + segment error boundaries). Exceptions: `/billing` (no loading.tsx), `/vocabulary` (none), `/author/[name]` (none, inherits root).

**Count:** 18 top-level routes + sub-routes, 65 files under `app/`, zero `route.ts` API handlers (the frontend calls the backend directly — no proxy).

---

## 5. Component Inventory (representative)

- **Shell/global:** `bottom-nav.tsx`, `desktop-nav.tsx`, `theme-provider.tsx`, `theme-toggle.tsx`, `language-init.tsx`, `auth-init.tsx`, `offline-banner.tsx`, `install-banner.tsx`, `subscription-expiry-banner.tsx`, `page-transition.tsx`, `scroll-to-top.tsx`, `service-worker-register.tsx`, `analytics-wrapper.tsx`, `web-vitals-reporter.tsx`, `content-error-boundary.tsx`, `segment-error.tsx`, `adaptive-image.tsx`, `skeletons.tsx`.
- **Auth (16):** `components/bayan/auth/*` — welcome, login, register, verify-email, forgot/reset password, magic-link, challenge-2fa, otp-input, password-strength, google-icon, telegram-login-button, telegram-icon, language-picker, auth-layout.
- **Reader (25):** `components/reader/*` — reader-container/screen/toolbar/settings (bottom sheet on mobile), reading-progress, toc-drawer, notes-panel, bookmark-list, highlight-overlay/actions, note-composer, translation-panel/popup, word-details-panel/sheet/content, virtualized-paragraph-list, review-session, report-dialog, audio-controls, pronunciation-button.
- **Chat/AI (17):** `components/bayan/premium/*` — sidebar, header, message-bubble (markdown, copy, reactions, edit), input-area (text/voice/book-context/mic), image-upload-button, image-preview, rename-conversation-modal, search-bar-row, quick-actions, typing-indicator, welcome-screen, error-banner, confirm-dialog, code-block.
- **Library (9):** library-grid/list/tabs, book-card, book-options-menu, my-library-screen, add-to-collection-modal, create-collection-modal, remove-book-modal, collection-card/detail.
- **Explore (15):** explore-screen, hero-section, category-grid/browse/results, smart-search-bar, search-results-screen, trending-carousel, advanced-filter-drawer, year-range-slider, rating-display, book-preview-sheet, book-detail-container/screen/skeleton.
- **Discover (10):** discover-screen, content-row, horizontal-scroller, book-card, personalized-row, genre-mood-board, seasonal-section, author-spotlight, reveal.
- **Profile (20+):** profile-header/screen, stats-dashboard, activity-timeline, settings-screen, settings/* (profile-form-modal, email-password-modal, two-factor-modal, notification-prefs, language-section, theme-section, accessibility-section, account-danger-zone, data-permissions-modal, fav-categories-modal, reading-history-modal, legal-modals, shared), sessions-screen, login-history-screen, api-keys-screen, preferences-screen.
- **Admin (24):** admin-container + 22 tab components + `system-tab-ui.tsx` (loading/error/refresh primitives).
- **Requests (5):** requests-container/screen, request-card, request-progress, request-timeline, new-request-form, empty-state.
- **Reviews (6):** review-card/form/list, star-rating, reviews layout.
- **Vocabulary (6):** vocabulary-page, word-card, filters, stats-bar, review-button, review-complete.
- **Notifications (4):** notification-badge/card, notifications-screen, notification-preferences.
- **Gamification (6):** achievement-card, confetti-burst, progress-ring, reading-challenge-card, streak-badge (used inside profile), plus `components/challenges/challenges-screen.tsx`.
- **UI primitives (10):** button, card, dialog, dropdown-menu, input, sheet, skeleton, badge, empty-state, error-state, toggle, sonner (toaster).

---

## 6. Feature Discovery & Status (master table)

Classification: **COMPLETE** = UI + logic + API + flow implemented. **PARTIAL** = important pieces missing/flag-gated/pending backend. **BROKEN** = exists but cannot work. **UNVERIFIED** = wired but runtime/contract unconfirmed. **MISSING** = does not exist.

### 6.1 Authentication & account
| Feature | Status | Evidence |
|---|---|---|
| Registration (name/tenant/email/password, strength meter) | ✅ COMPLETE | `components/bayan/auth/register-screen.tsx` → `POST /auth/register` (`lib/api/auth.ts:68`) → verify-email screen (`app/auth/page.client.tsx:175-178`) |
| Login (email+password) | ✅ COMPLETE | `login-screen.tsx` → `POST /auth/login` → getMe → sanitized redirect (`lib/utils/redirect.ts`) |
| Logout (revoke + local clean) | ✅ COMPLETE | `POST /auth/logout` (`auth.ts:92`), store reset, WS teardown (`auth-store.ts:122-143`) |
| Session persistence & restore | ✅ COMPLETE | `auth-store.ts:149-235` (refresh-token restore, single shared refresh, `GET /users/me`) |
| Token refresh funnel | ✅ COMPLETE | `client.ts:162-225`, dedupe queue, 401 retry-once, BroadcastChannel rotation |
| Email verification (OTP + resend timer) | ✅ COMPLETE | `POST /auth/verify-email` + `/confirm/resend`; no auto-login after verify (manual) |
| Password reset (forgot + reset w/ token) | ✅ COMPLETE | `POST /auth/forgot-password`, `/auth/reset-password` (`account.ts:120-126`) |
| Google OAuth (implicit id_token, nonce fail-closed) | 🟡 PARTIAL | `POST /auth/google`; flow works only when `NEXT_PUBLIC_GOOGLE_CLIENT_ID` set + nonce stored; vestigial `onCredential` callback (`use-google-signin.ts:17`) |
| Telegram login widget | ✅ COMPLETE (env-conditional) | hidden entirely when `NEXT_PUBLIC_TELEGRAM_BOT_USERNAME` unset; `POST /auth/telegram` |
| Magic link | ⚠️ UNVERIFIED | `POST /auth/magic-link`, `/auth/magic-link/verify` — **absent from OpenAPI spec**; flag defaults ON so button is live (`feature-flags.ts:19`) |
| 2FA enable/disable (TOTP, QR, recovery codes) | ✅ COMPLETE | `/users/me/2fa/setup|verify|disable` present in OpenAPI |
| 2FA login challenge | ✅ COMPLETE | `POST /auth/2fa` (challenge_token + code) |
| 2FA status endpoint | ⚠️ UNVERIFIED | `GET /users/me/2fa/status` **missing from OpenAPI**; degrades to setup view on failure |
| Account deletion | ✅ COMPLETE | `DELETE /users/me` (scheduled purge) → logout; password field is decorative (never sent, `use-profile.ts:249-255`) |
| Cookie-mode refresh (httpOnly) | 🔴 BLOCKED (by design) | `AUTH_REFRESH_COOKIE` contract `status: 'blocked'`; backend contract missing; `withCredentials` gap (`client.ts:339`) |
| API keys | ✅ COMPLETE | `GET/POST /api-keys`, `DELETE /api-keys/{id}`; plaintext-once reveal |
| Export my data | ✅ COMPLETE | `POST /auth/export-data` → JSON download |

### 6.2 Reader system
| Feature | Status | Evidence |
|---|---|---|
| Book/chapter content loading (real backend, EXTRACTING polling) | ✅ COMPLETE | `GET /books/{id}/content` (`lib/api/reader.ts:120`), timeout+retry (`use-reader.ts:90-104`); fixtures dev-only |
| Chapter list / TOC drawer / chapter tracking | ✅ COMPLETE | `toc-drawer.tsx`, `reader-screen.tsx:420-428` |
| Paragraph rendering (shared renderer, page anchors) | ✅ COMPLETE | `renderParagraph` (`reader-screen.tsx:435-515`) |
| Large-book virtualization (Virtuoso, threshold 500 ¶) | ✅ COMPLETE | `lib/utils/reader-pagination.ts:14`, `virtualized-paragraph-list.tsx` |
| Reading position save/restore (local) | ✅ COMPLETE | `reader-store.ts:114-143` (localStorage validate/clamp) |
| Reading-progress server sync | 🟡 PARTIAL (pending contract) | `PUT/GET /users/me/reading-progress` gated by `READING_PROGRESS_SYNC` flag, contract `pending` (`contracts.ts:49-62`) |
| Bookmarks CRUD + list + jump | ✅ COMPLETE | `GET/POST/DELETE /books/{id}/bookmarks`, optimistic w/ rollback |
| Notes/highlights create/delete/render | ✅ COMPLETE | `POST/GET/DELETE /books/{id}/notes` |
| Highlight anchors (cross-device) | 🟡 PARTIAL | anchors **local-only** (localStorage) until backend NoteOut includes `anchor` (contract `pending`) |
| Note recolour | 🟡 PARTIAL | **local-only** — no note-update endpoint exists in contract |
| Text selection (LTR + RTL ranges validated) | ✅ COMPLETE | `use-reader-selection.ts`, `lib/api/reader.ts:74-86` |
| Selection translation + tap-to-translate + cache | ✅ COMPLETE | `POST /translate`, IndexedDB 7-day TTL cache (1,000 cap) |
| Vocabulary / SRS review | ✅ COMPLETE | `/vocabulary*` full CRUD + `PATCH /vocabulary/{id}`, `/vocabulary/review`, local SRS math (`lib/utils/srs.ts`) |
| Pronunciation / audio | 🟡 PARTIAL | **browser `speechSynthesis` only**; API returns `audio_urls` but no network-audio playback engine is wired |
| Font size / themes / brightness / reader settings | ✅ COMPLETE | `bayan_reader_settings` persisted + clamped; day/night/warm/cool presets |
| RTL/LTR + CJK/Devanagari word handling | ✅ COMPLETE | `dir` set from locale; word-boundary split only for `zh` |
| Offline reading + downloads | ✅ COMPLETE | IndexedDB `downloadedContent`, SW `CACHE_BOOK` messages, offline.html fallback |
| Loading / error / EXTRACTING / empty states | ✅ COMPLETE | distinct states in `reader-container.tsx:35-85` |

### 6.3 Library & discovery
| Feature | Status | Evidence |
|---|---|---|
| Library tabs (saved / downloaded / recent) | ✅ COMPLETE | `library-store.ts:8-12`; recent = real IndexedDB `recentBooks` |
| Saved books / favorites sync + offline mirror | ✅ COMPLETE | `/users/me/saved-books` + IndexedDB mirror + confirmation + undo toast |
| Collections CRUD + add/remove books | ✅ COMPLETE | `/users/me/collections`, create/edit/modals, detail screen |
| Recently viewed | ✅ COMPLETE | `/users/me/recently-viewed` + local writes |
| Library reading-progress bars | 🟡 PARTIAL | best-effort, feature-flag-gated, pending sync contract |
| Discover home (trending/new/seasonal/authors) | ✅ COMPLETE | `GET /discover` + dev-fixture/offline fallbacks |
| Personalized discovery | 🟡 PARTIAL | "personalized" row is derived from first book's genre — no recommendation engine |
| Explore landing (categories + trending + suggestions) | ✅ COMPLETE | `GET /categories`, trending from `/discover` |
| Category tree browse + category results | ✅ COMPLETE | `CategoryBrowseView` + `GET /books/search?category_id=…` |
| Search (debounced, abortable, paged, infinite scroll) | ✅ COMPLETE | `GET /books/search` (`use-search.ts`), no prod fixture path |
| Multi-select filters | 🟡 PARTIAL | UI complete; **comma-joined single-value divergence** vs `/books/search` contract (`use-search.ts:16-31`) |
| Sort (relevance/title/year/rating) | ✅ COMPLETE | URL-state → API `sort` |
| Book detail (SSR metadata + JSON-LD, similar, reviews, download) | ✅ COMPLETE | `app/book/[id]/page.tsx`, `use-book-detail.ts` |
| Author page | 🟡 PARTIAL | search-based; works, not a true author entity page |
| Book request system (create/track/cancel, timeline, progress) | ✅ COMPLETE | `/requests` CRUD + `request-timeline.ts` |
| Self-publishing (upload, submissions) | ✅ COMPLETE (flag-gated) | presigned `/library/upload-url` → S3 PUT → `/library/submit` |
| Cover picker in publish flow | ❌ MISSING (documented by design) | backend `SubmitBookIn` has no cover field (`publish-container.tsx:37-40`) |

### 6.4 Chat & AI
| Feature | Status | Evidence |
|---|---|---|
| SSE streaming chat | ✅ COMPLETE | `POST /chat/send` + `SseLineBuffer` parser + rAF-batched flush (`chat-store.ts:102-139`) |
| New/auto-create conversations | ✅ COMPLETE | `POST /chat/conversations`, `conversation_done` event |
| Conversation sidebar (select/rename/pin/archive/delete) | ✅ COMPLETE | `chat.ts:197-224` |
| Server history + sessionStorage fallback | ✅ COMPLETE | `GET /chat/history` + `bayan_chat_history` fallback |
| Regenerate | ✅ COMPLETE | removes pair + resends, best-effort server delete |
| Edit user message | 🟡 PARTIAL | `PATCH /chat/messages/{id}` marked **BE contract pending** (`chat.ts:235-244`); local edit works |
| Delete message | 🟡 PARTIAL | `DELETE /chat/messages/{id}` BE pending; local optimistic |
| Clear conversation | ✅ COMPLETE | local clear + `DELETE /chat/history` |
| Copy message | ✅ COMPLETE | clipboard + feedback |
| Like/dislike/bookmark reactions | ✅ COMPLETE (gated on non-local ids) | `POST/DELETE /chat/messages/{id}/react` (D17 on backend ℹ️ PLANNED) |
| Image upload + rendering | ✅ COMPLETE (vision ⚠️ unverified) | 10 MB guard, `POST /chat/images/upload`, included in `images[]` |
| Book context attach + system persona | 🟡 PARTIAL | UI+payload complete but `system_prompt`/`book` **not declared in ChatSendIn** (contract `pending`) |
| Voice input (SpeechRecognition) | ✅ COMPLETE | with graceful no-op when unsupported |
| Export chat (.txt) | ✅ COMPLETE | Blob download |
| Share conversation | 🟡 PARTIAL | `navigator.share` with **no fallback** — silent no-op on desktop |
| Quick actions continue/improve/shorter/longer | ✅ COMPLETE | all wired, not dead buttons |
| In-message search + match highlight | ✅ COMPLETE | ordinals + scroll-into-view |

### 6.5 Profile & settings
| Feature | Status | Evidence |
|---|---|---|
| Edit name/bio | ✅ COMPLETE | `PUT /users/me/profile` |
| Avatar upload | ✅ COMPLETE | multipart `POST /users/me/avatar` |
| Change password (strength meter) | ✅ COMPLETE | `PUT /users/me/password` |
| Change email (2-step verify) / link email | ✅ COMPLETE | `POST /users/me/email/change` + `/confirm`; `POST /auth/link-email` |
| 2FA management | ✅ COMPLETE | setup/verify/disable + QR + recovery codes |
| Language & theme switching | ✅ COMPLETE (client-side; server sync UNVERIFIED) | language = client store only; theme via next-themes |
| Notification preferences (per-toggle optimistic) | ✅ COMPLETE | `GET/PUT /users/me/notification-preferences` |
| Notifications inbox (read-all/dismiss) | ✅ COMPLETE | `/users/me/notifications*` + realtime WS badge |
| Sessions list/revoke/revoke-all | ✅ COMPLETE | `/sessions`, `/sessions/{id}`, DELETE `/sessions` |
| Login history | ✅ COMPLETE | `GET /users/me/login-history` |
| Stats dashboard + activity timeline | ✅ COMPLETE | `/users/me/stats`, `/users/me/activity` |
| Gamification (streak, check-in, achievements) | 🟡 PARTIAL | wired in profile (`app/profile/page.client.tsx:82-109`), flag-gated; many gamification components orphaned (challenges) |
| Privacy-permissions / fav-categories / reading-history settings | 🟡 PARTIAL | fully coded but **dead by default** — their env flags are not defined in `.env.example` (`settings-screen.tsx:108,143,146`) |
| Install-app (PWA) control | ✅ COMPLETE | only when install prompt available |
| Payment methods shortcut | ✅ COMPLETE | routes to `/billing` |

### 6.6 Admin console (22 tabs)
Status: **✅ COMPLETE at UI+API level** for all 22 tabs — each has loading/empty/error/refresh states (`system-tab-ui.tsx`). Backend runtime contracts ⚠️ UNVERIFIED (cannot be exercised from this repo); authorization is documented as server-enforced, client gating is cosmetic.

Tabs: Overview, Users, Requests, Audit, Admins, Bulk upload, Ingest jobs, Content reports, Submissions, System health/services/cache/config/maintenance/control/users-online/queue/admin-room/stats-enhanced/monitoring/reports/backup.

Notable: destructive actions (cache flush, vacuum-db, backup restore, purge jobs) all have confirm dialogs. `ADMIN_RESTORE_BACKUP` gated behind flag.

### 6.7 Other
- **Reviews** — ✅ COMPLETE (create/list/delete/helpful, `/reviews`, `/reviews/{id}/helpful`, `/books/{id}/reviews`).
- **Billing/subscriptions** — ✅ COMPLETE UI; free-tier direct switch only; paid tiers force hosted checkout; no silent `select` fallback for paid (correct). ℹ️ `/billing/checkout` + `/billing/history` (D18) marked PLANNED in contract — frontend expects them (`billing.ts:63-71`).
- **Content licensing / reporting** flags — flag-gated (defaults ON in `.env.example`, off per README claim; see §12). Content-report admin tab present & wired.
- **Notifications realtime** — ✅ COMPLETE via single tested WebSocket client (`lib/api/websocket.ts`, exponential reconnect 1s→30s).

---

## 7. Feature Verification (11-point checklist — abridged)

Method applied to every feature: (1) UI exists → (2) logic wired → (3) correct endpoint+method → (4) endpoint present in contract → (5) request format correct → (6) response handled → (7) loading → (8) errors → (9) empty → (10) auth states → (11) flow completes.

**Verified end-to-end (UI→API→states→flow):** register→verify→login, login→refresh→session, logout, password reset, 2FA enable/challenge, reader content load→resume→bookmark→note→translate, search (debounce→abort→paging→infinite), saved-books add/remove, collections CRUD, chat stream→conversation→copy→regenerate, profile edit/avatar/password/email, notifications read/dismiss, sessions revoke, api-keys, requests create/track, publish upload→submit, all 22 admin tabs (UI contract), billing tiers/select.

**Identified gaps where UI≠function:** Google button without env (toast only), share-conversation no fallback, account-deletion password field decorative, `onCredential` dead callback, 3 env-gated settings rows invisible by default, admin gating cosmetic-only.

**Not runtime-verified (static audit):** every endpoint's live response shape outside the in-repo docs/handoff verification; e2e could not run in this environment.

---

## 8. Frontend ↔ Backend Compatibility Report

Backend source is not in this repo; compatibility is judged against `docs/handoff/openapi.json` + `API_CONTRACT.md` + `verify_contract_report.txt` (137/137 endpoints verified against `http://localhost:8000`). No backend endpoints are invented beyond those documents.

| Feature | Frontend call | Backend contract | Compatible | Status |
|---|---|---|---|---|
| Auth (login/register/refresh/google/telegram/logout/verify/forgot/reset) | `/auth/*` | present & verified | ✅ Yes | OK |
| Users (me/profile/stats/activity/preferences/avatar) | `/users/me/*` | present & verified | ✅ Yes | OK |
| 2FA setup/verify/disable | `/users/me/2fa/*` | present | ✅ Yes | OK |
| 2FA status | `GET /users/me/2fa/status` | **NOT in openapi** | ❌ No | GAP (degrades gracefully) |
| Magic link | `POST /auth/magic-link`, `/verify` | **NOT in openapi** | ❌ No | GAP (defaults ON) |
| Highlight anchors | `/books/{id}/notes` w/ anchor | **anchor not in backend schema**; no update endpoint | ❌ No | PENDING (`HIGHLIGHTS`) |
| Reading-progress sync | `GET/PUT /users/me/reading-progress*` | pending shape | 🟡 | PENDING (`READING_PROGRESS_SYNC`) |
| Cookie refresh mode | `POST /auth/refresh` (cookie) | contract absent | ❌ No | BLOCKED (`AUTH_REFRESH_COOKIE`) |
| Privacy prefs | `GET/PUT /users/me/preferences` | verified | ✅ Yes | VERIFIED |
| AI book context / persona | `POST /chat/send` body extras | `ChatSendIn` doesn't declare them | 🟡 | PENDING (`AI_BOOK_CONTEXT`) |
| Chat conversations | `/chat/conversations*` | not in 137-endpoint verify list | ⚠️ | UNVERIFIED |
| Chat message edit/delete/reactions | `PATCH/DELETE /chat/messages/{id}`, `/react` | D17 PLANNED | 🟡 | PENDING |
| Billing checkout/history | `POST /billing/checkout`, `GET /billing/history` | D18 PLANNED | 🟡 | PENDING (free-tier select verified) |
| Reader content/bookmarks/notes/translate | `/books/{id}/content`, `/bookmarks`, `/notes`, `/translate` | present (some older contract dump) | ⚠️ | UNVERIFIED runtime |
| Vocabulary | `/vocabulary*` | contract test asserts shape | ✅ | contract-tested |
| Search multi-value filters | comma-joined `category_id`/`language` | single-value contract | 🟡 | DIVERGENCE (documented) |
| Admin system endpoints | `/admin/system/*` | present (extended modules) | ⚠️ | UNVERIFIED runtime |
| Requests/collections/saved/reviews/notifications/admin | `/requests`, `/collections`, `/reviews`, `/users/me/notifications`, `/admin/*` | aligned with verified catalog | ✅ | OK |
| Offline book metadata | SW caches `/api/v1/books/{id}` (relative) | deployed API is **cross-origin** absolute | ❌ No | BUG (`sw.js:100,114`) |
| `downloaded` field | hardcoded `false` (`lib/api/library.ts:36,108`) | field missing on saved/recent responses | 🟡 | GAP (backend must add) |
| Search suggestions | derived live from trending | no `/books/suggestions` endpoint | 🟡 | GAP (documented) |

**Contract registry state (`lib/api/contracts.ts`):** 4 `pending` (HIGHLIGHTS, READING_PROGRESS_SYNC, AI_BOOK_CONTEXT, TWO_FA_STATUS), 1 `blocked` (AUTH_REFRESH_COOKIE), 2 `verified` (PRIVACY_PREFERENCES, ADMIN_RESTORE_BACKUP). Eight `.contract.test.ts` suites assert the request shapes the frontend emits.

---

## 9. Authentication & Account Flows (trace-level)

1. **Register:** `register-screen` → `POST /auth/register` → success → verify-email screen (60s resend) → OTP `POST /auth/verify-email` → "verified" splash → **manual login** (no auto-auth by design). Mid-tier fix would be auto-login.
2. **Login:** `login-screen` → `POST /auth/login` → either tokens (`TokenOut`) or 2FA challenge (response schema is `{}` in OpenAPI — shape only defined client-side) → getMe → `sanitizeRedirect` (blocks `//`, `\`, `http:`, `javascript:`).
3. **Session:** access token memory-only; refresh-token sessionStorage; `bayan_session=1` opaque cookie set by the client for middleware; backend enforces JWT on every call; single shared refresh with queue; `TOKEN_INVALID` → forced logout; BroadcastChannel cross-tab rotation.
4. **Logout:** `POST /auth/logout` best-effort revoke → clear tokens/cookie/WS → push `/auth`.
5. **Google:** implicit flow, nonce fail-closed, `POST /auth/google`. No PKCE (documented deferred to backend).
6. **2FA:** status → setup (QR `provisioning_uri`, recovery codes copy/download/ack) → verify → challenge at login.
7. **Deletion:** double-confirm + password (collected, **not transmitted**) → `DELETE /users/me` → `{scheduled, purge_at}` → logout.
8. **Weakest link:** magic link (endpoints not in contract but flag on), cookie-mode refresh (blocked), 2FA status endpoint (not in contract).

---

## 10. Broken & Missing Functionality

**BROKEN / cannot-work correctly**
1. **Cross-origin offline metadata cache** — `CACHE_BOOK`/`CACHE_BOOKS` write relative keys (`sw.js:100,114`) that never match the deployed absolute API origin; book metadata cached for offline is unreachable in production deployments.
2. **Feature-flag default-ON semantics** (`feature-flags.ts` uses `!== 'false'`) — HIGHLIGHTS and READING_PROGRESS_SYNC silently turn ON if env vars are omitted from a `.env.local`, enabling flows whose backend contract is pending.
3. **JSON-LD injection risk** — `app/book/[id]/page.tsx:59-76` injects unescaped backend `title`/`author`/`description` via `dangerouslySetInnerHTML` (a `</script>` breakout is possible if book metadata is ever attacker-influenced).

**MISSING**
- Network audio pronunciation engine (TTS-only).
- Publish cover picker (documented by design).
- Backend magic-link, 2FA-status, highlight-anchor, progress-sync, cookie-refresh contracts.
- Chat message edit/delete + reactions + billing checkout/history on backend (planned D17/D18).
- Privacy/fav-categories/reading-history settings visible by default (env flags undefined in `.env.example`).
- Note-update endpoint (recolour is local-only).

**DEAD / non-functional controls**
- "Continue with Google" when client ID unset (toast only).
- Conversation "share" on browsers without `navigator.share` (silent no-op).
- Account-deletion password field (never sent).
- `onCredential` Google callback (vestigial).
- Orphaned gamification/challenges components not mounted anywhere.

---

## 11. Internationalization

| Aspect | Finding |
|---|---|
| Locales | 10: ar, bn, en, es, fr, hi, pt, ru, ur, zh — ~1,552–1,556 leaf keys each; validator (`scripts/validate-i18n-keys.mjs`) passes; no locale is a literal copy of another |
| Missing keys | Zero actionable (only 6 unreferenced-key deltas: ar/en `reading.bookmark_page_label`, es `settings.accessibility.*` ×4 — none referenced by active `t()` calls) |
| Hardcoded text | Minimal & mostly justified (layout metadata, book-detail SEO strings are **Arabic for all locales**, offline-banner fallbacks, design-system samples) |
| RTL | Only ar/ur; `dir` set pre-hydration (`public/init-language.js`) + SSR (`app/layout.tsx`) + re-sync (`language-init.tsx`); logical props + `rtl:` variants used well |
| Language detection | Cookie `bayan_language` → Accept-Language on first visit (`middleware.ts` C-012); **cold-start precedence bug**: `init-language.js` checks localStorage→cookie while `language-store.ts` checks cookie→localStorage — first-paint language can differ |
| Dynamic switching | store-driven, instant; no server round-trip (server sync UNVERIFIED — not a backend feature) |
| Dates/numbers | Mostly `Intl` with app locale, but several `toLocaleDateString()` calls without locale arg → browser-locale output in admin/profile spots |
| Fonts | 7 Google fonts globally; per-locale `data-font` swap is done well; all font files shipped to all users |
| SEO | Localized titles/descriptions via `route-metadata.ts`; book pages hardcode Arabic title template |
| **Production readiness** | ✅ Functional and correct in-app; minor polish items (cold-start precedence, per-locale font/locale payload trimming, book-page SEO localization) remain |

---

## 12. PWA & Offline Capabilities

| Aspect | Status |
|---|---|
| Manifest (`public/manifest.json`) | ✅ Complete: name, RTL `lang/dir`, standalone, portrait, theme/background, 192+512 icons (any+maskable), screenshots |
| Service worker (`public/sw.js`) | ✅ Functional: precache app shell + offline.html; network-first nav → cache → `/offline.html`; SWR static; SWR API; `skipWaiting`/claim; versioned via `scripts/generate-sw-version.mjs` |
| Runtime caching of book metadata | 🔴 **Bug** — cross-origin cache-key mismatch (see §10) |
| Offline app experience | ✅ `public/offline.html` reads IndexedDB (library, downloads) + localStorage + renders offline library/detail/reader self-contained, AR/EN toggle |
| Offline reading | ✅ IndexedDB `downloadedContent` + `use-reader` offline path |
| Installability | ✅ `useInstallPrompt` + `InstallBanner` (dismissible), install control in profile |
| SW registration | ✅ production-only, best-effort, does not block rendering |
| Known limitation | Icons/published covers are remote URLs — not cached; Google fonts not intercepted (offline falls back to system fonts) |
| **Assessment** | Functionally configured and largely working; the cross-origin cache bug is the single meaningful defect |

---

## 13. Responsive & Mobile Experience

- **Mobile-first** throughout: `sm:` (185 uses), `md:` (23), `lg:` (39), `xl:` (1). Below 1024px a fixed bottom nav handles navigation; ≥lg a desktop nav.
- Reader: toolbar collapses, settings become a bottom sheet (`reader-settings.tsx` `side="bottom"`), drawers use side sheets, font-size auto scaling.
- Admin: tables wrapped in `overflow-x-auto`; tabs `flex-wrap`.
- Modals/forms: width-constrained, mobile-friendly.
- Likely-tension spots: install-banner uses physical `sm:right-4` (RTL edge), reader toolbar is dense on very narrow screens (~360px), bottom-nav + install banner overlap potential, admin tables degrade to horizontal scroll (acceptable).
- **Assessment:** solid responsive coverage; no obvious mobile breakage identified statically.

---

## 14. UI/UX Audit

**UI Quality: 88/100.** Reasons: consistent, cohesive glass design system with a single source of design tokens (`globals.css`); shadcn/ui primitives used uniformly; strong Arabic typography (Cairo/Reem Kufi) with per-locale font handling; RTL-correct layout; pleasant micro-animations with reduced-motion support. Deductions: several large unoptimized demo PNGs, minor physical-position RTL edges, occasional hardcoded strings.

**UX Quality: 82/100.** Reasons: loading skeletons for every route; error + retry + empty states nearly everywhere; offline banner and graceful offline fallbacks; undo toasts; confirm dialogs on destructive actions; accessibility-minded (skip link, focus styles, aria labels, axe e2e suite). Deductions: some settings invisible by default, cosmetic-only admin gating may confuse non-admins, chat share no-op, magic-link button can fail silently against current backend, no tour/onboarding for first-time users, no pull-to-refresh.

---

## 15. Code Quality / Technical Quality

**Strengths**
- Clean layering (route → component → hook → store → API module → types); domain folders.
- Single axios client owning refresh/error mapping; typed API modules per resource.
- Contract registry with explicit verified/pending/blocked status and matching tests.
- Deduped admin tabs, refactored reader hooks, unified types (recent commits 74424c6, 7b96470) — code debt actively paid down.
- Comprehensive docs: `ARCHITECTURE.md`, `PROJECT_MAP.md`, `DESIGN_SYSTEM.md`, handoff contracts.

**Weaknesses / debt**
- Large files: `reader-screen.tsx` (~770 lines), `admin-container.tsx`, `page.client.tsx` files (400-500+ lines) — monolith-by-feature, hard to test in isolation.
- Deliberate cross-domain duplication of `book-card`, `types`, `badge`/`button` (README documents it as intentional per-context copies) — costs maintainability.
- `feature-flags.ts` default-ON semantics is fragile (missing env var silently enables pending-contract features).
- Two parallel flag semantics (`!== 'false'` vs `=== 'true'` in `settings-screen.tsx`).
- Orphaned components (gamification, challenges) and dead code (`onCredential`, unused PNG fixtures).
- Runtime contracts for admin/chat v2 endpoints unverified against live backend.
- Light duplication of dev-fixture data across modules (by design but not centralized UI).

**TypeScript quality:** strong, typed domain models, discriminated unions for SSE events, strict mode, `tsc --noEmit` in CI. Occasional `any` in legacy screen files.

---

## 16. Performance

**Well-handled**
- Reader virtualization (Virtuoso, 500-¶ threshold, `increaseViewportBy`, `customScrollParent`) — the #1 perf lever for long books.
- Admin tabs lazy-loaded; reader sheets/panels `ssr:false` dynamic; markdown lazy.
- `next/image` avif/webp with remote-pattern allowlist; `AdaptiveImage` connection-aware quality.
- ISR for book pages (`revalidate: 300`), `force-dynamic` where needed.
- CSS-based scroll animations (moved off framer-motion per commit 6293c66); page transition respects `prefers-reduced-motion`.
- Web-vitals budgets wired into CI (`experimental.webVitals`).

**Concerns (mobile-impacting)**
- 7 Google fonts globally (Noto SC/Devanagari/Bengali preloaded for all users); Cairo+Inter both preloaded.
- i18n seed embeds current locale **+ full English** in the initial HTML (~160 KB+ extra on Arabic).
- Large locale JSON chunks (bn 124 KB, hi 119 KB) and ~30% unused keys (1,097 referenced of 1,555).
- Unoptimized `public/books|covers/*.png` (0.8–1.9 MB) reachable via plain `<img>`.
- framer-motion bundles across 39 client files.

**Mobile verdict:** likely acceptable on mid-tier devices; trim fonts/locale payloads for low-end/data-limited users.

---

## 17. Security

**Strong**
- Strict CSP (frame-ancestors none, object-src none, base-uri self, form-action self, img allowlist for book covers), HSTS preload, X-Frame-Options DENY, nosniff, Permissions-Policy, Referrer-Policy.
- Access token in **memory only** (never localStorage); refresh in sessionStorage (documented interim); target httpOnly SameSite=strict cookie (blocked on backend).
- Markdown sanitized via `rehype-sanitize`; `javascript:`/`data:` hrefs stripped.
- No `eval` in prod paths; dev-fixtures dead in production (`load-dev.ts` guard).
- Redirects sanitized; `withCredentials:false` by default; no secrets in repo (`.env` gitignored).
- Server-side authorization documented as backend's job; client layers are cosmetic.

**Weaknesses / must-be-enforced-server-side**
- Admin gating is client-cosmetic (`useIsAdmin`, cookie-presence) — **real role checks must exist on the backend**; the `/admin/system/*` modules assume backend enforcement.
- CSP relies on `unsafe-inline` for scripts (inline i18n seed + Google widget); no nonces/hashes.
- JSON-LD `dangerouslySetInnerHTML` on book metadata (§10) — escape string fields.
- No `Cross-Origin-Opener-Policy`/`Cross-Origin-Resource-Policy`.
- Frontend-only authorization is never treated as security (code comments agree).

---

## 18. Testing

**Inventory (unit-level, Vitest/jsdom):** 209 files, ~1,657 `it()` cases —
api 34 files (~306), components 103 (~582), hooks 28 (~318), stores 14 (~159), app 4 (~46), unit 10 (~56), system 7 (~113), utils 7 (~57), db 1 (~14), lib/i18n 1 (~6). Coverage thresholds enforced: statements 65%, branches 55%, functions 62%, lines 68% (`vitest.config.ts:31-36`), dev-fixtures excluded from coverage.

**E2E (Playwright):** 26 spec files (~172 tests) covering auth, 2FA, search, chat, billing, library, reader, reviews, profile, publish, notifications, vocabulary, i18n, RTL, accessibility (axe), PWA, admin + authorization + an endpoint/contract-verification matrix that writes `CONTRACT_MATRIX.md`. E2E requires a **live backend** (`STAGING_URL` or local `:8000`); the CI `e2e.yml` job is skipped when no staging secret is configured.

**CI:** `ci.yml` runs eslint + `tsc --noEmit` + coverage-gated `vitest run --coverage` + `pnpm audit`, then build; coverage regression fails the build.

**Actual run attempts (verbatim, no invention):**
```
$ pnpm vitest run --reporter=basic
  ERR_PNPM_RECURSIVE_EXEC_FIRST_FAIL  Command "vitest" not found
$ pnpm test
> vitest run
sh: 1: vitest: not found  →  ELIFECYCLE  Test failed
$ pnpm exec tsc --noEmit / eslint .  →  Command not found (both)
```
**Reason:** `node_modules` is absent in this environment (gitignored); network to the npm registry is available, and CI installs via `pnpm install --frozen-lockfile`. I did not install dependencies to honor the no-modification constraint. **Consequently no test results are claimed** — pass/fail is UNVERIFIED here; the codebase's breadth, thresholds, and CI wiring are documented as structured evidence only.

---

## 19. Completion Score (calculation)

Method: weighted judgment from the §6 feature matrix (69 audited features), route inventory, and §8 compatibility table. "Complete" features count 1.0, "partial/flagged" 0.55, "broken/gap" 0.2, "missing" 0.

- **UI Completion: 90%** — every intended screen/route exists and renders; only a handful of env-gated settings rows and orphaned gamification surfaces are invisible. (18/18 routes present; ~250 components; 22/22 admin tabs.)
- **Functional Completion: 76%** — most features work; the principled gaps (highlight anchors, progress sync, magic link contract, note recolour, network audio, billing D17/D18, feature-flag pitfalls) pull it down.
- **Backend Integration Completion: 80%** — 137 endpoints verified in docs; largest verified subset is auth/library/search/requests; pending = 4, blocked = 1, UNVERIFIED admin/chat-v2 runtime + magic-link/2FA-status gaps + SW cache bug.
- **UX Completion: 82%** — polish high; incomplete backend-gated flows and a few dead/silent controls keep it below 90.
- **Overall Frontend Completion: ≈ 80%** (average, with functional completion weighted highest as the product goal).

---

## 20. Production Readiness

| Dimension | Score | Basis |
|---|---|---|
| Architecture | 85/100 | Clean layering, contract registry, code-splitting, single-client design |
| Feature Completeness | 75/100 | §19; backend-gated gaps are the driver |
| UI | 88/100 | Consistent design system, strong Arabic/RTL typography, polish |
| UX | 80/100 | States everywhere; dead controls + invisible settings |
| API Integration | 78/100 | Real contracts, typed clients; pending/blocked items + SW cache bug |
| Performance | 78/100 | Virtualization/splitting/ISR excellent; fonts+locale payload heavy |
| Security | 78/100 | Strong CSP/token hygiene; unsafe-inline + JSON-LD edge + cosmetic admin |
| Testing | 82/100 | Exceptional breadth; not executable here; e2e needs live backend |
| Maintainability | 82/100 | Well-organized, documented; large monolith files + intentional duplication |
| Production Readiness | 75/100 | Single deploy config, web-vitals budgets, staging e2e gated on secrets; pending contracts + offline-cache bug block "ready" |

**Overall Frontend Score: 80/100**

---

## 21. Current Development Stage

**Production Candidate** (between Beta and Production Ready).

Why: The frontend is feature-complete, professionally engineered, contract-aware, and integrates with a real production backend (137 endpoints verified upstream; README documents a live deployment). It is well beyond a prototype/MVP — including PWA, i18n ×10, offline, admin console, and an e2e/contract-test apparatus. It is not yet **Production Ready** because (a) several backend-gated contracts are pending/blocked (highlights, progress sync, magic link, 2FA status, chat message ops, billing checkout/history), (b) the deployed offline book-cache is broken cross-origin, (c) the full live e2e/CI pass could not be confirmed in this audit, and (d) minor security-SEO-polish items remain.

---

## 22. Software Asset Valuation

**Assessment factors:** ~42,300 lines of TypeScript/TSX (app+components+lib) + ~28,000 lines of tests; 18 routes; ~250 components; 69 audited features of which ~50 complete; 10-language i18n; PWA+offline; real API contract; AI chat; SRS/vocabulary subsystem; 22-tab admin; heavy polish. **Counterweights:** no revenue/user base evidence in-repo; several flows depend on a separate backend; a subset of contracts pending; a few UI elements dead; niche market (Arabic digital library).

| Tier | USD | JOD (≈0.7090) |
|---|---|---|
| Conservative | $40,000 – $60,000 | ≈ JOD 28,000 – 43,000 |
| Realistic Market Value | $80,000 – $140,000 | ≈ JOD 57,000 – 99,000 |
| High-End Value | $180,000 – $300,000 | ≈ JOD 128,000 – 213,000 |

Rationale: buyers pay a fraction of replacement cost for an asset without bundled revenue/users (typical 20–30%). At ~$250k–$400k replacement (below), 30% ≈ $75k–$120k — matching the "realistic" band. "High-end" assumes the buyer values the reader/i18n/PWA engineering and the verified API contract package (e.g., an education/legacy-library vendor). No inflation was applied for raw file count.

---

## 23. Replacement Cost

Assumptions: build-to-spec rebuild of the same scope/quality incl. 10-locale i18n, PWA+offline, reader (virtualization/translation/SRS), AI chat (SSE), full admin, contract documentation, unit+e2e suite.

| Team profile | Team size | Duration | Engineering hours | Blended rate | Est. cost |
|---|---|---|---|---|---|
| Junior-heavy | 4 juniors + TL | ~5–6 months | ~4,000–4,500 h | $45–60/h | **$180,000 – $270,000** (≈ JOD 128k–191k) |
| Professional | 1 senior + 2 mid + 1 designer | ~4–5 months | ~3,200–3,600 h | $80–110/h | **$260,000 – $400,000** (≈ JOD 184k–284k) |
| Senior team | 2 seniors + designer/PM | ~3–4 months | ~2,600–3,000 h | $140–180/h | **$360,000 – $540,000** (≈ JOD 255k–383k) |

**Replacement Cost vs Current Market Value:** replacement ≈ **$260k–$400k (professional)** vs realistic market value ≈ **$80k–$140k** → a 3:1 to 3.5:1 discount, typical for an unaugmented code asset. The gap is the value of a finished, deployed, user-verified product.

---

## 24. Future Value

| State | Est. value (USD) | What justifies it |
|---|---|---|
| **Current State** | $80k – $140k | Feature-rich, polished, contract-documented, but backend-gated flows and offline bug |
| **After critical missing features are closed** | $150k – $240k | Ship remaining backend contracts (highlights sync, progress sync, magic link, 2FA status, chat ops, billing D17/D18), fix cross-origin SW cache, remove dead controls, make settings/features visible & working — this turns every "partial" into "complete", raising functional completion ~76%→92% |
| **Production Ready (+ deployed, verified, with users)** | $300k – $600k | Live verified deployment, green staging e2e + Lighthouse budgets, marketing/ onboarding, telemetry-driven iteration, and proven reliability raise it from "engineered asset" to "revenue-capable product"; for an enterprise buyer/licensee the reader+i18n+PWA stack becomes the platform layer for similar Arabic educational products |

---

## 25. Top 10 Remaining Tasks (ranked)

1. **Deliver the pending/blocked backend contracts (7 items)** — HIGHLIGHTS anchors + note-update, READING_PROGRESS_SYNC, magic-link endpoints, 2FA status, AI book-context fields, httpOnly refresh-cookie mode, chat message edit/delete/reactions + billing checkout/history. *Why:* ~8 features stay partial/blocked purely on the backend. *Effort:* backend work (front-end is written & contract-tested). *Effect:* functional + integration completion up ~15 pts → high value lift.
2. **Fix the cross-origin offline metadata cache in `sw.js`** (`sw.js:100,114` key by absolute API origin). *Why:* marks a shipped feature (offline book metadata) as non-functional in production. *Effort:* ~2–4 h. *Effect:* removes a "🔴 Broken" item → readiness +~3.
3. **Escape JSON-LD string fields in `app/book/[id]/page.tsx`.** *Why:* XSS breakout via malicious book metadata. *Effort:* ~1–2 h. *Effect:* security hardening.
4. **Confirm/align multi-value search filters with backend** (comma-joined vs single-value contract) or split requests. *Why:* multi-category browsing may silently drop results. *Effort:* 1–2 days incl. backend change/test. *Effect:* correct search UX.
5. **Fix language cold-start precedence** (`init-language.js` vs `language-store.ts`). *Why:* first-paint language mismatch / flash for returning users. *Effort:* ~2–4 h. *Effect:* UX + i18n polish.
6. **Wire network audio pronunciation (or gate behind feature flag honestly).** *Why:* reader promises pronunciation; currently TTS-only. *Effort:* 2–4 days. *Effect:* completes reader promise.
7. **Make the 3 env-gated settings rows (privacy/fav-categories/reading-history) visible by default via `.env.example` + consistent flag semantics.** *Why:* they are coded but invisible — dead product features. *Effort:* ~1 day. *Effect:* functional completion +.
8. **Trim font + i18n payloads** (per-locale `preload:false`, drop unused keys, single-language seed fallback strategy). *Why:* biggest measurable mobile slow-down on low-end devices. *Effort:* 2–3 days + Lighthouse. *Effect:* performance score +~5.
9. **Root out dead controls** (Google button env-gating with graceful invites, chat share fallback, account-deletion password removal or real send, remove `onCredential` dead path). *Effort:* 2–3 days. *Effect:* UX honesty.
10. **Run a full staging e2e + Lighthouse + a11y pass with the production backend and CI gated on it** (remove the "skipped if no staging secret" gap). *Why:* closes the only un-proven area of this audit. *Effort:* 1 week + backend stability. *Effect:* Production Ready certification.

---

## 26. Final Verdict

**What do I actually have right now?** A large, unusually complete Arabic-first digital-library *frontend product*: 18 routes, ~250 components, a real reader (virtualization, translation, SRS/vocabulary, offline downloads), an SSE AI assistant, a 22-tab admin console, full auth (email/OTP/Google/Telegram/2FA/magic-link-skeleton), 10 languages, PWA installability with an offline app shell, and a documented 137-endpoint API contract with ~1,650 unit tests + 26 e2e suites. It is real engineering — not a demo — but it is **frontend-complete rather than system-complete**: ~8 features are blocked on the separate backend's contracts, and no live e2e run was verifiable in this audit.

**Strongest features:** Reader (with offline reading), 10-locale i18n + RSS, the AI chat, the admin console breadth, and the testing/contract discipline — in that order.

**Weakest features:** highlight/reading-progress sync (backend-pending), magic link (unverified), network audio (missing), a few dead controls, and features hidden by un-maintained feature flags.

**Broken:** cross-origin offline book-metadata caching; JSON-LD injection edge; feature-flag default-ON foot-gun.

**Missing overall:** nothing structural — the missing pieces are backend contracts, one PWA bug, perf trimming, and production verification.

**Overall completion:** ≈ **80%** (UI 90 / Functional 76 / Backend-integration 80 / UX 82).

**Current stage:** Production Candidate. **Production readiness:** 75/100.

**Current software value:** ≈ **$80k–$140k USD**; **replacement cost:** ≈ **$260k–$400k USD** (professional team); **value after production-ready completion:** ≈ **$300k–$600k USD**.

---

## Direct Answers

- **Is this a real MVP?** Yes — it is well beyond MVP; it is a feature-complete production candidate.
- **Is it ready for Beta?** Yes — it is effectively in beta now; a live staging round with real users would certify it.
- **How much work remains before Production?** Small at the frontend layer: ~1 PWA bug fix, ~1 XSS-hardening pass, flag/perf/SEO polish (~2–3 focused weeks for a senior dev), plus the **backend contracts** (the real critical path) and one full staging e2e/Lighthouse pass.
- **Is the frontend commercially valuable?** Yes, as an engineered asset ($80k–$140k now, up to $600k once deployed with users), and as a product foundation for Arabic/regional digital libraries.
- **What is its strongest asset?** The combination of a genuinely complete reader + 10-language i18n + offline/PWA + a documented, contract-tested API surface — a rare "almost-shipped" package, not a toy.
- **What is its biggest weakness?** Coupling to a backend whose remaining contracts are the gap between "looks complete" and "actually complete" — plus the small but real offline-cache defect.
- **What would increase its value the most?** Shipping the outstanding backend contracts and green-flagging a live staging e2e + Lighthouse pass, turning "production candidate" into "production verified". That single milestone likely doubles the realistic market value.

---

## Final Assessment

**Overall Frontend Completion: 80%**

**Production Readiness: 75/100**

**Current Stage: Production Candidate**

**Current Estimated Software Value: $80,000 – $140,000 USD (≈ JOD 57,000 – 99,000)**

**Estimated Replacement Cost: $260,000 – $400,000 USD (≈ JOD 184,000 – 284,000)**

**Estimated Value After Production Readiness: $300,000 – $600,000 USD (≈ JOD 213,000 – 425,000)**

**Overall Verdict:** A near-complete, professionally engineered Arabic digital-library frontend at production-candidate stage — genuinely about 80% done as a product. It is substantially more than an MVP, visually and functionally impressive, and realistically worth roughly $80k–$140k today. It is not yet deployable-as-verified because roughly eight flows depend on backend contracts that remain pending/blocked (highlights sync, reading-progress sync, magic link, 2FA status, chat message ops, cookie-mode refresh, billing checkout/history), plus one real PWA caching bug and an unproven live CI/e2e run. Closing those — a focused 2–3 week sprint plus backend shipping — is what makes it a verified, production-ready product worth $300k+.