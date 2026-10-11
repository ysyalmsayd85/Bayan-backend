# Bayan Backend — Security Model (Tenancy & `<X-Tenant-ID>`)

> Authoritative decision record for the final multi-tenant model and the
> "who is entitled to set `X-Tenant-ID`" rule.  Codified in Phase 4 of
> `BAYAN_BACKEND_FIX_PLAN.md`; the behaviour described here is enforced by
> the code, not aspirational.
>
> Upstream findings: F1 (tenant enforcement), H-001 (header-only tenant
> selection), F10 (tenant/schema divergence), C-002 (schema allowlist).

## 1. Final tenant model

Bayan uses **two complementary isolation mechanisms**; today only the
first is active for real data.

### 1.1 Logical tenancy (active, default)

- Every tenant-scoped row carries a `tenant_id` column; repository queries
  filter by it.
- The **default tenant** (all-zeros UUID, `DEFAULT_TENANT_ID` in
  `shared/constants.py`) is *not* routed to a per-tenant schema — it resolves
  to the configured default schema `public` (`resolve_tenant_schema()` in
  `infrastructure/database/engine.py`), because all existing physical tables
  live there.
- This is the only model in production today.

### 1.2 Schema-per-tenant (opt-in hardening backstop)

- A Postgres schema per tenant (`tenant_<slug>`, see
  `infrastructure/database/tenant_schema.py`) can be layered **on top** of the
  logical `tenant_id` filtering; it never replaces it.
- Admission is config-driven, not code-driven:

  | Setting | Meaning |
  |---|---|
  | `TENANT_SCHEMA_ALLOWLIST` | Schemas valid as tenant scopes. Default `["public", "tenant_default"]`. |
  | `TENANT_SCHEMA_PREFIX` | Prefix for per-tenant schemas (`tenant_`). |
  | `TENANT_DEFAULT_SCHEMA` | Schema for the default tenant (`public`). Must be a member of the allowlist. |

- A resolved schema outside the allowlist is denied **fail-closed at the DB
  layer** (`assert_active_schema_allowed()` runs on every `before_cursor_execute`
  via the engine event, `infrastructure/database/engine.py`) — even a raw
  SQLAlchemy statement executes nothing while a non-allowlisted schema is active.
- Runtime-provisioned schemas are admitted by name validation +
  `register_tenant_schema()` after `CREATE SCHEMA`.

### 1.3 Per-request scoping mechanics

- `TenantContext` (`shared/tenant_context.py`) holds the active
  `tenant_id` + derived schema in a `ContextVar` — scoped to the async task,
  reset after every request.
- `TenantResolverMiddleware` (`presentation/api/middleware/tenant_resolver.py`)
  sets a **provisional** tenant+schema at `dispatch` time only, because it runs
  before auth dependencies populate `request.state.tenant_id` from the JWT.
- The **authoritative** tenant is re-activated inside FastAPI dependencies by
  `get_current_tenant` / `require_tenant_access` in
  `presentation/api/tenant_deps.py`.  Fixing tenant also resets the schema
  (F10) so a stale schema can never leak across tenants.

## 2. Who is entitled to set `X-Tenant-ID`

**Governing rule (F1 / H-001):** an `X-Tenant-ID` header must *never* select a
tenant the caller is not entitled to.  Resolution merges the header with the
JWT `tenant_id` claim in `_enforce_tenant_access()` (`tenant_deps.py`) as
follows:

| Case | Outcome |
|---|---|
| No `X-Tenant-ID` header | JWT `tenant_id` wins; else the default tenant. |
| Header present, no JWT (public route) | Honoured **only** on routes explicitly opted in via `require_tenant_access(allow_anonymous_header=True)` (e.g. `/books`, `/categories`). Otherwise ignored → default tenant. |
| Header present, JWT present, header == JWT tenant | Allowed (unambiguous). |
| Header present, JWT present, header ≠ JWT tenant | **Admins only** may override (see below); everyone else gets **403**. |
| Malformed header value | `400 INVALID_INPUT` on tenant-scoped routes; ignored with a warning at middleware level. |

### 2.1 The admin override (the only exception)

A caller proving **admin** status via `check_admin_any(request)`
(`presentation/api/auth.py`) may set an `X-Tenant-ID` that differs from their
JWT tenant. This is *always*:

1. audit-logged (`tenant_scope.override` event with JWT tenant → target tenant,
   actor, method, path) — `_audit_tenant_override()` in `tenant_deps.py`;
2. best-effort (never fails the request if auditing is unavailable).

Admin status means:
- `X-Admin-Key` matching `ADMIN_API_KEY` (constant-time compare, fail-closed
  `503` when unset — `require_admin`), or
- a Bearer JWT whose user holds a role with the `admin` permission
  (`require_admin_any` → `CheckPermissionUseCase`).

### 2.2 Public routes

Anonymous callers may select a tenant with the header **only** where the route
author explicitly opted in (`allow_anonymous_header=True` — public catalog,
categories, book detail/license). Every other public path ignores the header
and resolves to the default tenant.

## 3. Failure semantics

- **Request boundary:** 403 `PERMISSION_DENIED` for cross-tenant selection by
  a non-admin; 400 `INVALID_INPUT` for a malformed header on a tenant-scoped
  route.
- **DB boundary:** `TenantNotAllowedError` / fail-closed rejection when an
  active schema is outside `TENANT_SCHEMA_ALLOWLIST` (C-002).
- Admin API key routes (`/metrics`, `/admin/system/*`) fail closed with `503`
  when `ADMIN_API_KEY` is unset.

## 4. Reference

- Enforcement dependency: `presentation/api/tenant_deps.py`
- Provisional middleware: `presentation/api/middleware/tenant_resolver.py`
- DB schema resolution + allowlist: `infrastructure/database/engine.py`
- Settings: `config/settings.py` (`TENANT_*`), `presentation/api/auth.py`
- Tenancy Phase 2 plan (data backfill epic, not executed): `docs/TENANCY_PHASE_2_PLAN.md`

## 5. Token-in-response policy (R16)

**Decision record (fix-plan §2.11).** Raw access/refresh tokens are returned in
JSON bodies from the mint handlers — standard for a bearer SPA — and are NEVER
logged, are excluded from response caching, and are kept out of durable client
storage. Nothing below is aspirational beyond the two explicitly flagged
follow-ups.

### 5.1 Endpoints that return raw tokens (`response_model=TokenOut`)

- `POST /auth/telegram` — `auth_router.py`
- `POST /auth/google` — `auth_router.py`
- `POST /auth/refresh` — `auth_router.py` (token rotation)
- Magic-link / other minting flows that emit `access_token` in the body
  (`auth_router.py`)

### 5.2 Scan results

| Property | Status |
|---|---|
| Never log raw tokens | **Compliant.** No `logger.*` call in `auth_router.py`, the auth use cases, or the JWT/download-token adapters logs a token value; log lines use key prefixes, `jti`-derived store keys, and user IDs only. |
| No caching on token responses | **Needs follow-up.** Token-mint responses currently set no `Cache-Control` header. Chat SSE streams set `no-cache`, but the auth JSON responses should also carry `Cache-Control: no-store` so an upstream shared cache / CDN can never cache a credential-bearing response. Out of scope for §2.11 (scan + note only); tracked as a follow-up. |
| FE token storage policy | **Compliant (documented in code).** SPA keeps the access token **in memory only** (`_inMemoryAccessToken` in `lib/api/client.ts`, C-008 — never localStorage/sessionStorage for the access token). The refresh token is an **httpOnly, SameSite=Strict, Secure** `bayan_refresh` cookie by default (V-001), and the interim in-memory + sessionStorage transport is an explicit opt-out. Background-sync (`IndexedDB`) stores only the short-lived access JWT plus its `exp` stamp; the refresh token never reaches IndexedDB (R13), and the SW routes any refresh through the main thread. |

### 5.3 Related controls

- `R12` — offline/download tokens travel exclusively in the
  `X-Download-Token` header, never in URLs.
- `R11` — WebSocket auth is first-frame only; no token in the handshake URL.
- `R13` — background-sync `IndexedDB` records store only the short-lived access
  token with an expiry stamp.
- `R15` — `JWT_ALGORITHM` is wired to `JwtAdapter` and pinned on decode.