# ADR-002 — Logical tenancy + fail-closed schema backstop

> Status: ACCEPTED · Verified `800f0f2`, 2026-10-10.

**Context.** Multi-tenant SaaS on one Postgres cluster; tenant confusion = data leak
(`docs/security.md` §1–§3, S6).

**Decision.** Logical `tenant_id` filtering is primary (JWT → `get_current_tenant` /
`require_tenant_access` → `TenantContext`); schema-per-tenant (`tenant_<slug>`) is a
fail-closed backstop enforced at request AND DB layers against
`TENANT_SCHEMA_ALLOWLIST` (default `["public","tenant_default"]`); default tenant pins
to `public`. `X-Tenant-ID` never overrides JWT except admin (audit-logged) or explicit
`allow_anonymous_header` opt-in on public catalog routes.

**Consequences.** Admitting tenants is config-only; cross-tenant reads fail closed twice.
Cost: every repo must honor `TenantContext`; worker loops need push/pop discipline (S6
backlog); F2 backfill still pending (`archive/plans/active/TENANCY_PHASE_2_PLAN.md`).
