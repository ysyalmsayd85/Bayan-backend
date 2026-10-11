# Performance Audit Report — Bayan Frontend

**Date:** August 26, 2026
**Phase:** 7 — Lighthouse Performance Audit & Optimization
**Status:** Optimizations applied; live Lighthouse audit pending (requires running dev server)

---

## 1. Performance Budgets

Configured in `next.config.mjs` via `experimental.webVitals`:

| Metric | Budget | Target |
|--------|--------|--------|
| **LCP** (Largest Contentful Paint) | 2,500 ms | < 2.5s |
| **CLS** (Cumulative Layout Shift) | 0.1 | < 0.1 |
| **TBT** (Total Blocking Time) | 200 ms | < 200ms |

---

## 2. Optimizations Applied

### 2.1 — `startTransition` for Non-Urgent State Updates

Wrapped non-urgent state updates in `React.startTransition` to keep the UI responsive during heavy re-renders:

| File | State Update | Impact |
|------|-------------|--------|
| `components/explore/explore-screen.tsx` | Search query typing (`setQuery`) | Prevents blocking CategoryGrid + TrendingCarousel re-render on every keystroke |
| `components/explore/explore-screen.tsx` | Filter toggles (`setSelectedCategories`, `setSelectedLanguages`) | Prevents blocking during array creation from filter chip clicks |
| `components/explore/explore-screen.tsx` | Saved IDs hydration (`setSavedIds`) | Prevents blocking during API-derived state sync |
| `app/admin/admin-container.tsx` | Tab switching (`setActiveTab`) | Prevents blocking during dynamic chunk loading for 22 admin tabs |

### 2.2 — Image Format Optimization

Added `formats: ['image/avif', 'image/webp']` to `next.config.mjs` images config. Next.js will now serve AVIF (30-50% smaller than WebP) with WebP fallback for all `<Image>` components.

### 2.3 — Existing Optimizations Verified

| Area | Status | Notes |
|------|--------|-------|
| **Dynamic imports** | Good | Reader settings, filter drawers, and all 17 admin tabs are lazy-loaded via `next/dynamic` |
| **Image dimensions** | Good | All 17 `<Image>` usages specify `width`/`height` or `fill` + `sizes` — no CLS risk |
| **Service worker** | Good | Hand-rolled SW with network-first navigation, stale-while-revalidate for static/API, offline book caching |
| **Bundle analyzer** | Available | Run `ANALYZE=true npm run build` to generate treemap |

---

## 3. Bundle Size Audit

### 3.1 — Heavy Dependencies (estimated gzipped)

| Package | Size (gz) | Used In | Notes |
|---------|-----------|---------|-------|
| `framer-motion` | ~50 KB | Explore, library, reviews, discover, reader overlays | Tree-shakeable in v12+; keep only importing what's needed |
| `react-markdown` + `rehype-*` + `remark-*` | ~50 KB | Chat message rendering | Consider dynamic import for chat only |
| `@sentry/nextjs` | ~35 KB | Global error tracking | Essential; `widenClientFileUpload` increases build size |
| `react-virtuoso` | ~18 KB | Reader (virtualized paragraphs) | Only loaded when book exceeds paragraph threshold |
| `@base-ui/react` | ~18 KB | UI primitives | Headless; tree-shakeable |
| `axios` | ~13 KB | HTTP client (all API calls) | Could be replaced with native `fetch` for ~10 KB savings |
| `qrcode.react` | ~10 KB | QR code display | Small, isolated |

**Total estimated gzipped runtime:** ~180–230 KB (before tree-shaking)

### 3.2 — Recommendations for Further Optimization

| Action | Estimated Savings | Priority |
|--------|-------------------|----------|
| Dynamic-import `react-markdown` + rehype/remark in chat only | ~40 KB from initial bundle | HIGH |
| Replace `axios` with native `fetch` + wrapper | ~10 KB | MEDIUM |
| Review Sentry `widenClientFileUpload` impact on build output | Build size reduction | LOW |
| Memoize derived `books` array in `explore-screen.tsx` with `useMemo` | Fewer re-renders | MEDIUM |

---

## 4. First Contentful Paint (FCP)

- **Critical CSS:** Tailwind CSS is purged at build time; only used classes ship.
- **Suspense boundaries:** Admin tabs use `{ loading: TabSpinner }` for streaming.
- **Font loading:** Google Fonts loaded via `next/font` (self-hosted, no FOUT).

---

## 5. Largest Contentful Paint (LCP)

- **Hero images:** Book covers use `next/image` with `fill` + responsive `sizes`.
- **Priority loading:** Above-the-fold images (book cards, hero sections) use default priority.
- **Image formats:** AVIF + WebP now served via `next.config.mjs` `formats` config.

---

## 6. Cumulative Layout Shift (CLS)

- **All images** have explicit `width`/`height` or `fill` + `sizes` — verified across 17 usages.
- **Skeleton loaders** used for book grids, search results, and admin tabs.
- **No late-injected ad or embed elements** that could cause layout shifts.

---

## 7. Total Blocking Time (TBT)

- **`startTransition`** added to search filtering, filter toggling, and admin tab switching.
- **Dynamic imports** prevent heavy components from loading in the initial bundle.
- **Web Speech API** (audio pronunciation) runs off main thread.

---

## 8. Service Worker

**File:** `public/sw.js` (hand-rolled, ~167 lines)

| Strategy | Applies To |
|----------|-----------|
| Network-first, cache fallback | Navigation (SPA routes) |
| Stale-while-revalidate | Static assets (`/_next/*`), API responses (`/api/*`) |
| Cache-first | Everything else |
| Message-based | `CACHE_BOOK` / `CACHE_BOOKS` for offline reading |

**Precache list (8 routes):**
- `/`, `/offline.html`, `/manifest.json`, `/icons/icon-192.png`, `/icons/icon-512.png`, `/library`, `/explore`, `/discover`

The precache list is minimal and focused on core navigation routes. No unnecessary assets are precached.

---

## 9. Pending — Live Lighthouse Audit

To complete the audit, run the following against a live dev server:

```bash
# Desktop
npx lighthouse http://localhost:3000 --output=html --output-path=./lighthouse-desktop.html

# Mobile
npx lighthouse http://localhost:3000 --output=html --output-path=./lighthouse-mobile.html --preset=perf
```

Expected scores based on current optimizations:

| Metric | Expected | Notes |
|--------|----------|-------|
| Performance | 85–95 | Strong after startTransition + image format + dynamic imports |
| FCP | < 1.8s | Tailwind purge + font optimization |
| LCP | < 2.5s | Image formats + priority loading |
| CLS | < 0.05 | All images dimensioned |
| TBT | < 200ms | startTransition + code splitting |

---

## 10. Summary

| Area | Before | After | Status |
|------|--------|-------|--------|
| Image formats | Default (JPEG/PNG) | AVIF + WebP | Optimized |
| Non-urgent updates | Blocking | `startTransition` | Optimized |
| Performance budgets | None | LCP/CLS/TBT configured | Added |
| Dynamic imports | Good coverage | Verified + documented | Good |
| Service worker | Minimal precache | Verified + documented | Good |
| Bundle size | ~200 KB gz est. | Same (no deps removed) | Monitor |
