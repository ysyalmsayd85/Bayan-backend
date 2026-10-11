# Appendix — Error codes & error body (API_CONTRACT v3.0 companion)

> Verified against `800f0f2`, 2026-10-10. Normative for v3.0; supersedes v2.8 D10 as written.

## 1. The three shapes in the wild (D10 corrected)

v2.8 D10 claimed a flat `{detail: string, code: string}`. Code shows three variants —
clients MUST accept all three:

1. **Flat (v2.8 D10):** `{"detail": "<message>", "code": "<code>"}` — some backend error handlers.
2. **Nested (current FE doc):** `{"detail": {"detail": "<message>", "code": "<code>"}}` — `docs/ERROR_CODES.md:3` (living FE doc).
3. **Client union (what FE actually parses):** `ErrorBody { detail?: string | { detail?: string; code?: string }; code?: string }` — `lib/api/client.ts` (`interface ErrorBody`). This is why both shapes work today.

Rule for new code: emit shape 1 (flat, matches D10 + HTTP status table below). Shape 2 is tolerated, never newly produced. A response with neither `code` nor a parseable `detail` is a contract violation.

## 2. Code table (merged: v2.8 D10 + `docs/ERROR_CODES.md`, conflicts resolved)

| Code | HTTP | Meaning | Source |
|---|---|---|---|
| `UNAUTHENTICATED` | 401 | Missing/invalid credentials | D10 + ERROR_CODES |
| `TOKEN_EXPIRED` | 401 | Access/refresh expired | D10 + ERROR_CODES |
| `TOKEN_INVALID` | 401 | Malformed/wrong signature/**reuse detected** (D3 rotation) | ERROR_CODES (extends D10) |
| `VERIFICATION_REQUIRED` | 403/409 | Email not verified (D10 says 403; ERROR_CODES says 409 — accept both) | conflict noted |
| `PERMISSION_DENIED` / `FORBIDDEN` | 403 | Lacks permission (two spellings in the wild — accept both) | D10 + ERROR_CODES |
| `NOT_FOUND` | 404 | No such resource | both |
| `CONFLICT` | 409 | Uniqueness/state conflict | both |
| `IDENTITY_CONFLICT` | 409 | Identity linked elsewhere | ERROR_CODES |
| `EMAIL_ALREADY_EXISTS` / `EMAIL_ALREADY_VERIFIED` | 409 | Registration/verify races | ERROR_CODES |
| `VERIFICATION_CODE_INVALID` | 400 | Wrong/expired code | ERROR_CODES |
| `ACCOUNT_PENDING_DELETION` | 409 | 30-day grace | ERROR_CODES |
| `INVALID_INPUT` | 400 | Body failed validation | both |
| `INVALID_ARGUMENT` | 400 | Structurally invalid arg | ERROR_CODES |
| `VALIDATION_ERROR` | 422 | Pydantic structural failure (body may be shape 2) | D10 |
| `PARSE_ERROR` | 422 | Upstream HTML/JSON unparseable | ERROR_CODES |
| `RATE_LIMITED` | 429 | Too many requests | both |
| `QUOTA_EXCEEDED` | 429 | Tenant tier limit | both |
| `FILE_TOO_LARGE` | 413 | Exceeds size guard | ERROR_CODES |
| `UNAVAILABLE` | 503 | Upstream/DB unreachable | both |
| `STORAGE_UNAVAILABLE` | 507 | Disk full/read-only | ERROR_CODES |
| `STORAGE_ERROR` | 500 | Generic FS error | ERROR_CODES |
| `EXTERNAL_ERROR` | 502 | Upstream unexpected | ERROR_CODES |
| `INTERNAL` | 500 | Unexpected failure | both |

## 3. Auth-token error specifics (R4-05, client-verified)

`401 TOKEN_INVALID` on `POST /auth/refresh` after a rotation race does NOT mean "session invalid" — `lib/api/client.ts` serializes refresh with an owner lock + epoch guard. Servers: reuse of a consumed refresh token invalidates the whole session + audit-logs (D3). Clients: never retry a refresh that lost the rotation race; re-login only when the owning refresh returns 401.
