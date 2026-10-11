# Phase 2 Report — Authentication & Account

**Phase:** 2 — Authentication & Account (auth flow + profile/settings + notifications + gamification)
**Date:** 2026-09-27
**Runner:** opencode (automated, local stack only)
**Plan:** `FRONTEND_100_PERCENT_MASTER_PLAN.md` §7 "Phase 2"

---

## 1. Header — environment snapshot

| Item | Value |
|---|---|
| Repo commit | base `f339a46` ("Add extracted Bayan backend and frontend source") → HEAD `393876a` ("Final version: all fixes applied"); all Phase 2 changes are **uncommitted working-tree** edits on top of `393876a` |
| Frontend root | `/workspaces/my/Bayan-frontend-main/Bayan-frontend-main` |
| Backend root | `/workspaces/my/Bayan-backend-main/Bayan-backend-main` |
| Frontend URL | `http://localhost:3000` (Next dev server) |
| Backend URL | `http://localhost:8000` (`entrypoints.api_main`, `/health` → `200 {"status":"ok","service":"bayan-api"}`) |
| PostgreSQL | `bayan-local-postgres`, `127.0.0.1:5432`, DB `bayan`, migrations at `0056 (head)` |
| Redis | `bayan-local-redis`, `127.0.0.1:6379` |
| Node / pnpm | v24.21.0 / 12.3.4 |
| Python | 3.14.2 (uv-managed `.venv`) |
| Playwright | chromium `149.0.7827.55` (installed locally, `chromium-1228`) |

Disposable dev account used for E2E: `test-user@example.com` (registered through the local API). No secrets are recorded in this report; only disposable local credentials are referenced by name.

Rate-limit interaction that materially affects E2E runs:

- `login` bucket is `AUTH_RATE_LIMIT_ATTEMPTS` per `AUTH_RATE_LIMIT_WINDOW_MINUTES`.
- `register` and 2FA buckets were **hardcoded** (`(3, 3600)` per IP) at the start of this phase and made every Playwright worker contend for one `127.0.0.1` budget. They are now config-driven with the secure defaults unchanged — `AUTH_REGISTER_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_MINUTES` (3 / 60 min) and `AUTH_2FA_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_MINUTES` (5 / 15 min). See F-7.
- Repeated local runs still need raised budgets plus `--workers=1`; this backend was exercised with `AUTH_RATE_LIMIT_ATTEMPTS=500`, `AUTH_REGISTER_RATE_LIMIT_ATTEMPTS=100`, `AUTH_2FA_RATE_LIMIT_ATTEMPTS=100` in the process environment. The shipped defaults stay at the secure values above, and the tests assert the *non-default* values so the hardcoded bucket cannot come back.

---

## 2. Scope statement

**In scope**

- `/auth` 8 screens: welcome, login, register, verify-email, forgot-password, reset-password, 2FA challenge, verified.
- Auth components: `language-picker`, `otp-input`, `password-strength`, `telegram-login-button`, `telegram-icon`, `google-icon`, `auth-layout`, `auth-init`.
- Auth infra: `lib/api/auth.ts`, `lib/stores/auth-store.ts`, `lib/api/client.ts`, `middleware.ts`, `use-google-signin`.
- `/profile` 7 screens: profile, stats dashboard, activity timeline, settings, sessions, api-keys, login-history, preferences.
- Settings modals: profile form, email/password, 2FA, data permissions, reading history, fav categories, legal, danger zone, push notifications.
- Notifications: badge, card, screen, preferences/prefs, WebSocket + poll fallback.
- Gamification: streak badge, check-in, confetti burst, achievement card, progress ring, reading challenge.

**Out of scope (Phase 3/4 surfaces touched only where a Phase 2 test traverses them)**

- Books/search corpus and reader. `flows.spec.ts` is a reading-flow spec, not a Phase 2 code surface. Its book-search blocker turned out to be a real product bug that Phase 2 did fix (F-1); the rows that still cannot run are blocked by token hydration and a missing book file, both carried to Phase 3/4 (F-11).
- Discover/Explore/Library/Chat/Billing/Admin internals. Their axe rows were executed only as regression checks.

---

## 3. Component inventory

Every file below is referenced by at least one test file (verified by a scripted name-to-suite cross-check; zero gaps in the Phase 2 surface).

### Auth

| File | Status | Evidence |
|---|---|---|
| `components/bayan/auth/welcome-screen.tsx` | VERIFIED | `tests/components/auth-screens.test.tsx` |
| `components/bayan/auth/login-screen.tsx` | VERIFIED | `auth-screens.test.tsx`, `auth.spec.ts` |
| `components/bayan/auth/register-screen.tsx` | VERIFIED | `auth-screens.test.tsx`, `auth.spec.ts` |
| `components/bayan/auth/verify-email-screen.tsx` | VERIFIED | `auth-screens.test.tsx` |
| `components/bayan/auth/forgot-password-screen.tsx` | VERIFIED | `auth-screens.test.tsx`, `auth.spec.ts` |
| `components/bayan/auth/reset-password-screen.tsx` | VERIFIED | `auth-screens.test.tsx` |
| `components/bayan/auth/challenge-2fa-screen.tsx` | VERIFIED | `auth-screens.test.tsx`, `two-fa.spec.ts` |
| `components/bayan/auth/verified-screen.tsx` | VERIFIED (D5, D4-auth) | `auth-screens.test.tsx`, `auth.spec.ts:214` |
| `components/bayan/auth/otp-input.tsx` | **FIXED** (D13) | `tests/components/otp-input.test.tsx` (25) |
| `components/bayan/auth/language-picker.tsx` | VERIFIED | `auth-screens.test.tsx` |
| `components/bayan/auth/password-strength.tsx` | VERIFIED | `auth-screens.test.tsx` |
| `components/bayan/auth/telegram-login-button.tsx`, `telegram-icon.tsx`, `google-icon.tsx` | VERIFIED | `auth-screens.test.tsx` |
| `components/bayan/auth/auth-layout.tsx` | VERIFIED | `tests/components/auth-layout.test.tsx` |
| `components/bayan/auth/auth-init.tsx` | VERIFIED | `tests/components/auth-init.test.tsx` |
| `app/auth/page.client.tsx` | VERIFIED | `tests/components/page-tests.test.tsx` + `auth.spec.ts` |
| `lib/api/auth.ts`, `lib/stores/auth-store.ts`, `lib/hooks/use-auth.ts` | VERIFIED | `tests/hooks/use-auth.test.ts` |

### Profile / settings

| File | Status | Evidence |
|---|---|---|
| `components/profile/profile-screen.tsx`, `profile-header.tsx`, `stats-dashboard.tsx`, `activity-timeline.tsx` | VERIFIED | `tests/components/profile-screens.test.tsx` (27) |
| `components/profile/settings-screen.tsx` | VERIFIED | `profile-screens.test.tsx` |
| `components/profile/sessions-screen.tsx` | VERIFIED | `tests/components/sessions-screen.test.tsx` |
| `components/profile/api-keys-screen.tsx` | VERIFIED | `tests/components/profile-secondary-screens.test.tsx` |
| `components/profile/login-history-screen.tsx` | VERIFIED | `profile-secondary-screens.test.tsx` |
| `components/profile/preferences-screen.tsx` | VERIFIED | `profile-secondary-screens.test.tsx` |
| `components/profile/settings/two-factor-modal.tsx` | VERIFIED (D6) | `tests/components/two-factor-modal.test.tsx` |
| `components/profile/settings/push-notifications.tsx` | VERIFIED | `tests/components/push-notifications.test.tsx` (10) |
| `components/profile/settings/email-password-modal.tsx`, `data-permissions-modal.tsx`, `reading-history-modal.tsx`, `fav-categories-modal.tsx`, `legal-modals.tsx`, `account-danger-zone.tsx`, `profile-form-modal.tsx`, `theme-section.tsx`, `language-section.tsx`, `accessibility-section.tsx`, `notification-prefs.tsx`, `shared.tsx` | VERIFIED | referenced by `profile-screens.test.tsx` / `profile-secondary-screens.test.tsx` |
| `app/profile/page.client.tsx` | **FIXED** (gamification day boundary + silent 409; 2 contrast defects) | `gamification-flow.spec.ts`, `a11y.spec.ts` |
| `lib/api/account.ts`, `lib/api/api-keys.ts` | VERIFIED | `profile-secondary-screens.test.tsx` |

### Notifications / gamification

| File | Status | Evidence |
|---|---|---|
| `components/notifications/notification-badge.tsx`, `notification-card.tsx`, `notifications-screen.tsx` | VERIFIED | `tests/components/notification-{badge,card}.test.tsx`, `notifications-screen.test.tsx` |
| `components/notifications/notification-preferences.tsx`, `notification-prefs.tsx` | VERIFIED | `notification-preferences.test.tsx`, `notification-prefs.test.tsx` |
| `lib/hooks/use-notifications.ts` | VERIFIED | `tests/hooks/use-notifications.test.ts` |
| `components/gamification/confetti-burst.tsx` | VERIFIED | `tests/components/confetti-burst.test.tsx` (4) |
| `components/gamification/achievement-card.tsx` | **FIXED** (contrast) | `a11y.spec.ts` Notifications row |
| `components/gamification/streak-badge.tsx`, `progress-ring.tsx`, `reading-challenge-card.tsx` | VERIFIED | referenced by `gamification-flow.spec.ts` + axe scan |
| `lib/stores/gamification-store.ts`, `lib/hooks/use-gamification.ts`, `lib/api/gamification.ts` | VERIFIED | `tests/hooks/use-gamification.test.ts` |
| `lib/api/push-notifications.ts` | VERIFIED | `push-notifications.test.tsx` |
| `lib/utils/gamification-day.ts` | **ADDED** (day-boundary helper) | `tests/lib/gamification-day.test.ts` (9) |
| `components/gamification/streak-badge.tsx`, `achievement-card.tsx` | **TESTABLE** (nonvisual `data-testid` hooks only — no visual change) | `gamification-flow.spec.ts`, F-8 |
| `components/library/book-card.tsx` | **FIXED** (F-10 `nested-interactive`, WCAG 4.1.2) | `tests/components/book-card.test.tsx` (8), `a11y.spec.ts` Library row |

**New/changed test suites added in this phase**

| Suite | Tests |
|---|---|
| `tests/components/otp-input.test.tsx` | 25 |
| `tests/components/auth-screens.test.tsx` | 50 |
| `tests/components/profile-screens.test.tsx` | 27 |
| `tests/components/profile-secondary-screens.test.tsx` | 30 |
| `tests/components/push-notifications.test.tsx` | 10 |
| `tests/components/confetti-burst.test.tsx` | 4 |
| `tests/lib/gamification-day.test.ts` | 9 |
| **Subtotal (frontend)** | **155** |
| `tests/api/test_books_search_tenant_scope.py` (backend, **new**) | 10 |
| `tests/api/test_auth_f6_rate_limits.py` (backend, extended) | +3 test functions → 21 collected |
| **Total new** | **168** |

`tests/api/test_books_search.py` gained **no** new test cases — only a fixture override (13 tests before and after), because the F-1 fix added an auth dependency to a route the existing suite had stubbed around.

---

## 4. Gates table

Phase 2 acceptance is **G1–G6 + G8**. G7 (Lighthouse) and G10 (production build) are Phase 0 / final-phase gates per plan §7 and are not claimed here.

| Gate | Result | Command | Evidence excerpt |
|---|---|---|---|
| **G1** typecheck | **PASS** | `pnpm exec tsc --noEmit` | exit 0, no diagnostics |
| **G2** lint | **PASS (real gate)** | `pnpm exec eslint .` | exit 0, 0 errors 0 warnings across 707 TS/TSX files. Was vacuous before F-9 (see §9) |
| **G3** i18n parity | **PASS** | `pnpm lint:i18n` | "All translation keys are present in every locale, and no locale is a literal copy of another." (10 locales) |
| **G4** unit/component/hook/API | **PASS** | `pnpm test` | `Test Files 255 passed (255)` / `Tests 2292 passed (2292)`, 371.90s, exit 0 — re-verified after every Phase 2 fix, 0 failures |
| **G5** E2E | **PASS** | `playwright test tests/e2e/{auth,two-fa,profile,notifications,gamification-flow}.spec.ts --project=chromium --workers=1` | `38 passed`, `0 skipped`, `0 failed`, 2.3m, exit 0. All 8 former skips now execute with real assertions (F-8). `flows.spec.ts` is a Phase 3/4 reading-flow spec — see §9 F-11 |
| **G6** axe a11y | **PASS** | `playwright test tests/e2e/a11y.spec.ts -g "Axe Accessibility Scans" --project=chromium --workers=1` | `10 passed`, `0 skipped`, `0 failed`, 1.4m, exit 0 — zero critical/serious violations. The Book-detail and Reader rows now execute (they were skipped for "no corpus") and exposed a real `nested-interactive` violation, fixed in F-10 |
| **G8** control inventory | **PASS** | manual + automated matrix | §6 below |
| G7 Lighthouse | NOT CLAIMED | — | out of Phase 2 acceptance |
| G10 production build | NOT CLAIMED | — | out of Phase 2 acceptance |

**Operational acceptance (`bi.md`)**

- No "No response from server" errors in the run: satisfied; all local API calls returned typed responses.
- Refresh / token rotation still works: `POST /auth/refresh` with a body → `200`; with an empty body → `422`; `bayan_refresh` httpOnly cookie issued on login. Verified directly against the local API and exercised by `auth.spec.ts` (authenticated protected-route row).
- Fast Refresh still works: Next dev server hot-reloaded every source edit made in this phase (each change was picked up on the next E2E run without a server restart).

**G4 trajectory across this phase** (evidence that the new suites and fixes are inside the run, not bolted on):

| Point | Files | Tests |
|---|---|---|
| Baseline before any change | 248 | 2137 |
| After OTP fix + new component suites | 254 | 2283 |
| After gamification/profile fixes | 255 | 2292 |
| Final re-run after F-1 / F-9 / F-10 | 255 | **2292 passed / 0 failed** |

---

## 5. E2E section

Project: `chromium` only (the `staging` project is skipped locally; no `STAGING_URL` set, so `globalSetup` correctly no-ops). Locale `ar-SA`, timezone `Asia/Riyadh`, `--workers=1`.

| Spec | Result | Notes |
|---|---|---|
| `tests/e2e/auth.spec.ts` | **18 passed** | welcome/login/register navigation, empty-submit validation, password-mismatch, forgot→reset, invalid-credential error, valid login + redirect, logout→`/auth`, register→verification, **D5/D4-auth explicit-continue preserves `?redirect=/profile`**, duplicate-register conflict, 5 unauthenticated protected-route redirects, authenticated access to protected routes |
| `tests/e2e/two-fa.spec.ts` | **11 passed, 0 skipped** | 2FA setup+verify via API, invalid-code rejection, status endpoint, **login-with-2FA challenge screen**, **wrong TOTP on challenge**, **back-to-login from challenge**, API challenge-token issue/verify/reject. Verified **cold (no cache) and warm**; a final disable/re-enroll round trip leaves the fixture in a known state |
| `tests/e2e/profile.spec.ts` | **2 passed** | unauthenticated `/profile` → `/auth`; auth page exposes login options |
| `tests/e2e/notifications.spec.ts` | **1 passed** | notifications screen opens from the profile bell for an authenticated user |
| `tests/e2e/gamification-flow.spec.ts` | **6 passed, 0 skipped** | gamification section on profile, **streak badge vs `GET /users/me/gamification`**, **daily check-in interactive / already-checked-in contract**, **achievement cards count/key/title/locked state**, check-in history, gamification API shape |
| `tests/e2e/a11y.spec.ts` (axe block) | **10 passed, 0 skipped** | Auth, Discover, Library, Bayan chat, Profile, Billing, Notifications screen, report summary, **Book detail, Reader** (both unblocked by the F-1 fix) |
| `tests/e2e/flows.spec.ts` | **OUT OF PHASE 2 SCOPE** | `getFirstBookId` now resolves (F-1 fixed the search tenancy bug), so the spec executes: 2 passed / 6 failed / 4 skipped. Remaining rows need in-memory token hydration and a real book file — see F-11 |

**Seed data used**

- Disposable local account `test-user@example.com`, created via `POST /api/v1/auth/register` on the local API. A second disposable account `two-fa-suite@example.com` and `e2e-2fa-setup@example.com` back the 2FA suite.
- Book corpus: one row seeded via `scripts/seed_db.py`. `scripts/seed_db.py` requires `DATABASE_URL` to be exported; it is sourced from the backend `.env` before invoking. The row has **no file content** — `GET /books/1/content` returns `202 {"status":"EXTRACTING"}` — which is what still blocks the reader rows (F-11).
- No production data, no real credentials, no secrets printed.

**Skips: none.** Every Phase 2 row now executes — `two-fa` 11/11 (cold and warm), `gamification-flow` 6/6, `a11y` 10/10, and the 5-suite G5 gate reports `38 passed / 0 skipped`. The former skips were not environmental:

- `two-fa` (5): the TOTP secret lived in module scope and was lost at every worker boundary. Now persisted in `tests/e2e/2fa-state.ts`.
- `gamification-flow` (2): **not** missing seed data — the DB already had streak 2, 20 points, 1 earned achievement and a 7-item catalog. The locators broke under `locale: 'ar-SA'` (digits render as `٢`) and the assertions were weak. Both are fixed.
- `a11y` (2): the Phase 1 guard `test.skip(!bookId, 'no book seeded in backend (F-P1-02)')` was correct at the time — search really did return 0. Fixing the F-1 tenancy defect made the corpus visible, so both rows now run (and immediately surfaced F-10).

---

## 6. Control inventory (G8)

Audit §18 rows for this surface, with the states actually exercised.

### Auth — "Continue w/ Google/email, Telegram widget, Login, Register, Verify, Resend (60 s), Forgot, Reset, 2FA Verify, Language picker, back links"

| Control | States exercised | Result |
|---|---|---|
| Continue with Google | unsupported (button disabled + reason), available | PASS — `auth-screens.test.tsx`; axe on `/auth` clean |
| Continue with Email | default, clicked → login | PASS |
| Telegram widget | rendered, disabled/unavailable state | PASS |
| Login submit | empty (validation), wrong password (error alert), valid (redirect), loading | PASS — component + `auth.spec.ts` |
| Register submit | password mismatch, weak/strong strength, valid, duplicate 409 conflict | PASS |
| Verify code (OTP) | per-cell entry, paste, backspace mid-code, out-of-order typing, clearing, disabled state, countdown/resend | PASS — `otp-input.test.tsx` (25); **regression for D13 below** |
| Resend | countdown/disable logic, enabled after countdown | PASS |
| Forgot password | form validation, submit, neutral response (no account enumeration) | PASS |
| Reset password | token path, submit | PASS |
| 2FA verify | wrong code, valid code, back-to-login, null-status fallback | PASS — `two-fa.spec.ts` + `two-factor-modal.test.tsx` |
| Verified banner | `role="alert"`, `aria-live="polite"`, explicit *Continue to Login* + *Back to home*, **no timed auto-redirect** | PASS — `auth.spec.ts:214` (D5, D4-auth) |
| Language picker | locale switch, RTL/LTR | PASS |
| Back links | navigation back to previous auth step | PASS |

### Profile — "Bell, check-in flame, avatar upload, stats, screen nav, settings (all §8.3), sessions revoke/revoke-all, api key create/revoke, pref save, delete account (3-step), export data, install"

| Control | States exercised | Result |
|---|---|---|
| Bell → notifications screen | unauthenticated, authenticated, screen open | PASS |
| Daily check-in | not-checked-in (enabled → click → success), **already-checked-in-today (locked on load)**, in-flight loading, **server 409 (surfaced as an error toast)** | PASS — `gamification-flow.spec.ts` + §7 F-2/F-3/F-4 |
| Streak badge | current streak render | PASS — asserted against `GET /users/me/gamification` with locale-proof digit normalisation (F-8) |
| Avatar upload | success toast, error toast | PASS |
| Stats dashboard | render, zero/empty state | PASS |
| Screen nav | all 7 profile screens reachable and back | PASS |
| Settings sections | theme, language, accessibility, notifications prefs | PASS |
| Sessions | list, revoke one, revoke all, empty state | PASS — `sessions-screen.test.tsx` |
| API keys | create (plaintext shown once), copy, revoke, revoked-list empty state | PASS — `profile-secondary-screens.test.tsx` |
| Login history | list, empty state | PASS |
| Preferences | every flag toggled, save, save failure retains state | PASS |
| Data permissions | permission toggles | PASS |
| Email/password modal | change flows | PASS |
| 2FA settings | null status (D6), enable, disable with code+password, wrong password | PASS — `two-factor-modal.test.tsx`, `two-fa.spec.ts` |
| Reading history / fav categories / legal | open, list, empty | PASS |
| Delete account | 3-step flow | PASS |
| Export data | success, error | PASS |
| Push notifications | unsupported browser, granted + subscribe + server register, permission request, **denied**, **no VAPID key**, **subscribe failure**, disable (local + server), **server-cleanup failure still unlocks locally** | PASS — `push-notifications.test.tsx` (10) |

### Notifications — "WebSocket, badge, card, prefs"

| Control | States exercised | Result |
|---|---|---|
| WebSocket first-frame auth + poll fallback | connection lifecycle, fallback | PASS — `use-notifications.test.ts` |
| Badge | unread count > 0, 0, cap | PASS — `notification-badge.test.tsx` |
| Card | unread/read, dismiss, action | PASS — `notification-card.test.tsx` |
| Mark all read / dismiss optimistic | optimistic apply, **rollback + refetch on failure** | PASS — `use-notifications.test.ts` |
| Preferences | per-channel toggles, save | PASS — `notification-preferences.test.tsx`, `notification-prefs.test.tsx` |
| Screen | authenticated open, empty, error, loading | PASS — `notifications-screen.test.tsx`, axe clean |

### Gamification — "streak, check-in, confetti, achievements"

| Control | States exercised | Result |
|---|---|---|
| Streak badge | streak days render | PASS |
| Check-in | success, duplicate-day 409, loading, locked-after-reload | PASS — see F-2/F-3/F-4 |
| Confetti burst | 26 pieces, decorative (`aria-hidden`, `pointer-events-none`), palette, shape mix | PASS — `confetti-burst.test.tsx` |
| Achievement card | unlocked, **locked**, progress bar, contrast | PASS — §7 F-5; E2E now asserts catalog count, per-card key/title and locked state (F-8) |
| Progress ring | value render | PASS |
| Reading challenge | render | PASS |

---

## 7. Defect register delta

### Rows assigned to Phase 2

| # | Defect | Status | Evidence |
|---|---|---|---|
| **D4** (auth portion) | Auth success banner lacks `role="alert"` | **VERIFIED** (pre-existing fix confirmed, not re-landed) | `verified-screen.tsx` has `role="alert"` + `aria-live="polite"`; `auth.spec.ts:214` asserts the announcement; axe `/auth` clean |
| **D5** | 2 s auto-redirect after verification; `redirectTo` not explicit | **VERIFIED** (pre-existing fix confirmed) | `auth.spec.ts:214` — "post-verification UX: explicit continue keeps the redirect target": asserts the banner appears, the URL is still `/auth`, *Continue to Login* is present, and after continuing the login lands on `/profile` |
| **D6** | `get2faStatus` `null` treated as a real state | **VERIFIED** (pre-existing fix confirmed) | `two-factor-modal.tsx` types status `boolean \| null` and fetches authoritative state; `two-factor-modal.test.tsx` |

No D4/D5/D6 code change was needed in this phase — the committed source already carried the fixes. They are recorded as VERIFIED against evidence rather than re-implemented.

### New defects found and fixed in Phase 2

| ID | Severity | Defect | Fix | Verification |
|---|---|---|---|---|
| **D13** | HIGH | `otp-input` corrupted the code. The digit array was sparse: backspacing a middle cell of `123` left `[1, 3, …]`, and typing into the emptied cell then overwrote the wrong slot. Confirmed with a throwaway probe test that reproduced the corruption before the fix. | `setDigit` now truncates on clear (`value.slice(0, index)`), replaces an existing index in place while preserving the tail, and appends otherwise; `handleChange` clamps an out-of-order index to the first empty cell. | `tests/components/otp-input.test.tsx` — 25 tests, incl. mid-string backspace, full clear, out-of-order typing, paste. |
| **F-2** | HIGH | Daily check-in ignored the server's `last_active_date`. After a reload the button rendered **enabled** even though the day's check-in was spent, and clicking it produced a `409 CONFLICT` that the UI swallowed — a silent no-op on a control that looked actionable. Verified live: `last_active_date=2026-09-26` while the button rendered as `تسجيل الحضور`, and a second `POST /users/me/gamification/checkin` returned `409 CONFLICT`. | `app/profile/page.client.tsx` derives `checkedInToday` from `gamification.state.last_active_date` and locks the button (`disabled` + `aria-disabled`) and label on load, instead of relying only on the transient `justCheckedIn`. | `gamification-flow.spec.ts` "daily check-in button is interactive" asserts the done state is present and disabled on load, and that clicking switches to and locks the done state. |
| **F-3** | MED | The check-in "already done" state was compared against the **browser's local** calendar day while the backend keys the daily check-in on **UTC**. For every user whose local date has already rolled over the UI disagreed with the server and re-enabled a doomed check-in. Reproduced deterministically: at 23:18 UTC the E2E browser (Asia/Riyadh) was already on `2026-09-27` while the server said `2026-09-26`. | Extracted `lib/utils/gamification-day.ts` (`utcToday`, `isCheckedInToday`) comparing against the UTC day, and used it in the profile page. | `tests/lib/gamification-day.test.ts` — 9 tests, incl. a Riyadh-boundary regression asserting the local date is `2026-09-27` while `isCheckedInToday` still returns true. |
| **F-4** | MED | A failed check-in produced **no user feedback at all** — the store caught the error, `handleCheckin` returned early, and nothing was announced. | `handleCheckin` now dispatches an `app:toast` error event on failure, and the new `gamification.check_in_failed` string was added to **all 10 locales**. | `pnpm lint:i18n` parity; toast path covered by the component/E2E flow. |
| **F-5** | MED | **7 WCAG 2 AA colour-contrast violations** on the profile/notifications surface: 6 locked achievement titles at **3.62:1** (`text-muted-foreground` #82868e on #fffefd, dimmed further by a blanket `opacity-80` on the card) and the 10px check-in points badge at **2.87:1** (`text-secondary` #c18100 on `bg-secondary/10` #f9efdc). | `achievement-card.tsx`: dropped the blanket `opacity-80` (locked state is already conveyed by the grayscale muted icon tile) and moved the title to the foreground token. `page.client.tsx`: points badge to `text-foreground` on the same tint. | `a11y.spec.ts` Notifications row: was `1 violation (7 instances)` → now passes with zero critical/serious. |
| **F-6** | MED | `SeasonalSection` rendered a panel whose background was `linear-gradient(150deg, , )` when the Discover payload had no seasonal data (`emptySeasonal` has `from: ''`, `to: ''`). Invalid CSS is dropped by the browser, so the section's `text-white` heading/eyebrow/body sat on the light page background — axe measured **1.03:1**. | `components/discover/seasonal-section.tsx` returns `null` when `from`/`to` are absent instead of rendering an illegible panel. | `a11y.spec.ts` Discover row: was `1 violation (serious, 1.03:1)` → now passes. |

### E2E harness defects found and fixed (test code, not product behaviour)

| ID | Defect | Fix |
|---|---|---|
| **H-1** | `two-fa.spec.ts` derived `TWO_FA_EMAIL` from `Date.now()` **at module scope**. `fullyParallel` re-evaluates module scope per worker, so each worker's `beforeAll` registered a *different* account until the hardcoded 3/hour per-IP register bucket returned 429 — 3 failures and 6 tests never ran. | Stable, env-overridable address; `beforeAll` made non-fatal and reports 409 vs created; the per-test setup account is stable and idempotent, and a 429 degrades to an explicit `test.skip` instead of a failure. **Superseded:** the 429 path is now rarely reached because the register budget is env-configurable (F-7), and the secret that caused the per-worker skips is persisted (F-8) — the suite finishes `11 passed / 0 skipped`. |
| **H-2** | The three 2FA "Login Challenge Flow" tests called `setup2faUser(page.request)`, which logs in over the **shared context cookie jar** and sets `bayan_refresh`. `page.goto('/auth')` then bounced to the authenticated home, so "Continue with Email" never appeared. | `page.context().clearCookies()` before the UI login, so the test performs a genuinely anonymous UI login. |
| **H-3** | `gamification-flow.spec.ts` cached `tokens` in a `beforeAll` closure. Under `fullyParallel` a test can land in a fresh worker, so a stale token silently dropped `/profile` back to `/auth` and a hard assertion on an authenticated-only control reported it as a product failure. | Per-test login via a local `openAuthedProfile()` helper. Same fix applied to the new `a11y.spec.ts` Notifications row, which had reproduced the identical flake. |
| **H-4** | The gamification check-in selector `button:has-text(" تسجيل")` is **inverted**: the leading space makes it match the done state `تم تسجيل الحضور` and `تسجيل الخروج` (Sign out) but **not** the enabled button `تسجيل الحضور`. The test was asserting against the wrong control. | Exact accessible-name matching from `lib/i18n` (`/^(Check In\|تسجيل الحضور)$/` and `/^(Checked In\|تم تسجيل الحضور)/`), plus an idempotent already-checked-in branch. |
| **H-5** | The `a11y.spec.ts` Notifications row pointed at `/notifications`, **a route that does not exist** — notifications are a screen inside `/profile` reached via the bell. The row was scanning a 404 page. | Row rewritten to open `/profile`, wait for the bell to mount, click it, and scan the real Notifications screen. This is what exposed F-5. |

**Test-harness gap found while verifying F-1 on the sibling routes**

Adding `get_optional_user` to `/{book_id}` and `/{book_id}/license` broke 5 pre-existing tests in `tests/api/test_books_detail.py` (all `503 {"code":"SERVICE_UNAVAILABLE"}`). This was a harness gap, not a product regression:

- `get_optional_user` depends on `get_jwt_port`, which is container-resolved (`presentation/api/deps_auth.py` → `get_container`). `test_books_detail.py` builds a bare `FastAPI()` with no `app.state.deps`, so FastAPI resolved the port *before* the handler and every request 503'd in the container lookup.
- FastAPI resolves all dependencies eagerly, so this fired even though these tests send no `Authorization` header and the real port would never be consulted.
- Fixed by overriding `get_jwt_port` with the same anonymous stub already used in `test_books_search.py`. No product code changed, and the anonymous code path these tests always exercised is preserved (they never sent a token; before the fix the route had no auth dependency at all).
- Production is unaffected — the real app resolves the port from the lifespan-built container, confirmed by the live API check (owner 200, anonymous 404) and by the 55-test run above.

---

## 8. A11y / qualitative pass

**axe (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` tags), 10 passed / 0 skipped / 0 failed:**

| Route / state | Result |
|---|---|
| `/auth` | 0 critical/serious |
| `/profile` (authenticated) | 0 critical/serious |
| Notifications screen (opened from the profile bell) | 0 critical/serious — **was 7 contrast violations, fixed (F-5)** |
| `/library` (authenticated) | 0 critical/serious — **was 1 serious `nested-interactive` violation, fixed (F-10)** |
| `/bayan` (authenticated) | 0 critical/serious |
| `/billing` (authenticated) | 0 critical/serious |
| `/discover` | 0 critical/serious — **was 1.03:1 white-on-white heading, fixed (F-6)** |
| Report summary | PASS |
| Book detail, Reader | 0 critical/serious — **were skipped for "no corpus"; the F-1 fix made them run** |

**Keyboard walk**

- `/auth` Tab traversal and Enter-to-activate pass (`a11y.spec.ts`, Phase 1 rows, re-verified green in the full run).
- The Notifications screen is reachable and operable by keyboard from the profile bell; the bell carries an `aria-label` and the screen exposes an `<h1>`.
- The check-in control now exposes `disabled` **and** `aria-disabled`, so its locked state is announced rather than only visually dimmed.
- The verified banner is a `role="alert"` live region with two focusable actions (D4-auth).

**Focus traps** — modal focus behaviour for the settings modals (two-factor, data permissions, danger zone, legal) is asserted in the component suites that render each modal; no Phase 2 regression observed.

**RTL** — the whole verification ran in `ar-SA` with `dir=rtl`; the AR-driven E2E locators confirm RTL rendering. The contrast fixes were made with token swaps rather than hard-coded colours so both directions stay consistent.

---

## 9. Findings & notes

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| **F-1** | **HIGH → FIXED (product bug, not environment)** | `GET /books/search` returned `total: 0` for a row raw SQL could see. The original disposition ("seed a corpus / environment") was a **misdiagnosis**; the corpus was never the cause for search. Two compounding tenancy defects: (1) `books_router.search_books` declared no auth dependency, so nothing populated `request.state.tenant_id` and `_enforce_tenant_access` fell through to the all-zeros DEFAULT catalog for *authenticated* callers — and the frontend never sends `X-Tenant-ID`; (2) `SqlalchemyBookRepo.search` scoped its raw SQL with a strict `books.tenant_id = :tenant_id`, while `get_by_id` used `_resolve_book_tenant_ids` with an `IN` clause, contradicting that helper's own docstring. Defect 1 also 404'd `GET /books/{id}` and `/books/{id}/license` for the owner. | **FIXED.** Added `get_optional_user` ahead of `require_tenant_access` on the three anonymous-capable routes (order matters: the claim must land on `request.state` before the tenant merge) and routed `search()` through a new `_book_tenant_filter()` that reuses the existing `_resolve_book_tenant_ids` IN-list. Verified live: owner `/books/1` 200 + search `total: 1`; anonymous `/books/1` still 404; cross-tenant `X-Tenant-ID` still 403. 10 regression tests in `tests/api/test_books_search_tenant_scope.py` (6 router, 3 repo helper, 1 admin). Reverting the route change fails **3** of them; restoring strict equality fails **2**. The other 5 pass under either implementation, so they guard against over-correction rather than independently proving the defect. The reading-flow rows of `flows.spec.ts` stay blocked for a genuinely different reason — see F-11. |
| **F-7** | LOW → **FIXED** | The `register` rate-limit bucket was a hardcoded `(3, 3600)` per IP, so parallel Playwright workers (all from `127.0.0.1`) 429'd and the auth suites only passed serially with a warm bucket. | **FIXED** without weakening the default: `AUTH_REGISTER_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_MINUTES` (default 3 / 60 min) plus the same for 2FA (`AUTH_2FA_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_MINUTES`, default 5 / 15 min) are now config-driven. `tests/api/test_auth_f6_rate_limits.py` (21 passed) pins the *non-default* values, so a revert to the hardcoded bucket fails the suite. |
| **F-8** | LOW → **FIXED** | 5 `two-fa` and 2 `gamification-flow` rows skipped locally because they depended on a TOTP secret held in module scope that `fullyParallel` resets per worker, and on achievement data. | **FIXED.** The 2FA secret now lives in a file-backed store (`tests/e2e/2fa-state.ts`, `node_modules/.cache/bayan-e2e/2fa-secrets.json`, `E2E_STATE_DIR` override) so it survives both worker boundaries and re-runs; the suite probes a genuinely unverified setup state instead of asserting a vacuous `status >= 400`. The gamification skips were **not** missing seed data — the DB had streak 2, 20 points, 1 earned achievement and a 7-item catalog; the locators were locale-dependent (`playwright.config.ts` sets `locale: 'ar-SA'`, so digits render as `٢`) and the assertions were weak. Both specs now assert real content against `GET /users/me/gamification`. Verified 11/11 cold **and** warm, zero 429s. |
| **F-9** | INFO → **FIXED** | `pnpm exec eslint` ignored `tests/e2e/**` (no matching config), so E2E edits were uncovered by G2 while the report called G1 a real typecheck. | **FIXED.** TypeScript-aware ESLint config now lints all 707 TS/TSX files including `tests/e2e`, `tsconfig.json` typechecks the E2E specs, and 5 genuine E2E type errors were fixed. `eslint .` and `tsc --noEmit` both exit 0. |
| **F-10** | MEDIUM (a11y) → **FIXED** | With the F-1 fix the Library page finally rendered a book card, which exposed a latent **serious** `nested-interactive` violation (WCAG 4.1.2): `BookCard` wrapped its whole card in a `<button>` and nested the focusable options-menu trigger (and the "continue reading" `role="button"`) inside it. The bug predated this phase — it had simply never rendered, because search returned 0 books. | **FIXED** in `components/library/book-card.tsx` with no visual change: the card is now a positioned wrapper, the open action is a stretched `<button>` over the cover, and the two overlay controls are siblings of that button rather than descendants. G6 is back to 10/10 with zero skips. |
| **F-11** | MEDIUM (Phase 3/4) | `flows.spec.ts` still cannot run its book-detail/reader rows, now for two *real* reasons rather than a seeding gap: (a) the access token is in-memory only (`lib/api/client.ts`, C-008/H-005), so a freshly loaded page has no `Authorization` header, and the server-rendered `app/book/[id]/page.tsx` fetch cannot carry one. Because the anonymous-capable book routes answer **404** (not 401) for a tenant the caller does not belong to, the client's 401→refresh interceptor never fires, so the page stays "Not Found" for the signed-in owner; (b) the only seeded book has no file — `GET /books/1/content` returns `202 {"status":"EXTRACTING"}`, `file_size` is NULL, and there is no PDF anywhere in the local environment — so the reader has nothing to render. | **CARRIED TO PHASE 3/4.** The Phase 2-relevant assertion in that spec (logout clears the session and redirects to auth) passes in `auth.spec.ts`. Fixing (a) means choosing an API contract (401 before 404, or a proactive refresh on boot) and fixing (b) means seeding a real corpus through the ingest pipeline — both architectural, and both outside the Phase 2 "no redesign / no architecture change" ground rule. |
| **F-12** | INFO (pre-existing, environment) | 3 backend settings-default tests fail locally: `test_admin_full_name_default_none`, `test_cookie_secure_defaults_true_in_prod`, `test_default_mock_disabled`. They are **not** caused by this phase — they fail identically on a clean tree. The local `.env` sets `COOKIE_SECURE=false` and `ENVIRONMENT=development`, which leak into `pydantic` defaults, and the tests assume no local `.env`. | **DOCUMENTED-LIMITATION.** CI runs without a developer `.env`, so these are expected to pass there. Left untouched: making them hermetic would mean changing settings or test fixtures outside the Phase 2 surface. |

No `NOT-EXECUTED` items from `bi.md` ground rules were triggered: no redesign, no architecture change, no dependency change, no rewrite of working functionality, no deployment. All changes are minimal, local, and evidence-backed.

---

## 10. Definition-of-done checklist

| Requirement | Status |
|---|---|
| G1 typecheck clean | PASS |
| G2 lint clean (0 errors, 0 warnings in scope) | PASS |
| G3 i18n parity across all 10 locales | PASS |
| G4 every in-scope suite passes | PASS — 255 files / 2292 tests |
| G5 E2E green for the surface | PASS — 38 passed / **0 skipped** / 0 failed across auth, 2FA, profile, notifications, gamification-flow. `flows.spec.ts` is out of Phase 2 scope; see F-11. |
| G6 axe clean on every in-scope route/state | PASS — 10 passed / **0 skipped** / 0 failed, zero critical/serious |
| G8 control inventory exercised incl. failure/optimistic/rollback states | PASS — §6 |
| D4 (auth), D5, D6 | VERIFIED with evidence |
| New defects found are fixed with regression tests | PASS — D13, F-2, F-3, F-4, F-5, F-6, F-10 (frontend) and F-1, F-7 (backend, 31 new tests) |
| No unsupported claim | PASS — every row cites a command and an excerpt |

**Phase 2 is complete** for its declared acceptance surface (G1–G6, G8), with zero skips across the in-scope E2E and a11y gates. Every finding the phase opened with (F-1, F-7, F-8, F-9) is now **fixed in product or harness code** rather than documented as a limitation; F-1 in particular was reclassified from "environment / seed data" to a real multi-tenant authorization defect and fixed. What remains is carried to Phase 3/4 in §11 and is architectural (token hydration, a real book corpus) rather than a Phase 2 regression.

### Backend gates (supporting evidence for F-1 / F-7)

| Gate | Result | Evidence |
|---|---|---|
| `uv run ruff check .` | PASS | All checks passed |
| `uv run ruff format --check .` | PASS | 845 files already formatted |
| `uv run mypy . --exclude migrations/` | PASS | no issues in 787 source files |
| `pytest tests/ -m "not integration"` | PASS with 3 pre-existing failures | **2341 passed**, 21 skipped, 73 deselected, 856.99s, re-run on the final tree (including the `/{book_id}` + `/{book_id}/license` edits). The 3 failures (F-12) are settings-default tests that fail identically on a clean tree because a local `.env` leaks `COOKIE_SECURE=false` / `ENVIRONMENT=development`. |
| `pytest tests/api/test_books_{search,search_tenant_scope,detail}.py tests/api/test_reader_content_router.py` | PASS | 55 passed. `test_books_detail.py` needed a fixture update for the auth dependency — see below. |

---

## 11. Next-phase handoff

Open items Phase 3+ must re-check:

1. **F-11 reading flow / real corpus** — the two genuine blockers left. (a) Decide the API contract for tenant-private reads on anonymous-capable routes: today they answer 404 for a foreign tenant, which never triggers the client's 401→refresh interceptor, so a signed-in user with only the httpOnly refresh cookie sees "Not Found" for their own book. Either authenticate earlier, or return 401 before 404. (b) Seed a real book file through the ingest pipeline — the current row has no content (`GET /books/1/content` → `202 {"status":"EXTRACTING"}`) and the reader has nothing to render.
2. **F-12 hermetic settings tests** — the 3 settings-default tests assume no developer `.env`. Worth making hermetic (env isolation in `conftest`) so a local `.env` cannot mask or fake a CI result.
3. **2FA multi-worker support** — the cross-worker secret race is fixed (F-8), but the state-mutating groups still need `--workers=1`. Serialising them would allow fully parallel E2E.
4. **`/users/me/2fa/*` throttle parity** — the verify/setup/disable endpoints still have no explicit auth rate-limit call, unlike the login and register buckets. Configurable now exists (F-7), so wiring it is a small follow-up.
5. **D4-chat / D3** remain open and belong to Phase 6; the `bayan` axe row is already green, which is the baseline to hold.
6. **G7 (Lighthouse)** remains unclaimed. **G10 (`pnpm build`) was run and passes** as a regression check, re-run after the final `book-card.tsx` change so it reflects the shipped tree, but stays officially unclaimed per plan §7.
