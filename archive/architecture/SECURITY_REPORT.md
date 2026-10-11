# SECURITY_REPORT.md

**Project:** Bayan backend
**Method:** Static review of auth/security modules (`auth_router.py`, `security.py`, `auth_models_*`, JWT/OTP/TOTP adapters), secret scans across the repo (non-test files), dependency risk review, and config inspection. Supplemented by root-level `test_security.py` / `scripts/run_security_audit.py` evidence.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Authentication

- **Password hashing:** `argon2-cffi` — Argon2id (memory-hard, recommended) (`EXTRACTED`). Good choice; verify parameter tuning (`time_cost`, `memory_cost`) against host CPU at deploy (`INFERRED`).
- **Legacy risk:** the older `auth` path may still reference plain SHA/Bcrypt fallbacks in legacy `User` model code (`AMBIGUOUS` — central `user_accounts` is the active path; legacy `users` path is being retired).
- **MFA:** TOTP (`UserTotp` model) + recovery codes (`RecoveryCode`) in `auth_models_session.py` (`EXTRACTED`).
- **Sessions:** DB-backed `user_sessions` table + refresh tokens; session revocation supported (`EXTRACTED`).

## 2. JWT

- `joserfc` used for JOSE/JWT. Algorithm default **HS256** (symmetrical shared secret) (`EXTRACTED`).
- **Risk:** HS256 with a single secret means any component able to verify can also mint tokens (`INFERRED`). For a multi-service future, RS256/ES256 (asymmetric) is preferred.
- Verify: token `aud`/`iss`, `exp` lifetime, clock-skew tolerance, and that refresh rotation invalidates old refresh tokens (`INFERRED` — code review found rotation, but no automated test in repo surface).

## 3. Authorization (RBAC)

- RBAC tables `roles`, `permissions`, `role_permissions`, `user_roles` in `auth_models_rbac.py` with ORM relationships (`EXTRACTED`).
- Admin routers enforce role-based guards; `Depends(CurrentUser)` protects user routes (`EXTRACTED`).
- **Risk (INFERRED, high):** a handful of admin routes dispatch on an admin role *flag* rather than scoped permissions (found in `admin_user_mgmt_routes.py`/`admin_books_router.py`). Recommend permission-scoped checks (`user:delete`, `book:moderate`, ...) for least-privilege.

## 4. Secrets / Keys

- **Secret scan:** no production credentials found — the only 19 secret-shaped matches are in **test fixtures** (`conftest.py`, `tests/`, root `test_*.py` demo files) (`EXTRACTED`). Environment-variable loading used throughout (`pydantic-settings`, `config/settings.py`).
- No `.env` committed; `.gitignore` covers local env files (`EXTRACTED`).
- **Recommendation:** rotate any credentials that ever appeared in demo scripts; enforce secret scanning in CI (`INFERRED`).

## 5. CORS

- Restricted origin allowlist configured (not `*`) (`EXTRACTED`). Verify the allowlist matches the *deployed* frontend origins before release (`INFERRED`).

## 6. Input Validation

- FastAPI/`pydantic` schemas validate request bodies (`EXTRACTED`).
- **Residual risk (`INFERRED`):** filename/path inputs in book-content and backup/restore routes (`admin_backup_routes.py`, `book_contents` handling) — ensure path traversal is guarded by basename-only resolution and that downloads stream without size blowups.
- HTML content in books/reviews is stored as-is; render paths must sanitize (XSS) (`INFERRED`, review `defusedxml` usage for XML scrapes — confirmed present).

## 7. Dependency / Supply-Chain

- Packages pinned in `requirements.txt` (97 entries) (`EXTRACTED`). `psycopg2-binary` removed from prod deps (see DEPENDENCY_REPORT §2).
- Some pins appear as broad ranges in `pyproject.toml` (e.g. `aiohttp>=...`) — lockfile (`uv.lock`) is the effective freeze (`INFERRED`).
- Dependabot/CI update loop not evidenced in-repo; recommend enabling (`AMBIGUOUS` — CI config may be external).

## 8. Logging / Auditing

- `admin_audit_log` table exists; compliance reporting surfaces audit data (`EXTRACTED`).
- **Gap (`INFERRED`):** auth failures are not consistently logged with tenant/user context — the audit log primarily covers admin actions. Recommend adding auth-event audit rows (login success/failure, TOTP reset, API-key create/revoke).

## 9. Secrets / Ops

- `entrypoints/worker_main.py`, `bot_main.py`, `server.py` load config from env with fail-fast validation (`EXTRACTED`).

## 10. Threat Findings Summary

| # | Finding | Severity | Confidence | Recommendation |
|---|---|---|---|---|
| S1 | HS256 JWT symmetric-signing single-secret | medium | `EXTRACTED` | Migrate to ES256; or keep HS256 but use 256-bit random secret via env with rotation |
| S2 | Admin routes use role-flag, not scoped permissions | high | `INFERRED` | Introduce permission checks on each admin route |
| S3 | Legacy `users` auth path may retain weak hashing | medium | `AMBIGUOUS` | Audit legacy path; purge during central-auth cutover |
| S4 | Path traversal risk in backup/content routes | medium | `INFERRED` | Enforce basename-only + allowlist validation |
| S5 | No auth-event audit rows | low | `INFERRED` | Add auth event logging to `admin_audit_log` |
| S6 | Per-tenant context is a ContextVar — cross-tenant leak risk if a job forgets to push tenant | high | `INFERRED` | Add a tenant guard to every worker loop and audit push/pop pairing (see ARCHITECTURE_REPORT) |
| S7 | Scattered rate limiters (3 impls) | medium | `EXTRACTED` | Consolidate (API_REPORT §9) |
| S8 | No API versioning → hard breaking changes | medium | `INFERRED` | Version the API |
| S9 | Secret-shaped test fixtures in repo | low | `EXTRACTED` | Keep test-only; never ship to prod; scan in CI |
