# Tenancy Phase 2 — Plan (F2: tenant_id column backfill + repo-scope filters)

> Epic tracking doc for BAYAN_BACKEND_FIX_PLAN.md §1.4. **Plan only — nothing here
> is executed in Phase 1.** Phase 1 (F1 / H-001) ships the enforcement layer
> (`require_tenant_access` / `get_current_tenant`); this epic closes the *data*
> gap on tables that lack a direct `tenant_id` column and rely on indirect
> `user_id → user_accounts.tenant_id` isolation.

Status: **Planned — not started** · Blocks: none (explicitly non-blocking for Phase 1) · Effort: M + L + XL

---

## Problem

The following tables do **not** carry a `tenant_id` column. Today they are
isolated only because every repo method filters by `user_id`, and routes
extract `user_id` from a verified JWT. Two weaknesses remain:

1. Some adapters query these tables without an explicit tenant constraint, so a
   query shaped by a cross-tenant `user_id` (future bug or a lax route) would
   leak rows across tenants.
2. There is no tenant-level index/FK affordance, so tenant scoping can't be
   enforced at the DB layer.

Phase 1 already closed the *entitlement* gap at the request boundary
(`X-Tenant-ID` vs JWT `tenant_id`, default-deny for anonymous header misuse).
This epic hardens the storage layer underneath.

## Scope snapshot (columns are on these tables)

| Table | Direct `tenant_id` today |
|---|---|
| `user_sessions` | ❌ (via user) |
| `login_events` | ❌ (via user) |
| `roles` | ❌ (tenant via `tenant_id`? verified below) |
| `review_helpful` | ❌ (via review/user) |
| `reader_bookmarks` | ❌ (via user) |
| `reader_notes` | ❌ (via user) |
| `notifications` | ❌ (via user) |
| `chat_messages` | ❌ (via conversation/user) |
| `saved_books` | ❌ (via user) |
| `collections` | ❌ (via user) |
| `collection_books` | ❌ (via collection/user) |
| `reading_progress` | ❌ (via user) |
| `user_downloads` | ❌ (via user) |

> Verify each table's current columns in the migrations before writing the
> backfill; the table above is a planning snapshot.

## Phased execution

### Step 1 — Backfill migration (M)
Add **one** migration that:
- adds `tenant_id VARCHAR(36) NOT NULL DEFAULT '<all-zeros>'` to each table in
  the scope snapshot (matching the existing convention on `books` /
  `categories`),
- backfills **existing** rows from the owning relationship, in dependency
  order:
  - `user_sessions`, `login_events`, `reader_bookmarks`, `reader_notes`,
    `notifications`, `saved_books`, `collections`, `reading_progress`,
    `user_downloads` → `user_accounts.tenant_id` by `user_id`;
  - `review_helpful` → `reviews` → `user_accounts` (or `reviews.tenant_id` once
    present);
  - `collection_books` → `collections` → `user_accounts`;
  - `chat_messages` → `conversations` → `user_accounts`;
  - `roles`/`user_roles` → tenant via the tenants table.
- backfills any `NULL`/`''` tenant to the **default tenant**
  (all-zeros UUID) for legacy rows with no resolvable owner.

Idempotency: the migration must be safe to run forward only; include
`IF NOT EXISTS` column guards via a helper so re-runs on a partially-applied
DB are no-ops.

### Step 2 — Enforce at the repo layer (L)
- Add a tenant-scope helper (e.g. `tenant_where(alias)` in a shared
  infrastructure module) that expands to `tenant_id == TenantContext.get()`
  when a tenant is active and a no-op filter when the default tenant is active
  (matching the existing logical-tenancy policy).
- Apply the helper to every port/adapter method that touches the tables above;
  update use-case and repo contract tests to assert the emitted `WHERE`.
- Keep `user_id` filters in place — `tenant_id` is defense-in-depth, not a
  replacement.

### Step 3 — Follow-up cleanup migration (XL)
- The long tail: `reviews`, `book_requests`, `api_keys`, `recently_viewed`,
  `user_preferences`, gamification tables, content reports, etc.
- Add FK + composite index `(tenant_id, <natural key>)` for hot query paths.
- Consider dropping the legacy `admin_audit_log` → `audit_events` migration.

## Guard rails
- Do **not** hand-edit 33 tables in a single release. Land values first (Step 1),
  enforcement second (Step 2), cleanup last (Step 3).
- Schema-drift check (Phase 0, `scripts/check_migration_drift.py`) must stay
  green after each migration.
- All migrations must ship with a forward-only, idempotent design.