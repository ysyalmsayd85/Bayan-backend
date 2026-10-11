# Bayan Frontend — "100% Functional" Master Plan

**Project:** Bayan Library ("مكتبة بيان") — Next.js 16 e-book / reading platform frontend
**Source inputs:**
- `FRONTEND_DEEP_AUDIT_REPORT.md` — full-surface audit (routes, components, controls, §17 feature matrix, §19 defect register, §20 coverage checklist).
- `bi.md` — local-development brief defining the runtime environment and the "actually test it, don't claim it" verification doctrine.

**Objective:** Every frontend component — every screen, every button/control, every interface, every system-supported feature — verified and made to function perfectly (100%), as objectively measured by the gates in §3, against a locally-running full stack.

**Ground rules (inherited from `bi.md`):** no redesign, no architecture change, no dependency replacement, no rewrite of working functionality, no deployment; targeted remediation only; every claim backed by a run test, never by assertion.

---

## 1. Scope

The complete audited tree (`Bayan-frontend-main/`), organized into the surface map from the audit:

| # | Surface | Route(s) | Covered in phase |
|---|---------|----------|------------------|
| 1 | Shell & global infra (navs, theme, i18n, PWA, offline, errors, telemetry, UI primitives) | all | 1 |
| 2 | Authentication (8 screens + auth infra) | `/auth` | 2 |
| 3 | Profile hub (7 screens + 11 settings modals + notifications + gamification) | `/profile` | 2 |
| 4 | Home / Explore hub (4 modes + filter drawer + preview sheet) | `/`, `/explore` | 3 |
| 5 | Discover (5 row types), Book detail, Author | `/discover`, `/book/[id]`, `/author/[name]` | 3 |
| 6 | Reader (toolbar, settings, 5 annotation surfaces, audio, 4 drawers, report, SRS) | `/reader` | 4 |
| 7 | Library (3 tabs + collections + offline), Submissions, Requests, Recommendations, Reviews, Vocabulary, Publish | `/library`, `/library/submissions`, `/requests`, `/recommendations`, `/reviews`, `/vocabulary`, `/publish` | 5 |
| 8 | Bayan AI chat (12+ sub-components) | `/bayan` | 6 |
| 9 | Billing (2 tabs) + Admin console (23 tabs + system ops) | `/billing`, `/admin` | 7 |
| 10 | Design-system showcase | `/design-system` | 8 |

---

## 2. Environment prerequisite (from `bi.md`)

The plan is only executable against a **locally running, verified stack**. No phase's verification is valid without it.

| Layer | Local address | Provisioned by |
|-------|---------------|----------------|
| Frontend | `http://localhost:3000` | `pnpm dev` in `Bayan-frontend-main/` |
| Backend API | `http://localhost:8000` | backend dev command in `Bayan-backend-main/` |
| PostgreSQL | localhost, project-defined port | Docker Compose (preserve existing config) |
| Redis | localhost, project-defined port | Docker Compose (preserve existing config) |

Pre-flight checklist (confirmed in Phase 0): backend health endpoint responds · backend connects to PG and Redis · CORS allows `http://localhost:3000` with credentials · frontend reaches backend · registration/login/authenticated-request proved via API · no Codespaces/app.github.dev URLs in use · Next.js Fast Refresh observed working.

---

## 3. Definition of "100%" — the objective gates

Every phase closes **all** gates that apply to its area. A gate is either PASS (evidence captured in the phase report) or the phase is NOT complete.

| Gate | Check | Command / evidence |
|------|-------|--------------------|
| G1 | TypeScript typecheck clean, zero `any` escapes | `pnpm exec tsc --noEmit` |
| G2 | ESLint clean (0 errors, 0 warnings in scope) | `pnpm lint` |
| G3 | i18n key parity (all 10 locales, no orphan/missing keys) | `pnpm lint:i18n` |
| G4 | Every in-scope unit/component/hook/API-contract suite passes | `pnpm test` (per-file targeting allowed in scope) |
| G5 | Functional E2E for the surface green against the local stack | `pnpm test:e2e:<surface>` / `playwright test <spec>` |
| G6 | Axe a11y clean on every route/state in scope | `pnpm test:e2e:a11y` + per-surface axe scan |
| G7 | Lighthouse gates (perf/a11y/best-practices at threshold) | `pnpm test:lighthouse` |
| G8 | Interactive control inventory (audit §18 rows for the surface) exercised and PASS recorded — including failure states, optimistic rollback, loading/empty/error states | manual + automated matrix in report |
| G9 | No open defect from audit §19 stays open after this plan | register in §6; each item carries a phase + verification |
| G10 | Production build succeeds end-to-end | `pnpm build` |

Additional **operational** acceptance (from `bi.md`): no "No response from server" errors; refresh/token rotation demonstrably still works; Fast Refresh demonstrably works.

---

## 4. Verification toolkit (used in every phase)

- Unit/component/hook: `pnpm test` (Vitest, `fake-indexeddb`, Testing Library). Existing suites live in `Bayan-frontend-main/tests/` (~267 test files; ~110 suites per audit).
- E2E: `pnpm test:e2e:*` (Playwright). Existing specs: `auth, two-fa, flows, search-flow, chat-flow, billing-flow, contract-verify, a11y, admin, library, profile, offline, pwa, reader, reader-render, reviews, vocabulary, word-details, rtl, i18n, notifications, gamification-flow, publish-flow, report-flow, books, search, endpoint-coverage, authz, chat`.
- Static: `pnpm lint`, `pnpm exec tsc --noEmit`, `pnpm lint:i18n`, `pnpm build`.
- Every phase report must record **exact commands run, pass/fail counts, and evidence** (snippets, counts, screenshots where useful) — no prose-only claims.

---

## 5. Reporting discipline

1. Every phase produces a **standalone comprehensive report**: `Bayan-frontend-main/docs/perf-phase-NN-<area>.md` (NN = 00..08).
2. Every report follows the **mandatory template** in §10.
3. A defect found in a later phase that traces back to an earlier phase is recorded as a **regression** — that earlier phase is reopened.
4. No phase is "done" until its scoped gates (G1–G10), its E2E row, and its §18 control-matrix row all show PASS with evidence.

---

## 6. Defect register (from `FRONTEND_DEEP_AUDIT_REPORT.md` §19) — disposition

| # | Defect | Severity | Phase | Verification that proves it fixed |
|---|--------|----------|-------|-----------------------------------|
| D1 | Admin `roles-tab` "+" button grants `roleOptions[0]` silently; assignments not read back from server | HIGH | 7 | Playwright admin spec asserts explicit role picker + server read-back |
| D2 | Admin ingest delete is unconditional (no confirm) | MED | 7 | Confirm dialog appears; e2e covers cancel + accept |
| D3 | Chat image-upload errors silent (`handleImageError` no-op); conversation ops swallow failures (`catch {}`) | HIGH | 6 | Upload error badge tested; op failures surface toast and retain state |
| D4 | A11y: hardcoded English aria-labels (chat search-bar, image-preview); bayan modals lack `role=dialog`/`aria-modal`/focus trap; sidebar hover-only actions not keyboard-visible; auth banner lacks `role="alert"` | HIGH | 6, 2, 8 | Axe scans + keyboard-only test walk in chat/auth |
| D5 | Auth post-verification UX: 2 s auto-redirect, code cleared, `redirectTo` after verify not explicit | MED | 2 | E2E: verify → login → original redirect target honored |
| D6 | Two 2FA statuses: `get2faStatus` `null` treated as "unknown", no assumed state | LOW | 2 | Component test for null-state rendering + settings switch fallback |
| D7 | Reader touch tooltip (`HighlightOverlay`) has no keyboard alternative | MED | 4 | Keyboard-triggerable selection actions tested |
| D8 | Bulk upload uses raw `fetch` to presigned URLs (bypasses apiClient refresh/retry) | MED | 7 | Injectable fetcher / refresh-aware path; error surfacing tested |
| D9 | `/requests`, `/vocabulary` lack client auth gate (rely on middleware) | MED | 5 | Logged-out E2E asserts redirect/guard on both routes |
| D10 | Dev fixtures mask backend-unavailable data (dev only) | LOW | 0 (acknowledge) / 3, 5 | Documented inventory; prod build excludes dev-fixture injection |
| D11 | Reader span handling heuristic (rapid-tap vs multi-line selection) | LOW | 4 | Regression tests for tap-selection; documented limitation |
| D12 | PWA offline DB version must stay in lockstep with `public/sw.js` | MED | 1 | Build-time assert (`build:sw`) + offline E2E regenerates DB from SW version |

Phase reports must update this register's status column (OPEN / DONE / VERIFIED).

---

## 7. Phases

### Phase 0 — Ground Truth & Baseline Certification
**Objective:** Establish the measurable starting point and lock the definition of "100%".
**Scope:** entire tree.
**Activities:**
1. Run G1, G2, G3, G4 (full), G7, G10 across the whole repo; record every failure with file + test name.
2. Build the **component→coverage matrix** (every component under `components/`, `app/`, `lib/` mapped to its test suite or marked untested).
3. Verify the §2 local environment: backend health, PG/Redis connectivity, CORS, auth via API, Fast Refresh.
4. Snapshot audit §18 control inventory as the baseline matrix driving each phase's G8.
5. Set per-module coverage targets (statement/function/branch) and a registry of flag-gated surfaces (HIGHLIGHTS, READING_PROGRESS_SYNC OFF — documented as "flag-gated, not defective").
**Deliverable:** `docs/perf-phase-00-baseline-report.md` — full baseline numbers, component matrix, environment proof, defect-register snapshot.

### Phase 1 — Application Shell & Global Infrastructure
**Scope:** `app/layout.tsx`, loading/error/global-error/not-found, `DesktopNav`/`BottomNav`, theme provider + toggle, language init + i18n seed, `auth-init`, `page-transition`, `scroll-to-top`, install/offline/subscription-expiry banners, `service-worker-register`, `content-error-boundary`/`segment-error`, telemetry wrappers, skeletons, and `components/ui/*` (button, card, badge, input, toggle, dialog, sheet, dropdown-menu, empty-state, error-state, skeleton, sonner).
**Activities:**
1. Test/typecheck/lint all primitives (button variants × sizes, loading, ripple, aria-busy).
2. Verify nav gating (VOCABULARY, ADMIN flags), active states, hide-on-`/auth`/`/design-system`/`/reader`, safe-area bottom nav.
3. Verify i18n seeding (`window.__BAYAN_I18N__`), RTL/LTR switch, 10-locale picker parity.
4. Offline/PWA: SW registration, offline.html, install prompt, `SW_DB_VERSION` lockstep (D12), IndexedDB v3 upgrade path.
5. A11y pass over shell: skip link, focus traps on dialog/sheet/dropdown, reduced-motion.
**Defects:** D12.
**Verification/acceptance:** G1–G4, G6, G8 (shell rows of §18), offline/PWA E2E, i18n E2E.
**Deliverable:** `docs/perf-phase-01-shell-report.md`.

### Phase 2 — Authentication & Account (Auth flow + Profile/Settings + Notifications)
**Scope:** `/auth` 8 screens (welcome, login, register, verify, forgot, reset, 2FA, verified) + `language-picker`, `otp-input`, `password-strength`, `telegram-login`; auth infra (`lib/api/auth.ts`, `auth-store`, `client.ts`, `middleware`, `use-google-signin`); `/profile` 7 screens + all settings modals (profile form, email/password, 2FA, data permissions, reading history, fav categories, legal, danger zone) + sessions/api-keys/login-history/preferences + notifications (WebSocket, badge, card, prefs) + gamification (streak, check-in, confetti, achievements).
**Activities:**
1. Full auth journey E2E: Google implicit-flow stubs, 2FA TOTP, forgot/reset with token, OTP countdown/disable logic, neutral-login handling, cross-tab logout broadcast (`BroadcastChannel`).
2. Fix D5 (verification redirect intent), D6 (2FA null-state), D4-auth (`role="alert"` on success banner; keyboard-visible actions).
3. Profile: avatar upload, daily check-in → confetti, every settings modal exercised including 3-step account deletion, 2FA enable/disable.
4. Notifications: WebSocket first-frame auth, poll fallback, optimistic mark-all-read/dismiss with refetch-on-fail, drag-dismiss threshold.
5. Re-authenticated 401 path: forced logout on `TOKEN_INVALID` while other tabs rotate.
**Defects:** D5, D6, D4 (auth portion).
**Verification/acceptance:** G1–G6, G8 (auth + profile rows), `test:e2e:auth`, `test:e2e:2fa`, `test:e2e:flows`, `profile.spec.ts`, `notifications.spec.ts`, `gamification-flow.spec.ts`.
**Deliverable:** `docs/perf-phase-02-auth-account-report.md`.

### Phase 3 — Discovery Surfaces (Home / Explore / Discover / Book / Author)
**Scope:** `components/explore/*` (explore-screen, search-results, category modes, advanced-filter-drawer, year-range-slider, book-preview-sheet, trending-carousel, category-grid, smart-search-bar, hero), `components/discover/*` (personalized, content, genre-mood-board, author-spotlight, seasonal rows), `components/explore/book-detail-*` (Read/Download/Save/Share/Request-similar/Add-to-collection, reviews), `components/author/*`.
**Activities:**
1. Exercise all 4 explorer modes (`?q=`, `?category=`, `?cats=`, landing) with URL-state sync via `explore-url.ts`.
2. Search: debounce, suggestions, recent-search chips, sort menu, removable filter chips, infinite scroll (`use-infinite-scroll`), optimistic Save with rollback.
3. Filter drawer: category tree multi-select, language multi-select, year-range slider drag handles, Clear/Apply round-trips to URL.
4. Preview sheet: drag-to-dismiss, Download/Save/Add-to-collection/Details; parent `AddToCollectionModal`.
5. Book detail: all action buttons incl. download-state machine (fetching/saving/done), review form min/max validation, helpful marker, delete own review, similar-books carousel; not-logged-in routing to `/auth?redirect=`.
6. Discover rows + offline degrade (`WifiOff` + cached rows). Author screen 24-card search + error/empty states.
7. Inventory and gate dev-fixture injection (D10) so production build never ships fixture data as real.
**Defects:** D10 (ack).
**Verification/acceptance:** G1–G6, G8; `search-flow.spec.ts`, `books.spec.ts`, `search.spec.ts`, explore/discover/book-detail component suites.
**Deliverable:** `docs/perf-phase-03-discovery-report.md`.

### Phase 4 — Reader Experience
**Scope:** `components/reader/*` — reader-screen, ReaderToolbar (8 controls), ReaderSettings (4 themes, font/brightness sliders, target-language select), selection overlay (5 actions), NoteComposer, HighlightActionsPopover (5 colors + delete), TranslationPopup + WordDetailsPanel/Sheet, audio controls + pronunciation, TocDrawer/BookmarkList/NotesPanel/ParagraphTranslationSheet, reading-progress, report-dialog, SRS `ReviewSession`, `VirtualizedParagraphList`, `use-reading-sync`, pagination/bridges.
**Activities:**
1. Full reader flow: bookId gate, extraction progress (%/ETA + indeterminate), skip-to-paragraph from TOC, bookmark add/remove/list, notes add/delete + jump-to-context, paragraph translation, word tap → translation popup, save-to-vocabulary.
2. Settings persistence: `bayan_reader_settings` localStorage, theme presets, RTL-aware sliders, translation target select.
3. Audio: TTS/remote URLs, play/pause/stop, 4 speeds, retry + error states.
4. Report content: reason select + 1000-char description, focus trap, success screen with Report ID.
5. Offline reading path + progress sync (flag-gated), offset/bridge correctness, virtualized rendering for long books.
6. Fix D7 (keyboard alternative for selection actions) and harden D11 (tap vs multi-line selection) with regression tests.
7. 2FA/SRS: Show Answer, grades 1–4 (Again/Hard/Good/Easy), Esc close, no-due toast.
**Defects:** D7, D11.
**Verification/acceptance:** G1–G6, G8; `reader.spec.ts`, `reader-render.spec.ts`, `word-details.spec.ts`, `report-flow.spec.ts`, `vocabulary.spec.ts`, `offline.spec.ts`.
**Deliverable:** `docs/perf-phase-04-reader-report.md`.

### Phase 5 — Library, Requests, Recommendations, Reviews, Vocabulary, Publish
**Scope:** `components/library/*` (tabs, grid/list, book-options-menu, collections, offline-storage, recent-viewed strip, remove-book undo), `library/submissions`, `components/requests/*`, `components/recommendations/*`, `components/reviews/*`, `components/vocabulary/*`, `components/publish/*`.
**Activities:**
1. Library: 3 tabs, sort (recent/title/author/rating), search, grid/list toggle, per-card menu (open/read/add-collection/remove), collection create/edit/delete, remove-book modal + toast undo (IndexedDB fallback path), storage-estimate card + remove all downloads.
2. Requests: FAB form (create, optimistic), active/past sections, progress + timeline, cancel; author auto-fill from `?bookId=`.
3. Recommendations: 24-card grid, Retry on error, not-authenticated inline prompt + Go-to-login (no hard redirect).
4. Reviews: distribution bars, helpful (optimistic) + delete own, star input + validation (min 10 / max 500), keeps input on failure.
5. Vocabulary: stats bar, review-due badge + fetch-20, filters, word-card details/remove, SRS session.
6. Publish: license select + conditional URL input, dashed file drop, pre-signed upload → submit flow, success screen actions.
7. Add client auth gates to `/requests` and `/vocabulary` (D9).
**Defects:** D9.
**Verification/acceptance:** G1–G6, G8; `library.spec.ts`, `publish-flow.spec.ts`, `reviews.spec.ts`, `vocabulary.spec.ts`, relevant e2e for requests/recommendations.
**Deliverable:** `docs/perf-phase-05-content-surfaces-report.md`.

### Phase 6 — Bayan Premium AI Chat
**Scope:** `components/bayan/premium/*` — shell, header + overflow menu (rename/delete/share/export/archive/clear/pin), sidebar (new chat, sortable pinned list, inline rename, settings/sign-out), input area (auto-grow, char counter 2000/2100, image upload ≤10 MB, attach-book, AI context panel, Send/Stop/Mic), message bubble (markdown, images, edit/delete/copy/reactions/bookmark/share), `markdown-renderer`, `code-block`, `typing-indicator`, welcome screen + quick actions, search-bar-row, error-banner; `use-ai-chat` SSE streaming, RAF batching, stop/abort/retry/regenerate, conversation CRUD.
**Activities:**
1. Streaming fidelity: SSE deltas (OpenAI-style), `conversation_done` reconciliation, stream stop, retry, regenerate (server pair + local fallback), edit → PATCH → re-send.
2. Send gating: blocked while streaming/offline/empty/over-limit; destructive char color over-limit.
3. Image upload: success thumbnail, spinner, **error badge** (fix D3); attach-book search + removable chip; voice input with 30 s timeout.
4. Message actions: copy (2 s feedback), like/dislike via `/chat/messages/:id/react`, bookmark, share (Web Share + clipboard fallback), delete with confirm.
5. Conversation ops: rename/delete/archive/unarchive/pin/clear/export — with toasts on both success **and** failure (fix D3's `catch {}` swallowing).
6. Fix D4-chat: localize hardcoded aria-labels; add `role="dialog"`/`aria-modal`/focus trap to rename/confirm modals + sidebar; keyboard-visible row actions.
7. Draft persistence (`sessionStorage`), welcome suggestions, quick-action pills.
**Defects:** D3, D4 (chat portion).
**Verification/acceptance:** G1–G6, G8; `chat.spec.ts`, `chat-flow.spec.ts`, chat component/hook suites.
**Deliverable:** `docs/perf-phase-06-bayan-chat-report.md`.

### Phase 7 — Billing & Admin Console
**Scope:** `/billing` (Plans + History tabs, tier select, checkout redirect, downgrade confirm, invoice table + status styles, `subscription-store` status computation); `/admin` — 23 tabs: overview, users, requests, audit, admins, bulk-upload, ingest-jobs, content-reports, submissions, roles, plus 14 system-ops tabs (health, services, cache, config, maintenance, control, users, queue, admin-room, stats-enhanced, monitoring, reports, backup).
**Activities:**
1. Billing: plan card grid (Free/Basic/Pro per `getTierMeta`), startCheckout → hosted URL, free direct-select, downgrade dialog, invoice open-in-new-tab, expiry banner (`expiring_soon`).
2. Admin basic tabs: user status/admin role toggles, request Start/Cancel/Complete, audit filters, add/revoke admin dialogs, lockout screen.
3. Bulk upload: multi-select → presigned URLs → PUT → ingest jobs, progress list; inject refresh-aware upload path (D8).
4. Ingest jobs: Edit/Retry/Delete with confirm dialog (fix D2).
5. RBAC: explicit role assignment picker + server read-back so "+" never silently grants first role (fix D1); role-slug room mirroring.
6. Every system-ops tab: Refresh, Run/monitor/cancel, flush patterns + confirm, vacuum/cleanup/rebuild with confirms, backup Create/Download/Restore (confirm), monitoring-rule CRUD + delete confirm, report Generate, online-user bans.
7. Cross-check every control against admin e2e + per-tab component suites; confirm-dialog presence on every destructive action.
**Defects:** D1, D2, D8.
**Verification/acceptance:** G1–G6, G8; `billing-flow.spec.ts`, `admin.spec.ts`, `endpoint-coverage.spec.ts`, component suites per tab (in `tests/components/`).
**Deliverable:** `docs/perf-phase-07-billing-admin-report.md`.

### Phase 8 — Integration Certification & Final 100% Audit
**Objective:** Prove the whole application, not just the parts.
**Activities:**
1. Full E2E sweep against the §2 local stack: auth → 2FA → explore → search → reader → vocabulary → library → requests → reviews → publish → chat → billing → admin; plus `contract-verify.spec.ts` (FE↔BE API contract parity) and `authz.spec.ts`.
2. Offline/PWA certification: install banner, offline.html, IndexedDB sync, offline reader + library modes, SW version lockstep (D12).
3. A11y certification: axe on every route + keyboard-only navigation walk; fix any D4 residuals (design-system showcase included).
4. Performance: Lighthouse gates (G7) on home, explore, book detail, reader, chat; bundle-size review.
5. i18n/rtl certification: all 10 locales, RTL layout, `lint:i18n` (G3).
6. Final gates: full G1–G10 across the repo; `pnpm build` + smoke the production server on localhost.
7. Write the final consolidated certificate with a per-component check-off (100% table), the §19 register closed, coverage matrix closed, and the "How to run locally" handoff (per `bi.md` §14).
**Defects:** D4 (residuals), any regressions reopened from earlier phases.
**Verification/acceptance:** G1–G10 (full), every e2e spec, `test:coverage` thresholds met.
**Deliverable:** `docs/perf-phase-08-certification-report.md` + final `docs/PERF-CERTIFICATION.md` certificate.

---

## 8. Component coverage matrix (check-off ledger)

Populated in Phase 0 and maintained through Phase 8. One row per component file under `components/`, `app/`, and `lib/`. Columns: component | surface (phase) | test suite(s) | G8 control-row pass | status.

Phase-to-existing-test mapping (minimum bar — extend only where a surface lacks coverage):

| Phase | Component suites already present (representative) |
|-------|----------------------------------------------------|
| 1 | `button`, `bottom-nav`, `auth-layout`, `book-card`, ui primitives, page/shell tests |
| 2 | `auth`, `api-keys`, `accessibility-section`, `account-danger-zone`, `achievement-card`, profile/app suites |
| 3 | explore-page, design-system-page, `book-detail-*`, `book-preview-sheet`, `author-screen` |
| 4 | `bookmark-list`, reader/word-details suites, `reading-progress` hooks |
| 5 | `add-to-collection-modal`, `book-options-menu`, library/reviews/vocabulary/publish suites |
| 6 | chat component/hook suites, stream-parser |
| 7 | `bulk-upload-tab` + per-admin-tab suites, billing-page |
| 8 | endpoint-coverage, contract-verify, authz, all e2e |

---

## 9. Execution order & dependency rules

- Phases are strictly sequential; **Phase 0 must finish first** (baseline gates + environment proof gate the whole effort).
- Phase 2 depends on Phase 1 (shell/error boundaries must behave before auth flows are certified).
- Phases 3–7 depend only on Phase 1 + 2; they may not be merged or skipped.
- Phase 8 depends on all of 1–7 and re-verifies G10 + full E2E.
- Any phase landing in scope more than ±10% over its §7 activity list without a written deviation is a plan violation — stop, update this file, then continue.

---

## 10. Mandatory phase-report template (each phase's "comprehensive, detailed report")

Every report (`docs/perf-phase-NN-<area>.md`) MUST contain, in order:

1. **Header** — phase, date, author/runner, environment snapshot (frontend/backend/PG/Redis commit + addresses).
2. **Scope statement** — exact components/routes/suites in and out of scope.
3. **Component inventory** — table: file → status (VERIFIED / FIXED / FLAG-GATED / NOT PRESENT) → evidence.
4. **Gates table** — G1–G10 rows with PASS/FAIL and exact command + output excerpts (no prose-only claims).
5. **E2E section** — spec name, project, result, seed data used (disposable dev accounts only; no secrets printed).
6. **Control inventory (G8)** — audit §18 rows reproduced on a per-control basis; each control lists observed states tested (loading/empty/error/success/optimistic/rollback).
7. **Defect register delta** — §6 rows assigned to this phase: status OPEN→DONE→VERIFIED with evidence; regressions traced to earlier phases get a "REOPENED-Pn" tag.
8. **A11y/qualitative pass** — axe results (violations/serious/impact), keyboard-walk notes, focus-trap checks, RTL visual checks.
9. **Findings & notes** — anything new discovered; each carries a one-line severity and disposition (FIX-NOW / FOLLOW-UP / DOCUMENTED-LIMITATION).
10. **Definition-of-done checklist** — signed off only when all applicable gates pass.
11. **Next-phase handoff** — open registry rows that Phase NN+1 must re-check.

---

## 11. Risks & notes

1. Flag-gated surfaces (HIGHLIGHTS, READING_PROGRESS_SYNC, vocab/chat only under flags) are in scope as *component-level* correctness but documented "flag-gated, not defective" in the ledger (Phase 0 registry).
2. Live backend data may not exist for every surface (gamification, billing, admin system-ops). Phase 0 must seed representative disposable dev data and declare it; verification must not depend on production data.
3. `bi.md` forbids weakening security — D4/D8 fixes must keep CSP, nonce, token handling intact.
4. Full Playwright suite + Lighthouse require the §2 stack running; if PG/Redis are down, only unit/AST gates (G1–G4, G10) may be certified.
5. Any rewrite temptation (large refactors, dependency changes) is out of scope and must be logged as NOT-EXECUTED, per `bi.md` ground rules.

---

## 12. Definition of done (project level)

The mission is done only when, on the locally running stack:

- All 10 gates (G1–G10) PASS across the repository.
- The §8 coverage matrix shows every component VERIFIED.
- The §6 defect register shows every row VERIFIED (or explicitly FLAG-GATED/DOCUMENTED-LIMITATION with a written, non-blocking rationale).
- The full Playwright sweep is green, including `contract-verify` and `endpoint-coverage`.
- `pnpm build` succeeds and the production server smoke-tests on `http://localhost:3000`.
- A final `docs/PERF-CERTIFICATION.md` declares the frontend "100% functional" with the per-component check-off table and the bi.md "How to run locally" handoff.
- No claim remains that is unsupported by a recorded test.