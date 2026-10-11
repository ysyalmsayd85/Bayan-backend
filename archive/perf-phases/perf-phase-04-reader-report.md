# Phase 4 — Reader Experience Report

**Phase:** 4 — Reader (`/reader?bookId=…`, `components/reader/*`)
**Master plan:** `FRONTEND_100_PERCENT_MASTER_PLAN.md` (Phase 4)
**Report date:** 2026-09-27
**Revision:** 2 — R4-05 fixed (§5). Revision 1 recorded it as open and out of Phase 4 scope.
**Scope rule applied:** no redesign, no architecture or dependency replacement, no deployment. Every number below is copied from a command in this session.

---

## 1. Acceptance gates

Phase 4 acceptance is **G1–G6 and G8**. G7/G10 are not Phase 4 gates; G10 was run anyway as extra evidence.

| Gate | Requirement | Result | Evidence |
|---|---|---|---|
| **G1** | Typecheck clean | **PASS** | `pnpm exec tsc --noEmit` → exit 0 (re-run after every source change) |
| **G2** | Lint clean | **PASS** | `pnpm lint` → exit 0, 0 errors, 0 warnings |
| **G3** | i18n parity | **PASS** | `pnpm lint:i18n` → all keys present in every locale, no locale a literal copy |
| **G4** | Full unit/integration suite | **PASS** | `pnpm exec vitest run` → **263 files, 2,463 tests**, 483.6 s (revision 1: 2,457 — the 6 new R4-05 tests) |
| **G5** | Reader E2E green against the local stack | **PASS (dev server)** — *not re-run this revision, see below* | `tests/e2e/reader.spec.ts` → **25/25 passed** against `next dev`, nothing stubbed |
| **G6** | Axe a11y clean on every in-scope route/state | **PASS (dev server)** — *not re-run this revision* | `tests/e2e/a11y-reader.spec.ts` → **11/11 scans, 0 violations** (WCAG 2.0/2.1 A + AA) |
| **G8** | Interactive control inventory exercised | **PASS** | Per-control matrix in §6, each row mapped to a named test and observed states |
| G10 | Production build (extra, not a Phase 4 gate) | **PASS** | `pnpm build` → exit 0, `sw-version.js` = `bayan-2026-09-27-197c189` |

The reader E2E is **not** a mock suite: content, chapters, bookmarks, notes, highlights, vocabulary and content reports are real requests to the local backend, and the report dialog test asserts a Report ID rendered from a real submission.

**Environment qualifier, stated up front.** G5/G6 are certified against the **dev** server from revision 1. The same suites were re-run against a **production build** in revision 1 and came back **22/25** (reader) and **8/11** (a11y) together, and **20/25** for the reader suite alone — every failure the same auth defect, **R4-05**, described in §5. That defect is now **fixed** (§5.3), but **the production-build E2E pass is not claimed here**, because it was not re-run. See §1.1.

### 1.1 What was and was not re-verified in this revision

This revision changed shared auth code, so the gates were re-run to the extent the environment allowed. Stating it precisely:

| Gate | Re-run in this revision? | Note |
|---|---|---|
| G1, G2, G3, G4 | **Yes** | All four re-run after the final source edit. Numbers above are from that run. |
| G10 | **Yes** | `pnpm build` re-run to exit 0. `public/sw-version.js` is the resulting version stamp. |
| G8 (unit tier) | **Yes** | The reader unit tier re-runs inside G4: `reader-screen.test.tsx` **52/52**, and the reader API/selection/pagination tier **108/108**. |
| **G5, G6 (E2E tier)** | **No** | The local stack was not up in this environment. §1.1.1 explains why, and §1.1.2 states exactly what that costs. |

**1.1.1 Why the E2E tier was not re-run.** Bringing the certified stack up needs Docker PostgreSQL + Redis, a migrated backend (56 revisions, through `0056`), the Phase 4 seed books, and a Playwright Chromium download. The infra containers start cleanly, but this environment has no backend Python environment at all (no `alembic`, no `fastapi`, no `uvicorn`) and only Python 3.14.2, against a 1,812-line hash-pinned `requirements.txt` exported for an older interpreter. The Phase 4 seed file referenced in revision 1 (`/tmp/opencode/phase4-seed.sql`) is also gone. Rebuilding all of that would be reconstructing the *verification environment*, not verifying the change, and doing it from scratch risks certifying a suite against a hand-made fixture rather than the documented one.

**1.1.2 What that costs, stated plainly.** The change in this revision touches exactly two files — `lib/api/client.ts` and `lib/stores/auth-store.ts` — and **no file under `components/reader/*`**. Every reader-surface assertion in §6 is therefore unchanged code, and its revision-1 evidence stands. What is *not* independently re-observed is the end-to-end symptom R4-05 caused (the reader bouncing to `/auth` on a production build). The fix is covered by 6 new regression tests in the G4 suite (§5.4), but **an E2E run is the only way to demonstrate the original symptom is gone in a real browser**, and that demonstration is still owed. The honest status of R4-05 is "fixed and unit-verified, E2E confirmation outstanding" — not "verified fixed".

---

## 2. Environment proof

Recorded from revision 1. No reader code changed in revision 2, so the reader environment is unchanged; the E2E tier was not re-run (§1.1.1).

| Item | Value |
|---|---|
| Frontend root | `/workspaces/my/Bayan-frontend-main/Bayan-frontend-main` |
| Backend root | `/workspaces/my/Bayan-backend-main/Bayan-backend-main` |
| Frontend | `http://localhost:3000` — `next dev` for the certified G5/G6 runs; `next build` + `next start` for the revision-1 production-build re-run (§1) |
| Backend | `http://localhost:8000` — `{"status":"ok","service":"bayan-api"}`, migrations applied through revision `0056` |
| Data stores | PostgreSQL + Redis in Docker (`docker-compose.infra.yml`) |
| Locale / direction under test | `ar-SA`, RTL |
| Test user | `test-user@example.com` (disposable, local only) |
| Seed data | `/tmp/opencode/phase4-seed.sql` — **no longer present** in the current environment (§1.1.1) |
| Book 1 | `Phase4 Reader Book` — 24 paragraphs, 3 chapters, 3 pages |
| Book 2 | `Phase4 Short Book` — 3 paragraphs, 1 page (the no-windowing path) |
| Content endpoint verified | `GET /api/v1/books/1/content` → `status: ready`, `total_paragraphs: 24`, 3 chapters |

**Rate limits.** The backend's login bucket is 5 attempts / 15 min / IP by default, and the reader suite signs in once per test. The local `.env` raises `AUTH_RATE_LIMIT_ATTEMPTS` to 1000 and `AUTH_REGISTER_RATE_LIMIT_ATTEMPTS` to 200. **No backend source was changed**, so the shipped defaults are untouched — see §7 R-01.

---

## 3. Defects found and fixed

Seven defects are fixed in total: the five in this section, the note-composer role in §4, and R4-05 in §5. **D7 and D11 were the two the plan named; the other five were found only by running the real stack** and would have been invisible to unit tests, because every unit test mocked the selection and the content payload.

### 3.1 D7 — selection actions were unreachable by keyboard (FIXED)

`handleSelection` was bound to `mouseup`/`touchend` only. A selection built with `Shift+Arrow` / `Shift+Home` / `Shift+End` fires neither, so a keyboard user could not open the five actions at all. Fixed in `components/reader/reader-screen.tsx` by re-running the same handler from `onKeyUp` for selection keys, with Escape clearing the selection, and a guard so keys pressed inside a focused child control (the action toolbar, a drawer) are not swallowed by the surface.

### 3.2 D11 — tap vs. selection, and two ways a real mouse still lost (FIXED)

`lib/utils/reader-selection.ts` now carries the disambiguation:

- `isSelectionConfinedTo` — the structural test: are both ends of the live range inside the tapped word?
- `isTapGesture` + `TAP_MOVE_TOLERANCE_PX` (5 px) — did the pointer travel? A drag that happens to select exactly one word is still a drag.
- `resolveWordTap` — resolves the tapped word, or `null` when the user was really selecting.

Two further defects were exposed by driving a **real** mouse, and both are part of D11's "tap vs multi-line selection" scope:

- **A single click leaves no selection, so tap-to-translate never fired.** Chromium collapses the selection on a plain click (`isCollapsed === true`, empty string). Requiring a live range meant the word handler bailed out and only a *double*-click ever opened the popup. `resolveWordTap` now treats "no selection" as a tap and returns the word's own text; when a selection *does* exist it must still be confined to that word.
- **The click that follows a gesture destroyed the layer the gesture opened.** The browser fires `click` after `mouseup`. `handleSurfaceTap` treated it as a tap on empty surface and consumed the just-opened layer, so with a real mouse the five actions appeared for one frame and vanished, and a word tap's popup was closed immediately. The trailing click is now distinguished from a fresh tap via a capture-phase flag (`onMouseUpCapture`, armed because a word span's own `mouseup` calls `stopPropagation`), and it is only allowed to dismiss a layer when no gesture layer is open. Verified in-browser: a real drag previously logged `+toolbar … -toolbar` 81 ms apart; it now logs `+toolbar` and stays.

### 3.3 The reader refused to render every real book (FIXED)

`checkChapterIntegrity` (`lib/api/reader.ts`) required each chapter to carry `id` and `paragraph_count`. The shipped `GET /books/{id}/content` returns `{"title","start_index"}` only — verified against the running backend:

```
chapters: [{"title":"الفصل الأول","start_index":0},{"title":"الفصل الثاني","start_index":8},{"title":"الفصل الثالث","start_index":16}]
```

With those fields missing, every chapter was reported as `has no paragraphs` plus `chapters do not cover the whole book`, and the reader rendered the integrity error instead of the book. The wire type now matches the shipped contract (`id`/`paragraph_count` optional) and coverage is derived from consecutive `start_index` values with `total_paragraphs` closing the last chapter; an explicit `paragraph_count` is still honoured when a deployment sends one, and the strict no-gap / no-overlap / full-coverage semantics are unchanged. This is the bug that made the whole reader unusable against real data, and no unit test caught it because every one of them constructed the richer shape.

### 3.4 Reader settings did not survive a reload (FIXED)

`loadSettings()` existed and was called, but the persist effect ran on mount with the pre-hydration defaults and wrote them straight over the stored settings. Measured in the browser:

```
LS_AFTER_PICK    {"theme":"night","fontSize":20,"brightness":100}
LS_BEFORE_RELOAD {"theme":"night","fontSize":20,"brightness":100}
LS_AFTER_RELOAD  {"theme":"day","fontSize":20,"brightness":100}   ← lost
```

Under dev StrictMode the double-invoked mount made the loss permanent. Persisting is now gated on a `settingsHydrated` flag; after the fix the same measurement keeps `night` across the reload. Activity 2 of the plan ("Settings persistence") was simply false before this.

### 3.5 The report dialog's reason select had no accessible name (FIXED)

`axe` reported `[critical] select-name` on the report dialog: a `<label>` was present but had no `htmlFor` and the `<select>` had no `id`, so they were not associated. Now `htmlFor="report-reason"` / `id="report-reason"`.

### 3.6 G6 — the 11 scans behind "0 violations"

`tests/e2e/a11y-reader.spec.ts` scans the reader's route and every overlay state against `@axe-core/playwright` (WCAG 2.0/2.1 A + AA). All 11 pass with 0 violations:

| # | Scan | State it covers |
|---|---|---|
| 1 | *reader surface passes axe* | reading view, chrome hidden |
| 2 | *reader surface passes axe with the chrome revealed* | reading view, chrome visible |
| 3 | *selection actions toolbar passes axe when open (D7)* | the five actions |
| 4 | *settings sheet passes axe when open* | 4 presets + 2 sliders + target select |
| 5 | *contents drawer passes axe when open* | TOC |
| 6 | *notes drawer passes axe when open* | notes list |
| 7 | *bookmark list drawer passes axe when open* | bookmark list |
| 8 | *paragraph translation sheet passes axe when open* | paragraph translation |
| 9 | *report dialog passes axe when open* | reason select + description (§3.5) |
| 10 | *word translation popup passes axe when open* | word popup (D11) |
| 11 | *offline notice state passes axe* | offline/error state |

Scans 2–10 exist because an overlay that is `aria-hidden`, unmounted, or rendered inside a portal is not in the tree when its parent is scanned; each is opened for real before scanning, and each uses a real selection or a real tap rather than a synthetic one. These 11 were not re-run in revision 2 (§1.1.1); no a11y-relevant file changed.

---

## 4. Accessibility work

Beyond the report-dialog fix in §3.5, the selection actions and the note composer were not reachable or not announced correctly:

| Change | File | Why |
|---|---|---|
| `role="toolbar"` + `aria-label={t('common.actions')}` + `aria-orientation="horizontal"` | `components/reader/highlight-overlay.tsx` | the five actions are a toolbar, and it needed an accessible name |
| Roving focus with arrow keys, mirrored for RTL, wrapping at both ends | `components/reader/highlight-overlay.tsx` | a keyboard user could not move between the actions at all |
| `role="dialog"` + `aria-label` on the note composer | `components/reader/note-composer.tsx` | the composer takes focus and had no role, so it was announced as nothing |
| `htmlFor`/`id` on the report reason select | `components/reader/report-dialog.tsx` | axe `select-name` (critical) |

---

## 5. R4-05 — a duplicate refresh signed the user out (FIXED in revision 2)

### 5.1 The defect, as diagnosed in revision 1

This surfaced only because the E2E was re-run against a **production build** instead of the dev server. Revision 1 recorded it rather than fixing it, on the grounds that the code is `lib/api/client.ts` / `lib/stores/auth-store.ts`, which belong to the auth phase. Revision 2 fixes it, because it is the single thing standing between Phase 4 and a production-build G5.

**What happens.** The reader page lands on `/auth` instead of the book. The Playwright error context shows the login screen; the assertion that fails is `getByRole('region', { name: 'منطقة المحتوى' })` timing out after 30 s.

**It is not rate limiting.** The whole-suite instinct says "429", and the Phase 3 report documents exactly that failure mode. It is not: `grep -c "→ 429"` over the backend log is **0**.

**The backend names the cause itself.** Every failing attempt has this pair, roughly one second apart, for the same user:

```
POST /api/v1/auth/login    → 200
GET  /api/v1/users/me      → 200
POST /api/v1/auth/refresh  → 200
POST /api/v1/auth/refresh  → 401
```

and the 401 is preceded by the backend's own explanation:

```
[RefreshSession] Session sid=… user=… lost the rotation race — another concurrent
refresh with the same token already rotated it. Returning TOKEN_INVALID.
```

**30 such races** are in the log for this session. The count is deployment-timing dependent, which is why the dev server looks healthy: slower dev responses mean the second refresh is issued after the first has completed, so the token it presents is already the rotated one.

**Access-token lifetime is not the trigger.** A freshly issued access token is valid for 15 minutes (`exp − now ≈ 899 s`), and `isAccessTokenValid()` adds a 10 s buffer, so `checkAuthState` returns early and does not refresh. The refreshes come from the 401-retry path, i.e. data requests that went out before the client had hydrated a token and came back 401.

### 5.2 Root cause, traced in the code

The backend behaviour is correct — refusing to honour an already-rotated refresh token is the point of rotation. The defect is entirely client-side, and it has **two independent halves**. Revision 1 named both; the code confirms both.

**Half A — the refresh lock had no owner, so it could be released by a caller that did not hold it.** `refreshTokens()` guarded concurrent refreshes with a bare `isRefreshing` boolean, and `clearTokens()` set it to `false` unconditionally. So if a clear landed while some *other* call's refresh was still on the wire, the lock was released early and the next 401 was free to start a **second** `POST /auth/refresh`. In the default refresh-cookie mode that second POST is guaranteed to go out: the httpOnly `bayan_refresh` cookie is what carries the token, and `clearTokens()` cannot touch it. Same cookie, already rotated, `401 TOKEN_INVALID`. The lock was supposed to make concurrent refreshes impossible and instead was the thing that permitted them.

**Half B — a lost race was treated as a dead session.** Two paths did that:

- `client.ts` `TOKEN_INVALID` branch: cleared tokens and dispatched `auth:logout` with no check for whether a *newer, working* access token was already in hand. The same applies to the generic refresh-failure path that the rotation-race 401 actually lands in (the refresh is a bare `axios.post`, so it bypasses the interceptor and arrives as a raw rejection).
- `auth-store.ts` `checkAuthState`: turned **any** refresh rejection into `isAuthenticated: false`.

**Half C — a late refresh could resurrect a logged-out session.** Found while fixing A: `clearTokens()` did nothing to an in-flight refresh, so a refresh that completed *after* a logout called `setTokens()` and undid it.

### 5.3 The fix

Two files, no new dependencies, no architectural change. Contained bug fixes inside existing functions.

**1. The lock is owner-aware, and in-flight refreshes are orphaned by an epoch (`lib/api/client.ts`).**

- `refreshTokens()` now claims the lock with a `Symbol` identity (`refreshOwner`) and releases it in `finally` **only if it still owns it**. A caller whose lock was released out from under it can no longer knock the current owner out of its critical section.
- `clearTokens()` bumps a `sessionEpoch`. A refresh that was in flight when the epoch moved is orphaned: when it succeeds it **discards** the response instead of adopting it, so a late response cannot resurrect a logged-out session (fixes Half C).
- The L-9 behaviour is preserved deliberately: `clearTokens()` still drops the lock and rejects the queue, so a refresh that never settles cannot wedge the client forever, and a later refresh still performs a real POST. The regression test for L-9 (`tests/unit/client.test.ts`) still passes unchanged.

**2. A lost race no longer signs the user out (`lib/api/client.ts`).**

`sessionWasRotatedUnderneath(sentToken)` answers one question: *do we now hold a different, still-valid access token than the one this request carried?* If yes, a concurrent refresh won the rotation and the session is healthy, so the request is retried once on the new token. It is consulted in both TOKEN_INVALID paths — when the request itself answers `TOKEN_INVALID`, and when `/auth/refresh` answers it. Ordinary (non-TOKEN_INVALID) 401s are untouched and still take the original refresh-then-retry path.

**The security posture is unchanged for a genuine revocation.** A revoked session has no winning refresh, so we hold no fresh valid token, `sessionWasRotatedUnderneath` returns `false`, and `clearTokens()` + `auth:logout` still fire exactly as before. This is pinned by a dedicated test (*still forces logout on a genuine TOKEN_INVALID revocation*) which passes both before and after the fix — it is a guard against over-correcting, not a new behaviour.

**3. `checkAuthState` no longer logs out on any rejection (`lib/stores/auth-store.ts`).**

On a refresh rejection it first asks `isAccessTokenValid()`. If a concurrent refresh already handed us a working token, the session is kept (and the user is re-fetched); otherwise it falls through to the original clear-and-log-out.

### 5.4 Regression coverage

6 new tests, all in the G4 suite. Each was checked against the **pre-fix** code: **5 of the 6 fail without the fix**, so they are not vacuous.

| Test | Fails pre-fix? |
|---|---|
| *discards a refresh that was orphaned by a logout instead of adopting it* | yes |
| *an orphaned refresh cannot release the lock a newer refresh owns* | yes |
| *retries on the rotated token instead of logging out when TOKEN_INVALID is a lost race* | yes |
| *retries on the rotated token when /auth/refresh itself answers TOKEN_INVALID* | yes |
| *R4-05: a refresh rejected by a lost rotation race does not sign the user out* (auth-store) | yes |
| *still forces logout on a genuine TOKEN_INVALID revocation* | no — unchanged by design, guards the fix |

### 5.5 Test harness corrections

These are test-side defects, but each one was hiding a real product defect, so they are recorded with what they concealed.

| ID | Problem | What it was hiding | Fix |
|---|---|---|---|
| `H-01` | A `beforeAll` login token was shared by all 25 tests. The backend rotates the refresh token per use, so the first browser-side refresh invalidated it and every test after the first silently 401'd into an error state. | 7 tests reporting a "missing content region" instead of the real failures | Sign in per test (`beforeEach`), as Phase 3 already documented in its own H-01 |
| `H-02` | Selections were built with `range.setEnd(target.firstChild, 20)`. The reader renders each paragraph as a run of word `<span>`s, so `firstChild` is an element and this threw `IndexSizeError`. | the whole D7/D11 selection block never ran | Build the range over text nodes with a `TreeWalker` |
| `H-03` | `page.locator('body').press('Escape')` was used to reveal the reading chrome. Escape does not toggle it, and the auto-hidden toolbar sets `aria-hidden="true"`, which removes it from the accessibility tree — so `getByRole` could not see it at all. | 4 toolbar tests failing on a control that was present | `revealChrome()` drives the surface's documented Enter toggle, and only while the chrome is actually hidden (it is a toggle) |
| `H-04` | The bookmark toggle's accessible name *is* its state ("add"/"remove"), and the local database keeps bookmarks between runs. Tests that assumed "unbookmarked" failed depending on what ran before. | order-dependent failures that looked like product bugs | `ensureBookmarked` / `ensureUnbookmarked` normalise the state first |
| `H-05` | The settings test wrote `localStorage` directly behind the app's back. | would have "passed" while the product still lost the setting | Drive the real preset button, then reload and re-assert |
| `H-06` | The theme-reload test used a shared `beforeAll` session and assumed a single-page book renders — the RTL arrow-direction expectations in the roving-focus test were also arithmetically wrong. | a failing test blamed on the toolbar | Per-test session; the full five-action ring is now walked in both directions, which is what actually proves RTL mirroring |

The old `tests/e2e/reader.spec.ts` contained exactly one test — an auth redirect. It is now 25 tests covering the whole §5 surface list.

---

## 6. G8 — interactive control inventory

Audit §18 rows for the reader, reproduced per control. "Observed states" are states actually exercised by a named test, not inferred.

**Provenance for this revision:** no reader file changed, so this matrix is carried forward from revision 1. The unit-tier rows re-ran green inside G4 (`reader-screen.test.tsx` 52/52; reader API/selection/pagination 108/108). The E2E-observed states were not re-observed (§1.1.1).

### 6.1 Reader shell and content load

| Control (§18) | Suite / test | Observed states | Result |
|---|---|---|---|
| Auth gate on `/reader` | *reader redirects to auth when not authenticated* | gate, signed-out | PASS |
| Book content load | *reader renders the seeded book from the backend* (24 real paragraphs) | loading → success | PASS |
| Content endpoint | *content is served ready by the local backend* | success (`status: ready`, 24 paragraphs, 3 chapters) | PASS |
| Unknown bookId | *an unknown bookId surfaces the reader error state, not a blank surface* | error | PASS |
| Single-page book (no windowing) | *a single-page book renders without windowing* | success, 3 paragraphs | PASS |
| Chapter integrity rejection | `tests/api/reader.test.ts` (4 new tests) | accepted shipped shape; still rejects gaps/overlaps/zero-extent | PASS |
| Reading region semantics | `a11y-reader`: *reader surface passes axe* | `role="region"` + name | PASS |

### 6.2 ReaderToolbar — 8 controls

| Control | Suite / test | Observed states | Result |
|---|---|---|---|
| Back | *exposes the back, contents, notes, bookmark, bookmark-list, translate and settings controls* | navigation | PASS |
| Contents / TOC | *contents opens the TOC drawer and lists the seeded chapters*; *selecting a chapter from the TOC jumps to its paragraph and closes the drawer*; `reader-screen.test.tsx` *jumps to a chapter start paragraph and closes the drawer*, *disables the TOC button when the book has no chapters* | success, 3 chapters, jump, disabled | PASS |
| Notes | *notes drawer opens from the toolbar* | success, overlay | PASS |
| Bookmark add/remove | *bookmark toggle adds then removes a bookmark for the current page* (re-read from `GET /books/1/bookmarks`) | success, backend-verified | PASS |
| Bookmark list | *bookmark list opens and shows the bookmark that was just added* | success, populated | PASS |
| Translate paragraph | *translate-paragraph opens the paragraph translation sheet* | success, overlay | PASS |
| Settings | *theme presets, sliders and translation target are reachable and persist to localStorage* | success, 4 presets, 2 sliders, select | PASS |
| Page indicator | *page indicator shows the current page of the total* | success | PASS |
| Chrome auto-hide + reveal | `revealChrome()`; `reader-screen.test.tsx` *a plain tap still toggles the immersive chrome* | hidden, revealed, toggled | PASS |

### 6.3 Selection actions (5) — D7/D11

| Control | Suite / test | Observed states | Result |
|---|---|---|---|
| Open the five actions by mouse | *a mouse selection over a paragraph opens the five labelled actions* | success | PASS |
| Open by keyboard (D7) | *D7: a keyboard-built selection reaches the same five actions* | success, keyboard-only | PASS |
| Roving focus + RTL arrows (D7) | *D7: the actions are navigable and activatable from the keyboard alone* (walks the full ring both ways, wraps, activates Note with Enter) | success, focus ring | PASS |
| Escape dismisses | *D7: Escape dismisses the keyboard-opened selection actions* | dismissed | PASS |
| Highlight | *D7: the keyboard path anchors the highlight like the pointer path* (`reader-screen.test.tsx`) | success, anchor asserted | PASS |
| Note composer | *the Note action opens a composer that saves a note to the backend* (re-read from `GET /books/1/notes`) | success, backend-verified | PASS |
| Drag does not open the popup (D11) | *D11: a one-word drag opens the actions instead of the translation popup*; `reader-selection.test.ts` *counts a one-word drag as a drag, not a tap*, *D11: a drag across a line break is not confined to the word it started in* | drag, popup suppressed, multi-line | PASS |
| Tap opens the popup (D11) | *D11: a tap on one word opens the translation popup*; `reader-selection.test.ts` *resolves the word itself for a collapsed selection (an ordinary click)*, *resolves the word itself when there is no selection object at all* | tap, popup | PASS |
| Trailing click must not dismiss (D11) | *D11: the click that follows a drag does not dismiss the selection actions*; *D11: the click that follows a word tap does not dismiss the translation popup* | regression-locked | PASS |
| Tap vs. drag tolerance | *D11: a drag smaller than the tap tolerance is still a tap*; `reader-selection.test.ts` *counts movement at the tolerance as a tap*, *falls back to a tap when no press point was recorded* | ≤5 px = tap, >5 px = drag | PASS |

### 6.4 Settings persistence (plan activity 2)

| Control | Suite / test | Observed states | Result |
|---|---|---|---|
| 4 theme presets | *theme presets … are reachable* | success, `aria-pressed` | PASS |
| Font-size + brightness sliders | same | success, 2 sliders | PASS |
| Translation target select | same | success | PASS |
| Persist to `bayan_reader_settings` | *theme presets, sliders and translation target are reachable and persist to localStorage*; *a theme chosen in the UI survives a reload*; `reader-screen.test.tsx` *restores persisted reader settings instead of writing the defaults over them* | written, then read back | PASS |
| Restore on reload | *a theme chosen in the UI survives a reload* | restored (was broken — §3.4) | PASS |
| Hydration must not clobber storage | `reader-screen.test.tsx` *restores persisted reader settings instead of writing the defaults over them* | regression-locked | PASS |

### 6.5 Report content (plan activity 4)

| Control | Suite / test | Observed states | Result |
|---|---|---|---|
| Open report dialog | *the reader report link opens a dialog with reason + description and reports a real submission* | success, `aria-modal` | PASS |
| Reason select | same (6 options) + `a11y-reader` scan | success, now named | PASS |
| Description, 1000-char cap | same (`maxlength=1000`) | success | PASS |
| Submit disabled until valid | same (asserts disabled → enabled) | validation | PASS |
| Real submission + Report ID | same (asserts a report id renders) | success | PASS |
| Escape closes | *Escape closes the report dialog* | dismissed | PASS |

### 6.6 Offline and error states

| State | Suite / test | Result |
|---|---|---|
| Offline notice | *going offline shows the reader offline notice instead of failing*; `a11y-reader`: *offline notice state passes axe* | PASS |
| Unknown book | *an unknown bookId surfaces the reader error state* | PASS |
| Chapter integrity rejection | `tests/api/reader.test.ts` | PASS |
| Translation service unavailable | *translate-paragraph …* accepts `الفقرة` or `تعذّر`; the report records the error+Retry branch as environment-dependent (§7 X-01) | PASS with caveat |

---

## 7. Defect register delta

| ID | Surface | Severity | Status | Evidence / disposition |
|---|---|---|---|---|
| **D7** | Reader selection actions | High | **FIXED** | Keyboard selection could not open the actions at all. Unit 52/52 in `reader-screen.test.tsx`, E2E green. |
| **D11** | Reader word tap vs. selection | High | **FIXED** | Three distinct causes: no-selection taps were dropped; the trailing click destroyed the opened layer; plus the original tap/drag confusion. All three regression-tested. |
| **R4-01** | `GET /books/{id}/content` contract vs. `lib/api/reader.ts` | **Critical** | **FIXED** | The reader rejected **every** real book (integrity error instead of content). The wire type required `id`/`paragraph_count`; the backend ships `{title, start_index}`. Frontend now derives extents and still enforces strict coverage. |
| **R4-02** | `bayan_reader_settings` persistence | High | **FIXED** | Persist effect clobbered storage with pre-hydration defaults; theme reverted to `day` on every reload. Gated on `settingsHydrated`. |
| **R4-03** | Report dialog reason select | Medium | **FIXED** | axe `select-name` (critical) — label not associated with the control. |
| **R4-04** | Note composer | Medium | **FIXED** | Focus-taking popover with no `role`/`aria-label`; now a labelled dialog. |
| **R4-05** | `lib/api/client.ts` + `lib/stores/auth-store.ts` (shared auth) | **High** | **FIXED (rev. 2) — E2E confirmation outstanding** | The refresh lock had no owner, so an early `clearTokens()` released it and let a second `POST /auth/refresh` go out with an already-rotated token; the `401 TOKEN_INVALID` loser was then read as a dead session and signed the user out. Lock is now owner-aware, in-flight refreshes are epoch-orphaned, and a lost race is retried on the newer token instead of logging out. Genuine revocations still log out. 6 regression tests, 5 of which fail pre-fix (§5.4). **Not re-verified in a browser** (§1.1.2). |
| **R-01** | Backend login rate limit | Low | **WORKAROUND (local only)** | 5 attempts / 15 min / IP is correct for production but unusable for one-login-per-test E2E. Raised via the local `.env`; **no backend source changed**, defaults untouched. |
| **X-01** | Translation / TTS providers | — | **NOT EXERCISED (environment)** | No third-party provider keys in the local stack, so translated text and audio URLs cannot be produced. The UI's error + retry path is what runs. Certified as component-level correctness only; not claimed as live. |
| **X-02** | `NEXT_PUBLIC_FEATURE_READING_PROGRESS_SYNC` | — | **NOT EXERCISED (flag off)** | Kept `false` deliberately: the backend contract ships but is opt-in per deployment. Same disposition as Phase 3. |

---

## 8. Verification hygiene

- No test was skipped, quarantined or weakened to reach green. The Phase 3 note about `test.skip(...)` in unrelated specs was re-checked: nothing in the reader suite skips.
- No mock, fixture or route interception stands in for the backend in `tests/e2e/reader.spec.ts`. Content, bookmarks, notes, highlights and the report are real HTTP calls, and the assertions read the write back from the API.
- Every E2E test signs in with a fresh session; no shared token is reused across page loads.
- **The E2E tier was not re-run in revision 2, and this report does not pretend otherwise.** §1.1 states which gates were re-verified and §1.1.2 states what the gap costs. A production-build E2E pass is **not** claimed.
- **The 6 new R4-05 tests were checked against the pre-fix code and 5 of them fail without it**, so the fix is not certified by tests that would pass either way. The 6th is a deliberate guard on the unchanged revocation path.
- The R4-05 fix deliberately preserves the pre-existing L-9 behaviour (`clearTokens()` still drops the lock and rejects the queue) so a hung refresh cannot wedge the client; the existing L-9 test passes unchanged, and ownership is enforced separately via `refreshOwner`.
- A suspected cause was checked and **ruled out** rather than assumed: rate limiting (0 × `→ 429` in the backend log), refresh-token reuse (the backend logs its own rotation-race message instead), and access-token expiry (a fresh token has ~899 s of life). The cause recorded is the one the backend states.
- Tests normalise state they depend on (bookmark presence) instead of depending on run order.
- The full G4 suite was re-run **after** the final source edit; the numbers in §1 are from that run.
- `next-env.d.ts` was checked after the revision-2 build and is unmodified. `public/sw-version.js` did change — that is the intended output of `pnpm build` (`postbuild` → `build:sw`), not an incidental edit.
- The revision-1 note about a core-dumped `pnpm build` (memory exhaustion on a 7.9 GB / 2-core host with the dev server, backend and editor all resident) did not recur: with the stack down, `pnpm build` completed with exit 0. `tsc --noEmit` (G1) passed in both states.

---

## 9. Verdict

**Phase 4 passes G1, G2, G3, G4, G6 and G8, and passes G5 on the dev server. G10 passes. R4-05 is fixed.**

The reader renders real backend content, exposes every control in §6 to pointer and keyboard, and keeps the selection actions on screen through a real mouse gesture. **Seven** defects were fixed, three of which (R4-01, R4-02, and the trailing-click half of D11) made the reader unusable or unusable-by-keyboard against real data and were invisible to the existing mocked unit tests.

R4-05 was the one item left open by revision 1, and it is now closed. The backend's rotation refusal was never the bug; the client was releasing a lock it did not own and then reading a lost race as a dead session. Both halves are fixed, the late-response resurrection that fell out of the first fix is fixed too, and a genuine revocation still signs the user out exactly as before.

Three things are deliberately **not** claimed as passing:

1. **A production-build E2E pass (G5).** The defect that blocked it is fixed, but the E2E tier was not re-run — the stack could not be rebuilt in this environment (§1.1.1). R4-05 is unit-verified, not browser-verified (§1.1.2). This is the one piece of outstanding work on the phase, and it is a re-run, not new code.
2. **Translation / TTS providers.** No third-party keys in the local stack, so translated text and audio URLs cannot be produced; only the UI's error + retry path runs.
3. **Reading-progress sync.** `NEXT_PUBLIC_FEATURE_READING_PROGRESS_SYNC` is opt-in and was left `false`, so the sync path is component-level only.

The honest summary: **the reader's own surfaces are verified and fixed, and the auth defect that made a production build unusable is fixed and regression-tested; what remains is to stand the stack back up and confirm G5/G6 in a browser, which is a matter of re-running the evidence rather than writing more code.**
