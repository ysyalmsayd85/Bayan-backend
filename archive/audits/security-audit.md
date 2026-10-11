# Security Audit Report — Bayan Frontend

**Date:** August 26, 2026
**Phase:** 9 — Security Audit & Hardening
**Scope:** Client-side security only (no backend access)

---

## 1. Content Security Policy (CSP)

### Current Configuration (`next.config.mjs`)

| Directive | Value | Assessment |
|-----------|-------|------------|
| `default-src` | `'self'` | Good |
| `script-src` | `'self' 'unsafe-inline' https://accounts.google.com https://apis.google.com` | **MEDIUM** — `unsafe-inline` weakens XSS protection |
| `style-src` | `'self' 'unsafe-inline' https://fonts.googleapis.com` | Acceptable (required for CSS-in-JS) |
| `font-src` | `'self' https://fonts.gstatic.com` | Good |
| `img-src` | `'self' data: blob: + CDN origins` | Good |
| `connect-src` | `'self' https://api.telegram.org ${apiOrigin} ${wsOrigin} ws://localhost ws://127.0.0.1` | **Fixed** — was `wss: ws:` (any origin), now restricted to API host |
| `frame-src` | `'self' https://accounts.google.com` | Good |
| `object-src` | `'none'` | Good — blocks plugins |
| `base-uri` | `'self'` | Good — prevents base tag hijacking |
| `form-action` | `'self'` | Good — prevents form hijacking |
| `frame-ancestors` | `'none'` | Good — prevents clickjacking |
| `upgrade-insecure-requests` | Present | Good |
| `block-all-mixed-content` | Removed (Stage 5.9) — deprecated and redundant with `upgrade-insecure-requests` | Good |

### Other Security Headers (all set via `next.config.mjs`)

| Header | Value | Assessment |
|--------|-------|------------|
| `X-Frame-Options` | `DENY` | Good |
| `X-Content-Type-Options` | `nosniff` | Good |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains; preload` | Good — 1 year HSTS |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=(), interest-cohort=()` | Good |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Good |

### Remaining CSP Concerns

| # | Severity | Issue | Mitigation |
|---|----------|-------|------------|
| C-1 | MEDIUM | `unsafe-inline` in `script-src` allows inline `<script>` execution | Migrate to nonce-based CSP using Next.js middleware |
| C-2 | LOW | No CSP reporting (`report-uri` / `report-to`) | Add `Content-Security-Policy-Report-Only` header |

---

## 2. Dependency Audit

### `npm audit` Results

| Severity | Count | Status |
|----------|-------|--------|
| Critical | 0 | — |
| High | 10 | Transitive dependencies (Sentry peer dep conflict) |
| Moderate | 20 | `tmp` path traversal, `uuid` buffer bounds check |
| Low | 2 | — |

**Key vulnerabilities:**
- **`tmp` (moderate):** Path traversal via unsanitized prefix/postfix. Transitive dependency of `inquirer` (dev tool). Not exploitable in production.
- **`uuid` (moderate):** Missing buffer bounds check in v3/v5/v6. Transitive dependency of `@sentry/webpack-plugin`. Only used at build time.
- **Sentry peer conflict:** `@sentry/nextjs@9` requires Next.js 13-15, but the project uses Next.js 16. No production impact (Sentry works fine).

**Assessment:** No critical production vulnerabilities. All high/moderate issues are in dev-only or build-time dependencies.

---

## 3. Token Security

### Token Storage Architecture

| Token | Storage | Location | Assessment |
|-------|---------|----------|------------|
| Access token | In-memory only | `client.ts` module scope | **GOOD** — never persisted |
| Refresh token | httpOnly cookie (default) | BE-set `bayan_refresh`, `Path=/`, SameSite=Strict | **GOOD** — JS-unreadable (R7/§2.2); legacy `sessionStorage` opt-out only via `NEXT_PUBLIC_AUTH_REFRESH_COOKIE=false` |
| Google id_token | Transient (URL hash → memory) | `page.client.tsx` | Cleared from URL immediately; verified client-side before use |
| Session marker | None (removed) | n/a | **R7/§2.2** — the JS `=1` marker was deleted; server gating now reads the httpOnly `bayan_refresh` cookie, FE state derives from the in-memory bearer token |

### localStorage Contents (no tokens)

| Key | Data | Risk |
|-----|------|------|
| `bayan_user` | User profile JSON | LOW — accessible to XSS but contains no tokens |
| `bayan_chat_history` | Last 50 chat messages | LOW — user query content persists |
| `bayan_language` | Language code | NONE |
| `bayan_reader_position_*` | Reading position | NONE |
| `bayan_reader_anchors_*` | Highlight anchors | NONE |
| `bayan_reader_settings` | UI preferences | NONE |
| `bayan_recent_searches` | Search terms | NONE |

### BroadcastChannel Security

Tokens are shared between tabs via `BroadcastChannel('bayan-auth')`. This is **same-origin only** by browser spec — cross-origin frames cannot intercept these messages. Does not expand the attack surface beyond same-origin XSS.

### URL Parameter Tokens

| Token | Location | Assessment |
|-------|----------|------------|
| `?redirect=` | Auth page | **FIXED** — now uses `sanitizeRedirect()` |
| `?reset_token=` | Auth page | LOW — short-lived, single-use |
| `#id_token=` | Auth page (OAuth) | Cleared immediately; verified client-side |

---

## 4. Input Sanitization & XSS Protection

### Markdown Rendering Pipeline (3 layers of defense)

1. **React JSX auto-escaping** — User messages rendered as plain text in `<p>` tags. No HTML parsing.
2. **`rehype-sanitize`** (strict default schema) — Strips `<script>`, `<iframe>`, `<object>`, `<form>`, event handlers, `style` attributes. Called with zero arguments for maximum strictness.
3. **Custom `safeComponents`** — Link handler blocks `javascript:` and `data:` URIs. Code blocks rendered as plain text via `<span>`.

### `dangerouslySetInnerHTML` Usage (2 instances)

| File | Content | Risk |
|------|---------|------|
| `app/layout.tsx:111` | Static JSON-LD (WebSite schema) | NONE — static data + `JSON.stringify` |
| `app/book/[id]/page.tsx:61` | Server-fetched book metadata in JSON-LD | LOW — `JSON.stringify` escapes `</script>` |

### `eval()` Usage

| File | Context | Risk |
|------|---------|------|
| `lib/utils/load-dev.ts:11` | `eval('require')` for dynamic dev imports | NONE — gated by `NODE_ENV !== 'development'` |

### Dead Dependency Removed

- `rehype-raw` — Was in `package.json` but never imported. Removed to reduce supply chain risk. If added to the rehype pipeline in the future, it would re-parse raw HTML and potentially bypass `rehype-sanitize`.

---

## 5. Open Redirect Protection

### `sanitizeRedirect()` (`lib/utils/redirect.ts`)

Blocks:
- Protocol-relative URLs (`//evil.com`)
- Backslash-prefixed paths (`\evil.com`, `/\evil.com`)
- All URI schemes via regex (`javascript:`, `https:`, `data:`)
- URI-encoded bypasses (decodes before checking)

**Test coverage:** `tests/utils/redirect.test.ts` — 39 lines covering all major attack vectors.

### Usage Sites

| File | Status |
|------|--------|
| `lib/hooks/use-auth.ts:14,20` | Uses `sanitizeRedirect()` — Good |
| `lib/hooks/use-google-signin.ts:91,113` | Uses `sanitizeRedirect()` — Good |
| `app/auth/page.client.tsx:34` | **FIXED** — now uses `sanitizeRedirect()` instead of inline check |

---

## 6. API Security (Client-Side Observations)

### External URL Validation

| File | Issue | Fix Applied |
|------|-------|-------------|
| `lib/hooks/use-book-detail.ts:200` | `window.open(download_url)` without scheme validation | **FIXED** — validates `https?://` before opening |
| `app/billing/page.client.tsx:358` | `window.location.assign(checkout_url)` without validation | **FIXED** — validates `https?://` before assigning |
| `app/billing/page.client.tsx:249` | Invoice link `href` without validation | **FIXED** — validates `https?://` before rendering `<a>` |

### CORS

CORS is configured server-side. Client-side observation: the frontend only makes requests to `NEXT_PUBLIC_API_BASE_URL` and Google OAuth endpoints. No cross-origin requests to untrusted origins.

---

## 7. Fixes Applied in This Phase

| # | File | Change |
|---|------|--------|
| 1 | `next.config.mjs` | Restricted `connect-src` WebSocket from `wss: ws:` (any) to API host origin only |
| 2 | `lib/hooks/use-book-detail.ts` | Added `https?://` scheme validation before `window.open()` |
| 3 | `app/billing/page.client.tsx` | Added `https?://` scheme validation for checkout URL and invoice link |
| 4 | `lib/hooks/use-auth.ts` | Removed 20-char `idTokenPreview` from `console.error` (replaced with boolean `hasIdToken`) |
| 5 | `app/auth/page.client.tsx` | Replaced inline redirect validation with `sanitizeRedirect()` |
| 6 | `package.json` | Removed unused `rehype-raw` dependency |

---

## 8. Remaining Recommendations (Not Fixable Client-Side)

| # | Severity | Recommendation | Blocker |
|---|----------|---------------|---------|
| R-1 | HIGH | Enable `NEXT_PUBLIC_AUTH_REFRESH_COOKIE` and deploy backend httpOnly cookie contract for refresh tokens | Requires backend changes |
| R-2 | HIGH | Migrate OAuth from implicit flow to authorization-code + PKCE | Requires backend + Google Cloud Console changes |
| R-3 | MEDIUM | Migrate CSP to nonce-based `script-src` (remove `unsafe-inline`) | Requires Next.js middleware + build pipeline changes |
| R-4 | MEDIUM | Add CSP reporting (`Content-Security-Policy-Report-Only`) | Requires endpoint to receive reports |
| R-5 | LOW | Add `X-XSS-Protection: 0` header (modern best practice is to disable it in favor of CSP) | Trivial config change |
| R-6 | LOW | Move user profile data from localStorage to sessionStorage | Minor UX trade-off (loss of persistent profile across sessions) |
| R-7 | LOW | Move chat history from localStorage to sessionStorage | Minor UX trade-off |

---

## 9. Architecture Quality Assessment

The overall security posture is **strong for a client-side application**:

- Access tokens are in-memory only — never persisted to any browser storage
- Single refresh path with queue-based deduplication prevents concurrent refresh races
- `rehype-sanitize` with strict defaults + custom safeComponents provides defense-in-depth against XSS
- Open redirect protection is thorough and well-tested
- Session cookie is an opaque marker, not a JWT
- BroadcastChannel is same-origin only by browser spec
- All `router.push()` calls use hardcoded paths or `encodeURIComponent()` on user input
- Service worker is properly scoped and only handles GET requests
- All storage access is wrapped in try/catch for graceful degradation
