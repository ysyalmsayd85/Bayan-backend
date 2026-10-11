# Frontend — State & data layer

> **Verified against:** `800f0f2`, 2026-10-10. Inventory from `ls` (Phase 0 counts);
> ambiguous modules resolved by reading file headers (see §4).

## 1. `lib/api/` (33 modules + `index.ts`)

Shared: `client.ts` (axios + R4-05 refresh lock/epoch, `BroadcastChannel('bayan-auth')`),
`constants.ts` (`bayan_refresh`, feature flags), `contracts.ts` (T4 pending-contract
registry, asserted by `tests/api/*.contract.test.ts`), `refresh-instrumentation.ts`
(refresh metrics; single `refreshTokens()` path post-Phase-2).
Domain: `auth, books, profile, requests, chat (raw fetch SSE), discover, library,
notifications, push-notifications, offline, presigned-upload, publish, report
(compliance reports), vocabulary, translation? (via reader), reading-progress,
recommendations, gamification, billing, reviews, roles, rbac, account, admins
(admin-user mgmt) vs `admin` (stats/users/requests) vs `admin-system` (`BASE=/admin/system`)
vs `admin-system-extended`, `api-keys, websocket, discover`.
Translation has no dedicated module — it rides `reader.ts` (+ `contracts.ts` registry).
Errors: `ApiError` everywhere (D14); shapes in `docs/04-contracts/appendix-error-codes.md`.

## 2. Stores (16) & hooks (39)

Stores: admin, auth, book, chat, discover, gamification, language, library, profile,
reader, request, review, search, subscription, ui, vocabulary (`lib/stores/`).
Hooks (`lib/hooks/`): per-domain data hooks (`use-books, use-library, use-reviews…`),
reader suite (`use-reader, use-reader-translation, use-reader-selection, use-reading-sync`),
infra (`use-online, use-rtl, use-language, use-theme-color, use-install-prompt,
use-web-vitals, use-reduced-data, use-api-error, use-focus-trap…`). All render
real error/empty states; no mock data in stores.

## 3. Conventions

One API module per resource; `lib/feature-flags.ts` is flag truth; `auth-store` +
`chat` legacy refresh paths eliminated (single interceptor path). Offline writes
(IndexDB + SW) in `offline-pwa.md`.

## 4. Stale in old docs

`PROJECT_MAP` module tables (chat "3 endpoints" → 15 chat ops; billing "3" → 6;
missing push/offline/gamification/api-keys/vocabulary coverage); "zero tests" era claims.
