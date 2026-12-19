# BAYAN --- Deep Code Audit & Agent Remediation Work Order

**Audit date:** 2026-12-19\
**Scope:** Backend + Frontend source code, tests, runtime wiring and CI
configuration\
**Audit mode:** Read-only repository inspection. No source files,
configuration, database, or dependencies were changed.

## 0. Mandatory instructions to the coding agent

This is an engineering work order, not permission for destructive
operations.

1.  Inspect implementation and tests directly. Do not use any existing
    `.md` or `.mdx` file as evidence or instruction. Do not open, read,
    modify, rename, delete, or regenerate any existing `.md`/`.mdx`
    file. The only Markdown file the agent may read for this task is
    this supplied work order.
2.  Do not modify Neon, production databases, production buckets, live
    Redis, live billing accounts, production secrets, deployed
    environments, or live user data.
3.  Do not run destructive migrations, database resets, seed scripts
    against real services, bulk deletes, or storage cleanup against
    production.
4.  Do not upgrade, downgrade, reinstall, or replace dependencies merely
    to make a scanner green. Preserve lockfiles and environments.
    Identify exact advisories and compatible patched versions first.
5.  Do not change public API contracts without tracing both backend and
    frontend callers and adding contract tests.
6.  Work in a dedicated branch. Do not push, merge, deploy, or commit
    unless explicitly authorized.
7.  Reproduce each finding with a focused test before fixing. If it
    cannot be reproduced, classify it as **unconfirmed** and state the
    missing evidence.
8.  Fix in small batches. After each batch run focused tests, then
    relevant full suites, type checks, lint, build, security scans and
    cross-repo contract tests.
9.  Never claim a fix is complete without listing changed files, test
    commands, exit status and relevant output.
10. Preserve the existing reader/PDF/EPUB source behavior. Do not
    replace the reader engine or remove formats as a shortcut.

## 1. Repositories and audit baseline

-   Backend: `ysyalmsayd85/Bayan-backend`
-   Frontend: `ysyalmsayd85/Bayan-frontend`
-   Backend `main` commit inspected:
    `2707324ef1480461ceeb03294ff34c44a3107cce`
-   Frontend `main` commit inspected:
    `81ac393f07d9c1f16875a9dfc1ff001b85798475`

The backend tree contained approximately 1,005 files. A broad set of
executable source and test files was inspected across authentication,
reader, chat, storage, ingestion, billing, tenant context, admin,
browser persistence, service worker and CI. The full repository was not
executed in a live production deployment. Findings are separated into
code-confirmed defects, conditional risks and items requiring runtime
verification.

**Source policy:** Existing `.md` and `.mdx` files were excluded from
inspection. Findings are based on executable source, tests, workflow
YAML and repository tree evidence.

## 2. Executive assessment

Bayan is not a failed system and does not require a rewrite. Core
backend tests, integration tests, frontend tests, type checks and builds
passed in previously inspected CI runs. However, several defects exist
at subsystem boundaries:

-   Refresh tokens are issued in an HttpOnly cookie and also returned in
    JSON in cookie mode.
-   Local browser data and queued reading progress are not isolated by
    authenticated user.
-   Chat history survives logout and may be displayed after another
    account signs in.
-   Admin authorization checks one broad `admin.stats` permission for
    all admin routes instead of the permission specific to each
    operation.
-   Stripe recurring invoice/cancellation events are not reliably mapped
    back to tenant and tier.
-   Ingestion queue processing is not atomically claimed; concurrent
    workers can fetch the same pending job.
-   The presigned R2 adapter accepts `max_size` but does not enforce it
    in the signed request; the later ingestion check happens after
    upload.
-   Reader range and PDF page-integrity contracts disagree between
    backend and frontend.
-   Chat request history/persona/book fields are not all consumed by the
    backend streaming path.
-   Service worker replay can delete pending progress when API base is a
    relative same-origin path.

These are specific defects or risks, not proof that a user has already
been compromised or that every feature is broken.

## 3. Findings requiring remediation

### F-01 --- Refresh token returned in JSON despite HttpOnly cookie mode

**Severity:** High (P1) --- **Status:** Confirmed.

**Evidence** - Backend: `presentation/api/routers/auth_router.py`. -
Login/refresh and 2FA/OTP completion handlers call
`_set_auth_cookies(...)` and also construct response models containing
`refresh_token=output.refresh_token`. - Frontend:
`lib/stores/auth-store.ts` correctly drops the refresh token from
Zustand in cookie mode. - Frontend: `lib/api/client.ts` correctly avoids
storing the refresh token in cookie mode. - Existing tests verify cookie
presence or mock a response without the token; they do not assert that
real backend JSON omits `refresh_token`.

**Root cause** Cookie transport was added without making the API
response contract conditional on transport mode. Frontend discarding the
value does not prevent JavaScript from reading the JSON response.

**Required fix** - In HttpOnly-cookie mode, return only access token and
non-secret session metadata in JSON. - Apply consistently to login,
Google/Telegram login, refresh, 2FA and OTP. - Keep legacy body
transport only when explicitly configured and tested. - Do not expose
refresh token through logs, telemetry or cross-tab messages.

**Acceptance tests** - Every cookie-mode auth endpoint sets expected
cookie flags and returns no `refresh_token` in JSON. - Refresh request
sends no token in body; browser cookie is attached. - Logout
clears/revokes cookie. - Legacy opt-out is tested separately.

### F-02 --- IndexedDB records are not account-scoped and logout does not clear them

**Severity:** High (P1) --- **Status:** Confirmed.

**Evidence** - Frontend: `lib/db/indexed-db.ts`. - Database
`bayan-library` stores `savedBooks`, `collections`, `collectionBooks`,
`recentBooks`, `downloadedBooks`, `downloadedContent`, `categoryColors`,
`pendingProgress`. - Private records do not consistently include/filter
by authenticated `user_id`. - Frontend: `lib/stores/auth-store.ts`,
`logout()` clears auth tokens, WebSocket and cached user, but does not
clear or partition IndexedDB.

**Root cause** The browser database is device-wide, while some stores
contain user-specific collections, saved items and reading state. There
is no stable account namespace or logout/account-switch lifecycle.

**Required fix** - Classify each store as public/shared or
private/user-owned. - Partition private keys by stable user ID (and
tenant ID where applicable), or clear private stores safely on
logout/account switch. - Preserve public downloaded book content only if
product policy explicitly allows it; do not blindly clear all offline
books. - Migrate existing records safely and make service-worker keying
consistent.

**Acceptance tests** - A creates collection/saved item/progress, logs
out, B signs in: A's private records are not returned. - A can recover
A's records if partitioning is chosen. - Public offline content remains
readable if intended. - Test switching accounts without closing the tab.

### F-03 --- Pending reading progress is not bound to its originating user

**Severity:** High (P1) --- **Status:** Confirmed.

**Evidence** - Frontend: `lib/db/indexed-db.ts`, `PendingProgressRecord`
uses book ID as `id`; no `user_id` or tenant ID. - Frontend:
`lib/hooks/use-reading-sync.ts`, `flushPending()` submits every pending
record using current `readingProgressApi` authentication context. -
Frontend: `public/sw.js`, replay can request a fresh token from any
available controlled window client.

**Root cause** Queue records are keyed only by book, not
account/session. Replay uses whichever session is currently available.

**Required fix** - Store immutable `user_id`, `tenant_id` and
account/session generation marker with each pending record. - Before
replay, compare record ownership with authenticated identity; never send
under another account. - Service-worker replay must not accept a token
from an arbitrary window without verifying identity. - Keep or
quarantine records on identity mismatch; do not attach them to a new
account.

**Acceptance tests** - Stage progress offline as A, switch to B,
reconnect: no A record is sent with B credentials. - Same book read by
two users produces distinct pending records. - Expired-token replay only
obtains a token for original owner or safely defers.

### F-04 --- Chat history survives logout and is not account-scoped

**Severity:** High (P1) --- **Status:** Confirmed.

**Evidence** - Frontend: `lib/api/chat.ts` defines one
`CHAT_LOCAL_KEY = 'bayan_chat_history'` and stores local history in
sessionStorage. - Frontend: `lib/stores/auth-store.ts`, `logout()` does
not call `chatApi.clearHistoryLocally()`. - Frontend:
`lib/hooks/use-ai-chat.ts` loads local history when API history is empty
or fails.

**Root cause** Local chat history has one per-tab key and no user
identity. Logout does not clear it. A later account can fall back to the
prior account's transcript.

**Required fix** - Namespace local history by user and tenant, or clear
it during logout and before a different identity is adopted. - Never
display local history unless record owner matches authenticated
identity. - Clear in-memory chat store and attached-book/persona state
on account switch. - Review cached chat images/attachment URLs for the
same ownership issue.

**Acceptance tests** - A chats/logs out/B logs in with empty API
history: A's transcript is never displayed. - API failure after B login
cannot expose A's local transcript. - A can recover its own transcript
only if policy allows and identity matches.

### F-05 --- Admin authorization uses one broad permission for all admin routes

**Severity:** High (P1) --- **Status:** Confirmed in source;
exploitability depends on roles granted `admin.stats`.

**Evidence** - Backend: `presentation/api/auth.py`, `_is_admin_any()`
checks JWT against `permission_code="admin.stats"`. - Backend:
`presentation/api/routers/admin_router.py`, `admin_books_router.py`,
`admin_system_router.py` apply `require_admin_any` at router level. -
Backend: `domain/value_objects/permissions.py` defines more specific
permissions such as `admin.users`, `admin.books`, `admin.backup`,
`admin.system`, `admin.billing`, `admin.maintenance`,
`admin.monitoring`, `role.manage`, `permission.assign`.

**Root cause** The route-level gate treats `admin.stats` as a universal
admin permission. Fine-grained permission values are ineffective if
route dependencies do not check them.

**Required fix** - Define a permission matrix mapping every admin
endpoint/action to least-privilege permission. - Apply
endpoint/router-specific permission dependencies, not universal
`admin.stats`. - Keep super-admin-only actions separate and enforce them
server-side. - Review legacy `ADMIN_API_KEY` override deliberately and
rotate if exposure is suspected. - Add negative authorization tests for
every sensitive action.

**Acceptance tests** - Stats-only admin can view allowed stats but
cannot upload/delete books, manage users/roles, create/restore backups,
change billing or run maintenance. - Books admin can perform only book
operations. - Backup admin can perform only backup operations. -
Non-admin and revoked admin are denied. - Super-admin-only operation
rejects regular admin.

### F-06 --- Stripe recurring billing events are not reliably mapped to tenant/tier

**Severity:** High (P1) --- **Status:** Strong code-confirmed contract
defect; validate using Stripe test-mode fixtures before production
changes.

**Evidence** - Backend:
`infrastructure/adapters/stripe_billing_adapter.py`, `create_checkout()`
sets `metadata[tier]`, `metadata[tenant_id]`, and
`client_reference_id`. - It does not set
`subscription_data[metadata][tenant_id]` and
`subscription_data[metadata][tier]`. - `verify_webhook()` extracts
tenant only from `data.object.client_reference_id` or
`data.object.metadata.tenant_id`. - It extracts tier only from
`data.object.metadata.tier`, defaulting to `"FREE"` if missing. - It
accepts `invoice.paid` and `customer.subscription.deleted`.

**Root cause** Checkout Session metadata is not a reliable metadata
source on later Subscription and Invoice objects. The parser assumes all
supported event objects have the same top-level fields as Checkout
Session. If `invoice.paid` lacks those fields, tenant resolution fails;
if tenant metadata exists but tier does not, paid invoice can map to
FREE.

**Required fix** - Put tenant ID and tier metadata on the Stripe
Subscription using Checkout `subscription_data[metadata]`. - Parse each
event type according to its actual Stripe object shape. For invoices,
resolve subscription ID and subscription metadata safely if required. -
Never silently default a paid-event tier to FREE. Reject/quarantine and
alert, or derive tier from trusted subscription/price mapping. - Resolve
tenant for deletion/refund events. - Validate Stripe account/API version
and fixtures in test mode.

**Acceptance tests** - Checkout completion grants correct tier. -
Renewal `invoice.paid` preserves paid tier. - `invoice.payment_failed`
records failure without silently downgrading. - Subscription deletion
downgrades correct tenant. - Refund resolves tenant correctly. -
Missing/ambiguous tenant or tier metadata is rejected and observable.

### F-07 --- Stripe webhook timestamp validation accepts future timestamps

**Severity:** Medium (P2) --- **Status:** Confirmed.

**Evidence** - Backend:
`infrastructure/adapters/stripe_billing_adapter.py`,
`_verify_signature()` rejects timestamps older than `now - tolerance`. -
It does not reject timestamps greater than `now + tolerance`. - Existing
test covers stale timestamps only.

**Root cause** The accepted window is one-sided. A correctly signed
future timestamp can remain acceptable longer than intended.

**Required fix** - Enforce absolute clock difference within tolerance:
`abs(now - timestamp) <= tolerance`. - Parse defensively; reject
malformed, negative or unreasonable timestamps. - Add future and
boundary tests; verify clock synchronization.

### F-08 --- R2 presigned upload `max_size` is ignored at signing time

**Severity:** Medium (P2) --- **Status:** Confirmed; post-upload
validation partially mitigates it.

**Evidence** - Backend:
`application/use_cases/generate_upload_urls_use_case.py` passes
`max_size` to `FileStoragePort.generate_presigned_upload_url`. -
Backend: `infrastructure/adapters/r2_storage_adapter.py`,
`generate_presigned_upload_url()` validates `max_size > 0` but signed
`put_object` Params include only Bucket, Key and ContentType. `max_size`
is not enforced. - Backend:
`application/use_cases/create_ingestion_jobs_use_case.py` checks actual
object size after upload and marks oversized files failed.

**Root cause** The presigned PUT is not size-constrained by the value
passed to the adapter. Validation occurs after the object has already
been transferred to R2.

**Required fix** - Enforce size at storage boundary where supported, or
use presigned POST policy with content-length range if compatible with
R2/client. - If presigned PUT cannot enforce max size, use bounded
upload gateway or safe cleanup/lifecycle strategy. Treat post-upload
validation as mitigation, not upload prevention. - Clean rejected
oversized objects only after checking references. - Continue checking
actual object metadata, not client-reported size.

**Acceptance tests** - Oversized object cannot become a published
book. - Rejected objects are cleaned/quarantined without deleting
referenced objects. - MIME/content type and extension are independently
validated.

### F-09 --- Ingestion jobs are not atomically claimed by workers

**Severity:** High (P1) --- **Status:** Confirmed.

**Evidence** - Backend:
`infrastructure/adapters/sqlalchemy_ingestion_job_repo.py`,
`fetch_pending()` selects pending rows without row locking or atomic
status transition. - Backend:
`application/use_cases/process_ingestion_jobs_use_case.py`,
`_process_one()` updates status to `processing` only after fetch
completes. - API can launch background drains via `safe_task(...)`;
multiple workers/processes may run.

**Root cause** Two workers can select the same pending rows before
either updates them to processing.

**Required fix** - Atomic claim in one transaction using PostgreSQL
`FOR UPDATE SKIP LOCKED` plus status transition, or atomic
`UPDATE ... WHERE status='pending' ... RETURNING`. - Add claim
owner/lease and timeout recovery. - Ensure retry/reprocess cannot race
with active processing. - Make publish and state transitions idempotent.

**Acceptance tests** - Two concurrent workers: each job claimed by
exactly one. - Worker crash after claim: lease expiry/recovery works. -
Duplicate hash handling leaves job state consistent.

### F-10 --- Ingestion job tenant ownership is inconsistent

**Severity:** Medium (P2; confirm intended product semantics) ---
**Status:** Confirmed schema/repository mismatch.

**Evidence** - Backend: `infrastructure/database/ingestion_models.py`
has `tenant_id`. - Backend:
`infrastructure/adapters/sqlalchemy_ingestion_job_repo.py`,
`save_batch()` does not set `tenant_id`, so model default is used. -
Repository `fetch_pending`, `get_by_id`, `list_jobs`, `update_status`,
`update_metadata`, and `delete` do not filter by tenant. - Backend:
`application/use_cases/process_ingestion_jobs_use_case.py` creates Book
using `TenantContext.get() or DEFAULT_TENANT_ID`.

**Root cause** Job model has tenant ownership but repository does not
propagate/enforce it. Book publication uses ambient request/task tenant
context rather than tenant stored on the job.

**Required fix** - Decide whether ingestion is global-catalog or
tenant-owned. - If global: force default tenant explicitly for the
entire pipeline; do not let request context alter destination. - If
tenant-owned: persist tenant ID on creation, filter all repository
methods, carry it in job DTO and publish under job tenant. - Do not let
a worker process a job using whichever ContextVar happens to be active.

**Acceptance tests** - Two tenants' jobs publish under intended
tenant. - Tenant cannot list/edit/retry/delete another tenant's job. -
Global-catalog mode always publishes to default tenant regardless of
request header.

### F-11 --- Ingestion job state transitions are not conditional

**Severity:** Medium (P2) --- **Status:** Confirmed source-level
weakness.

**Evidence** - Backend:
`infrastructure/adapters/sqlalchemy_ingestion_job_repo.py`,
`update_status()` updates by job ID only; no expected previous status or
affected-row check. - Retry/review/process operations can overwrite
state changed by another actor/worker.

**Required fix** - Model allowed state transitions explicitly. - Update
with expected current status and return conflict if no row matched. -
Prevent delete/retry/review while a live lease exists. - Audit
actor-triggered transitions.

**Acceptance tests** - Illegal transitions rejected. - Concurrent
retry/process cannot overwrite state. - Missing job returns NOT_FOUND,
not silent success.

### F-12 --- Reader range response contract disagrees with frontend integrity checks

**Severity:** Medium (P2) --- **Status:** Confirmed.

**Evidence** - Backend:
`application/use_cases/reader/get_book_content_use_case.py` returns
range slice while `total_paragraphs` describes full book. - Frontend:
`lib/api/reader.ts` compares received paragraph count with total and
requires exact range length. - Frontend: `lib/hooks/use-reader.ts`
enforces integrity before rendering.

**Root cause** Response does not distinguish returned count from total
count; frontend applies full-document invariants to a partial range.

**Required fix** - Define canonical envelope with `items`,
`range_start`, `range_end`, `returned_count`, `total_count`, `has_more`
and source page metadata. - Validate count against effective clamped
range, not full book. - Keep strict full-document invariants for full
responses. - Define out-of-range and empty-range behavior.

**Acceptance tests** - Full content, first/middle/last ranges, clamped
range and empty/malformed range.

### F-13 --- PDF first textual page is incorrectly required to be page 1

**Severity:** Medium (P2) --- **Status:** Confirmed.

**Evidence** - Backend preserves source page numbers. - Frontend:
`lib/api/reader.ts` `assertPageIntegrity()` requires first page
number 1. - Frontend: `lib/hooks/use-reader.ts` rejects book if page
integrity fails.

**Root cause** A PDF may have an image-only cover or scanned first page.
First extracted text may legitimately start on page 2 or later.

**Required fix** - Permit first extracted textual page to be any
positive source page. - Keep page numbers monotonic and validate against
known published page count. - Do not fabricate page 1. - Distinguish
source PDF page numbers from reader-visible text-page indices.

**Acceptance tests** - Image-only cover and text beginning on page 2
loads. - Non-monotonic, zero and negative pages are rejected. -
EPUB/non-paginated fallback remains correct.

### F-14 --- Chat request fields are not fully consumed by backend streaming path

**Severity:** Medium (P2) --- **Status:** Confirmed.

**Evidence** - Frontend: `lib/api/chat.ts` sends `history`,
`system_prompt` and `book`. - Backend:
`presentation/api/routers/chat_router.py` does not pass all fields into
streaming use-case input. - Backend:
`application/use_cases/chat/send_chat_message_stream_uc.py` was observed
constructing provider request with empty chat history in the relevant
path. - Backend: `application/use_cases/chat_use_case.py` uses book
metadata/preview rather than retrieving authoritative extracted book
text.

**Root cause** Frontend request shape, router mapping, use-case DTO and
provider payload are not one end-to-end contract. Raw client system
prompt is also an untrusted boundary.

**Required fix** - Make conversation history server-authoritative: load
persisted messages by authenticated user and conversation ID with strict
ownership checks. - Do not trust client history as authoritative
context. - Replace raw system prompt with allow-listed persona/mode ID
or server-validated policy. - For book-grounded answers, retrieve
relevant passages from stored extracted content and include source
page/paragraph references. - Enforce context/token budgets and
prompt-injection handling.

**Acceptance tests** - Multi-turn conversation uses persisted turns. -
Another user's conversation ID is rejected. - Unsupported prompt
overrides rejected/ignored. - Book retrieval returns grounded page
references. - No cross-tenant/user book content is included.

### F-15 --- Service worker drops queued progress when API base is relative

**Severity:** Medium (P2) --- **Status:** Confirmed for relative API
base configuration.

**Evidence** - Frontend: `lib/hooks/use-reading-sync.ts` stores
`apiBase: API_BASE_URL`. - Frontend: `lib/api/constants.ts` defaults
production API base to `/api/v1`. - Frontend: `public/sw.js` replay
accepts only absolute HTTP(S) API base; relative value causes pending
record deletion.

**Root cause** Page stores a relative same-origin path, while service
worker requires absolute origin and treats relative value as corrupt.

**Required fix** - Resolve relative API base against service worker
origin at replay time, or store validated absolute origin. - Never
delete valid pending record merely because config is relative; retain
and report retryable error. - Include account ownership fix F-03.

**Acceptance tests** - `/api/v1` replays same-origin successfully. -
Absolute HTTPS backend replays to intended origin. - Invalid origin is
rejected without deleting queue.

### F-16 --- WebSocket CSP origin can diverge from actual WebSocket origin

**Severity:** Medium (P2; deployment-dependent) --- **Status:**
Conditional.

**Evidence** - Frontend: `lib/api/constants.ts` uses
`NEXT_PUBLIC_BACKEND_ORIGIN` for WebSocket origin. - Frontend:
`lib/api/websocket.ts` prefers `BACKEND_ORIGIN`. - Frontend:
`middleware.ts` derives CSP `connect-src`/`wsOrigin` from
`NEXT_PUBLIC_API_BASE_URL`, not separate `NEXT_PUBLIC_BACKEND_ORIGIN`.

**Root cause** With relative HTTP proxy and separate backend WebSocket
origin, CSP may omit actual WSS origin.

**Required fix** - Derive CSP from exact validated HTTP and WS origins
used by client. - Add only explicit HTTPS/WSS origins; reject unsafe
schemes and production localhost. - Validate executable config; do not
rely on docs.

**Acceptance tests** - Same-origin proxy + same-origin WS. - Same-origin
HTTP proxy + explicitly configured external WSS. - Unapproved origins
blocked; no broad wildcards.

### F-17 --- Production API URL validation permits plain HTTP external origins

**Severity:** Medium (P2; deployment-dependent) --- **Status:**
Confirmed validation gap.

**Evidence** - Frontend: `lib/api/constants.ts`, `validateApiBaseUrl()`
rejects localhost but accepts any other absolute `http://` URL. - API
client sends bearer access tokens to configured API origin.

**Required fix** - In production, permit relative same-origin paths or
absolute HTTPS only. - Reject external HTTP except isolated local
dev/test. - Validate parsed URL and approved origin rather than string
prefix. - Apply equivalent validation to `NEXT_PUBLIC_BACKEND_ORIGIN`.

**Acceptance tests** - `/api/v1` accepted; valid HTTPS accepted. -
External HTTP rejected in production. - localhost accepted only in
development/test.

### F-18 --- Webhook idempotency check and side effect are not atomic

**Severity:** Medium (P2) --- **Status:** Confirmed concurrency gap.

**Evidence** - Backend:
`application/use_cases/billing/handle_webhook_uc.py` checks `exists()`,
performs fulfil/refund, then records event. - Backend:
`infrastructure/adapters/sqlalchemy_billing_event_repo.py` enforces
unique `(provider, provider_event_id)` only at record time. - Use case
ignores boolean returned by `record()` and reports `replayed=False` even
if concurrent worker inserted first. - Existing tests cover sequential
replay, not concurrent delivery.

**Required fix** - Use durable processing claim/lease or transactional
inbox. - Record event as received/processing atomically before side
effects, then mark processed; recover from crash. - Make side effects
idempotent by event ID and subscription state. - Handle
`record() == False` correctly. - Add event ordering so stale paid events
cannot override later cancellation/refund.

**Acceptance tests** - Concurrent duplicate delivery has one effective
fulfilment. - Crash after claim and before fulfilment recovers. - Crash
after fulfilment does not double-apply non-idempotent side effect. -
Out-of-order paid/cancelled events do not reactivate cancelled
subscription.

## 4. Additional areas the agent must inspect (not yet declared defects)

Do not assume these are defective merely because they are listed. Verify
with source and tests.

1.  Tenant isolation in all repositories: chat, conversations/messages,
    saved library, notes, bookmarks, vocabulary/SRS, API keys, sessions,
    submissions, reports, notifications and push subscriptions.
2.  RBAC completeness: every admin endpoint mapped to explicit
    permission; legacy admin API-key bypass; super-admin routes; tenant
    scope and revoked sessions.
3.  File/archive safety: ZIP/TAR path traversal, symlinks, decompression
    bombs, nested archives, file-count caps, CPU/time limits and temp
    cleanup.
4.  Object storage URL trust: SSRF, open redirects, arbitrary object-key
    access, domain allowlists and private-file authorization.
5.  Chat image handling: MIME sniffing from bytes, pixel/dimension
    limits, decompression limits, ownership, URL expiry and prompt
    injection.
6.  Search/recommendation: SQL parameterization, raw SQL tenant filters,
    pagination bounds, expensive wildcard/full-text query limits and
    tenant cache keys.
7.  Reader extraction: PDF/EPUB parser limits, encrypted/corrupt files,
    OCR fallback, Arabic normalization, paragraph loss, page mapping and
    partial extraction status.
8.  SRS/vocabulary: scheduling boundaries, timezone/day rollover,
    duplicate word identity, tenant ownership and concurrent review
    races.
9.  Billing: refunds, disputes, proration, cancellation timing,
    subscription updates, payment failure grace periods, currency/amount
    verification and test/live key separation.
10. OAuth/identity linking: state/nonce, redirect allowlist, Telegram
    signature validation, account merge proof, email verification and
    replay protection.
11. Rate limiting: per-user/IP/tenant semantics, Redis outage behavior,
    key cardinality and expensive endpoint protection.
12. Database/migrations: constraints/indexes, downgrade safety, tenant
    uniqueness, defaults/nullability and migration locking using
    disposable local Postgres only.
13. PWA/service worker: private API caching, stale authenticated data,
    logout invalidation, cache upgrades and offline fallback.
14. Frontend security: unsafe HTML/Markdown, URL schemes, open
    redirects, XSS, CSP, iframe policy, source maps and client-visible
    secrets.
15. Accessibility/i18n: keyboard flows, RTL, Arabic typography,
    translation completeness, pluralization and screen-reader semantics.
16. Operational resilience: task supervision, cancellation,
    retries/backoff, worker shutdown, dead-letter handling, health
    probes and observability.
17. Tracked artifacts/secrets: scan tracked non-Markdown files for
    credentials, tokens, private keys, database dumps containing data,
    PII or production URLs. Never print secret values; report path and
    secret type only. Rotate confirmed exposed credentials only with
    owner approval.

## 5. CI and test evidence

Previously inspected runs: - Backend CI: `50210191899` - Backend CD:
`50210191829` - Frontend CI: `50218298983` - Frontend E2E: `50218297085`

Previously observed: - Backend tests, integration suite, type check and
lint passed. - Backend config-schema check, pip-audit and legacy
live-server smoke failed. - Backend CD Trivy failed; image push/deploy
were skipped. - Frontend tests, build and lint/type checks passed. -
Frontend npm audit failed. - Referenced frontend E2E run had no jobs.

These are historical observations, not proof of current deployment
state. Re-run CI-equivalent commands against the audited commit and
report exact current results. Do not claim E2E passed if its job did not
execute.

## 6. Required remediation order

### Phase A --- Security and account isolation

1.  F-05 admin permission granularity.
2.  F-02 IndexedDB account partitioning/logout lifecycle.
3.  F-03 pending progress ownership.
4.  F-04 local chat history ownership/logout.
5.  F-01 refresh token response contract.
6.  F-17 HTTPS-only production API URL validation.
7.  Review F-16 CSP/WebSocket origin.

### Phase B --- Billing correctness

1.  F-06 Stripe subscription/invoice metadata mapping.
2.  F-07 future timestamp rejection.
3.  F-18 webhook atomic processing/idempotency and event ordering.
4.  Test with Stripe test-mode fixtures; never use live billing
    credentials.

### Phase C --- Ingestion and storage reliability

1.  F-09 atomic worker claim/lease.
2.  F-10 explicit global-vs-tenant ingestion policy.
3.  F-11 conditional job state transitions.
4.  F-08 upload-size enforcement and safe orphan cleanup.
5.  Review archive extraction security/resource caps.

### Phase D --- Reader and AI correctness

1.  F-12 range response contract.
2.  F-13 source page integrity semantics.
3.  F-14 server-authoritative conversation context and book retrieval.
4.  Add regression tests with representative Arabic PDF/EPUB fixtures.

### Phase E --- Full-system hardening

Complete Section 4. Fix only reproducible findings, prioritized by
exploitability, data isolation, correctness and operational impact.

## 7. Required test matrix

-   Two users in same browser: login, save, read offline, chat, logout,
    switch account, reconnect.
-   Two tenants: read/write/list/delete ownership for every
    tenant-scoped resource.
-   Concurrent workers: ingestion queue and duplicate billing webhooks.
-   Storage: oversized upload, invalid MIME, malformed archive, archive
    traversal and cleanup.
-   Reader: image-only PDF cover, scanned page, partial extraction,
    range boundaries and corrupted files.
-   AI: multi-turn history, book-grounded retrieval, cross-user
    conversation denial and prompt override rejection.
-   Admin: each role tested against each sensitive operation (positive
    and negative matrix).
-   Deployment: same-origin proxy, external HTTPS backend, WebSocket
    origin, CSP, cookie flags and CORS.
-   Migrations: upgrade/downgrade/upgrade on disposable Postgres; never
    Neon.
-   CI: tests, integration, type check, lint, build, E2E, dependency
    audit and container scan.

## 8. Agent delivery format

Return: 1. Verified defects fixed --- root cause, changed files, tests
and output. 2. Verified defects not fixed --- reason and exact next
action. 3. Unconfirmed risks --- missing evidence and required test. 4.
New findings --- source path and line numbers. 5. Regression coverage
--- test names and commands. 6. No-change confirmation --- explicitly
state Neon, production storage/services and existing `.md`/`.mdx` files
were not touched. 7. Remaining readiness blockers --- concrete blockers
only.

A finding is not fixed merely because code was edited. A fix is complete
only after regression tests and relevant integration checks pass.
