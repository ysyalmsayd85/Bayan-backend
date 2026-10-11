# Bayan — Frontend ↔ Backend Linking Plan

**Based on:** `BAYAN_FRONTEND_AUDIT_REPORT.md` (Aug 29, 2026)
**Purpose:** Complete the product during the linking phase between the Bayan frontend (this repo) and its backend. The frontend is ≈80% complete; the remaining work is dominated by a small set of backend contracts that are pending/blocked, plus closing the reader pipeline end-to-end.

**How to read this plan**
- **Part 1 — Frontend work packages (FP-n):** everything the frontend repo must change.
- **Part 2 — Backend work packages (BP-n):** the contracts the backend must ship for the frontend to flip its flags on.
- **Part 3 — Reader completion matrix:** every reader feature (scanning/content, offline, translation, word-details, pronunciation audio, SRS, highlights) mapped to frontend↔backend actions.
- **Part 4 — Execution order (integration sprints) and definition-of-done.**

Work is contract-first: **backend cannot be guessed.** Each integration is defined by an exact request/response schema, asserted by the frontend's contract tests (`tests/api/*.contract.test.ts`) and the e2e contract-verification spec (`tests/e2e/contract-verify.spec.ts`). Flags in `lib/feature-flags.ts` stay OFF until the backend schema ships and a contract test passes; then the flag flips and the local fallback is removed.

---

# Part 1 — Frontend Work Packages

## FP-0. Baseline verification (do first, ~2–3 days)

Before any feature work, prove the audit's assumptions in a live environment.

1. `pnpm install --frozen-lockfile`, then run and **capture** the required gates:
   - `pnpm lint`, `pnpm exec tsc --noEmit`, `pnpm test` (must meet coverage: stmts 65 / branches 55 / fns 62 / lines 68), `pnpm build`, `pnpm audit`.
2. Boot the app against staging backend and run:
   - `pnpm test:e2e:staging` (needs `STAGING_URL` + seeded user secrets).
   - `pnpm test:e2e:contracts:staging` → regenerates `tests/e2e/CONTRACT_MATRIX.md`. This file is the linking-phase source of truth.
3. Fix whatever the run surfaces before starting feature work. **Acceptance:** all unit tests green, all contract-matrix rows `verified`, Lighthouse web-vitals budgets passing on `/` (LCP ≤ 2500 ms, CLS ≤ 0.1, TBT ≤ 200 ms).

## FP-1. Canonicalize the book-content contract (~3–5 days) — *pair with BP-1*

The reader must **render scanned/extracted books correctly**, which requires one canonical schema for `GET /books/{id}/content`.

Problems today:
- The schema is **not in `lib/api/contracts.ts`** — it is runtime-unverified.
- The frontend accepts **two shapes** (`paragraphs: string[]` + `pages?: number[]` OR `paragraphs: { index, text, page }[]`) and silently falls back to a ÷N page heuristic when page data is missing/inconsistent (`lib/api/reader.ts:35-46,120-137`).

Tasks:
1. Add a `BOOK_CONTENT` contract to `lib/api/contracts.ts` implementing exactly one schema (below), with a contract test (`tests/api/reader-content.contract.test.ts`) asserting the URL, method, and response mapping.
   **Canonical schema:**
   ```jsonc
   GET /books/{id}/content
   200:
   { "status": "ready",
     "book_id": 123,
     "language": "ar",
     "chapters": [ { "id": "ch1", "title": "الفصل الأول", "start_index": 0, "paragraph_count": 120 } ],
     "paragraphs": [ { "index": 0, "text": "…", "page": 1 } ],
     "total_paragraphs": 5120,
     "extraction": { "engine": "bayan-scanner-v1", "quality": "high" } }
   // While extraction is in progress:
   202: { "status": "EXTRACTING", "progress_percent": 42, "eta_seconds": 300 }
   ```
2. Update `lib/api/reader.ts` + `use-reader.ts` to consume only the canonical shape (drop the second shape); keep one defensive mapper for `400`.
3. **Content-integrity guards (the "reader types it correctly" requirement):**
   - Detect and surface (not silently render): empty paragraphs, truncated last paragraph, binary/mojibake bytes, paragraph text > ~10 KB, chapter overlaps/gaps against `start_index`.
   - Assert `page` is monotonically non-decreasing, starts at 1, and `max(page) ≤ total_pages` from `GET /books/{id}`.
   - Render test: load a known scanned book (Arabic + Urdu) in dev fixtures and verify RTL paragraph integrity, Tashkeel preservation, line-wrapping, and chapter boundaries in an e2e reader test.
4. Respect `EXTRACTING` progress: drive the existing polling (base 2 s → 30 s, 12 attempts) off the `progress_percent`/`eta_seconds` fields and show a live progress bar instead of a static spinner (`reader-container.tsx`).
5. Large-book strategy: keep the single-call content endpoint for now (heading to ~5k–20k paragraphs), but add a **chapter-range fetch** (`GET /books/{id}/content?from=…&to=…`) in contract and an incremental loader only if a real 20k+ paragraph book proves too heavy. Do not build this speculatively.

**Acceptance:** `book-content.contract.test.ts` passes; e2e reader renders a scanned Arabic and Urdu book with correct pages/chapters; a truncated/empty paragraph surfaces an error instead of rendering garbage.

## FP-2. Offline reading & book loading (~5–7 days) — *pair with BP-2*

1. **Fix the cross-origin offline cache bug (P0).** `public/sw.js:100,114` (`CACHE_BOOK`/`CACHE_BOOKS`) writes keys relative to the SW origin (`/api/v1/books/{id}`) which never match the absolute deployed API origin. Fix: key by the actual request URL scheme/authority, or store a `url` on the record and resolve absolute in `staleWhileRevalidate`. Add an e2e offline test that asserts a cached book is readable after `goOffline()`.
2. **Add a proper Downloads manager** in `/library` (Downloads tab already exists but is IndexedDB-derived):
   - Show download state (`downloaded`, `size`, `format`, `updated_at`) per book from a new `downloaded` field on saved-books/recently-viewed (see BP-2).
   - Storage management: `navigator.storage.estimate()` → warn before download, block at quota, allow per-book delete, "remove all offline content".
   - Track download **progress** (content fetch + file download) with cancellable abort; persist partial state.
   - Content download flow (refactor `use-book-detail.ts:140-202`): fetch content → validate against FP-1 schema → store in IndexedDB `downloadedContent` → mark `downloaded: true` → prefetch cover into SW cache. Never mark "downloaded" while `EXTRACTING` (keep current rule).
3. **Offline reader parity:** ensure offline mode supports resume (saved position — already works), chapter jump, bookmarks list, notes list (local), and cached translations; show a clear "online operation unavailable" for server-only actions (sync notes/progress). Add e2e: download → offline → open reader → read → resume.
4. **Reading-progress offline queue:** when offline, stage progress locally; on reconnect, flush via the debounced sync (current `use-reading-sync` only fires when online — add a buffer + flush trigger).
5. Contract test for the download response shape and the new `downloaded` field.

**Acceptance:** e2e test "download → go offline → read full chapter → delete download" passes; no quota crashes; cached metadata reachable offline in a cross-origin deployment.

## FP-3. Translation (+ enhanced metadata) (~3–4 days) — *pair with BP-3*

1. Add a `TRANSLATION` contract to `lib/api/contracts.ts` pinning `POST /translate` request/response (see canonical schema in BP-3), with `tests/api/translation.contract.test.ts`. Today `/translate` is not in the verified 137-endpoint list — runtime unverified.
2. Wire `TRANSLATION_ENHANCED` (`use-translation-enhanced.ts`) to render `phonetic`, `part_of_speech`, `definitions[]`, `examples[]`, `root`, `alternatives[]` and the `audio_urls` object in the word-details panel — currently the code path exists but is gated/partially rendered.
3. Add a **target-language preference** (auto = app language, or explicit override) and persist it; pass `source_language` when known (else let backend auto-detect).
4. Keep the IndexedDB 7-day/1,000-entry translation cache, but add:
   - cache key = `{text}|{target}|{has_context}` so paragraph-context lookups don't poison word lookups;
   - a **word-only cache** (no context) that is shared by the word-details panel and selection translation.
5. UX: add "Translate this paragraph" quick action in the reader toolbar (distinct from selection), showing a bottom sheet with the paragraph's translation — reuses the translation panel.
6. AbortController cleanup and race-guard for rapid word taps (mostly exists — verify with the word panel in FP-4).

**Acceptance:** contract test passes; e2e translates a selected Arabic sentence and a tapped word; enhanced metadata renders; cache hit doesn't re-fetch.

## FP-4. Word-details panel (tap-a-word screen) (~3–4 days) — *pair with BP-3/BP-5*

The screen that appears when tapping a word already exists (`word-details-panel`, `word-details-sheet`, `word-details-content`) — its job in this phase is to **become fully live and consistent**.

1. Consistent trigger: **tap on mobile, single-click on desktop** (long-press only as fallback for text-selection conflicts) → always opens the same lookup with the selected word and its sentence context.
2. Panel content contract:
   - Word, phonetic, part-of-speech, definitions with context, example sentence + its translation, root word, alternatives, difficulty.
   - **Audio button** → plays `audio_urls.slow` (or `british`/`american`) via an audio engine (FP-5). Show disabled/hidden if no audio.
   - **Save to vocabulary** button → `POST /vocabulary` (existing) + link to the Review session.
3. Empty/error/loading states for every field; cancellation of in-flight lookups when the word changes (AbortController).
4. RTL/LTR: render phonetic (Latin) LTR inside the RTL panel (wrap in `dir="ltr"` spans), ensure audio button side matches reading direction.
5. e2e: tap a word → panel opens → definition+audio+save all functional.

**Acceptance:** word panel populated from a real `/translate` (enhanced) response; audio plays; save-to-vocabulary works; no stale data between rapid taps.

## FP-5. Pronunciation audio engine (~2–3 days) — *pair with BP-3*

1. Add a small **`use-audio-playback`** hook wrapping `HTMLAudioElement`:
   - queue + cancel, `playing`/`error` states, preload policy (load word audio only when tapped), fallback to `speechSynthesis` when `audio_urls` is absent (keep `use-audio-pronunciation` for that).
2. Use it in: word-details panel, translation panel, and vocabulary review (`review-session`) "pronounce" buttons.
3. Respect reduced-motion / autoplay policy (only play on explicit tap; handle `NotAllowedError`).
4. Contract test asserting `audio_urls` shape mapping; e2e that mocks the audio URL and asserts the play call.

**Acceptance:** tapping audio plays network audio when present and falls back to TTS otherwise; no silent failures.

## FP-6. Highlights & reading-progress contract flip (~2–3 days, after BP-4) — *pair with BP-4*

1. Once backend ships anchors + note update: enable the `HIGHLIGHTS` flag, stop writing anchors only locally (`use-reader.ts:24-32`), remove `mergeLocalAnchors` and the "local-only" note-recolour path, push anchor on every note create.
2. Enable `READING_PROGRESS_SYNC` flag; delete the local-first/`READING_PROGRESS_SYNC` gating in `use-reading-sync` and the library progress-bar best-effort branch.
3. Add contract tests for note-anchor create and `PATCH /books/{id}/notes/{id}` (recolour); flip flags only when green.

**Acceptance:** two separate devices show the same highlights and reading position for the same book.

## FP-7. Auth contract completion (~2–4 days) — *pair with BP-5*

1. **Magic link:** keep the button **hidden by default** (new default-OFF flag) until backend ships `/auth/magic-link` paths; when live, enable flag + add `tests/api/auth-magic-link.contract.test.ts`.
2. **2FA status:** add contract test for `GET /users/me/2fa/status`; when live, remove the error-swallow fallback in `two-factor-modal.tsx`/`account.ts`.
3. **Cookie refresh mode:** when backend ships httpOnly cookie refresh, implement `withCredentials` on login/register/refresh/logout paths and stop mirroring refresh tokens to sessionStorage (contract `AUTH_REFRESH_COOKIE`, currently `blocked`).
4. Dead controls cleanup (independent, can ship now):
   - Google button when `NEXT_PUBLIC_GOOGLE_CLIENT_ID` is unset → render a notice instead of a clickable-toast button.
   - Conversation share: add clipboard/copy fallback when `navigator.share` unavailable.
   - Account-deletion password field: either send it (backend advisory) or remove the field.
   - Remove vestigial `onCredential` callback in `use-google-signin.ts`.

**Acceptance:** auth e2e passes in staging for magic-link + 2FA-status; no dead controls remain.

## FP-8. Feature-flag hygiene (~1–2 days, frontend-only)

1. Change `lib/feature-flags.ts` from `!== 'false'` (default-ON trap) to **explicit enable** (`=== 'true'`), with a documented default table. This prevents `HIGHLIGHTS`/`READING_PROGRESS_SYNC` silently turning on when env vars are omitted.
2. Move the three settings flags (`FEATURE_FAV_CATEGORIES`, `FEATURE_PRIVACY_SETTINGS`, `FEATURE_READING_HISTORY`) into `feature-flags.ts` + `.env.example` with defaults ON so those settings are visible; dedupe flag-parse semantics in `settings-screen.tsx`.
3. Decide gamification: either mount the orphaned challenges/gamification screens behind the flag or remove them from the bundle.

**Acceptance:** `tests/unit/feature-flags.test.ts` updated; toggling each feature flag in `.env.local` changes behavior predictably.

## FP-9. Security + i18n + perf polish (~3–4 days, frontend-only, can parallelize)

1. **JSON-LD escaping (P0):** escape `<`, `>`, `&`, `"` in `app/book/[id]/page.tsx:59-76` string fields (book title/author/description) before `JSON.stringify`, reuse for `generateMetadata`.
2. **Language cold-start:** align `public/init-language.js` precedence with `lib/stores/language-store.ts` (cookie → localStorage → navigator → ar), eliminating first-paint mismatch.
3. **Perf/bytes:** per-locale font `preload` gating (`preload: false` for non-active script families), single-locale (non-English-duplicated) i18n seed strategy or lazy-load secondary locale, trim unused locale keys, and route the large `public/books|covers/*.png` demos through `next/image` or convert to webp.
4. **SEO:** localize book-page title/description template by locale (currently hardcoded Arabic for all locales).
5. RTL edges: fix physical-position spots (e.g., `install-banner.tsx` `sm:right-4` → logical).

**Acceptance:** axe e2e green; Lighthouse budgets green on mobile; no first-paint language flash in a navigation test.

## FP-10. Chat & billing integration completion (~2–3 days) — *pair with BP-7*

1. `AI_BOOK_CONTEXT`: add contract test for the `system_prompt`/`book` fields; keep flag semantics explicit; extend to `books[]` when backend confirms.
2. Message edit/delete + reactions: remove optimistic-swallow + local-only paths once backend endpoints are verified in staging; add contract tests.
3. Billing paid tiers: keep hosted-checkout-only (`startCheckout`), add a staged fallback notice when `/billing/checkout` returns a non-202; do **not** fall back to `/billing/select` for paid tiers (correct behavior per code comment).

**Acceptance:** chat e2e with edit/delete/reaction passes against staging; billing checkout redirect works end-to-end.

---

# Part 2 — Backend Work Packages

> Scope note: the backend repository is not in this workspace. Everything here is **derived from the frontend's documented contracts** (`docs/handoff/openapi.json`, `lib/api/contracts.ts`) — these are the endpoints/schemas the frontend already calls and expects. Treat this as the backend's linking-phase backlog. Server authorization for all of these must be enforced backend-side (the frontend's gating is cosmetic).

## BP-0. Contract-verification backend (do first)

1. Stand up a staging environment reachable at `STAGING_URL` with `api/v1` prefix and the seeded test user (email/password set as e2e secrets).
2. Ensure CORS allows the frontend origin with credentials support for `POST /auth/refresh` (cookie mode).
3. Run `pnpm test:e2e:contracts:staging` against it and push all 137+ documented endpoints to `verified` in `tests/e2e/CONTRACT_MATRIX.md`. Anything that does not come back contract-correct is a backend bug — fix it first.
4. Provide a stable rate-limit + unified error-code envelope (frontend already maps D10 error codes in `client.ts:285-332`): `VALIDATION_ERROR`, `CONFLICT`, `NOT_FOUND`, `TOKEN_EXPIRED`, `TOKEN_INVALID`, `VERIFICATION_REQUIRED`, `PERMISSION_DENIED`, `RATE_LIMITED`, `SESSION_EXPIRED`, `EXTRACTING`.

## BP-1. Book scanning/extraction → reader-content contract *(the "reader types it correctly" fix)*

The reader will render `GET /books/{id}/content` per the canonical shape in FP-1. Backend must:

1. **Expose the extraction lifecycle** on both `GET /books/{id}` and `GET /books/{id}/content`:
   - `status: "QUEUED" | "EXTRACTING" | "READY" | "FAILED"` + `progress_percent` + `eta_seconds` while extracting, and `failure_reason` on FAILED.
2. **Guarantee content integrity** from the scanner pipeline — this is the core quality bar:
   - Paragraph = one logical block of text with a stable `index`, a valid `page`, and byte-clean UTF-8 (Arabic/Urdu/Bengali/CJK-safe, Tashkeel preserved, no mojibake, no embedded control chars).
   - `chapters[]` with `{id, title, start_index, paragraph_count}`; `start_index` values strictly define non-overlapping ranges that exactly cover `0..total_paragraphs-1` (no gaps, no overlaps).
   - `page` per paragraph: integer, ≥1, non-decreasing, `max(page) ≤ book.pages` where `book.pages` comes from `GET /books/{id}`; if the scanner cannot produce page numbers, set `"paging": "scroll"` on the book and return *no* `page` field (explicit) rather than wrong numbers.
   - Line-join: merge scanned hard-wrapped lines into paragraphs (do not ship scanner line-breaks as paragraphs).
   - Post-QC: run a checksum/validation step in extraction that rejects books whose paragraph text fails a readability/script-ratio check (e.g., Arabic book with <70% Arabic script → flag for human review/OCR re-run).
3. **Stable IDs:** content reads must not renumber paragraphs between polls (index is the reader's anchor source for bookmarks, notes, highlights, position).
4. **Backward-compat:** for one release, accept requests and respond in the canonical shape while also tolerating the legacy `paragraphs: string[]` read (frontend drops it in FP-1 anyway).
5. Range reads for very large books: implement `GET /books/{id}/content?from={index}&to={index}` returning the same envelope scoped to the slice (used by FP-1.5 only if heavy books appear).
6. `GET /books/{id}/download` must return an entity you can resume (Content-Length + Accept-Ranges) or a signed URL with lifetime, and must 404/409 before the content is READY.

## BP-2. Offline reading support

Frontend expects (from `lib/api/library.ts` + downloads manager FP-2):

1. Add to `GET /users/me/saved-books` and `GET /users/me/recently-viewed` responses:
   ```jsonc
   { id, …, "downloaded": false, "file_size_mb": 4.2, "content_format": "pdf" }
   ```
2. Make the Downloads tab reliable — the frontend derives "downloaded" from IndexedDB today as a workaround; the API field lets it stay in sync across devices/restores. Provide a **download receipt** endpoint set (optional but recommended):
   - `GET /users/me/downloads` (list + sizes) and `POST /users/me/downloads/{bookId}` / `DELETE /users/me/downloads/{bookId}` so the server knows which devices have which books offline (also enables legitimate-license checks).
3. Tolerant download/file-serving with quota headers (`X-Length`, `Accept-Ranges`), correct `Content-Type` per `content_format`, and stable ETag for caching.
4. Never serve content while `EXTRACTING`; return `409`/`202` accordingly so the frontend's "refuse to mark downloaded while EXTRACTING" rule matches a server contract.

## BP-3. Translation + pronunciation audio

Canonical `/translate` contract (frontend already sends exactly this — `lib/api/reader.ts:205-235`):

```jsonc
POST /translate
Body: { text, target_language, source_language?, context?: { sentence?, paragraph?, book_title?, book_author? } }
200:
{ "translated_text": "…",
  "source_language": "ar", "target_language": "en",
  "phonetic": "…", "part_of_speech": "noun",
  "definitions": [ { "meaning": "…", "context": "…", "examples": ["…"] } ],
  "examples": [ { "sentence": "…", "translation": "…" } ],
  "alternatives": [ { "part_of_speech": "verb", "meaning": "…" } ],
  "root": "…", "difficulty": 5,
  "audio_urls": { "american": "https://…/a.mp3", "british": "…", "slow": "…" } }
```

Backend:
1. Return the **enhanced** object whenever `TRANSLATION_ENHANCED` is requested (flag `with_metadata: true` in body if you prefer an opt-in — make it explicit in the contract).
2. **Pronunciation audio (required):** generate/host TTS `audio_urls` for the word (and ideally sentence) — one of `american`/`british`/`slow` is required for the frontend's audio engine; serve over HTTPS with CORS headers, and support `Range` so scrubbing/looping is smooth.
3. Provide context-aware disambiguation: same word returns different senses when `context.sentence` differs; cache aggressively server-side (translations are highly cacheable).
4. Auto source-language detection when `source_language` is absent (Arabic/Urdu/Bengali/English/CJK/hi).
5. Rate-limit `/translate` per user per minute and return the D10 `RATE_LIMITED` code so the frontend shows the typed error (already handled).

## BP-4. Highlights & reading-progress (unblock two reader flags)

1. **Note anchors (`HIGHLIGHTS` contract):** extend `NoteCreate`/`NoteOut` to include
   `anchor: { paragraph_index, start_offset, end_offset }` (`end_offset > start_offset`), and round-trip it on `GET /books/{id}/notes`.
2. **Note update endpoint (required for recolour):** add `PATCH /books/{id}/notes/{id}` (body: `{ color?, note? }`) — currently missing, which is why recolour is local-only.
3. **Reading progress (`READING_PROGRESS_SYNC` contract):**
   - `GET /users/me/reading-progress` → `{ records: [ { book_id, page, total_pages?, percent?, updated_at } ] }` (or bare array — pick one, document it).
   - `GET /users/me/reading-progress/{bookId}` → record or **404** ("no saved position" is valid, not an error).
   - `PUT /users/me/reading-progress/{bookId}` upsert with `updated_at`; accept `last_written_at` (client clock) and resolve server-side by timestamp (frontend breaks ties with server-wins).
4. Multi-device determinism: progress writes must be idempotent by `book_id`, last-write-wins on `last_written_at`, and reads must be consistent (no partial record).

## BP-5. Remaining auth contracts

1. **Magic link (frontend calls these today):**
   - `POST /auth/magic-link` body `{ email }` → always `200 { sent: true }` (no account enumeration).
   - `POST /auth/magic-link/verify` body `{ token }` → full `TokenOut`; single-use token, short TTL, and the email link the backend generates must direct the user to `https://<frontend>/auth?magic_token=…`.
2. **2FA status:** `GET /users/me/2fa/status` → `{ enabled: boolean, methods?: string[] }` (frontend treats absence as setup view only until this ships).
3. **Cookie refresh mode:** `POST /auth/refresh` accepting the httpOnly `SameSite=strict` cookie scoped to `/auth/refresh` (empty body, credentials), issuing a rotated access token and *not* echoing a refresh token in JSON; `POST /auth/logout` must clear the cookie. Cross-origin cookie deployment requires `SameSite=None; Secure` + CORS credentials — decide the cookie attributes in the contract and document them.
4. `POST /auth/link-email`, `/auth/export-data`, email-change endpoints already present — verify they behave per frontend expectations in staging (export returns a download).

## BP-6. Search-filters contract fix

1. Decide **multi-value filters**: either (a) accept comma-joined `category_id`/`language` in `/books/search`, or (b) add `category_ids[]`/`languages[]` params. The frontend currently sends comma-joined single params (`use-search.ts:16-31`) — pick option (a) for zero frontend change, or option (b) and the frontend updates its serializer. Then document in `API_CONTRACT.md`.
2. Add `GET /books/suggestions?q=` (or keep live trending-derived suggestions in frontend — document which is canonical) so search suggestions are stable.

## BP-7. Chat (AI) + billing completion

1. **`AI_BOOK_CONTEXT`:** extend `ChatSendIn` with optional `system_prompt` and `book` (later `books[]`); document that non-declared fields are tolerated. Confirm streaming response events (`chunk` / `conversation_done` / `error` and `[DONE]`) match `lib/chat/stream-parser.ts` and add the event schema to the OpenAPI spec.
2. **Message ops (D17):** ship `PATCH /chat/messages/{id}` (edit body), `DELETE /chat/messages/{id}`, and `POST/DELETE /chat/messages/{id}/react` with defined reaction semantics; the frontend already calls all three.
3. **Conversations:** confirm `GET/POST /chat/conversations`, `PATCH /chat/conversations/{id}/rename`, `POST …/pin|archive`, `DELETE /chat/conversations/{id}` and `POST /chat/images/upload` (multipart, 10 MB cap) as first-class endpoints.
4. **Billing (D18):** implement `POST /billing/checkout` (Stripe session) and `GET /billing/history` (invoices) so paid-tier upgrades and invoice history work; keep `POST /billing/select` free-tier/downgrade only.

## BP-8. Cross-cutting backend standards

1. **Pagination envelope:** pick one — `{ items, total, has_next }` or `{ records, total }` — and standardize across admin/chat/history endpoints; the frontend maps both today out of necessity.
2. **Errors:** enforce the D10 unified code envelope everywhere (`detail.code`), including 429 + `Retry-After`.
3. **Admin/enforcement:** all `/admin/*`, `/chat/*`, `/users/me/2fa/*`, `/billing/*` and `/library/*` must be role/tenant-authorized server-side (frontend UI gating is cosmetic by design). Add an authorization abuse/readiness e2e (already have `tests/e2e/authz.spec.ts` — keep it green against staged role matrix).
4. **Timezone/timestamps:** emit UTC ISO-8601 with `Z`; the frontend formats per locale.

---

# Part 3 — Reader Feature Completion Matrix

| Reader feature | Frontend status (audit) | Backend required | Action this phase |
|---|---|---|---|
| Book content loading (scanning → render) | ✅ wired, ⚠️ schema unverified | BP-1 canonical content schema + EXTRACTING progress + quality guarantees | FP-1 (single canonical shape, integrity guards) |
| Chapters / TOC / paragraph paging | ✅ | BP-1 chapter integrity rules | FP-1 |
| EXTRACTING progress UX | ✅ basic poll | BP-1 progress/ETA fields | FP-1.4 live progress bar |
| **Offline reading / downloads** | ✅ IndexedDB + offline.html, 🔴 SW cache bug | BP-2 downloaded field + receipts + resumable download | FP-2 (cache fix P0, downloads manager, offline e2e) |
| Reading resume / progress (local) | ✅ | — | — |
| Reading-progress sync (cross-device) | 🟡 flag off | BP-4.3 | FP-6 (flag flip) |
| Bookmarks | ✅ (runtime ⚠️) | verify shape | contract test |
| Notes / highlights create/delete | ✅ | BP-4.1 (anchors) | FP-6 |
| Highlight anchors (cross-device) | 🟡 local-only | BP-4.1 | FP-6 |
| Note recolour | 🟡 local-only | BP-4.2 PATCH note | FP-6 |
| Text selection (LTR+RTL) | ✅ | — | — |
| **Translation** | ✅ wired, ⚠️ unverified | BP-3 canonical `/translate` | FP-3 (contract, enhanced metadata, context-aware cache) |
| **Word-details panel (tap-a-word)** | 🟡 partial render | BP-3 enhanced response | FP-4 (full live panel + save-to-vocab) |
| **Pronunciation audio** | 🟡 TTS-only | BP-3.2 audio_urls (TTS hosting) | FP-5 (audio engine + fallback) |
| Vocabulary / SRS review | ✅ | verify review semantics server-authoritative | FP-4.3 + contract test |
| Font size / themes / brightness | ✅ | — | — |
| RTL/LTR + multilingual | ✅ | — | FP-9.5 RTL edge polish |
| Loading/error/empty states | ✅ | — | FP-0 verify |

---

# Part 4 — Execution Order (integration sprints)

Dependencies: backend contracts gate frontend flag flips, so the two tracks run in parallel with tight review.

**Sprint 1 — "Prove it" (week 1)**
- FP-0 baseline verification (all gates + contracts matrix).
- BP-0 staging + CORS + seeded user; all existing endpoints verified.

**Sprint 2 — "Reader spine" (weeks 2–3)**
- Backend: BP-1 (content schema + quality gates), BP-4 (anchors + progress + note PATCH).
- Frontend: FP-1 (canonical content + integrity guards), FP-6 (flag flips after BP-4 green).
- Gate: e2e reader + highlights + progress-sync pass; FP-1.3 render QA for Arabic + Urdu.

**Sprint 3 — "Learning features" (weeks 3–4)**
- Backend: BP-3 (translate + audio_urls), BP-5 (magic link + 2FA status).
- Frontend: FP-3 (translation), FP-4 (word panel), FP-5 (audio engine), FP-7 (auth flips + dead controls).
- Gate: translation/word/audio/vocab e2e pass; auth e2e pass.

**Sprint 4 — "Offline & resilience" (weeks 4–5)**
- Backend: BP-2 (downloaded + receipts), BP-6 (filters).
- Frontend: FP-2 (SW cache fix + downloads manager + offline e2e), FP-8 (flag hygiene), FP-9 (security/i18n/perf).
- Gate: offline e2e suite green; feature-flags tests green; Lighthouse mobile budget green.

**Sprint 5 — "Chat, billing & hardening" (weeks 5–6)**
- Backend: BP-7 (chat ops + conversation + billing D18), BP-8 (standards).
- Frontend: FP-10 (chat/billing), plus final cross-cutting: a11y e2e, authz e2e, security re-scan, `pnpm audit`.

**Definition of done (per integration)**
1. OpenAPI/contract updated and documented (backend).
2. Frontend contract test added (`tests/api/*.contract.test.ts`) and green.
3. Feature flag flipped and the corresponding local fallback removed.
4. e2e covering the happy path + one offline/error path green against staging.
5. No regressions: `lint`, `tsc --noEmit`, coverage-gated vitest, `pnpm audit` all pass.
6. CONTRACT_MATRIX.md regenerated with the new endpoints `verified`.

**Target outcome:** all 7 pending/blocked contracts resolved, cross-origin SW cache fixed, reader renders scanned books correctly with full offline + translation + word-details + audio, and the frontend reaches the "Production Ready" state described in the audit ($300k+ value band).