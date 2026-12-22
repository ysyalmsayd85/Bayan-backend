# Audit Fix Execution Log — 2026-12-20

## Meta
- Date (env): Sun Dec 20 2026
- Repo: /workspaces/Bayan-backend (git clean at start)
- Work order: `BAYAN_DEEP_CODE_AUDIT_AGENT_WORK_ORDER_2026-12-19.md` (read-only; not modified)
- Constraint confirmation: No Neon/production DB/storage/Redis/secrets touched. No destructive migrations. No dependency/lockfile changes. No commits/pushes. No existing `.md/.mdx` files modified.

## Timeline / Progress
- [started] Read work order and inspected codebase structure.
- [started] Confirmed frontend source not present in workspace; will produce frontend change spec/patch file.
- [in-progress] Backend fixes by phase.

## Environment
- Python: 3.14.2
- uv: not on PATH
- OS: linux

## Findings / Actions


## [2026-12-20] Progress update (logged on request)

### Confirmed actions taken (code changes)

#### F-01 (backend, partial/implemented; needs tests)
- `presentation/api/auth_schema.py`
  - Made `refresh_token` optional (`str | None = None`) in `TokenOut`, `Auth2faOut`, `VerifyOtpOut`.
  - Rationale: cookie-mode default must not expose refresh token in JSON; legacy body mode can still be supported explicitly.
- `config/settings.py`
  - Added `AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY: bool = False` (explicit legacy opt-out, default secure cookie-mode behavior).
- `presentation/api/routers/auth_router.py`
  - Added `_refresh_token_for_body()` helper (returns refresh token only when `AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY` is true).
  - Replaced direct `refresh_token=output.refresh_token` JSON responses with gated helper for Telegram/Google/login/refresh/2FA/OTP verify responses.
  - Cookies are still set via `_set_auth_cookies()` (httpOnly refresh cookie) in all success paths.

Status: implemented in backend response contract. Needs regression tests for all cookie-mode auth endpoints asserting no `refresh_token` in JSON and cookie set; and separate legacy-mode test.

#### F-05 (backend, partial/implemented; needs tests)
- `presentation/api/auth.py`
  - Refactored admin auth helpers:
    - added `_presented_admin_key()`, `_has_valid_admin_api_key()`
    - added `_jwt_has_any_permission(request, authorization, permission_codes)`
    - kept `_is_admin_any()` as backward-compat shim (admin API key OR `admin.stats`)
    - added `require_admin_permission(*permission_codes)` dependency factory for least-privilege endpoint checks
    - kept `require_admin_any()` for backward compatibility but marked as prefer specific permission.
- `presentation/api/routers/admin_router.py`
  - Removed router-wide `require_admin_any` dependency.
  - Added per-endpoint permission checks:
    - `GET /admin/stats` -> `admin.stats`
    - `GET /admin/audit-log` -> `admin.audit` or `admin.users`
    - `GET /admin/users` -> `admin.users` or `user.manage`
    - `POST /admin/users/{id}/toggle-status` -> `admin.users` or `user.manage`
    - `POST /admin/users/{id}/toggle-admin` -> `role.manage` or `admin.users` (plus existing super_admin role check inside handler)
    - `GET /admin/admin-users` -> `admin.users` or `role.manage`
    - `POST /admin/admin-users/grant` -> `role.manage` or `admin.users` (UC also enforces)
    - `POST /admin/admin-users/revoke` -> `role.manage` or `admin.users` (UC also enforces)
    - `GET/PUT /admin/requests*` -> `admin.requests` or `book.fulfill`

Status: partially fixed (core admin router). Other admin routers (`admin_books_router.py`, `admin_system_router.py` and its subrouters, rbac_router, compliance_router etc.) still need per-endpoint permission mapping (many still use broad `require_admin_any` at router-level). This is a confirmed remaining gap.

#### F-06 (backend, partial/in-progress)
- `infrastructure/adapters/stripe_billing_adapter.py`
  - `create_checkout()`: added `subscription_data[metadata][tenant_id]` and `subscription_data[metadata][tier]` so recurring subscription/invoice events can carry tenant/tier metadata.
  - Added subscription metadata lookup helpers (`_fetch_subscription`, `_extract_subscription_id`).
  - `verify_webhook()`:
    - rejects missing/invalid tenant (no silent fallback)
    - for refund/cancel events maps tier to FREE (tenant still required)
    - for non-refund/cancel events requires explicit tier metadata (no silent default to FREE); returns INVALID_INPUT when missing/invalid
    - resolves tenant/tier from subscription metadata when missing (uses Stripe subscription fetch as fallback)
    - includes `amount` fallback field

Status: partially implemented. Needs tests/fixtures for invoice.paid/invoice.payment_failed/subscription.deleted/refund with subscription metadata shapes. Need to ensure fetch path is safe (no secrets logged) and handle event ordering/idempotency (F-18). Also need to confirm no regression in existing tests.

#### F-07 (backend, implemented; needs test)
- `infrastructure/adapters/stripe_billing_adapter.py`
  - `_verify_signature()` now rejects timestamps outside tolerance on both sides using `abs(now - ts) > tolerance`.
  - malformed/old/future timestamps rejected.

Status: code fixed; add future-timestamp and boundary tests.

#### F-08/F-09/F-10/F-11/F-12/F-13/F-14/F-15/F-16/F-17/F-18
- Not implemented yet.

### Frontend (not present in workspace)
- Frontend source code (`Bayan-frontend`) is not present under `/workspaces` (only `Bayan-backend` exists).
- I cannot modify frontend code directly. I will create a frontend patch/spec file with required changes for F-02/F-03/F-04/F-12/F-13/F-15/F-16/F-17.

### Tests/commands run so far
- No pytest/ruff/mypy executed yet (tooling discovery only).
- Tooling discovered: `/usr/local/py-utils/bin/pytest`, `/usr/local/py-utils/bin/mypy`; `ruff` module/binary not found in PATH.
- Python: 3.14.2 (`python -V`).

### Errors / blockers
- `uv` not installed in PATH; AGENTS commands use `uv run ...` but environment has no uv.
- `ruff` not found on PATH / as python module.
- Frontend codebase unavailable locally; can only provide patch/spec.
- Full CI-equivalent backend tests require local Postgres+Redis services and specific env vars; not started.

### Next actions
1. Add/adjust focused backend tests for F-01, F-05, F-06, F-07.
2. Implement F-18 webhook atomic/idempotent processing.
3. Implement F-09/F-10/F-11 ingestion repo/UC fixes.
4. Implement F-08 R2 presign size constraint / mitigation.
5. Implement backend-side F-12/F-14 as applicable.
6. Produce frontend patch/spec for F-02/F-03/F-04/F-12/F-13/F-15/F-16/F-17.
7. Run focused tests and lint/type checks available.


## [2026-12-20] Update 2 (detailed test/command log)

### Commands executed (evidence)

1. `python -V`  
   - Exit: 0  
   - Output: `Python 3.14.2`

2. `uv --version`  
   - Exit: 127 (not found)
   - Output: `/bin/bash: line 1: uv: command not found`

3. Tool discovery: `which pytest ruff mypy uv pip`  
   - Found: `/usr/local/py-utils/bin/pytest`, `/usr/local/py-utils/bin/mypy`, `/home/codespace/.python/current/bin/pip`
   - Not found: `ruff`, `uv`

4. `python -m pytest --version` / `python -m ruff --version` / `python -m mypy --version`  
   - Exit: 1 for each (modules not installed in current python env)
   - Output: `No module named pytest/ruff/mypy`

5. `/usr/local/py-utils/bin/pytest --version`  
   - Exit: 0
   - Output: `pytest 9.2.0`

6. Syntax/compile check for modified backend files:
   - Command: `python -m py_compile presentation/api/auth.py presentation/api/auth_schema.py presentation/api/routers/auth_router.py presentation/api/routers/admin_router.py presentation/api/routers/admin_books_router.py presentation/api/routers/admin_backup_routes.py application/use_cases/billing/handle_webhook_uc.py infrastructure/adapters/stripe_billing_adapter.py infrastructure/adapters/r2_storage_adapter.py infrastructure/adapters/sqlalchemy_ingestion_job_repo.py application/use_cases/process_ingestion_jobs_use_case.py application/ports/repositories/ingestion_job_repo.py application/use_cases/generate_upload_urls_use_case.py config/settings.py`
   - Exit: 0
   - Output: `COMPILE_OK`

7. Attempted targeted unit tests (blocked by env):
   - Command: `/usr/local/py-utils/bin/pytest tests/unit/test_billing_webhook_uc.py -q`
   - Exit: non-zero
   - Error: `ImportError while loading conftest '/workspaces/Bayan-backend/conftest.py' ... ModuleNotFoundError: No module named 'pytest_asyncio'`

8. Attempted with `--noconftest -o addopts=`:
   - Command: `PYTHONPATH=. /usr/local/py-utils/bin/pytest --noconftest -o addopts= tests/unit/test_billing_webhook_uc.py -q`
   - Exit: 1
   - Result: `9 failed, 1 warning in 0.09s`
   - Cause: async tests cannot run without async plugin (`async def functions are not natively supported`); also pytest config warning for `asyncio_mode` when addopts overridden. This is an environment limitation, not an assertion failure.

9. Attempted schema test:
   - Command: `PYTHONPATH=. /usr/local/py-utils/bin/pytest tests/api/test_auth_schemas.py -o addopts= -q`
   - Exit: 2 (collection/import blocked by conftest pytest_asyncio missing in this environment)

10. Quick runtime smoke (blocked by missing deps in system python):
   - Command: `PYTHONPATH=. python - <<'PY' ... StripeBillingAdapter ... PY`
   - Exit: 1
   - Error: `ModuleNotFoundError: No module named 'pydantic'`

11. Lint/typecheck status:
   - `ruff`: not available in environment (cannot run `uv run ruff ...` / no binary).
   - `mypy` binary exists but full project mypy not executed due to dependency/env uncertainty and risk of noisy false setup failures; no CI-equivalent env prepared.
   - Result: **not run (blocked by missing tooling/deps in this container)**.

### Code changes made (this session)

#### F-01 Refresh token returned in JSON despite HttpOnly cookie mode (Backend: fixed in default cookie mode)
- `presentation/api/auth_schema.py`
  - `TokenOut.refresh_token`, `Auth2faOut.refresh_token`, `VerifyOtpOut.refresh_token` changed to optional (`str | None = None`).
- `config/settings.py`
  - Added `AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY` (default `False`) as explicit legacy opt-out.
- `presentation/api/routers/auth_router.py`
  - Added `_refresh_token_for_body()`; JSON responses now omit refresh token unless legacy flag enabled.
  - Refresh token is still set in httpOnly cookie via `_set_auth_cookies()` for login/google/telegram/refresh/2FA/OTP verify.

Regression coverage added: **none executed** (env blocked). Existing schema test still asserts refresh_token field can be present when constructed; API behavior tests need update/addition under proper test env.

#### F-05 Admin authorization uses one broad permission for all admin routes (Backend: partially fixed)
- `presentation/api/auth.py`
  - Added `require_admin_permission(*permission_codes)` for endpoint-specific checks.
  - Added JWT permission check helper (`_jwt_has_any_permission`) and admin-key helper.
  - Kept `require_admin_any()` as backward-compat shim (admin key or `admin.stats`).
- `presentation/api/routers/admin_router.py`
  - Removed router-wide broad admin dependency; added per-endpoint permission requirements (stats/audit/users/admin-role/requests mapped).
- `presentation/api/routers/admin_books_router.py`
  - Removed router-wide broad admin dependency; added per-endpoint permissions for upload/ingest/list/update/retry/delete.
- `presentation/api/routers/admin_backup_routes.py`
  - Added per-endpoint `admin.backup`/`admin.system` checks.
- `presentation/api/routers/admin_system_router.py`
  - Replaced broad `require_admin_any` with specific permission bundle dependency (`admin.system|admin.monitoring|admin.maintenance|admin.backup|admin.users`) as an intermediate hardening step (still broader than ideal per-action).
- `presentation/api/routers/admin_user_mgmt_routes.py`
  - Switched to specific permission dependency (`admin.users|admin.system|role.manage`) (intermediate; should be per-endpoint).
- `presentation/api/routers/rbac_router.py`
  - Switched to `require_admin_permission("role.manage","admin.users")`.

Remaining F-05 gaps (not fully fixed): per-endpoint least-privilege mapping across all admin subrouters (`admin_system_health.py`, `admin_system_ops.py`, `admin_monitoring_reports.py`, metrics/ops submodules, other admin routers), explicit super-admin-only separation where required, and negative authorization matrix tests.

#### F-06 Stripe recurring billing events not reliably mapped to tenant/tier (Backend: partially fixed)
- `infrastructure/adapters/stripe_billing_adapter.py`
  - `create_checkout()` now sets `subscription_data[metadata][tenant_id]` and `subscription_data[metadata][tier]`.
  - Added `_fetch_subscription()` and `_extract_subscription_id()` for invoice/subscription-shaped events.
  - `verify_webhook()`:
    - resolves tenant from client_reference_id/metadata/subscription metadata.
    - rejects missing/invalid tenant.
    - for refund/cancel: maps to FREE but still requires tenant.
    - for success events: requires tier metadata (no silent default to FREE); invalid/missing tier rejected.
    - for failure events (`invoice.payment_failed`/`charge.failed`): allows missing tier (records failure, no tier mutation in use case) while still requiring tenant.
    - amount fallback includes `amount`.

Remaining F-06 gaps: subscription fetch failure currently returns invalid/missing metadata error (safe but may reject recoverable events) — needs product decision/retry strategy; no Stripe fixture tests added; no out-of-order event policy beyond idempotent tier assignment.

#### F-07 Stripe webhook timestamp validation accepts future timestamps (Backend: fixed)
- `infrastructure/adapters/stripe_billing_adapter.py`
  - Uses `abs(now - ts) > tolerance` (rejects stale and future timestamps).

Test added (not executed in this env): `tests/unit/test_stripe_billing_adapter.py::test_replay_window_rejects_future_timestamp`.

#### F-08 R2 presigned upload max_size ignored at signing time (Backend: mitigated/partially fixed)
- `infrastructure/adapters/r2_storage_adapter.py`
  - Presigned PUT now includes `ContentLength` when `max_size` is provided (best-effort S3 SigV4 constraint).
- `application/use_cases/generate_upload_urls_use_case.py`
  - Passes configured max size (`max_size`) instead of client-declared `file_item.size_bytes` to signer.

Remaining F-08 gaps: presigned PUT size enforcement is not a perfect policy-enforced range like POST policy; browser/client behavior varies. Existing post-upload validation remains required. No cleanup/lifecycle change implemented.

#### F-09 Ingestion jobs not atomically claimed by workers (Backend: partially fixed)
- `application/ports/repositories/ingestion_job_repo.py`
  - Added `claim_pending()` port method (default Protocol signature).
- `infrastructure/adapters/sqlalchemy_ingestion_job_repo.py`
  - Implemented `claim_pending()` with `SELECT ... FOR UPDATE SKIP LOCKED`, marks rows `processing`, commits, returns claimed rows.
  - Added `_to_dict()` helper; `save_batch()` now stores `tenant_id`.
- `application/use_cases/process_ingestion_jobs_use_case.py`
  - `drain_pending()` uses `claim_pending()` when available (fallback to `fetch_pending()` for compatibility).

Remaining F-09 gaps: lease/owner/heartbeat/timeout recovery not implemented; archive job claiming path not audited/updated; tests for concurrent workers not run.

#### F-10 Ingestion job tenant ownership inconsistent (Backend: partially fixed)
- `infrastructure/adapters/sqlalchemy_ingestion_job_repo.py` saves `tenant_id` from job payload.
- Need to propagate tenant_id from create use case and enforce/filter by tenant in repo methods + worker publish path (not fully done).

#### F-11 Ingestion job state transitions not conditional (Backend: not fixed)
- `update_status()` still updates by id without expected previous status / affected-row guard.

#### F-12 Reader range response contract disagrees with frontend (Backend: not fixed / frontend missing)
- No backend/frontend changes made. Frontend patch/spec file created.

#### F-13 PDF first textual page incorrectly required to be page 1 (Frontend: not fixed here)
- Frontend missing; patch/spec provided.

#### F-14 Chat request fields not fully consumed by backend streaming path (Backend: not fixed)
- Confirmed by inspection: `send_chat_message_stream_uc.py` passes `history=input_dto.history or None` to prompt builder but LLM request uses `chat_history=[]` and raw prompt composition; router/use-case contract needs careful alignment.
- No safe fix applied yet (needs design decision around server-authoritative history vs client-provided history and book retrieval).

#### F-15/F-16/F-17 Frontend issues (Frontend: not fixed here)
- Frontend missing; patch/spec provided in `FRONTEND_AUDIT_FIXES_REQUIRED_2026-12-20.md`.

#### F-18 Webhook idempotency check and side effect not atomic (Backend: partially mitigated)
- `application/use_cases/billing/handle_webhook_uc.py`
  - Handles `record()` returning `False` as replayed (concurrent insert loser).
  - Kept idempotent side effects + unique-constraint ledger gate; documented remaining crash-window/reaper need.
  - Did not introduce schema changes / outbox worker.

### Files created
- `AUDIT_FIX_EXECUTION_LOG_2026-12-20.md` (this log)
- `AUDIT_TIME_LOG_2026-12-20.txt`
- `FRONTEND_AUDIT_FIXES_REQUIRED_2026-12-20.md`

### Files modified (backend)
- `presentation/api/auth_schema.py`
- `presentation/api/routers/auth_router.py`
- `config/settings.py`
- `presentation/api/auth.py`
- `presentation/api/routers/admin_router.py`
- `presentation/api/routers/admin_books_router.py`
- `presentation/api/routers/admin_backup_routes.py`
- `presentation/api/routers/admin_system_router.py`
- `presentation/api/routers/admin_user_mgmt_routes.py`
- `presentation/api/routers/rbac_router.py`
- `infrastructure/adapters/stripe_billing_adapter.py`
- `application/use_cases/billing/handle_webhook_uc.py`
- `application/ports/repositories/ingestion_job_repo.py`
- `infrastructure/adapters/sqlalchemy_ingestion_job_repo.py`
- `application/use_cases/process_ingestion_jobs_use_case.py`
- `application/use_cases/generate_upload_urls_use_case.py`
- `infrastructure/adapters/r2_storage_adapter.py`
- `tests/unit/test_stripe_billing_adapter.py` (added future-timestamp test)

### No-change confirmation
- No Neon/production databases, production buckets, live Redis, live billing accounts, production secrets, or deployed environments were touched.
- No destructive migrations, resets, seed scripts against real services, or bulk deletes were run.
- No dependency upgrades/downgrades/installs and no lockfile changes.
- No existing `.md`/`.mdx` files were modified.
- No commits/pushes/merges/deploys performed.

