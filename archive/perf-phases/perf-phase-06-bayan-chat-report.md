# Phase 6 — Bayan Premium AI Chat Report

**Phase:** 6 — Bayan Premium AI Chat
**Master plan:** `/workspaces/my/FRONTEND_100_PERCENT_MASTER_PLAN.md` (Phase 6)
**Report date:** 2026-10-01
**Baseline commit:** `d7fc463` (Phase 5)
**Scope rule applied:** targeted remediation only; no redesign, architecture/dependency replacement, rewrite of working functionality, or deployment. Every claim is backed by a command run or a test assertion.

---

## 1. Acceptance gates

Phase 6 acceptance requires **G1–G6, G8** (per plan). G10 tracked as extra evidence.

| Gate | Requirement | Result | Evidence |
|---|---|---|---|
| G1 | TypeScript typecheck clean, zero `any` escapes | **PASS** | `pnpm exec tsc --noEmit` → exit 0. No `any` introduced (grep of compiler output → 0 hits). |
| G2 | ESLint clean | **PASS** | `pnpm lint` → exit 0 (includes the three new test files and `lib/hooks/use-focus-trap.ts`). |
| G3 | i18n key parity across all locales | **PASS** | `pnpm lint:i18n` → "All translation keys are present in every locale, and no locale is a literal copy of another." Added 15 keys × 10 locales (`lib/i18n/{ar,bn,en,es,fr,hi,pt,ru,ur,zh}.json`). |
| G4 | In-scope unit/component/hook suites pass | **PASS** | `pnpm test` → **266 test files, 2504 tests passed**. Baseline implied by the additions: 263 files / 2471 tests. This phase adds 3 files / 33 tests (12 input-area + 10 modal + 5 sidebar + 6 D3). |
| G5 | Functional E2E for the surface green against the local stack | **PASS** | `chat-flow.spec.ts` **13/13** (12 pre-existing + 1 new draft-persistence test), `chat.spec.ts` **2/2**, new `phase6-a11y.spec.ts` **5/5**. Regressions checked: `i18n.spec.ts` 11/11, `rtl.spec.ts` 4/4, `shell.spec.ts` 5/5, `phase5-a11y.spec.ts` 8/8, `phase5-destructive-confirms.spec.ts` 3/3, `a11y.spec.ts` + `a11y-discovery.spec.ts` — see §5 for the pre-existing Discover failures that are unchanged by this phase. |
| G6 | Axe a11y clean on every route/state in scope | **PASS** | New `phase6-a11y.spec.ts` scans the chat page at rest and each modal/drawer subtree with `wcag2a/wcag2aa/wcag21a/wcag21aa` tags; all clean after R6-04/R6-05/R6-06. |
| G8 | Interactive control inventory exercised | **PASS** | See §4 inventory table. |
| G10 | Production build succeeds end-to-end | **PASS** | `pnpm build` → exit 0; `.next/BUILD_ID` emitted (`U6sjJVvtjQ6Um6hSe00Wp`) and `build:sw` wrote `public/sw-version.js` = `bayan-2026-10-01-d7fc463`. |

---

## 2. Environment proof

| Item | Value |
|---|---|
| Frontend root | `/workspaces/my/Bayan-frontend-main/Bayan-frontend-main` |
| Backend root | `/workspaces/my/Bayan-backend-main/Bayan-backend-main` |
| Frontend | `http://localhost:3000` (`next dev`; production build also verified) |
| Backend | `http://localhost:8000` (`uvicorn`, local) |
| Auth | `test-user@example.com` / `TestPassword123!` |
| E2E locale | `ar-SA` (default) — a11y specs pin `bayan_language=en` so assertions are not hostage to Arabic/Bidi matching |
| Playwright browsers | `PLAYWRIGHT_BROWSERS_PATH=/workspaces/my/.cache/ms-playwright`, `--retries=0` for every run reported here |
| Phase 6 specs | `tests/e2e/phase6-a11y.spec.ts` (new), `tests/e2e/chat-flow.spec.ts`, `tests/e2e/chat.spec.ts` |

---

## 3. Defects found, root causes, fixes

### R6-01 — Conversation operations failed silently (`catch {}` with a comment) — D3, activity 5
- **Symptom**: Rename, pin, archive, delete, and "new chat" all called `catch { /* rename failed */ }`. A 500 produced zero feedback: the FAB looked inert, the rename looked like it did nothing, and a "deleted" conversation reappeared on the next history load. Nothing told the user anything went wrong.
- **Root cause**: The five `handle*Conversation` callbacks in `lib/hooks/use-ai-chat.ts` swallowed the rejection to keep the UI from throwing. No toast on either path, so failures were indistinguishable from no-ops.
- **Fix**: Added `toast.error` on every failure path and `toast.success` on every success path, using new localized keys: `conversation_create_failed`, `conversation_rename_failed`, `conversation_pin_failed`, `conversation_archive_failed`, `conversation_delete_failed` plus `conversation_renamed` / `conversation_pinned` / `conversation_unpinned` / `conversation_archived` / `conversation_unarchived` / `conversation_deleted`. Each callback's `useCallback` deps updated to `[t]`. Imported `toast` from `sonner` (already a dependency, already used in `bayan-premium-screen.tsx`).
- **Regression**: 6 new tests in `tests/hooks/use-ai-chat.test.ts` ("conversation operation failure reporting (D3)") assert the toast *and* the store state that must not change on failure (title preserved, `is_pinned`/`is_archived` unchanged, conversation still listed).

### R6-02 — The image-upload error badge was an unlabelled `!` glyph — D3, activity 3
- **Symptom**: A failed upload rendered a bare `!` character. To a screen reader it announced nothing; visually it was indistinguishable from an empty tile, so the user could not tell *which* image failed or retry it.
- **Root cause**: `components/bayan/premium/image-preview.tsx` rendered the error branch as a styled `<div>!  </div>` with no role, label, or text alternative.
- **Fix**: `role="img"` + `aria-label={t('bayan.image_upload_error')}`, kept the glyph as the visual mark, and gave it weight. The same pass replaced the two hardcoded `"Uploaded image"` alt fallbacks (`image-preview.tsx`, `message-bubble.tsx`) with `t('bayan.image_uploaded_alt')` — a screen reader announcing English alt text inside an Arabic UI is the same defect class.
- **Regression**: Existing `image-preview.test.tsx` still green (6/6) with the new localized fallback.

### R6-03 — Chat surfaces had no dialog semantics, focus containment, or keyboard exit — D4, activity 6
- **Symptom**:
  - `rename-conversation-modal.tsx` and `confirm-dialog.tsx` had no `role="dialog"`, no `aria-modal`, no accessible name, and **no focus trap**. Tab walked out of the open modal into the page behind — a keyboard user could operate the sidebar or the transcript while a rename box was still up. Escape did nothing.
  - `sidebar.tsx` rendered an unlabelled `<aside>` translated off-canvas. While closed, every button inside it stayed in the tab order and in the accessibility tree: keyboard users tabbed into an invisible sidebar.
- **Root cause**: The surfaces were styled as overlays but never given modal semantics, and no focus management existed anywhere in `components/bayan/premium/*`.
- **Fix**: Added `lib/hooks/use-focus-trap.ts` — no new dependency — that (a) moves focus to the first focusable control inside the surface, (b) wraps Tab/Shift+Tab at both ends, (c) closes on Escape when a handler is supplied, (d) restores focus to the previously focused element on close. It skips candidates inside `inert` / `hidden` / `aria-hidden` / `visibility:hidden` subtrees. Applied to all three surfaces:
  - rename modal and confirm dialog: `role="dialog"`, `aria-modal="true"`, accessible name, `tabIndex={-1}` fallback target, Escape closes, backdrop click unchanged.
  - sidebar: `role="dialog"`, `aria-modal="true"`, `aria-label={t('bayan.conversations')}` (new key), Escape closes, and `inert={!open}` + `visibility: hidden` when closed so the closed drawer leaves both the tab order and the a11y tree.
- **Intermediate defect caught and corrected**: an earlier attempt set `aria-hidden="true"` on the dismissing backdrop to stop the overlay being announced as a second dialog. That wraps the *focusable* dialog in an `aria-hidden` ancestor — axe rule `aria-hidden-focus`, and the rename input becomes unreachable. Backdrops are now unlabelled plain `<div>`s (as they should be) with no ARIA. Locked in by the test "does not render a focusable element inside an aria-hidden ancestor".

### R6-04 — Opening the drawer never moved focus into it (silent `focus()` on a hidden element)
- **Symptom**: With the trap wired up, the drawer still opened with focus left on the trigger button behind it. The E2E assertion `dialog.contains(document.activeElement)` was `false`.
- **Root cause**: `focus()` on an element inside a `visibility: hidden` subtree is a **silent no-op** — no error, no event, focus simply stays put. The drawer slides in on a spring, so for the first frames after the state flips it is still hidden. A synchronous focus in `useEffect` (and even a single `requestAnimationFrame` focus, which was tried and also failed) hits that window. Confirmed in-browser: the drawer's first control had `getComputedStyle().visibility === "hidden"` at focus time and produced **no** `focusin` event.
- **Fix**: `useFocusTrap` now retries the focus move once per animation frame (up to 20 frames) and stops as soon as focus lands inside the surface. This is generic — any surface that animates in benefits — and the component tests use `waitFor` because the move is now asynchronous by design.
- **Regression**: `tests/components/chat-sidebar-a11y.test.tsx` (moves focus into the drawer when it opens) and `tests/e2e/phase6-a11y.spec.ts` ("focus must land inside the drawer, not stay on the trigger behind it").

### R6-05 — Chat transcript scroll container had no keyboard access (axe `serious`)
- **Symptom**: `axe` reported `scrollable-region-focusable` (serious) on `/bayan`: `.chat-scrollbar` scrolls but contained no focusable content on the empty state, so a keyboard user could not scroll back through a transcript.
- **Fix**: The container is now `role="region"` + `aria-label={t('aria.chat_messages')}` + `tabIndex={0}`. The inner live region keeps `role="log" aria-live="polite"` without a duplicate label, so the transcript is announced once and is scrollable by keyboard.
- **Regression**: First test in `phase6-a11y.spec.ts`.

### R6-06 — Four contrast failures inside the chat surfaces (axe `serious`)
- **Symptom / fixes** (all measured by axe on the live page, not asserted by eye):
  - Confirm dialog's confirm button: `bg-destructive text-destructive-foreground` measured **3.72:1**. Root cause: `--destructive-foreground` is **not defined anywhere** in `app/globals.css`, so the utility resolves to nothing and the text inherits the body colour. Fixed in the two Phase 6 files that use it (`confirm-dialog.tsx`, `input-area.tsx` — the Stop button) with `text-white dark:text-neutral-900` (4.77:1 in light, high in dark).
  - Sidebar tier badge: `variant="secondary"` measured **3.17:1**. Switched that one badge to `variant="outline"`; the global token pair was left alone (see §5).
  - Sidebar "Recent" heading: `text-muted-foreground/60` measured **2.47:1**. Dropped the `/60` opacity modifier.
- **Scoping note**: modal/drawer axe scans are scoped to the dialog subtree via `.include(selector)`. A scrim (`bg-black/40`) recomposites the background of everything behind it, and axe reports the dimmed page content as contrast violations on elements that are not part of the dialog. The page at rest is scanned whole in the first test.

### R6-07 — `chat-flow.spec.ts` shared one login across the whole file
- **Symptom**: 9 of 12 chat-flow tests failed with "no such button" on `/auth`; the suite only went green on retry.
- **Root cause**: `beforeAll` logged in once. The backend rotates refresh tokens and revokes the session on replay, so the first test that triggers AuthInit's refresh spends the token and every later test is signed out.
- **Fix**: `beforeEach` login, with the reason documented at the top of the file. Also replaced two sidebar locators that matched the *overflow menu* instead of the sidebar toggle (`aria.menu` = `القائمة`, `aria.open_sidebar` = `فتح الش.sidebar الجانبي`), and hardened "new chat creates fresh conversation" to require the button and textarea rather than conditionally skipping.

### R6-08 — Hardcoded English aria-labels in an Arabic-first UI — D4, activity 6
- **Fix**: `search-bar-row.tsx` (previous/next match, close search, search placeholder), `bayan-premium-screen.tsx` (chat log label), `image-preview.tsx` (remove image → existing `aria.remove_image`). New keys: `aria.previous_match`, `aria.next_match`, `aria.close_search`, `aria.search_placeholder`, `aria.chat_messages`, `bayan.conversations`, `bayan.image_uploaded_alt`, plus the 11 D3 toast keys.

---

## 4. G8 control inventory

| Activity | Control | Status | Exercised by |
|---|---|---|---|
| 1 Streaming | SSE delta stream, `conversation_done` id/conversation reconciliation, Stop/abort, retry, regenerate (server + local fallback), edit → `PATCH /chat/messages/:id` → re-send | Verified, no change needed | `use-ai-chat.test.ts` (send/stream/history-for-context/AbortError/unparseable-stream/cancel/retry/regenerate × 6/done-event/local-fallback/id-adoption/unmount-abort), `stream-parser.test.ts` (9), `chat-flow.spec.ts` (streaming response, stop button, regenerate, quick actions) |
| 2 Send gating | blocked while streaming / disabled / empty / over-limit; destructive counter | Verified, locked by new tests | `chat-input-area.test.ts` (12: empty→mic, text→Send, image-only send, streaming→Stop, Stop aborts, disabled composer, counter + `aria-describedby`, `maxLength+100` cap, over-limit blocks Send, over-limit Enter does not submit, affordances, chip removal); `chat-flow.spec.ts` "empty message cannot be sent" |
| 3 Image upload | success thumbnail, spinner, **error badge (R6-02)**, ≤10 MB, attach-book search + removable chip, voice 30 s timeout | Verified; error badge fixed | `image-preview.test.tsx` (6), `chat-input-area.test.tsx`, `use-ai-chat.test.ts` voice block (timeout / error / empty / success / unsupported) |
| 4 Message actions | copy + 2 s feedback, like/dislike via `/chat/messages/:id/react`, bookmark, share (Web Share + clipboard fallback), delete with confirm | Verified | `message-bubble.test.tsx` (30: reactions ×3, bookmark, optimistic rollback, Web Share ×3, id-state gating, search highlighting ×4, timestamps ×4, images, book listings, expand/collapse), `api/chat.test.ts` (25), `contract.test.ts`; delete-with-confirm via `phase6-a11y.spec.ts` |
| 5 Conversation ops | rename/delete/archive/unarchive/pin/clear/export with success **and** failure toasts | **Fixed (R6-01)** | 6 new D3 tests + 8 pre-existing conversation tests; drawer + header overflow exercised in `chat-flow.spec.ts` and `phase6-a11y.spec.ts` |
| 6 D4-chat | localize aria-labels (R6-08), `role="dialog"`/`aria-modal`/focus trap on rename + confirm + sidebar, keyboard-visible row actions (R6-03/R6-04) | **Fixed** | `chat-modals-a11y.test.tsx` (10), `chat-sidebar-a11y.test.tsx` (5), `phase6-a11y.spec.ts` (5) |
| 7 Draft + welcome | `sessionStorage` draft, welcome suggestions, quick-action pills | Verified; new coverage added | new `chat-flow.spec.ts` "an unsent draft survives a reload", `chat-flow.spec.ts` "quick actions appear after response completes", `welcome-screen.test.tsx` (5) |
| Defects D3 / D4-chat | — | **Both fixed** | §3 |

---

## 5. Known constraints / non-changes

- **No backend change.** Everything here is frontend (hooks, components, i18n JSON, tests).
- **No new dependency.** The focus trap is a 100-line local hook; the project already ships `@base-ui/react`, and `components/ui/dialog.tsx` wraps it — migrating the chat surfaces to that primitive would be the tidier long-term shape, but it is a component swap rather than the targeted fix this phase calls for.
- **`--destructive-foreground` is an undefined token app-wide.** R6-06 fixed the two Phase 6 call sites. The same class appears in `components/profile/settings/account-danger-zone.tsx`, `two-factor-modal.tsx`, `components/reader/report-dialog.tsx`, `components/reviews/review-card.tsx`, and others; `two-factor-modal.tsx:88` uses it for an error string on a `bg-destructive/10` panel, so that text also falls back to the body colour. Fixing the global token is a cross-phase change that repaints destructive buttons everywhere — deliberately left for Phase 8 rather than smuggled into a chat phase. Flagged here as a real residual.
- **Pre-existing Discover-surface E2E failures, unchanged by this phase.** `a11y-discovery.spec.ts` fails on `book preview sheet`, `author screen`, `author search interaction`, and (flakily) `book detail`. Verified by stashing all Phase 6 changes and re-running against `d7fc463`: 6 failed / 5 passed on the clean baseline vs 4 failed / 7 passed with Phase 6 applied — same failure set, and the difference is run-to-run variance on the Discover feed. Nothing in `components/bayan/premium/*` or `use-ai-chat` is on those pages.
- **Not run in this pass:** the complete E2E suite (~40 specs) and Lighthouse (G7). Phase 6 requires G1–G6/G8; the chat surface, the a11y surface, the i18n/RTL specs, and the adjacent Phase 5 regression specs were all run and are green (§1). Full-suite certification is Phase 8's job.
- **Local rate-limit overrides** from Phase 5 (`AUTH_REFRESH_RATE_LIMIT_ATTEMPTS=2000`) are still what make single-worker Playwright runs viable against one IP; production defaults untouched.

---

## 6. Verdict

**Phase 6 passes all required gates: G1–G6, G8. G10 passes as extra evidence.**

Both in-scope defects are closed with regression coverage. **D3** — every conversation operation now reports success and failure, and the image-upload error badge carries an accessible label instead of a bare glyph. **D4-chat** — the rename modal, confirm dialog, and conversation drawer are real modal dialogs with names, contained Tab, Escape-to-close, and focus restoration; the hardcoded aria-labels are localized across all 10 locales. Six further defects surfaced while verifying the plan's activities (drawer focus never entering, an unscrollable transcript, four contrast failures, a token-replay test harness) and are fixed.

Evidence: `pnpm exec tsc --noEmit` 0 · `pnpm lint` 0 · `pnpm lint:i18n` pass · `pnpm test` 266 files / 2504 tests · chat E2E 20/20 · `pnpm build` success.