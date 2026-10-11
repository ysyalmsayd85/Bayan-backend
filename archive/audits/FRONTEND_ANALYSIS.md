# Frontend Analysis — مكتبة بيان

## Overview

| Metric | Value |
|---|---|
| Framework | Next.js (App Router) |
| Language | TypeScript, TSX |
| Styling | Tailwind CSS v4 + shadcn/ui (base-nova) |
| State | Zustand stores |
| i18n | 10 languages, custom engine |
| Testing | Vitest (unit/integration) + Playwright (e2e) |
| PWA | Custom service worker, manifest, offline support |
| Total TS/TSX files | 283 |
| Test files | 94 |
| Translation keys (en) | 908 |

---

## 1. Build & Configuration

### `next.config.mjs`
- Image domains: `covers.openlibrary.org`, `picsum.photos`, `via.placeholder.com`
- `reactStrictMode: true`
- Uses `@next/bundle-analyzer` (conditional)
- Custom headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: strict-origin-when-cross-origin`
- **No Content-Security-Policy header** — HIGH risk

### `tsconfig.json`
- `strict: true`, `noUncheckedIndexedAccess: true`
- Path aliases: `@/*` → `./*`
- JSX: `preserve`

### `vitest.config.ts`
- Coverage thresholds: statements 50%, branches 30%, functions 45%, lines 50%
- Includes: `lib/**`, `components/**`, `app/**`
- Excludes: `lib/types/**`, `lib/dev-fixtures/**`, `lib/i18n/**`, `node_modules/**`, `tests/**`

### `playwright.config.ts`
- Chromium only, Arabic locale (`ar-SA`), Asia/Riyadh timezone
- CI: 2 retries, 1 worker; local: dev server auto-start

### `.env.example`
- 16 variables defined, all prefixed `NEXT_PUBLIC_`
- Feature flags cover 11 features (library, reader, reviews, notifications, discover, profile, admin, chat, gamification, content licensing/reporting, self-publishing)

---

## 2. i18n System

### Engine (`lib/i18n/index.ts`)
- Lazy-loads JSON via dynamic `import()` with in-memory cache
- Dot-notation key resolution with `{{param}}` interpolation
- Fallback chain: requested → English → `'[key]'`
- Supports 10 languages: ar, en, hi, bn, es, fr, pt, ru, ur, zh

### Translation Coverage

| Language | Keys | Missing | Notable Gaps |
|---|---|---|---|
| **en** | 908 | — | reference |
| **ar** | 876 | 32 | admin (18), settings (13), bayan.thinking |
| **hi** | 608 | 300 | missing `error` + `challenges` categories entirely |
| **bn** | 608 | 300 | same as hi |
| **es** | 608 | 300 | same as hi |
| **fr** | 608 | 300 | same as hi |
| **pt** | 608 | 300 | same as hi |
| **ru** | 608 | 300 | same as hi |
| **ur** | 608 | 300 | same as hi |
| **zh** | 608 | 300 | same as hi |

**Concerning:** 8 of 10 languages are missing 33% of keys and 2 full categories (`error`, `challenges`). Arabic (native) is near-complete at 96.5%.

---

## 3. CSS / Styling

### `app/globals.css` (527 lines)
- Tailwind CSS v4 with `@import 'tailwindcss'`
- shadcn/ui theme integration (`@import 'shadcn/tailwind.css'`)
- RTL-aware by default (`dir="rtl"` in layout)
- Custom font variables: Cairo (sans), Reem Kufi (heading), Geist Mono (code)
- Full light/dark color schemes using OKLCH
- Custom colors: gold (reviews), flame (achievements), glass (glassmorphism)
- Custom border-radius scale (sm–4xl) based on `--radius`
- Dark mode via `.dark` class variant

### Design Tokens
- `--radius` base unit drives all border radii (6 levels)
- Chart colors (5 levels) defined
- Sidebar colors (8 levels) defined
- All shadcn/ui CSS variables present

---

## 4. Test Coverage

### By Category (94 total test files)

| Category | Count | Scope |
|---|---|---|
| `tests/stores/` | 14 | All Zustand stores — auth, books, library, reader, search, discover, gamification, admin, language, reviews, UI, profile, requests, chat |
| `tests/api/` | 19 | All API modules — HTTP calls, response transforms, error handling, WebSocket |
| `tests/hooks/` | 20 | React hooks — mount behavior, store integration, user flows |
| `tests/components/` | 38 | UI components — rendering, events, states, a11y | v
| `tests/unit/` | 5 | Utils, constants, types, feature flags, i18n |
| `tests/db/` | 1 | IndexedDB roundtrip |
| `tests/e2e/` | 2 | Playwright: auth + books |
| `tests/system-simulation.test.ts` | 1 | 1607-line cross-module integration sim |

### Test Quality Observations
- Store tests cover CRUD, edge cases, and state transitions thoroughly
- API tests verify response transformation, error codes, and streaming (chat SSE, WebSocket)
- Component tests use `@testing-library/react` with `user-event`
- Only 2 Playwright e2e tests — **thin e2e coverage** for a 283-file SPA
- Coverage thresholds are **low** (50% statements, 30% branches) — likely unmet
- admin store test (220 lines) is the largest; chat hook test (580 lines) is the most complex

---

## 5. PWA / Service Worker

### `public/sw.js`
- Cache name: `bayan-v1`
- **Precache:** `/`, `/offline.html`, `/manifest.json`, icons
- **Strategy:** Cache-first for precached, network-first for navigations, stale-while-revalidate for statics
- **Lifecycle:** `skipWaiting()` on install, delete old caches + `clients.claim()` on activate
- **Offline fallback:** `/offline.html` for failed navigations

### `public/manifest.json`
- `display: standalone`, `orientation: portrait`
- Theme: `#0f766e` (teal), background: `#0b1f22`
- Categories: books, education, productivity
- Maskable icons at 192 and 512

### Registration
- `components/service-worker-register.tsx` — registers SW with `updatefound` listener

---

## 6. Root Layout (`app/layout.tsx`)

### Providers (execution order)
1. **Inline script** — reads `bayan_language` from localStorage, sets `lang`/`dir` before hydration (prevents RTL flash)
2. **ThemeProvider** (next-themes) — `class` attribute, system default
3. **LanguageInit** — initializes i18n language
4. **AuthInit** — checks auth state on mount
5. **PageTransition** — wraps children with bottom-nav padding (`pb-20`)
6. **InstallBanner** — PWA install prompt
7. **Toaster** (sonner) — `richColors`, `bottom-center`, `rtl`
8. **ServiceWorkerRegister** — registers SW
9. **BottomNav** — persistent nav bar
10. **Analytics** (Vercel) — production only

### SEO / Metadata
- Title + description in Arabic
- `appleWebApp` capable
- Adaptive icons (light/dark mode)
- Viewport: `colorScheme: "light dark"`
- Adaptive themeColor (indigo light, near-black dark)

---

## 7. Route Protection Strategy

As documented in `app/layout.tsx`:
- **Middleware** (`middleware.ts`) validates JWT session cookie for protected routes
- **AuthInit** calls `checkAuthState()` once on load
- **Individual pages** redirect to `/auth` via `useEffect` guards
- **Backend** enforces auth on every endpoint — 401 rejection handled by Axios interceptor

---

## 8. Environment Variables

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Backend API URL |
| `NEXT_PUBLIC_ENV` | development/production |
| `NEXT_PUBLIC_TELEGRAM_BOT_USERNAME` | Telegram login |
| `NEXT_PUBLIC_FEATURE_*` (11 flags) | Feature toggles |

---

## 9. Key Findings & Risks

### High Priority

| Issue | Location | Details |
|---|---|---|
| **No CSP** | `next.config.mjs` | Missing `Content-Security-Policy` header — XSS vector |
| **`dangerouslySetInnerHTML`** | `app/layout.tsx:82` | Inline script uses `dangerouslySetInnerHTML` — review for injection |
| **i18n coverage gap** | `lib/i18n/*.json` | 8/10 languages missing 300 keys (33%); 2 categories absent |
| **Low coverage thresholds** | `vitest.config.ts` | 50% statements, 30% branches — likely unmet |
| **Thin e2e coverage** | `tests/e2e/` | Only 2 Playwright tests for a 283-file SPA |

### Medium Priority

| Issue | Location | Details |
|---|---|---|
| **Local storage auth** | `layout.tsx:85` | `localStorage.getItem('bayan_language')` — not sensitive but see tokens |
| **RTL-only assumption** | `layout.tsx:74` | Hardcoded `lang="ar"` `dir="rtl"` — fixed by inline script but initial HTML is RTL |
| **Analytics production-only** | `layout.tsx:110` | No analytics in development — expected but note |
| **Service worker single cache** | `public/sw.js:1` | Single `bayan-v1` cache — no dynamic cache versioning |
| **No generic offline page** | `public/sw.js` | Only `/offline.html` — no cached content fallback for specific routes |

### Low Priority / Notes

| Issue | Details |
|---|---|
| **Font display swap** | All fonts use `display: swap` — good UX but FOIT possible |
| **`components.json` uses `base-nova`** | Shadcn/ui Nova style — not the classic style |
| **`system-simulation.test.ts` (1607 lines)** | Very large test — consider splitting |
| **Arabic-first naming** | `globals.css` has Arabic comments — fine for this project |
| **No Docker configuration** | Not present in frontend directory |

---

## 10. Tailwind Config Observations (v4)

- CSS-first config via `@theme` block (not `tailwind.config.ts`)
- Custom font families as CSS variables
- Custom radius scale derived from `--radius`
- Uses `@tailwindcss/postcss` plugin (v4 syntax)
- Dark mode via `@custom-variant dark` (v4 syntax)

---

## 11. Dependency Highlights

| Category | Key Packages |
|---|---|
| UI | shadcn/ui, next-themes, sonner, lucide-react |
| State | zustand |
| Network | axios (with interceptors) |
| Charts | recharts |
| Forms | react-hook-form + zod |
| i18n | custom (no react-i18next) |
| Testing | vitest, @testing-library/react, playwright |
| Quality | eslint, prettier, husky, lint-staged |
