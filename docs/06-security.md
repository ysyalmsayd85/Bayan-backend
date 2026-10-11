# Bayan — Security (current posture + backlog)

> **Verified against:** `800f0f2`, 2026-10-10. Merges living BE `docs/security.md`
> (re-verified), FE CSP (re-read `middleware.ts`), Aug `SECURITY_REPORT.md` S1–S9
> (status re-checked in code), Sep deep-integration MEDIUMs (status re-checked).
> Detail: `docs/07-decisions/ADR-*.md`. Contract errors: `docs/04-contracts/`.

## 1. Fixed since the audits (verified in code, close these)

- **WS transport (MEDIUM 9, R11):** first-frame `{"type":"auth"}` ≤30 s, `?token=` → 1008,
  origin check, per-IP handshake budget (`websocket_router.py:115-160`). Phase 2 verified.
- **CSP C-1:** nonce `script-src`, no `unsafe-inline` in prod; dev-only `unsafe-eval`
  (test-guarded) (`middleware.ts:43-80`, `tests/middleware/csp.test.ts`).
- **Offline URL leak (MEDIUM 5, R12):** `download_url` clean, `?token=` rejected
  (`offline_router.py:17-20`); `X-Download-Token` header enforced (`books_router.py:326-352`).
- **SMTP event-loop block (Jul 2026 outage):** `smtplib` offloaded to `asyncio.to_thread`,
  10 s timeout (`email_adapter.py:77`). Railway postmortem closes.
- **`bayan_session` + dead CSRF plumbing:** removed (FIX §2.2/§2.5); bearer-header only.
- **S4 backup traversal:** `BACKUP_NAME_PATTERN` allowlist + match (`admin_backup_routes.py:28-34`).
- **D17/D18:** reactions + billing checkout/history shipped (Phase 2).

## 2. Accepted / mitigated (documented risk, not silent)

- **IDB-staged access token (MEDIUM 6/8, R13):** `pendingProgress` still holds a
  short-lived access JWT + `exp` (`lib/db/indexed-db.ts`, `sw.js:80-113` refreshes via
  main thread — the "no refresh path" half is fixed). Residual: page-JS-readable by
  design; refresh token never touches IDB. Revisit only with a storage redesign.
- **S1 HS256 single secret:** keep HS256 + ≥32 B env secret + rotation; asymmetric
  algs only if services split. `JWT_ALGORITHM` wiring — verify before citing either way.
- **S6 ContextVar tenancy:** guarded by fail-closed schema allowlist at DB layer
  (`engine.py` event); worker-loop push/pop audit still recommended.

## 3. Open backlog (carry, don't lose)

- **C-2 CSP reporting:** no `report-uri`/`report-to` in builder — needs endpoint + header.
- **`Cache-Control: no-store`** on auth JSON mint responses (only chat SSE sets `no-cache`).
- **S2 scoped permissions:** `require_permission` defined (`rbac_deps.py`, `security.py`)
  but unused in routers; admin = role-flag (see also FE D1 roles-tab pitfall).
- **S5 auth-event audit rows** (login/TOTP/API-key events beyond admin actions).
- **S7 three rate-limiter impls** → consolidate; **S8** unversioned `/api/v1` (v3.0 is the
  version until routes version); **S3** legacy-hash path (dual repos both present —
  `sqlalchemy_user_repo.py` + `sqlalchemy_user_account_repo.py`); book-content path
  traversal (S4 half, unverified); **S9** secret-scan in CI (Phase 4 adds the job).
- **F2 tenancy backfill** (`archive/plans/active/TENANCY_PHASE_2_PLAN.md`).
- Offline `download_token` in response body (by design → header; any new consumer must
  follow R12), `allow_anonymous_header` opt-in review per public route.
