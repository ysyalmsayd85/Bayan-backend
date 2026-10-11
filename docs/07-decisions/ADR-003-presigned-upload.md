# ADR-003 — Presigned-upload transport (D8 flow)

> Status: ACCEPTED · Verified `800f0f2`, 2026-10-10.

**Context.** Admin bulk-upload PUTs to storage-signed URLs; old code used raw `fetch`
(no ok-check, no retry, dead expired URLs) and risked attaching the Bayan token to a
third-party host (`lib/api/presigned-upload.ts`, `POST /admin/books/upload-urls`
`admin_books_router.py:97`).

**Decision.** URL minting (`generate_upload_urls`) stays behind admin auth; the PUT
transport never attaches Bayan credentials (would leak + break signatures); expiry
is recovered by minting a fresh URL, not retrying the dead one; fetcher is injectable
for tests. Local-backend variant uses `PUT /internal/storage/upload/{key}`, mounted
only when `STORAGE_BACKEND=local` (`app.py:199-204`).

**Consequences.** No silent "successful" failed uploads; storage errors surface with
retry path. New upload consumers must reuse this transport, not raw `fetch`.
