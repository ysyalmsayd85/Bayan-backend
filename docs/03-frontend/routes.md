# Frontend — Routes & middleware gates

> **Verified against:** `800f0f2`, 2026-10-10. Route list from `find app -name page.tsx`
> (19 files); gates verbatim from `middleware.ts:9-20,90-99`.

## 1. Pages (19)

`/`, `/auth`, `/bayan` (AI chat), `/billing`, `/book/[id]`, `/author/[name]`,
`/design-system`, `/discover`, `/explore`, `/library`, `/library/submissions` (nested),
`/profile`, `/publish`, `/reader`, `/recommendations`, `/requests`, `/reviews`,
`/vocabulary`, `/admin`. Shells: `layout.tsx` (+`#main-content` skip link),
`loading.tsx`, `error.tsx`/`global-error.tsx`, `not-found.tsx`; PWA manifest `app/manifest.ts`.

## 2. Gates (`middleware.ts`)

- **Protected (→ `/auth?redirect=` if no `bayan_refresh` cookie):**
  `/`, `/explore`, `/billing`, `/library`, `/profile`, `/requests`, `/reviews`,
  `/vocabulary`, `/admin` (+ subpaths). Cookie checked by **existence only** — gating on
  the 15-min access token would bounce users mid-session (`middleware.ts:120-128`).
- **Public:** `/auth`, `/bayan`, `/discover`, `/design-system`, `/publish`.
- **Bypassed (own checks):** `/book/*`, `/reader/*`.
- Matcher skips `api/`, `_next/static`, `_next/image`, favicon, `*.svg` (`:146-148`).

## 3. Per-request headers

Nonce CSP (`buildCspHeader`, `:43-80`): `default-src 'self'`, nonce scripts (no
`unsafe-inline`), Google/Telegram script hosts, cover/archive/R2 image hosts, API+WS
`connect-src`; dev-only `unsafe-eval` + local WS hosts (guarded by
`tests/middleware/csp.test.ts`). Static shell (`public/offline.html`) uses external
same-origin JS, never inline (`tests/contracts/offline-static-shell.test.ts`).
Language: `Accept-Language` → `bayan_language` cookie (1 yr, `Secure`, `Lax`) when unset.

## 4. Stale in old docs

FE `README`/`PROJECT_MAP` guard tables (pre-`/vocabulary`-gate, pre-cookie logic);
"20 routes" counts (19 pages); any `/auth`-is-only-public simplification (redirect
targets preserved via `?redirect=`).
