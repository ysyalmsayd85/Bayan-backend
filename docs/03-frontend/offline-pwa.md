# Frontend — Offline & PWA

> **Verified against:** `800f0f2`, 2026-10-10. Files confirmed present; runtime
> behavior claims from `ARCHITECTURE.md` marked CARRIED (not re-run here).

## 1. Pieces

- `public/sw.js` (vended; version stamped by `scripts/generate-sw-version.mjs` on
  `postbuild`) + `public/offline.html` + `public/offline.js` (external same-origin
  runtime — never inline, CSP rule; guarded by
  `tests/contracts/offline-static-shell.test.ts`).
- Registration: `components/service-worker-register.tsx`; PWA manifest `app/manifest.ts`.
- Client store: `lib/db/indexed-db.ts` — holds short-lived access JWT + `exp` only;
  refresh token never reaches IndexedDB (R13); SW refresh goes through the main thread.
- Hooks touching SW/cache: `use-discover` (cover preload), `use-reading-sync`
  (progress background sync), `use-book-detail`.

## 2. Server side

`GET/POST/DELETE /api/v1/offline/downloads*` (4 ops, `offline_router.py`) +
`X-Download-Token` header transport (R12, never URLs). Staged-download open/mark
flows pair with the SW cache.

## 3. UX contract (CARRIED from ARCHITECTURE.md)

Discover keeps last cached rows with a non-blocking offline notice; reader reconciles
server notes with device-local anchors (`mergeLocalAnchors`) until anchor schema
verifies — note anchors now exist server-side (`reader_router.py:266,282,304`),
so this registry entry is a cleanup candidate.

## 4. Stale in old docs

"SW cross-origin bug" (Aug audit — verify before citing; SW scoping not re-tested
here); any claim that offline/IDB may hold refresh tokens (R13 forbids it).
