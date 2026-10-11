# Bayan Frontend — Deep Full-Surface Audit Report

**Project:** Bayan Library ("مكتبة بيان") — Next.js e-book / reading platform frontend
**Audited tree:** `Bayan-frontend-main/`
**Audit date:** 2026-09-20
**Scope:** All screens/routes, every button & interactive control, every interface, and every system-supported feature across the frontend codebase.

---

## 1. Executive Summary

The frontend is a single Next.js 16 (App Router) application that presents an Arabic-first, RTL-native digital library with a multilingual (10-language) UI. It is organized as a set of stitched-together feature "applets" — Explore/Discover, Reader, Library, Profile/Settings, Billing, Publish, Requests, Reviews, Vocabulary, Recommendations, a premium AI chat ("Bayan"), and a 23-tab Admin console — all wrapped in a shared shell (nav, theme, language, PWA, offline, notifications, telemetry).

### Key characteristics

| Dimension | Value |
|---|---|
| Framework | Next.js `16.3.3` (App Router), React 19, TypeScript 5.7 |
| Styling | Tailwind CSS v4 + `tw-animate-css`, CSS-variable design tokens |
| State | Zustand v5 (13 stores), `framer-motion` v12 for animation |
| Data layer | Axios API client + IndexedDB offline DB + WebSocket (notifications) + SSE streaming (AI chat) |
| UI primitives | Base UI (`@base-ui/react`) + `shadcn`-style wrappers (`components/ui/*`) |
| i18n | 10 locales (ar, en, zh, hi, es, fr, bn, ru, pt, ur); ~1,600 translation keys per locale; EN fallback; RTL/LTR switch |
| PWA | Manifest + service worker (`public/sw.js`) + install banner + offline first | 
| Quality gate | ESLint v10, Vitest (~110 component/hook/unit suites + API contracts), Playwright e2e, Lighthouse CI, axe-core |
| Telemetry | @sentry/nextjs, @vercel/analytics, Web Vitals reporter, dev-analytics toggle |
| Size | `app/` ≈ 4.1k LOC, `components/` ≈ 20.8k LOC, `lib/` (api+hooks+stores) ≈ 11.6k LOC |

### Route map (complete)

| Route | Screen | Primary file(s) |
|---|---|---|
| `/` | Home / Explore landing | `app/page.tsx` → `components/explore/explore-screen.tsx` |
| `/auth` | Auth state machine (8 screens) | `app/auth/page.client.tsx` |
| `/admin` | Admin console (23 tabs) | `app/admin/admin-container.tsx` |
| `/author/[name]` | Author books | `components/author/author-screen.tsx` |
| `/bayan` | Premium AI chat | `app/bayan/page.client.tsx` + `components/bayan/premium/*` |
| `/billing` | Plans & invoice history | `app/billing/page.client.tsx` |
| `/book/[id]` | Book detail | `components/explore/book-detail-*` |
| `/design-system` | Internal component showcase | `app/design-system/page.client.tsx` |
| `/discover` | Curated discovery feed | `components/discover/discover-screen.tsx` |
| `/explore` | Explore hub (4 modes) | `app/explore/page.client.tsx` |
| `/library` | My Library | `components/library/my-library-screen.tsx` |
| `/library/submissions` | Self-publishing submissions | `components/publish/submissions-screen.tsx` |
| `/profile` | Profile hub (7 screens) | `app/profile/page.client.tsx` |
| `/publish` | Self-publish form | `components/publish/publish-container.tsx` |
| `/reader?bookId=` | E-book reader | `components/reader/reader-screen.tsx` |
| `/recommendations` | AI book recommendations | `components/recommendations/recommendations-screen.tsx` |
| `/requests` | Book-request hub | `components/requests/requests-screen.tsx` |
| `/reviews` | My reviews | `components/reviews/*` |
| `/vocabulary` | Vocabulary + SRS review | `components/vocabulary/vocabulary-page.tsx` |

---

## 2. Application Shell & Global Infrastructure

### 2.1 Root layout (`app/layout.tsx`)
Belt-and-suspenders shell (mount order):
`ThemeProvider (next-themes)` → `LanguageInit` → `AuthInit` → `ContentErrorBoundary` → `DesktopNav` (lg+) → `SubscriptionExpiryBanner` → `<Suspense><PageTransition>{children}</PageTransition></Suspense>` → `InstallBanner` → `Toaster (sonner, bottom-center)` → `ServiceWorkerRegister` → `BottomNav` (mobile) → `OfflineBanner` → `ScrollToTop`. Below-the-fold telemetry each in `<Suspense fallback={null}>`: `AnalyticsWrapper`, `DevAnalyticsToggle`, `WebVitalsReporter`.

Notable:
- Per-request **CSP nonce** threaded from middleware (`x-nonce`) into every inline script and `<Script>` (nonce-based policy, H-3).
- **Server-rendered i18n seeding**: root layout resolves locale → embeds locale + EN fallback as `window.__BAYAN_I18N__` (`bayan-i18n-seed`) so the first client paint never shows raw translation keys; 7 Google fonts loaded per locale variant (`data-font`), RTL-aware.
- **Skip-to-content link** ("تخطي إلى المحتوى الرئيسي") present.
- WebSite JSON-LD with `SearchAction` → `/explore?q={query}`.
- Dev-only font-metrics probe script.

### 2.2 Navigation
Both navs hide on `/auth`, `/design-system`, `/reader`.

- **`components/desktop-nav.tsx`** (sticky top, `lg+`): brand "بيان" + items: Home (`/`), Discover (`/discover`), Library (`/library`), Vocabulary (`/vocabulary`, only when `FEATURE_FLAGS.VOCABULARY`), Bayan AI (`/bayan`), Profile (`/profile`), and **Admin** (`/admin`, only for admins). Active item = underline + `bg-primary/10`. Icons via lucide.
- **`components/bottom-nav.tsx`** (fixed bottom, `<lg`): identical item set; active indicator = top border-pill; safe-area padding.

### 2.3 Global cross-cut components
| Component | Behavior |
|---|---|
| `theme-provider.tsx` / `theme-toggle.tsx` | next-themes light/dark/system; class on `<html>` |
| `language-init.tsx` | Seeds language store from cookie `bayan_language` |
| `auth-init.tsx` | Runs `checkAuthState()` once at startup |
| `install-banner.tsx` | PWA A2HS prompt banner (`use-install-prompt`) |
| `offline-banner.tsx` | Fixed notice when `navigator` offline |
| `subscription-expiry-banner.tsx` | Warning when plan `expiring_soon`/`expired` |
| `page-transition.tsx` / `scroll-to-top.tsx` | Page fade + back-to-top ring button |
| `service-worker-register.tsx` | Registers `public/sw.js` (offline caching, IndexedDB-synced version) |
| `content-error-boundary.tsx` / `segment-error.tsx` / `app/error.tsx` / `global-error.tsx` | Error boundaries with "Try Again" (`reset()`) |
| `analytics-wrapper.tsx`, `dev-analytics-toggle.tsx`, `web-vitals-reporter.tsx` | Telemetry; dev-only toggle |
| `skeletons.tsx`, `loading-spinner.tsx` | Shared placeholders |

### 2.4 Shared UI primitives (`components/ui/*`)
- **`button.tsx`** — 7 variants (`primary`, `default`, `outline`, `secondary`, `ghost`, `destructive`, `link`) × 8 sizes (default/md/xs/sm/lg/icon/icon-xs/icon-sm/icon-lg); `loading` (spinner) and `ripple` props (CSS `.btn-ripple`); aria-busy on load.
- `card.tsx`, `badge.tsx`, `input.tsx`, `toggle.tsx` — presentational primitives.
- `dialog.tsx`, `sheet.tsx`, `dropdown-menu.tsx` — accessible overlays (used by settings modals, admin confirmations, chat sidebar).
- `empty-state.tsx`, `error-state.tsx`, `skeleton.tsx`, `sonner.tsx` — status surfaces.

---

## 3. Authentication Flow (`/auth`)

### 3.1 Route
`app/auth/page.tsx` (server, `force-dynamic`) injects the Google client id; `app/auth/page.client.tsx` is an 8-screen reducer with `AnimatePresence mode="wait"`.

**Controls overview (the whole flow):**
| Screen | Controls |
|---|---|
| `welcome` | LanguagePicker; **Continue with Google** (disabled → `auth.google_unavailable` if no client id); **Continue with email** → login; Telegram widget button (only if `TELEGRAM_BOT_USERNAME` set) |
| `login` | Email input (ltr, email type); Password input; **Forgot password?**; **Login** (primary, loading spinner); "Register" text link |
| `register` | Name; Tenant name; Email; Password + `PasswordStrength` meter; Confirm password; **Register** (gated on non-empty password); "Login" link |
| `verify` | 6-cell OTP; **Verify** (enabled at 6 digits); **Resend code** (60 s countdown `m:ss`); auto→login 2 s after success |
| `forgot_password` | Email input; **Send reset link**; **Back to login**; inline "sent" success state + Back |
| `reset_password` | New password; Confirm; **Reset password**; post-success "Back to login" (token via `?reset_token=`) |
| `challenge_2fa` | **Back** circular button; 6-cell OTP; **Verify** (custom) |
| `verified` | Static success (`h2`+`p`) |

**Auth components:**
- `login-screen.tsx`, `register-screen.tsx`, `verify-email-screen.tsx`, `forgot-password-screen.tsx`, `reset-password-screen.tsx`, `challenge-2fa-screen.tsx`, `welcome-screen.tsx`, `auth-layout.tsx` (glass card + brand glow).
- `language-picker.tsx` — listbox dropdown (role `listbox`/`option`, `aria-selected`, Check icon) syncing 10 languages.
- `otp-input.tsx` — 6 boxes, `inputMode=numeric`, RTL-aware arrow-key navigation, paste support, per-cell `aria-label`.
- `password-strength.tsx` — 4-bar meter; score rules: `len>=8`, mixed case, digit, symbol; `aria-live="polite"`.
- `telegram-login-button.tsx` — injects `telegram-widget.js?22`, `onBayanTelegramAuth` global, posts `/auth/telegram`.

### 3.2 Flow logic
Login 200-`requires_2fa` → 2FA screen; `requires_2fa:false`+empty challenge (neutral bad-credentials response) → generic error; unknown email → `verification_required` → verify screen. Google OAuth via implicit flow returning `#id_token` → **fail-closed client verification** (decode, exp, `iss === accounts.google.com`, `aud` contains clientId, one-time nonce from `sessionStorage`) → `googleLogin` → `/auth/google`. Redirect honored only after `sanitizeRedirect` (blocks `//`, `\`, schemes).

### 3.3 Auth infra
- `lib/api/auth.ts` — `/auth/register|login|verify-email|resend-verification|google|telegram|logout`, `GET /users/me`. Cookie-mode withCredentials by default.
- `lib/stores/auth-store.ts` — in-memory access token; refresh token httpOnly cookie default (legacy sessionStorage fallback); neutral-login handling; `checkAuthState` with single auto-refresh; WebSocket teardown on logout.
- `lib/api/client.ts` — axios instance, 401 refresh queue, `BroadcastChannel('bayan-auth')` cross-tab rotation, `fetchWithAuth` for streaming/uploads, 429 backoff, `auth:logout` CustomEvent on `TOKEN_INVALID`.
- `lib/auth/server.ts` — server cookie sniff (`bayan_refresh`) for `/admin` SSR gate.
- `lib/hooks/use-google-signin.ts` — OAuth nonce + redirect in `sessionStorage`.

**Auth-related account/modals (in profile settings):** change email/password, 2FA TOTP setup (QR via `qrcode.react`), avatar upload, login history, delete account (3-step confirm) — see §8.

---

## 4. Explore / Discover / Book / Author Surfaces

### 4.1 Home (`/`) & Explore hub (`/explore`)
Auth-gated (client redirect to `/auth`). `app/explore/page.client.tsx` switches on URL params into 4 modes:

**Landing mode** (`components/explore/explore-screen.tsx`):
- `hero-section.tsx` — greeting by `display_name`, brand tagline, book-art backdrop.
- `smart-search-bar.tsx` — search input (debounced), live suggestions + recent-search chips, submits to `/explore?q=`.
- `category-grid.tsx` — category tiles; click → `/explore?category=…` (colour per `lib/data/category-colors.ts`).
- `trending-carousel.tsx` — horizontal trending cards with **Save** (optimistic + rollback).
- Recommendations CTA banner → `/recommendations`.
- Lazy `advanced-filter-drawer.tsx` via `next/dynamic ssr:false`.

**Search-results mode** (`search-results-screen.tsx`):
- Sort menu: relevance / title / year / rating; **removable filter chips** (category/language/year); infinite-scroll grid (react-virtuoso-ish `use-infinite-scroll.ts`); `BookGridSkeleton`, `EmptyState`, `ErrorState`.

**Category modes** (`category-browse-view.tsx`, `category-results.tsx`): sub-category grid; breadcrumb + results grid; links into `/explore?cats=`.

**Advanced filter drawer** (mobile `Sheet`):
- Category tree (multi-select `cats`), language multi-select (`langs`), **year-range slider** (`year-range-slider.tsx`, drag handles, `ymin/ymax`), sort radios, Clear/Apply → URL sync via `lib/utils/explore-url.ts`.

**Book preview sheet** (`book-preview-sheet.tsx`):
- `role="dialog" aria-modal` bottom sheet: cover, category chip, title/author, `RatingDisplay`, synopsis, conditional metadata pills (reading level/pages/file size) + up-to-5 tags (only from real API data).
- Controls: drag-to-dismiss, **Close (X)** (until 4.1 item list) — buttons: **Download** (`onDownload`), **Save** (bookmark toggle, `saved` state), **Add to collection** (`FolderPlus`, aria+title), **Details** (`book.details` → `/book/[id]`); parent also gathers recent views + `AddToCollectionModal`.

### 4.2 Discover (`/discover`)
Server feature-gated (`DISCOVER_API`). `components/discover/discover-screen.tsx` builds rows from `useDiscover()`:
- `personalized-row.tsx` — genre-chip selector → `/explore?category=`.
- `content-row.tsx` — bento "Trending" / "New Arrivals" rows, **See all** → `/explore`.
- `genre-mood-board.tsx` — genre mosaic → `/explore?category=`.
- `author-spotlight.tsx` — author cards → `/author/[name]`.
- `seasonal-section.tsx` — persona/seasonal reveals.
Every book card → `/book/[id]`. Offline: falls back to last cached/fixture rows with `WifiOff` notice (`S8` degrade pattern).

### 4.3 Book detail (`/book/[id]`)
SSR server page, `React cache()` + `revalidate: 300`; SEO (`book-seo.ts`), OpenGraph/Twitter, JSON-LD `buildBookJsonLd`. `components/explore/book-detail-screen.tsx`:
- Breadcrumbs, cover, `RatingDisplay`, badges (license, provenance chips), expandable description, tag chips.
- **Primary actions** (row of buttons):
  **Read** → `/reader?bookId=`, **Download / Cancel download** (`downloadState` fetching/saving/done), **Save to library / Remove** toggle, **Share**, **Request similar** → `/requests?bookId=`, **Add to collection** → `AddToCollectionModal`.
- **ReviewForm / ReviewList** (§11): rating stars + textarea (`maxLength 500`, `minLength 10`), helpful-marker, delete own review.
- Similar-books `BookRow` carousel. User actions gated: not logged in → `/auth?redirect=/book/{id}`.
- Downloads use library offline API + IndexedDB `addRecentBook`.

### 4.4 Author (`/author/[name]`)
Public. `author-screen.tsx`: back button, "Books by {name}", up to 24 `BookCard`s via `booksApi.search({q:name,page_size:24})`; error/empty states (`author.load_error`/`author.no_books`).

---

## 5. Reader (`/reader?bookId=`)

Gate: `READER` flag + auth redirect. Server route passes awaited `bookId`. `reader-container.tsx` orchestrates states: loading spinner → **extraction progress bar** (determinate `%` + ETA via `aria-valuenow`, else indeterminate pulse) → empty content → error → `ReaderScreen`.

### 5.1 Reader surface (`reader-screen.tsx`, 870 lines)
- Fixed inset reading area, `role="region" aria-label`, `tabIndex`, Enter/Space toggles chrome. Paragraphs rendered as tappable word spans + `<mark>` highlights; RTL/LTR follows UI.
- **Immersive chrome auto-hide**: tap surface toggles header; transient layers (composer → highlight actions → selection overlay → translation popup) consume taps first.
- Offline mode notice (`role="status"`), book header w/ author/title/current chapter, page footer `— page N —`, optional **Report content** link (`CONTENT_REPORTING`).

### 5.2 ReaderToolbar (top, auto-hiding, `role`-managed tabbability)
Buttons (icon, aria-label):
| Control | Action |
|---|---|
| **Back** | history back or `/book/[id]` |
| page indicator (`page_of` + `percent_complete`) | — |
| **Contents/TOC** (`ListOrdered`, disabled without chapters) | opens `TocDrawer` |
| **Notes** (`StickyNote`) | opens `NotesPanel` |
| **Bookmark toggle** (`Bookmark`, `aria-pressed`) | add/remove current-page bookmark |
| **Bookmark list** (custom bars icon) | opens `BookmarkList` |
| **Translate paragraph** (`Languages`) | opens paragraph translation sheet (FP-3.5) |
| **Settings** (`Settings`) | opens `ReaderSettings` |

### 5.3 ReaderSettings (bottom `Sheet`, lazy-loaded)
- **Theme presets** (4 `ThemePreset` swatches, `aria-pressed`, Check badge) — day/night/warm/cool.
- **Font size slider** (14–32 px, custom `ReaderSlider` RTL-aware range).
- **Brightness slider** (20–100 % overlay dim).
- **Translation target language** `<select>` (auto + 10 locales, wired to `bayan_translation_target`).
- Persisted to `localStorage bayan_reader_settings`.

### 5.4 Selection & annotation subsystem
- `HighlightOverlay` — tooltip on text selection with 5 labelled icon buttons: **Highlight**, **Note**, **Translate**, **Listen**, **Share**.
- `NoteComposer` — popover textarea (**Cancel / Save**, ⌘/Ctrl+Enter saves, Esc cancels), auto-focus.
- `HighlightActionsPopover` — existing `<mark>` tap → 5 recolor color-dots (amber/green/sky/violet/pink, `aria-pressed`) + **Delete highlight** (Trash). Flag `HIGHLIGHTS` OFF default (backend anchor schema pending).
- Tap-to-translate word popup (`TranslationPopup`, lazy) — header (word, phonetic, POS), close (X); actions: `PronunciationButton`, **Save to vocabulary** (Bookmark/BookmarkCheck; `VOCABULARY` gate), **Word details** (BookOpen), **Copy translation**.
- `WordDetailsPanel` (desktop dialog) / `WordDetailsSheet` (mobile) — sections: Word info (phonetic/POS/root/difficulty), Pronunciation (AmE/BrE/slow `PronunciationButton`s), Meanings w/ context+examples, Alternatives (POS+meaning), Examples, Context (book/author/sentence/chapter/page), **Save to vocabulary** / Saved + **Start Review** link; loading skeletons + error + Retry.

### 5.5 Audio / pronunciation
- `pronunciation-button.tsx` — plays TTS/audio URL(s); retry + error states.
- `audio-controls.tsx` — floating panel: truncated current text, **Play/Pause**, **Stop**, **speed selector** (1x/0.75x/1.25x/1.5x buttons, active highlighted), **Close (X)**.
- Backed by `useAudioPronunciation` (`speech-synthesis.ts` + optional remote audio URLs) and `useAudioPlayback`.

### 5.6 Drawers (All `Sheet`s, RTL side-aware)
- `TocDrawer` — chapter list buttons w/ index badge + backend page pill, `aria-current` on active, count badge; empty state; selecting jumps (`scrollToParagraph`) and closes.
- `BookmarkList` — rows (page badge, label, saved time), current-page highlight, per-row **remove (X)** on hover/focus.
- `NotesPanel` — highlight/note cards (colour edge, page pill, date, quote, note text), per-row **remove (X)**; open selects → jumps context.
- `ParagraphTranslationSheet` — bottom sheet: source quote block + translated block; translating spinner; error + **Retry**; target-language label chip.

### 5.7 Progress, reports, review
- `reading-progress.tsx` — top progress bar emphasizing when chrome visible.
- `report-dialog.tsx` — accessible modal (`role="dialog"`, focus trap, Esc, focus-restore), reason `<select>` (copyright/inappropriate/inaccurate/spam/other) + description textarea (`maxLength 1000`) → `reportApi.reportBook`; success screen shows Report ID + status; **Cancel / Submit** (submit disabled when empty reason).
- **SRS Review session** `review-session.tsx` (§10) integrates into reader (`ReviewSession`), keyboard 1–4 = Again/Hard/Good/Easy.
- `VirtualizedParagraphList` — react-virtuoso windowing for long books (`shouldVirtualizeParagraphs`).

### 5.8 Reading sync & persistence
- `use-reading-sync.ts` — debounced `PUT /users/me/reading-progress/:bookId` (flag `READING_PROGRESS_SYNC` OFF default).
- `lib/db/indexed-db.ts` — `bayan-library` DB v3 synced with SW; stores: savedBooks, collections, collectionBooks (index by collectionId), recentBooks, downloadedBooks, downloadedContent, categoryColors, pendingProgress. Reader offsets/bridges: highlights anchors `lib/utils/highlights.ts`, pagination `reader-pagination.ts`, word boundaries `word-boundaries.ts`.
- Reader data from `lib/api/reader.ts` incl. paragraph extraction, chapters 2.3, pages, bookmarks/notes endpoints.

---

## 6. Bayan Premium AI Chat (`/bayan`)

Gate: `CHAT` flag + auth redirect + draft persistence (`sessionStorage bayan_chat_draft`).

### 6.1 Chat shell (`bayan-premium-screen.tsx`)
Full-height column: `PremiumHeader` → optional `SearchBarRow` → `ErrorBanner` → `PremiumSidebar` (drawer) → `role="log" aria-live="polite"` message list → `PremiumInputArea` → `RenameConversationModal` / `ConfirmDialog`.

- **Header**: menu button (open sidebar), online/generating status dot, **Search**, overflow **⋯ menu** (Sheet): rename / delete (danger) / share / export / archive / clear (danger) / pin.
- **Message context menu actions** (`handleMenuAction`): **rename**, **delete** (confirm dialog), **archive/unarchive**, **pin/unpin**, **clear history** (confirm), **share** (Web Share → clipboard+toast fallback), **export** (`bayan-chat-{date}.txt` download).
- **Sidebar**: profile block (avatar, name, email, tier Badge), **New Chat** (gradient), sortable conversation list (pinned first) with per-row hover actions (rename inline / pin / archive / delete), inline rename (Check/X, Enter, Esc), **Settings** → `/profile?screen=settings`, **Sign Out** → `/auth`.

### 6.2 Compose area (`input-area.tsx`)
- Auto-growing textarea (cap 8 rows), char counter `n/2000` (destructive over-limit; maxLength 2100).
- **ImageUploadButton** (`accept=image/*`, ≤10 MB, image/* only) → `POST /chat/images/upload`; thumbnails w/ remove (upload spinner / error badge).
- **Attach book** popover (search → `GET /books/search?q=&page_size=6`) with removable chip.
- **AI context panel** — system-prompt textarea toggle.
- **Send** (shown when `canSend`), **Stop** (red square while streaming), **Mic/Stop-recording** (`SpeechRecognition`, 30 s timeout).

### 6.3 Messages
- `message-bubble.tsx` — user (markdown, images, edit/copy controls, **edit** (Save/Cancel) and **delete** actions, long-msg collapse/**Read more**) and assistant (MarkdownRenderer: sanitized GFM + code blocks; images grid; book cards; streaming caret; **copy** 2 s, **like/dislike** reactions via `/chat/messages/:id/react`, **bookmark**, **share**, **delete**).
- `markdown-renderer.tsx` — `rehype-sanitize` first, blocks `javascript:`/`data:` links, `<mark data-search-match>` highlight injection.
- `code-block.tsx` — line-numbered dark block, **Copy**, **Download**, **Fullscreen**.
- `typing-indicator.tsx` — 3-dot pulsing ("Bayan is thinking…"), `role=status`.
- `welcome-screen.tsx` — 5 suggestion cards (Explain/Summarize/Code/Translate/Plan) + 5 quick-prompt pills.
- `quick-actions.tsx` — **Regenerate / Continue / Improve / Shorter / Longer** pills.
- `search-bar-row.tsx` — in-conversation search, counter `n/m`, **prev/next** arrows, **Close**.
- `error-banner.tsx` — `role=alert` + **Retry** / **Dismiss**.

### 6.4 Streaming & API
- `lib/hooks/use-ai-chat.ts` — SSE via `fetchWithAuth` `POST /chat/send` / `POST /chat/regenerate`; `SseLineBuffer` + `parseChatStreamEvent` (OpenAI-style deltas supported); RAF-batched chunk append in `chat-store`; `conversation_done` reconciles server id + auto-creates conversation (title = first 50 chars); stop/abort; retry; regenerate (server pair w/ fallback local); edit → PATCH then re-send; voice input.
- `lib/api/chat.ts` — `/chat/images/upload`, `/chat/send`, `/chat/regenerate`, `GET|DELETE /chat/history`, conversations CRUD + pin/archive, messages CRUD + react; local sessionStorage last-50 fallback (`bayan_chat_history`).
- Limits: 2000-char soft, 2100 hard; send blocked while streaming/offline/empty/over-limit.

---

## 7. Library (`/library`) & Offline

Gate: `LIBRARY` flag + auth.

### 7.1 My Library (`my-library-screen.tsx`)
- Header w/ search + sort (`recent|title|author|rating`).
- `library-tabs.tsx` — role `tablist`: **Saved (`المحفوظة`)** / **Downloaded (`التحميلات`)** / **Recently viewed (`مُؤخرًا`)**; grid/list view toggle.
- `library-grid.tsx` (`aspect-2:3` covers, "downloaded" badge), `library-list.tsx` (row = button, actions via `book-options-menu`).
- `book-options-menu.tsx` — per-card DropdownMenu (variant overlay/button): open/read/download state/add-to-collection/remove. Interactions stopPropagation.
- **Recently viewed strip** — horizontal `next/image` cards → `/book/[id]`.
- **Modals**: `create-collection-modal.tsx`, `add-to-collection-modal.tsx` (IndexedDB fallback), `remove-book-modal.tsx` (explicit confirm + toast undo).
- `offline-storage-card.tsx` — `navigator.storage.estimate()` usage bar + **Remove all downloads**.
- **CollectionDetailScreen** — full-screen `AnimatePresence` slide-in: edit name/delete.
- Related entry: **View submissions** (`SELF_PUBLISHING` gate) → `/library/submissions`.

### 7.2 Submissions (`/library/submissions`)
`submissions-screen.tsx` → `submissions-list.tsx` (`StatusBadge` approved/rejected/pending tones, `data-testid="submissions-loading"`); back button; `ErrorState` retry; `publishApi.getMySubmissions({limit:50})`.

### 7.3 Offline model
- `lib/api/offline.ts` — `GET /offline/downloads?device_id=`, `POST/DELETE /offline/downloads/:bookId`, mark-opened.
- `lib/utils/device-id.ts` — persistent device identity for download sync.
- Service worker serves cached book content + last-loaded pages (S8 pattern). IndexedDB stores content/bridges.

---

## 8. Profile & Settings (`/profile`)

Gate: auth; `?screen=` param (settings/sessions/api-keys/notifications/login-history/preferences) mirrored to URL via `history.replaceState`.

### 8.1 Profile hub (`app/profile/page.client.tsx`)
- Top brand bar w/ **notification bell** + `NotificationBadge` (unread count, capped at 99).
- **Gamification panel** (GAMIFICATION flag): `StreakBadge` (🔥), **daily check-in** flame button → `gamificationApi.checkin()` → `ConfettiBurst` on new achievements; `ProgressRing`, `AchievementCard` grid, recent check-in chips.
- Screens: `ProfileScreen`, `SettingsScreen`, `SessionsScreen`, `ApiKeysScreen`, `NotificationsScreen`, `LoginHistoryScreen`, `PreferencesScreen`, feature-gated `FeatureDisabledScreen` fallbacks (PROFILE_EXTENDED, NOTIFICATIONS).

### 8.2 ProfileScreen (`components/profile/profile-screen.tsx` + `profile-header.tsx`, `stats-dashboard.tsx`, `activity-timeline.tsx`)
- Header: avatar w/ **upload** (hidden file input png/jpeg/webp → `accountApi.uploadAvatar`), name/bio, subscription tier badge (`use-subscription`).
- Stats dashboard (total/following/etc. cards, CSS-variable accents), activity timeline (type-mapped icons), achievements.

### 8.3 SettingsScreen (`settings-screen.tsx`) — ModalType union
Sections & controls:
- **Profile**: name, avatar, bio → `profile-form-modal` (`name_avatar` | `bio`, only-submit-changed).
- **Account**: username/email row, **API keys** → ApiKeysScreen, **Billing** → `/billing`.
- **Language** (`language-section`) — 10-language dropdown.
- **Theme** (`theme-section`) — light/dark/system radiogroup.
- **Accessibility** (`accessibility-section`) — reduced-motion toggle (persists `bayan_reduced_motion` + `data-reduced-motion`).
- **Notifications** (`notification-prefs`) — 4 toggles (new books / order updates / reading reminders / offers) mapped to backend pref ids.
- **Push notifications** (`push-notifications`) — VAPID subscribe via `PushManager`, support check.
- **Privacy** (FAV_CATEGORIES / PRIVACY_SETTINGS / READING_HISTORY gates):
  - `fav-categories-modal` — 10 category chips multi-toggle.
  - `data-permissions-modal` — data-permission toggles.
  - `reading-history-modal` — reading-history toggles.
  - `email-password-modal` — change email (2-step w/ code) + password (strength meter).
  - `two-factor-modal` — enable (TOTP QR + verify) / disable; `get2faStatus` authoritative.
  - `legal-modals` — Terms / Privacy / Contact (copy support email/@handle).
  - `account-danger-zone` — 3-step **Delete account** (confirm → final confirm + password → success auto-close 1.5 s) calling `deleteAccount(password)`.
- **Install app** → install prompt; **About** version (`NEXT_PUBLIC_APP_VERSION || 'v3.2.0'`).
- Shared `settings/shared.tsx` — `Modal` with focus-trap, Esc, focus-restore, `role=dialog` `aria-modal`, `BackButton`, `NavRow`, `SettingsSection`.

### 8.4 Sessions / API keys / Login history / Preferences
- `sessions-screen.tsx` — device session cards (OS icon map) with per-session **Revoke** + **Sign out of all sessions**; inline login-history (last 20).
- `api-keys-screen.tsx` — create/list/revoke; plaintext shown once (`blur-sm select-none`, copy 2 s); revoke = 2-click destructive confirm.
- `login-history-screen.tsx` — provider icons (google/telegram/password), success flag, IP, timestamps.
- `preferences-screen.tsx` — 7 generic toggles + single **Save**.

### 8.5 Notifications (inside profile, `NOTIFICATIONS` gate)
- `notifications-screen.tsx` — grouped by date (today/yesterday/this-week/earlier), header "Mark all read", preferences drawer toggle.
- `notification-card.tsx` — framer-motion horizontal drag **dismiss** (threshold 110 px / velocity 500).
- `notification-preferences.tsx` — 4 pref toggles (icon per type).
- `notification-badge.tsx` — spring pop, pulse on unread, caps 99.
- `lib/hooks/use-notifications.ts` — WebSocket (`BayanWebSocket`, first-frame auth — never in URL), 60 s polling fallback, optimistic mark-read/all/dismiss with refetch-on-fail.
- Types map server types → `bookFound / requestUpdate / system / discovery / offer / review`.

---

## 9. Billing (`/billing`)

Gate: `BILLING` flag + auth. `?checkout=success|cancelled` banners.
- **Plans tab** — `TierCard` grid for Free/Basic/Pro (Enterprise hidden or meta-limited) via `getTierMeta` (labels, prices, feature lists, accent colors); current-plan summary card.
- Plan selection: paid tier → `billingApi.startCheckout` → hosted Stripe-like URL; free → direct `selectPlan`; downgrade → confirmation `Dialog`.
- **History tab** (`BillingHistoryTab`) — invoices table w/ `STATUS_STYLES` (paid/open/failed/void), renewal countdown, failed-invoice warning banner, `hosted_invoice_url` open-in-new-tab.
- `lib/api/billing.ts` — `/billing/tiers|current|select|checkout|history`.
- `subscription-store.ts` — status computation: FREE active; `expiring_soon` when renewal ≤ 7 days.

---

## 10. Vocabulary & SRS Review (`/vocabulary`)

Gate: `VOCABULARY` flag (nav visible only when flag on).
- `vocabulary-page.tsx` — sticky back header, `VocabularyStatsBar` (total/saved/due), `ReviewButton` (**Review due words**) showing due-count badge → fetches 20 due (`fetchDueWords`; no-due → toast), `VocabularyFilters` (level/status/source), `VocabularyWordCard` list (translation, phonetic, audio `PronunciationButton`, sentence, page; **Details** → WordDetailsPanel; **Remove** w/ confirm dialog + toast).
- `vocabulary-word-card.tsx`; `review-button.tsx`; `review-complete.tsx` (stats + close).
- **`review-session.tsx`** — SRS flashcard: word + pronunciation → **Show Answer** (Space/Enter) → reveal translation → 4 grade buttons **Again / Hard / Good / Easy** (red/orange/green/blue; keys 1–4), progress bar, Esc close, `ReviewComplete`.
- Backed by `useVocabulary` → `/vocabulary` API (`vocabulary.ts`: fetch/delete/srs submit, due words) and `lib/utils/srs.ts`.

---

## 11. Reviews (`/reviews`) & Rating Components

Gate: `REVIEWS` flag + auth; `layout.tsx` wraps `reviews-bg` gradient.
- `review-list.tsx` — rating distribution bars + summary glass card; sorts **helpful / newest**.
- `review-card.tsx` — avatar, name (anonymous placeholder), stars, text, timestamp, helpful count (optimistic), **Mark helpful**, **Delete** (own only, `marked`/`pending` flags).
- `review-form.tsx` — 5 interactive stars (hoverable), textarea (`maxLength 500` default / `minLength 10`), status `idle|pending|success|error`; keeps input on failure.
- `star-rating.tsx` — `dir="ltr"`, radiogroup/`aria-label`.
- `use-book-reviews.ts` load per book; `use-reviews.ts` feeds `/reviews`.

---

## 12. Requests (`/requests`)

- `requests-screen.tsx` — header, **Active requests** / **Past requests** sections, floating **+ FAB** → `NewRequestForm`.
- `new-request-form.tsx` — title (required), optional author, optional notes (auto-filled from `?bookId=`), **Submit** → `createRequest`; cancel.
- `request-card.tsx` — title, author, status badge, progress + timeline; cards with `RequestProgress`/`RequestTimeline`.
- `request-progress.tsx` (tone map), `request-timeline.tsx` (dot icons, RTL rail; statuses QUEUED/PENDING waiting; FAILED/REJECTED failed) — pure logic in `lib/utils/request-timeline.ts`.
- `empty-state.tsx` — icon + CTA.
- `requests-container.tsx` — gateway to screen; `use-requests.ts` single-load guard, optimistic create.

---

## 13. Recommendations (`/recommendations`)

- `recommendations-screen.tsx` — header badge + subtitle; grid of 24 `RecommendationsCard` (gradient covers, category chip, title/author, view count); `Loader2` while loading; **Retry** on error.
- Not authenticated → inline prompt + **Go to login** (no hard redirect). Popularity fallback for anonymous; `RECOMMENDATIONS` feature gate. `recommendationsApi.get(24)`.

---

## 14. Self-Publishing (`/publish`)

Gate: `SELF_PUBLISHING` flag + auth.
- `publish-container.tsx` — form: title*, author*, description, tags, **license `<select>`** (LICENSE_TYPES: public_domain → proprietary), conditional license URL input (for non-PD), dashed file-drop area; **Submit** (disabled without title/author/file).
- **Flow**: `POST /library/upload-url` (pre-signed) → `fetch` PUT to `upload_url` → `POST /library/submit`; `submitting` spinner; success screen (**View submissions** → `/library/submissions`, **Submit another** reset).
- `submissions-list.tsx` — status badges + skeletons.
- Backend contract has no cover field (cover picker intentionally absent).

---

## 15. Admin Console (`/admin`)

Gate: server-side — `ADMIN_EXTENDED` flag, `isServerAuthenticated()` cookie check → `/auth?redirect=/admin`; client-side — `useIsAdmin` permission heuristic (`admin`/`super_admin` slugs etc.) + probe `GET /admin/users` (403 → hide) + `serverForbidden` lockout on any `PERMISSION_DENIED`.

### 15.1 Basic tabs (`components/admin/tabs/`)
- **overview-tab** — platform stat cards + recent activity.
- **users-tab** — user table (id/name/email/status/role) with **Toggle user status** (ban/active) + **Toggle admin role** per row.
- **requests-tab** — book-request rows with status actions **Start / Cancel / Complete** (PUT).
- **audit-tab** — audit-log table w/ filters.
- **admins-tab** — admins list w/ revoke.

### 15.2 Content & ingest tabs (`components/admin/`)
- **bulk-upload-tab** — file multi-select → presigned URLs (`POST /admin/books/upload-urls`) → `fetch` PUT → `POST /admin/books/ingest` jobs; progress list.
- **ingest-jobs-tab** — job table w/ **Edit**, **Retry**, **Delete** (delete unconditional, no confirm).
- **content-reports-tab** — report queue w/ **Resolve** (+ resolution type).
- **submissions-tab** — self-publish submissions w/ **Approve / Reject** (`POST /admin/submissions/:id/review`).
- **roles-tab** — RBAC: role list, user assignment w/ per-row roles + **Assign/Revoke** (numeric role id; note: first-row "+" grants first catalog role), `POST /roles/assign|revoke`.

### 15.3 System-ops tabs (each with **Refresh**) — mapped to `admin-system.ts` / `admin-system-extended.ts`:
| Tab | Controls & data |
|---|---|
| **system-health** | health cards + `/metrics` (CPU/RAM/latency) |
| **system-services** | service list w/ **Run** triggers, toggle, **Purge failed jobs** |
| **system-cache** | cache summary, **Flush pattern** (input), **Flush all** (confirm) |
| **system-config** | env/config key-value table (read-only per contract) with Refresh |
| **system-maintenance** | **Vacuum DB**, **Cleanup sessions**, **Rebuild search index** (all confirm-dialog) |
| **system-control** | service toggle + guardrail inputs |
| **system-users** | online user list + ban controls |
| **system-queue** | task queue table w/ status + cancel |
| **system-admin-room** | role-slug assign/revoke (mirrors RBAC; the role-read endpoint) |
| **system-stats-enhanced** | overview cards (books/users/reviews/requests), today's metrics, storage bar |
| **system-monitoring** | monitoring rules CRUD (create dialog: name/metric/threshold/toggle; delete confirm) |
| **system-reports** | report types cards w/ **Generate** + generated-reports table (status badge) |
| **system-backup** | status cards, **Create backup** (optional name), **Toggle auto-backup**, per-backup **Download** (blob) / **Restore** (confirm) |
| **submissions / roles** handled above | |

### 15.4 Admin container
Header + 23-tab bar (`startTransition` switching), add-admin dialog (user-id <Input>), revoke-admin confirm dialog, "back to home" button on lockout screen; `useAdmin({enabled})` gating for prefetches.

---

## 16. Design System Showcase (`/design-system`)
Public dev route with `Section` blocks: Button variants/sizes, Input variants (icon/error/disabled), Card family, Skeleton variants, LoadingSpinner, EmptyState, ErrorState; framer-motion whileInView. Theme toggle demonstrates switch. No real actions.

---

## 17. System-Supported Features — Consolidated Matrix

### 17.1 Cross-cutting
| Feature | Implementation |
|---|---|
| Auth | Email/password + Google + Telegram; 2FA TOTP; email verification; forgot/reset password; refresh-token rotation (cookie default); cross-tab token sync; open-redirect guard |
| Feature flags | `lib/feature-flags.ts`: 27 flags, explicit `=== 'true'` opt-in; ON: LIBRARY, READER, REVIEWS, NOTIFICATIONS, DISCOVER_API, PROFILE_EXTENDED, ADMIN_EXTENDED, CHAT, BILLING, GAMIFICATION, CONTENT_LICENSING, CONTENT_REPORTING, SELF_PUBLISHING, VOCABULARY, TRANSLATION_ENHANCED, FAV_CATEGORIES, PRIVACY_SETTINGS, READING_HISTORY, ADMIN_RESTORE_BACKUP; OFF: HIGHLIGHTS, READING_PROGRESS_SYNC (backend contract pending) |
| i18n | 10 locales; ~1.6k keys each; EN fallback; RTL/LTR; auto-detect via Accept-Language; `bayan_language` cookie; `lint:i18n` script validates keys |
| Theming | next-themes + 6 CSS-var presets, wide-gamut `dynamic-range` boost |
| PWA / offline | Manifest, sw.js + version sync, offline.html, install prompt, IndexedDB, offline banner, offline reader/library modes |
| Routing | Middleware protects protectedRoutes (cookie-based, access-token-expiry-safe); nonce CSP built per-request |
| Security | CSP (nonce + host allowlists), sanitizeRedirect, Google ID-token fail-closed verify, in-memory access token, httpOnly refresh cookie, token-invalid force-logout |
| Telemetry | Sentry (0.1 trace in prod), Vercel Analytics, Web Vitals (LCP/INP/CLS…), dev analytics toggle |
| Accessibility | Skip-link, aria labels on icon buttons, `role=dialog` in key modals, focus traps, reduced-motion + reduced-transparency support, axe e2e |
| Testing | Vitest unit/component/hook (+ fake-indexeddb), ~110 component suites incl. per-admin-tab, API contract suites, Playwright e2e (auth/2FA/flows/search/chat/billing/contracts/a11y), Lighthouse CI |

### 17.2 Notifications & realtime
WebSocket (`BayanWebSocket`) auto-reconnect backoff 1–30 s, auth via first-frame `{"type":"auth","token"}`; poll fallback 60 s; push notifications (VAPID).

### 17.3 AI / chat
SSE token streaming; conversation CRUD/pin/archive/rename/share/export/clear; quick actions & suggestions; in-conversation search; voice input; image upload; book attachment; persona context; markdown + code blocks.

---

## 18. Button & Control Inventory (global quick-reference)

| Screen | Primary buttons / actions |
|---|---|
| Global | Bottom/Desktop nav (7 items), theme toggle, scroll-to-top, install banner, offline/subscription banners |
| Auth | Continue w/ Google/email, Telegram widget, Login, Register, Verify, Resend (60 s), Forgot, Reset, 2FA Verify, Language picker, back links |
| Home/Explore | Search (submit), recent-search chips, category tiles, save (optimistic), filter drawer (sort radios, lang/cat chips, year slider, Apply/Clear), preview sheet (Download/Save/Add-detail), sort menu, chip remove |
| Discover | Genre chips, See all, Book/article cards, author cards |
| Book | Read, Download/Cancel, Save/Remove, Share, Request similar, Add to collection, review stars + submit, helpful mark, breadcrumbs |
| Reader | Toolbar (8), settings (4 themes + 2 sliders + target select), selection overlay (5), composer (Cancel/Save), highlight popover (5 colors + delete), translation popup (pronounce/save/details/copy), word details (AmE/BrE/slow + save + review), audio (play/pause/stop/4 speeds/close), TOC/bookmarks/notes drawers, paragraph translate, report dialog, SRS review (Show answer / 4 grades) |
| Bayan chat | Sidebar (new/select/rename/pin/archive/delete/settings/signout), menu (share/export/clear), input (send/stop/mic), attach-book search, image upload, context toggle, message copy/reactions/bookmark/edit/delete, code copy/download/fullscreen, search prev/next, retry/dismiss |
| Library | Tabs, sort, search, grid/list toggle, card menu (open/read/add-collection/remove), collection create/edit/delete, remove-book confirm+undo, offline estimate, view submissions, back |
| Profile | Bell, check-in flame, avatar upload, stats, screen nav, settings (all §8.3), sessions revoke/revoke-all, api key create/revoke, pref save, delete account (3-step), export data, install |
| Billing | Tier select, checkout, downgrade confirm, history refresh, invoice link |
| Vocabulary | Back, Review due, filters, remove word, review grades |
| Reviews | Star input, submit, helpful, delete |
| Requests | FAB+, form submit/cancel, cancel request, retry |
| Publish | Title/author/desc/tags/license/file, submit, success (view/again) |
| Admin | 23 tab buttons, per-row status/admin toggles, request status, bulk upload, ingest edit/retry/delete, report resolve, submission approve/reject, RBAC assign/revoke, add/revoke admin dialogs, 24 system tasks + refresh |

---

## 19. Notable Findings, Gaps & Risk Notes

1. **Admin `roles-tab` default-privilege pitfall**: per-row "+" button assigns `roleOptions[0]` (typically `super_admin`) with a single click; assignments table only mirrors session-local state (no persisted read-back).
2. **Ingest delete is unconditional** (no confirm, any status) — inconsistent with other destructive flows.
3. **Chat upload errors are silent in practice** — `handleImageError` in `input-area` is a no-op; conversation create/rename/pin/archive/delete swallow failures (`catch {}`).
4. **Accessibility gaps**: chat `search-bar-row` and `image-preview` use hardcoded English aria-labels; bayan modals (rename/confirm) and premium sidebar lack `role="dialog"`/`aria-modal`/focus trap; reader sidebar rows' hover-only actions are not keyboard-visible; auth success banner lacks `role="alert"`.
5. **Auth post-verification UX**: verify screen auto-redirects to login after 2 s with code cleared (no persistence of pending login); assignment of `redirectTo` after verify is not explicit.
6. **Two 2FA statuses**: `get2faStatus` `null` treated as "unknown" (no assumed state).
7. **Reader touch tooltip** (`HighlightOverlay`) has no keyboard alternative beyond selection surface.
8. **Bulk upload** uses raw `fetch` to presigned URLs (bypasses apiClient retry/refresh); no resume/retry beyond generic error.
9. **Book download flows** rely on API 401 interceptor (some routes rely on middleware instead — `/requests`, `/vocabulary` have no client auth gate).
10. **Client fallbacks** (dev fixtures via `lib/dev-fixtures/*` + `loadDev`) mask backend-unavailable data in several screens (discover, profile, requests, explore, reader) in development only.
11. **Reader span handling**: rapid-tap vs multi-line selection disambiguation is heuristic (`window.getSelection` compare); highlight anchor support gated OFF awaiting backend note-schema.
12. **PWA offline DB version** must stay in lockstep with `public/sw.js` (`SW_DB_VERSION`) — manual sync point.

---

## 20. Coverage Checklist (verified surfaces)

/ · /auth (8 screens) · /admin (23 tabs) · /author/[name] · /bayan (chat: 12+ sub-components) · /billing (2 tabs) · /book/[id] · /design-system · /discover (5 row types) · /explore (4 modes + filter drawer + preview sheet) · /library (3 tabs + collections + offline) · /library/submissions · /profile (7 screens + 11 settings modals + notifications) · /publish · /reader (toolbar, settings, 5 annotation surfaces, audio, 4 drawers, report, SRS) · /recommendations · /requests · /reviews · /vocabulary (+ SRS session) · global shell (nav ×2, banners, error/loading/not-found, PWA).

All files referenced are under `Bayan-frontend-main/`. This document is a new standalone audit; existing reports (`BAYAN_FRONTEND_AUDIT_REPORT.md`, `BAYAN_FRONTEND_DEEP_SYSTEM_AUDIT.md`, `FRONTEND_ANALYSIS.md` etc.) remain in the tree unmodified.