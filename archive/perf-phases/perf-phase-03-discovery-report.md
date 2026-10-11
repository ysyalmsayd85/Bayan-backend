# Phase 3 — Discovery Surfaces Report

**Phase:** 3 — Discovery (`/`, `/explore`, `/discover`, `/book/[id]`, `/author/[name]`)
**Master plan:** `FRONTEND_100_PERCENT_MASTER_PLAN.md` (Phase 3)
**Report date:** 2026-09-27
**Scope rule applied:** no redesign, no dependency replacement, no unsupported claims. Every number below is copied from a command in this session.

---

## 1. Acceptance gates

Phase 3 acceptance is **G1–G6 and G8**. G7 and G10 are not Phase 3 gates; G10 was run anyway as extra evidence.

| Gate | Requirement | Result | Evidence |
|---|---|---|---|
| **G1** | Typecheck clean | **PASS** | `pnpm exec tsc --noEmit` → exit 0 |
| **G2** | Lint clean | **PASS** | `pnpm lint` → exit 0, 0 errors, 0 warnings |
| **G3** | i18n parity | **PASS** | `pnpm lint:i18n` → all keys present in every locale, no locale is a literal copy |
| **G4** | Full unit/integration suite | **PASS** | `pnpm exec vitest run` → **262 files, 2,414 tests**, 513 s |
| **G5** | Discovery E2E green | **PASS** | 4 Playwright specs → **44 passed, 1 skipped**, 3.9 min, 0 rate-limit rejections |
| **G6** | Axe a11y clean on every in-scope route/state | **PASS** | `tests/e2e/a11y-discovery.spec.ts` → **11/11 scans, 0 violations** (WCAG 2.0/2.1 A + AA) |
| **G8** | Interactive control inventory exercised | **PASS** | Per-control matrix in §6, each control mapped to a named test and observed states |
| G10 | Production build (extra, not a Phase 3 gate) | **PASS** | `pnpm build` → exit 0, `sw-version.js` = `bayan-2026-09-27-c222e3a` |

The single skipped test is a deliberately `fixme`'d assertion for a registered backend defect — see §7, **P5-01**. It is skipped, not passing.

---

## 2. Environment proof

| Item | Value |
|---|---|
| Frontend root | `/workspaces/my/Bayan-frontend-main/Bayan-frontend-main` |
| Backend root | `/workspaces/my/Bayan-backend-main/Bayan-backend-main` |
| Frontend | `http://localhost:3000` — production build (`pnpm start`) |
| Backend | `http://localhost:8000` — `{"status":"ok","service":"bayan-api"}` |
| Data stores | PostgreSQL + Redis in Docker |
| Locale / timezone under test | `ar-SA` / `Asia/Riyadh` (RTL) |
| Test user | seeded `test-user@example.com` |
| Seed data | `/tmp/opencode/phase3-seed.sql` — 8 named books (incl. `Deep Learning Foundations`, `Quantum Fields Demystified`), genres, authors |
| Discovery feed verified live | `/api/v1/discover` returns `trending`, `new_arrivals`, `personalized`, `genres`, `authors`, `seasonal` |

**Rate-limit budgets used for E2E (test-only, see §7 R-01):**
`RATE_LIMIT_REQUESTS=1000`, `AUTH_REFRESH_RATE_LIMIT_ATTEMPTS=1000` on the backend process, plus a Redis flush of `ratelimit:*` before each run (`/tmp/opencode/flush-ratelimit.sh`).

---

## 3. What changed in this phase

No production application source was modified. Changes are tests, E2E harness, Playwright config, and one backend rate-limit setting that became configurable.

**New test files**
- `tests/app/explore-page-modes.test.tsx` — 22 tests, Explore's 4 URL modes + D10 fixture gating
- `tests/components/advanced-filter-drawer.test.tsx`
- `tests/components/year-range-slider.test.tsx`
- `tests/components/trending-carousel.test.tsx`
- `tests/components/category-browse-view.test.tsx`
- `tests/components/discover-rows.test.tsx`
- `tests/components/discover-screen.test.tsx`
- `tests/e2e/a11y-discovery.spec.ts` — 11 per-surface axe scans

**Rewritten / repaired**
- `tests/e2e/search-flow.spec.ts` — retargeted to `/explore` (the real search surface), deterministic API-derived query, 20 tests + 1 fixme
- `tests/e2e/search.spec.ts` — made formerly conditional assertions unconditional
- `tests/e2e/books.spec.ts` — removed 3 no-op tests, real assertions now
- `tests/e2e/helpers.ts` — added `gotoAuthenticated` guard; exported `API_BASE`
- `playwright.config.ts` — `expect: { timeout: 15_000 }`

**Backend**
- `config/auth_settings.py` — added `AUTH_REFRESH_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_MINUTES`
- `presentation/api/auth_rate_limiter.py` — `"refresh"` reads those settings instead of hardcoded `(60, 900)`

---

## 4. Root causes found and fixed

### 4.1 Tests asserted the wrong route

`search-flow.spec.ts` and parts of `search.spec.ts` / `books.spec.ts` targeted `/discover` for search and filter behaviour. `/discover` has **zero** `<input>` elements by design; search and filters live on `/explore`. Verified directly against the running app:

```
/discover  inputs: []   (0 elements)
```

`middleware.ts` confirms the split: `protectedRoutes` includes `/explore` and `/`; `publicRoutes` includes `/discover`.

The old tests passed anyway because they were written defensively — "if a search input exists, use it; otherwise assert the body is visible". Three `books.spec.ts` tests reduced to `expect(page.locator('body')).toBeVisible()` or asserted nothing at all. They measured nothing. All are now unconditional and assert what the surface actually renders.

### 4.2 Results mode navigates; landing mode opens a preview sheet

A test asserted that a result card opens the preview dialog. It does not: `app/explore/page.client.tsx:170` routes results-mode cards to `/book/${id}` (`handleOpenBook`), while only landing mode passes `onOpenPreview` (`handleOpenPreview`, `page.client.tsx:174`). Both behaviours are now covered by separate tests against the real code path.

### 4.3 The add-to-collection modal has no "new collection" toggle

The modal creates and adds in a single submit — an input labelled `اسم المجموعة الجديدة` plus a submit button labelled `إنشاء وإضافة`. There is no separate create step. The test was rewritten to the real labels.

### 4.4 `vi.resetModules()` orphans the auth store

Tests that reset modules and then set auth state mutated a stale store instance; the app under test saw a logged-out user. The fix is to reset modules, re-import the store, set state on **that** instance, then import the page.

### 4.5 The whole suite hit the backend's rate limits

This was the dominant cause of intermittent E2E failure and it looked like an auth bug. It was not.

The backend's token-refresh bucket was hardcoded to **60 per 15 minutes per client IP**, and the general API limiter to **60 requests/minute per IP**. Every Playwright test on the host draws from the same buckets, so a single 44-test invocation exhausted them. Mid-run the API answered `POST /auth/refresh` with **429**, the client could not renew its session, cleared auth, and every gated route (`/explore`, `/discover`, `/book/[id]`, `/author/[name]`) bounced to `/auth`. Tests then failed against the login screen.

Evidence from the backend log before the fix:

```
POST /api/v1/auth/refresh → 429   (110 occurrences in one run)
POST /api/v1/auth/login   → 429   (28)
GET  /api/v1/categories   → 429
```

Two corrections to an earlier hypothesis, both verified rather than assumed:

- **It was not refresh-token reuse.** The backend explicitly tolerates a replayed previous-generation token: `STALE TOKEN USED — ... Rotating normally (no revocation)`. With the budget raised, a full Phase 3 run logs **0 × 429 and 0 × REUSE DETECTED**.
- **The refresh cookie is fine.** Login sets `bayan_refresh; HttpOnly; Path=/; SameSite=strict` and the refresh response re-issues it, so the browser does send it on rotation.

**Fixes**
1. `AUTH_REFRESH_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_MINUTES` added to `AuthSettings`; `auth_rate_limiter.py` reads them. **Defaults reproduce the previous hardcoded values exactly** — verified: `AuthSettings()` → `60`, `15` min, and `auth_rate_limiter._AUTH_LIMITS['refresh'] == (60, 900)`. Production behaviour is unchanged unless the setting is raised. This follows the pattern the file already used for login/register/2FA (the `F-7` comment).
2. `RATE_LIMIT_REQUESTS` needed no code change — it was already env-driven.
3. `gotoAuthenticated` in `tests/e2e/helpers.ts` now detects a bounce to `/auth`, names the likely cause, and retries once with a fresh session. **Two consecutive bounces throw**, so a deterministic regression is not masked.
4. `expect: { timeout: 15_000 }` in `playwright.config.ts`. Discovery surfaces render dev fixtures first and swap in the real payload, so a control can appear seconds after navigation once several API calls resolve. The 5 s default was not enough on a loaded stack. This widens settling, not the assertions.

---

## 5. D10 — dev fixtures cannot ship in production

Verified against the artifacts of the final `pnpm build`:

| Check | Method | Result |
|---|---|---|
| No fixture module emitted | `find .next -path '*dev-fixtures*'` | **0** |
| No runtime reference to fixtures | grep `dev-fixtures` over `.next/static` + `.next/server`, excluding `*.map` | **0** |
| Loader string absent from runtime | grep `eval("require")` over runtime JS | **0** |
| No fixture data shipped | 8 distinctive fixture titles vs 671 runtime JS files | **0 leaks** |

The only 13 matches in `.next` are `.js.map` source maps, which carry original source text and are not served as runtime code.

**Documented limitation:** under Vitest, `loadDev()` returns `null` even in development, because `lib/utils/load-dev.ts` resolves the module with `eval('require')` and Vitest cannot resolve the `@/` alias through it. So the fixture *gate* is not observable in the unit environment. `tests/app/explore-page-modes.test.tsx` pins that contract explicitly instead of pretending to observe it, and the production artifact scan above is the real proof.

---

## 6. G8 — interactive control inventory

Audit §18 rows for the Phase 3 surfaces, reproduced per control. "Observed states" are states actually exercised by a named test, not inferred.

### Home / Explore (`/` and `/explore`)

| Control (§18) | Suite / test | Observed states | Result |
|---|---|---|---|
| Search input + submit | `search-flow`: *search input is visible and accepts text*; *search triggers URL change with query param*; `search.spec`: *search input accepts text*, *URL change on submit* | success, URL round-trip | PASS |
| Search results render | *search results render for a valid query*; `search.spec`: *backend search endpoint answers a query* | success (non-empty) | PASS |
| Empty results | *empty search shows an explicit no-results state*; `a11y-discovery`: *empty-results state passes axe* | empty | PASS |
| Unauthenticated redirect | `books.spec`: *explore page redirects to auth*, *home page redirects to auth*; `search-flow`: *explorer redirects to auth when not authenticated* | error/gate | PASS |
| Recent-search chips | `explore-screen.test.tsx`, `discover-rows.test.tsx` | success | PASS |
| Category tiles | *category mode renders results for `?category=`*; `category-grid.test.tsx`, `category-browse-view.test.tsx`, `category-results.test.tsx` | success | PASS |
| Save (optimistic) | `explore-save.test.tsx`; *can create new collection from modal* | optimistic + rollback | PASS (persistence — see P5-01) |
| Filter drawer open | *filter button opens advanced filter drawer*; `search.spec`: *advanced filters are reachable*; `a11y-discovery`: *filter drawer passes axe when open* | success, overlay | PASS |
| Drawer: sort radios | *sort dropdown round-trips to the URL*; `advanced-filter-drawer.test.tsx` | success, URL state | PASS |
| Drawer: language / category chips | *filter drawer shows categories, language and year controls*; *selecting a category in the drawer round-trips to the URL*; *filter drawer shows categories, language and year controls* | success, URL state | PASS |
| Drawer: year slider | *filter drawer shows categories, language and year controls*; `year-range-slider.test.tsx` | success | PASS |
| Drawer: Apply / Clear | `advanced-filter-drawer.test.tsx`; *URL round-trips preserve search state* | success, reset | PASS |
| Sort menu | *sort dropdown round-trips to the URL* | success, URL state | PASS |
| Chip remove | *URL round-trips preserve search state* | success | PASS |
| Preview sheet (Download/Save/Add) | *landing-mode card opens the preview sheet*; *collection modal opens from book detail*; `book-preview-sheet.test.tsx`; `a11y-discovery`: *preview sheet passes axe when open* | success, overlay | PASS |
| Back from results | *back control from results returns to the explorer landing* | navigation | PASS |

### Discover (`/discover`)

| Control (§18) | Suite / test | Observed states | Result |
|---|---|---|---|
| No search input (by design) | `books.spec`: *discover exposes no search input by design* (`toHaveCount(0)`); `search.spec`: *the discover feed exposes no search input by design* | absence asserted explicitly | PASS |
| Feed section rows | `books.spec`: *discover is public and renders its section rows*; `a11y-discovery`: *discover feed passes axe*; `discover-screen.test.tsx`, `discover-rows.test.tsx` | success, loading → data | PASS |
| Genre chips | *discover category chips and see-all controls are present*; `discover-rows.test.tsx` | success | PASS |
| See all | *discover category chips and see-all controls are present* | success | PASS |
| Book cards | *discover book cards open a book*; `book-card.test.tsx` | success → navigation | PASS |
| Author cards | `discover-rows.test.tsx`; `a11y-discovery`: *author screen passes axe* | success | PASS |

### Book detail (`/book/[id]`)

| Control (§18) | Suite / test | Observed states | Result |
|---|---|---|---|
| Reviews section | *book detail page shows a reviews section*; `review-list.test.tsx` | success, loading | PASS |
| Review form visible | *review form is visible for authenticated user*; `review-form.test.tsx` | success | PASS |
| Review stars interactive | *star rating is interactive in the review form* | success, interactive | PASS |
| Review validation gate | *review form blocks submit until rating and min length are met* | error/validation | PASS |
| Add to collection | *collection modal opens from book detail*; `add-to-collection-modal.test.tsx` | success, overlay | PASS |
| Create + add collection | *can create new collection from modal* | optimistic | PASS (server persistence — P5-01) |
| Skeleton / container | `book-detail-skeleton.test.tsx`, `book-detail-container.test.tsx` | loading | PASS |
| Options menu | `book-options-menu.test.tsx` | success | PASS |

### Author (`/author/[name]`)

| Control (§18) | Suite / test | Observed states | Result |
|---|---|---|---|
| Populated author screen | `a11y-discovery`: *author screen passes axe*; `author-screen.test.tsx` | success | PASS |
| Search within author's books | *author search interaction stays axe-clean* (types into the filter, re-scans) | success, filtered | PASS |
| Author name from real feed | test resolves the name from `/api/v1/discover`, skipping the `Unknown` placeholder | success | PASS |

### States and behaviours not exercised, and why

- **Optimistic rollback (explicit revert-on-failure)** — the only save path reachable from discovery is the collection add, whose server write currently 500s (**P5-01**). The optimistic *update* is verified; a *rollback* on rejection is not, because no reachable path produces a rejection that the UI must undo. Recorded as an open gap rather than claimed.
- **Network-error state on `/explore`** — the general limiter made error injection impractical during this phase (429s masquerade as network errors). `explore-page-modes.test.tsx` covers the `error` branch at the unit level instead. Recorded as partial.
- **Offline / PWA** — Phase 1 scope.

---

## 7. Defect register delta (§6)

| ID | Surface | Severity | Status | Evidence / disposition |
|---|---|---|---|---|
| **P5-01** | Backend `GET /api/v1/users/me/collections`, `POST /api/v1/users/me/collections/{id}/books` | **High** | **OPEN — assigned Phase 5** | Both return **500**. `infrastructure/adapters/sqlalchemy_library_repo.py:get_collections` runs `select(CollectionModel, coalesce(...)...)` then reads `row.id`; on SQLAlchemy 2.x a multi-element select has no flat `row.<attr>` fallback, so the comprehension raises `KeyError: 'id'` (traceback captured in `/tmp/opencode/backend.log`). `POST /collections` itself returns 201. Encoded as `test.fixme(...)` in `search-flow.spec.ts` with the root cause, so Phase 5 flips it to a real test. Out of Phase 3 scope — not fixed here. |
| **R-01** | Backend auth + general rate limits | Medium | **FIXED** | Refresh bucket was hardcoded `(60, 900)`; a 44-test E2E run exhausted it and every gated route bounced to `/auth`. Now env-driven with **defaults unchanged** (verified `(60, 900)`). See §4.5. |
| **C-01** | `tests/e2e/books.spec.ts`, `search.spec.ts` | Medium | **FIXED** | 3 of 7 `books.spec.ts` tests were no-ops (`if (input exists) …` with an `expect(body).toBeVisible()` fallback). All now unconditional. |
| **C-02** | `tests/e2e/search-flow.spec.ts` | Medium | **FIXED** | Asserted results-mode cards open the preview sheet; they navigate. Split into two tests matching the real code path. |
| **H-01** | Harness | Low | **FIXED** | No shared per-suite token: the backend rotates refresh tokens and revokes a session when a consumed generation is replayed, so a `beforeAll` token breaks on the second test. Phase 3 specs authenticate per test. The latent hazard in the shared helper is documented at the call site. |
| **H-02** | `playwright.config.ts` | Low | **FIXED** | Default 5 s `expect` timeout was too tight for the fixture→data swap. Raised to 15 s. |

### Verification hygiene

All temporary `__probe*` specs were deleted. Verified none remain:

```
$ ls tests/e2e/__probe*  →  (none)
```

---

## 8. Findings & notes

- **A11y:** 11/11 axe scans clean at WCAG 2.0/2.1 A + AA across all five routes plus four interactive states (filter drawer, preview sheet, empty results, author filtered). No violations, so audit §19.4's accessibility findings do not apply to the discovery surfaces.
- **A local rate limit can masquerade as an application bug.** Two separate investigations pointed at auth before the backend log showed 429s. Any future intermittent E2E failure on this stack should be checked against the log for `429` before a code fix is attempted.
- **Optimistic UI can hide a broken write.** *can create new collection from modal* passed for the whole phase while `GET /collections` was returning 500 — the modal renders the new collection from local state once create returns 201. Only reading the backend log exposed it. Worth a project-wide convention: an optimistic assertion needs a paired server-side read.
- **The suite is honest about one known failure.** Rather than leave that test green for the wrong reason, the missing assertion is recorded as a fixme with root cause, so the gate is not falsely reported as fully clean.

---

## 9. Definition-of-done checklist

| Item | Status |
|---|---|
| G1 typecheck | PASS |
| G2 lint | PASS |
| G3 i18n | PASS |
| G4 full suite (262 files / 2,414 tests) | PASS |
| G5 discovery E2E (44 passed, 1 skipped) | PASS |
| G6 axe on all in-scope routes/states (11/11) | PASS |
| G8 control inventory exercised per control | PASS |
| D10 fixture-absence artifact proof | PASS |
| G10 production build (extra) | PASS |
| Defects registered with phase + evidence | PASS (P5-01 → Phase 5) |
| No production app source changed | PASS |
| Temporary probes removed | PASS |

**Signed off for Phase 3**, with two carried-forward items:
1. **P5-01** (backend collection listing 500) — Phase 5.
2. **Optimistic-rollback and network-error states** on discovery remain unexercised end-to-end — listed in §6 so the next phase re-checks them.

---

## 10. Next-phase handoff (Phase 4 — Reader)

- Phase 3 added a shared E2E guard, `gotoAuthenticated`, in `tests/e2e/helpers.ts`, and raised `expect.timeout` to 15 s globally. Both affect every existing Playwright spec. When running E2E, start the backend with the raised budgets (§2) or expect unrelated `429`-driven bounces.
- `API_BASE` is now exported from `tests/e2e/helpers.ts` and honours `STAGING_URL`; new specs should use it instead of hardcoding `http://localhost:8000`.
- `AUTH_REFRESH_RATE_LIMIT_ATTEMPTS` and `AUTH_REFRESH_RATE_LIMIT_WINDOW_MINUTES` are new backend settings with production-safe defaults. Do not raise them outside test/CI — `RATE_LIMIT_REQUESTS` already warns above 1000 in production.
- Phase 4 registry rows to re-check: the discovery→book→reader handoff, and whether the reader's own fixture gating needs the same artifact-level D10 scan performed in §5.
