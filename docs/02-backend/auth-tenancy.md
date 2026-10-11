# Backend — Auth & tenancy

> **Verified against:** `800f0f2`, 2026-10-10. Condenses living `docs/security.md`
> (re-verified below; its `TENANCY_PHASE_2_PLAN.md` pointer now `archive/plans/active/`).

## 1. Dual settings (hard rule)

`Settings` (`config/settings.py` → `get_settings()`) = infra/features; `AuthSettings`
(`config/auth_settings.py` → `get_auth_settings()`) = JWT/identity only. Both read one
`.env`, both `extra="ignore"` — a var in the wrong class is **silently dropped**.
`BOT_TOKEN` exists in both (API-side vs identity); JWT secret ≥32 B; TOTP key mandatory in prod.

## 2. Tenancy: logical filtering + schema backstop

Primary: `tenant_id` column filtering, tenant from JWT via `get_current_tenant` /
`require_tenant_access` (`presentation/api/tenant_deps.py`), carried in
`TenantContext` (`shared/tenant_context.py:33`, ContextVar, reset per request).
Backstop: schema-per-tenant (`tenant_<slug>`) fail-closed at request + DB layers
(`config/settings.py:126-158`): allowlist default `["public","tenant_default"]`,
default tenant → `public`. Diagram: `docs/01-architecture.md` §5.

`X-Tenant-ID` entitlement: no header → JWT/default tenant; header-only honored on
opt-in public routes (`allow_anonymous_header`, e.g. books/categories); mismatch →
admin-only override (audit-logged `tenant_scope.override`), else 403; malformed → 400.

## 3. Tokens & cookies (current, R7/R8/R11/R13/R16)

- Access JWT in memory only (FE); refresh = httpOnly `bayan_refresh` (`Path=/`, 30 d,
  `Secure`⇐`COOKIE_SECURE`, SameSite=Strict) — `auth_router.py:139-162`. No `bayan_session` cookie.
- Mint endpoints return raw tokens in JSON (bearer-SPA standard), never logged, excluded
  from caches — but **`Cache-Control: no-store` on auth JSON is still an open follow-up**
  (verified absent; only chat SSE sets `no-cache`). Offline/download tokens ride headers only.
- WS: first-frame auth, `?token=` rejected (R11); rotation with reuse-kill + audit (D3).

## 4. Backlog (not started)

F2 tenant hardening (backfill `tenant_id`, repo-scope helper, cleanup migration):
`archive/plans/active/TENANCY_PHASE_2_PLAN.md` — explicitly non-blocking, Phase-1
enforcement above is the live model.
