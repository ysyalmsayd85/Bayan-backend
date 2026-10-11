# COMPREHENSIVE_SYSTEM_REPORT.md

**Project:** Bayan backend (Arabic e-book / library platform)
**Synthesis of:** All 14 reports in `reports/architecture/` — ARCHITECTURE, BACKEND_ARCHITECTURE, API, DATABASE, DEPENDENCY, PERFORMANCE, SECURITY, CODE_QUALITY, CALL_FLOW, SYSTEM_HEALTH, KNOWLEDGE_GRAPH, FRONTEND_ARCHITECTURE, REFACTORING_PLAN, VISUALS.
**Purpose:** Consolidated inventory of system errors, flaws, and an actionable remediation plan.
**Confidence legend (preserved from sources):** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Executive Summary

Bayan is a **Clean Architecture / Hexagonal (Ports & Adapters)** Python 3.12 backend serving three processes — FastAPI REST API (`entrypoints/api_main.py`), an aiogram Telegram bot (`entrypoints/bot_main.py`), and a background worker (`entrypoints/worker_main.py`) — backed by Postgres (asyncpg), Redis, and R2/S3. It exposes **143 HTTP endpoints across 29 router files** plus a WebSocket surface, a Telegram bot surface, and 4+ async job workers.

**The architecture is fundamentally sound:** the top-level import graph is acyclic (0 cycles over 650 modules, Tarjan-verified), layer boundaries hold structurally, naming is disciplined, migrations are a clean 38-revision linear chain, and the use-case test suite is strong (108 test files). **Health scorecard (from SYSTEM_HEALTH_REPORT):** Architecture 8.5, Testing 7.5, Security 7.0, Performance 6.0, Maintainability 7.0, Observability 8.0, Data integrity 7.0.

**But the report set surfaces 7 critical (high-severity) defects, 6 of which are production-safety concerns and 1 of which is a structural bottleneck:**

| # | Critical finding | Type | Risk |
|---|---|---|---|
| 1 | Legacy vs central auth duality (two user repos/tables) | Error | Divergent auth behavior, dual-write risk, wrong-repo resolution |
| 2 | Tenant ContextVar unguarded in worker loops | Error | Silent cross-tenant data leakage |
| 3 | Admin authorization uses role flags, not scoped permissions | Error | Over-privileged admin routes |
| 4 | Legacy ORM has 0 `relationship()` / `cascade=` | Error | N+1 queries, orphaned rows, duplicated hand-written joins |
| 5 | No application-level cache | Error | Hot data (RBAC, catalog) recomputed per request |
| 6 | Sparse composite indexes | Error | Full scans on hot columns |
| 7 | 846-line `setup_features()` god function | Flaw | Single choke point; every flow routes through DI hub |

These map 1:1 to the top-10 remediation priorities (SYSTEM_HEALTH §8) and are fully sequenced in §8 below.

---

## 2. System Errors (confirmed defects)

Errors are defects with concrete evidence. Grouped by domain.

### 2.1 Architecture & Dependency Errors

| ID | Error | Evidence | Severity | Source |
|---|---|---|---|---|
| E1 | **Runtime DI cycle hidden in composition root** — use-case → port → adapter → bootstrap → use-case. Acyclic on disk only because wiring is by string/attribute reference inside bootstrap; no tool enforces it. | On-disk acyclicity (0 cycles) vs runtime cycle; `resolve_dep(container, Port, "Name")` at `presentation/api/dependencies.py:108` | High | BACKEND B2/B3, ARCHITECTURE §6.3, DEPENDENCY §3 |
| E2 | **String-based DI** couples routers to container internals by naming convention; renaming a port silently breaks routers at runtime. | `resolve_dep(..., "Name")` convention | Medium | BACKEND B3, DEPENDENCY §7 |
| E3 | **Multi-tenancy as ContextVar** threaded through every layer (`TenantContext`, 290 edges); schema resolution invisible at call sites. | `shared/tenant_context.py:40` | High | ARCHITECTURE §5, DEPENDENCY §7, SECURITY S6 |
| E4 | **6 confirmed-dead modules + root `conftest.py`** (dead after R2) add conceptual load and mislead reviewers. **Re-audit correction:** 2 files in the original list (`backfill_identities.py`, `sentinel.py`) are *mislabeled dead* — they are dormant-but-needed (see §2.8). | Zero import fan-in for `audit.py`, `chat.py`, `export_code.py`, `tenant_schema.py`, `repo_comparison_job.py`, `sqlalchemy_notification_dispatcher.py`; root `conftest.py` supports root `test_*.py` scripts | Low | DEPENDENCY §4, BACKEND B7, verified against repo |
| E5 | **Dead dispatcher shipped** — `sqlalchemy_notification_dispatcher.py` never instantiated; live path is `RedisStreamNotificationDispatcher` (`bootstrap_features.py:570`). | Zero fan-in; two dispatcher implementations | Low | ARCHITECTURE §10.7, DEPENDENCY §6 |
| E6 | **No architectural enforcement tooling in CI** — import-linter config exists (`ops/importlinter.ini`) but CI enforcement unproven; acyclicity is a human artifact. | Config present; no CI evidence | Medium | ARCHITECTURE §10.8 note |

### 2.2 Database Errors

| ID | Error | Evidence | Severity | Source |
|---|---|---|---|---|
| E7 | **Legacy vs central tables coexist** — `users`/`users_profiles` alongside `user_accounts`. Auth migration in flight; login flow reads from *two* adapters. | `sqlalchemy_user_repo.py` + `sqlalchemy_user_account_repo.py`; CALL_FLOW C2 | High | DATABASE §1, DEPENDENCY §6, CALL_FLOW C2 |
| E8 | **0 `relationship()`, 0 `cascade=` in legacy/domain models** — joins are hand-written SQL per adapter; deletes must be hand-managed, risking orphaned `book_contents`/`collection_books`/`review_helpful` rows. | 0 matches for `relationship(`/`cascade=` in `orm_models.py`/`book_models.py` etc.; new auth models do use them | High | DATABASE §3/§5, ARCHITECTURE §10.5 |
| E9 | **Sparse composite indexes** — only 4 model files declare indexes; missing composites on `book_requests(status,created_at)`, `review_helpful(review_id,user_id)`, `reader_notes(user_id,book_id)`, `daily_download_queue(status)`, `notifications(recipient,read_at)`. | 4 index-declaring files vs 44 tables | High | DATABASE §4, PERFORMANCE P3 |
| E10 | **No `ondelete` FKs** on legacy tables — DB-level referential integrity absent; cascades (where present) run only at the ORM layer and won't fire for raw SQL deletes. | No `cascade=` legacy; raw-SQL deletes | Medium | DATABASE §5 |
| E11 | **N+1 joins on legacy tables** — eager per-row join instead of `selectin` eager loading. | 0 relationships in legacy models | High | DATABASE §8, PERFORMANCE P2 |

### 2.3 API Errors

| ID | Error | Evidence | Severity | Source |
|---|---|---|---|---|
| E12 | **No API versioning** — flat routes, no `/v1/` prefix; breaking changes force coordinated client deploys. | Route inventory | Medium | API §4/§9 |
| E13 | **Pagination duplicated per router** — each read router re-implements `page`/`limit` parsing + envelope instead of a shared `PaginationParams`. | API §3; graph clusters | Medium | API §9 |
| E14 | **Rate limiting implemented 3×** — `rate_limiter.py`, `auth_rate_limiter.py`, `admin_rate_limiter.py`; auth file itself comments "consistent with rate_limiter.py". Auth+admin limited; public content endpoints have none. | Three files, `EXTRACTED` | High (drift risk) | API §5, DEPENDENCY §6, SECURITY S7 |
| E15 | **Under-documented error contracts** — not every router declares `response_model`/`responses`; OpenAPI spec thinner than actual error surface. | API §6 | Medium | API §6 |
| E16 | **`compliance_router.py` defines 6 routers in one file** (report, review_report, selfpub, my_reports, admin_report, admin_selfpub). | 10 endpoints, 6 prefixes | Low | API §2, CODE_QUALITY §7 |
| E17 | **Admin routers scattered across 8 files** — consistent but hard to navigate. | Admin file inventory | Low | API §2 |
| E18 | **Billing surface unverified** — billing router/stubs have low confidence in production wiring. | Billing routes `AMBIGUOUS` | Low | API §2 |

### 2.4 Security Errors

| ID | Error | Evidence | Severity | Source |
|---|---|---|---|---|
| E19 | **Admin routes use role-flag, not scoped permissions** — handful of admin routes dispatch on admin role flag (e.g. `admin_user_mgmt_routes.py`, `admin_books_router.py`) instead of `user:delete`/`book:moderate` permissions. | RBAC tables exist but flag checks remain | High | SECURITY S2, CALL_FLOW §10 |
| E20 | **HS256 JWT single shared secret** — any component able to verify can also mint tokens. | `joserfc` HS256 default, `EXTRACTED` | Medium | SECURITY S1 |
| E21 | **No auth-event audit rows** — login success/failure, TOTP reset, API-key revoke not logged with tenant/user context. | `admin_audit_log` covers admin actions only | Low | SECURITY S8, CALL_FLOW C3 |
| E22 | **Path-traversal risk** on backup/content routes — filename/path inputs in `admin_backup_routes.py`/`book_contents` need basename-only + allowlist validation; large archives must stream, not buffer. | SECURITY S4, PERFORMANCE P8 | Medium | SECURITY S4 |
| E23 | **Legacy `users` path may retain weak hashing** (SHA/Bcrypt fallbacks) — `AMBIGUOUS` but must be audited during cutover. | Legacy `User` model code | Medium | SECURITY S3 |
| E24 | **Refresh-token reuse detection untested** — implemented, but no automated test covers the race (undetected token-theft vector). | CALL_FLOW §1/C3 | Medium | CALL_FLOW C3 |
| E25 | **Secret-shaped values in test fixtures** — 19 matches in test files only; prod clean. Keep test-only, scan in CI. | Secret scan | Low | SECURITY S9 |
| E26 | **No dependabot/renovate or deploy pipeline evidenced in-repo.** | CI inventory | Low | SECURITY §7, SYSTEM_HEALTH §2 |

### 2.5 Performance Errors

| ID | Error | Evidence | Severity | Source |
|---|---|---|---|---|
| E27 | **No application-level cache** — no `lru_cache`/`cachetools`/`TTLCache` in infra/application; roles, permissions, config, catalog aggregates recomputed per request; Redis underutilized. | Scan of `infrastructure/`/`application/` | High | PERFORMANCE P1, BACKEND B6 |
| E28 | **OFFSET pagination** on large tables. | `page`/`limit` pattern | Medium | PERFORMANCE P4 |
| E29 | **Unbounded harvest/download fan-out** — `asyncio.Semaphore` present in exactly one use case (`run_daily_discovery_use_case.py`); `harvest_book_use_case.py` fan-out unbounded. | Semaphore scan | Medium | PERFORMANCE P5, CALL_FLOW C7 |
| E30 | **No public rate limit** on high-traffic content endpoints. | Limiter placement | Low | PERFORMANCE P7 |
| E31 | **Backup streaming unverified at scale** — backup loop (`pg_dump`) timing/pipeline not load-tested. | PERFORMANCE P8, CALL_FLOW C8 | Medium | PERFORMANCE P8 |
| E32 | **Startup import explosion** — 846-line bootstrap imports every use case; boot time unmeasured. | PERFORMANCE §8, P9 | Low | PERFORMANCE P9 |

### 2.6 Code-Quality / Structural Flaws (non-error debt)

| ID | Flaw | Evidence | Severity | Source |
|---|---|---|---|---|
| E33 | **`setup_features()` god function — 846 lines** (`infrastructure/bootstrap_features.py:185`, file 1,031 LOC) wiring ~170 DI components; boot-time failures affect all 3 processes; largest single merge-conflict surface. | Highest fan-out node in graph | High | ARCHITECTURE §10.1, CODE_QUALITY §1/§6, BACKEND B1 |
| E34 | **Anemic domain** — `domain/` 3,341 LOC vs `application/` 22,955 LOC; pricing tiers, quotas, review rules live in use cases; entities are DTOs; invariants drift. | LOC distribution; `get_system_stats_use_case.py`/`manage_users_use_case.py` >150-line executes | Medium | ARCHITECTURE §3.2/§9 |
| E35 | **`SqlalchemyBookRepo` monolith (657 LOC)** — catalog/content/search concerns in one adapter. | File length | High | CODE_QUALITY §1/§7, BACKEND §7 |
| E36 | **Large orchestrators** — `harvest_book_use_case.py` (674 LOC, 222-line `execute`), `index_channel_document_use_case.py` (582), `manage_users_use_case.py` (577), `worker_main.py` (583), `users_router.py` (584, 16 endpoints mixing profile/2FA/prefs/gamification), `categories_handler.py` (600, 210-line `_render_books_view`). | File LOC | Medium | CODE_QUALITY §1, ARCHITECTURE §9 |
| E37 | **Duplicate test infrastructure** — root `test_security.py`/`test_business.py`/`test_jobs.py`/`test_performance.py` (2,735 LOC) parallel `tests/`; risk of drift. | Root scripts vs `tests/` | Low | CODE_QUALITY §5, ARCHITECTURE §10.6 |
| E38 | **Telegram bot 0% tested** — 13 handlers, untested surface on a secondary channel. | Coverage measurement | High | FRONTEND F1, CALL_FLOW C5 |
| E39 | **Two halves, two persistence idioms** — new auth models use typed `relationship()`+cascade; legacy tables use none. | Model comparison | Medium | DATABASE §3 |
| E40 | **Single `Base`/`BaseModel` for all ORM models** — schema changes are global; `BaseModel` 196 in-edges. | Graph | Low | DEPENDENCY §7 |
| E41 | **Static clock seams** — `utc_now`/`FakeClock` injected by module attribute, not DI (`FakeClock` 192 edges). | Graph | Low | DEPENDENCY §7 |
| E42 | **Result/AppError hub risk** — `shared/result.py` (288 importers, 44%), `shared/ids.py` (280), `shared/errors.py` (279); any signature change to `Result` ripples ~43% of codebase. | Fan-in measurement | High (change risk) | ARCHITECTURE §3.1, KNOWLEDGE G1 |
| E43 | **Migration chain linear-only (38 revisions)** — fine today, breaks on hotfix branches. | Revision graph | Low | DATABASE §8 |
| E44 | **No alerting rules committed** for Prometheus beyond defaults. | Ops config | Low | SYSTEM_HEALTH §5 |

### 2.7 Frontend/Contract Flaws (from committed assessment + contract)

| ID | Flaw | Evidence | Severity | Source |
|---|---|---|---|---|
| E45 | **No visual regression testing** on frontend (external repo). | Frontend report | Medium | FRONTEND F3 |
| E46 | **~40% statements uncovered** on frontend; auth/premium-chat/admin screens untested. | Coverage 59.16% stmts vs threshold | Medium | FRONTEND F2 |
| E47 | **No Storybook** for shared components; design tokens hand-maintained. | Frontend report | Low | FRONTEND F4/F7 |
| E48 | **No API versioning → client breakage risk** as multiple clients ship. | E12 | Medium | FRONTEND F5 |

### 2.8 Dead vs Dormant Files — Disposition (post re-audit, verified against source)

The DEPENDENCY report's blanket "delete 9" was too aggressive. Repo-verified verdicts:

| File | What it is | Verdict | Reason |
|---|---|---|---|
| `audit.py` (422 L) | One-off CLI audit script that pip-installs ruff/mypy/bandit/vulture/radon at runtime and writes `ultimate_audit_report.txt` | **Delete** | Duplicate of `scripts/` + CI; self-installing tools is a footgun |
| `chat.py` (66 L) | Personal interactive OpenAI/GitHub-Models CLI (`o3`) reading `GITHUB_TOKEN` | **Delete** | Not project code; reads a secret from env |
| `export_code.py` (43 L) | Personal script concatenating the whole codebase into `ISSA_Codebase.txt` | **Delete** | Throwaway; could dump secrets into a text file |
| `infrastructure/database/tenant_schema.py` (183 L) | Per-tenant schema provisioning (`provision_tenant_schema`) | **Delete** | Single-schema tenancy is the documented design |
| `infrastructure/jobs/repo_comparison_job.py` (41 L) | Legacy asyncpg-vs-SQLAlchemy safety net; already a no-op stub | **Delete** | Its own docstring says "should be removed" after S8 (done) |
| `infrastructure/adapters/sqlalchemy_notification_dispatcher.py` (76 L) | SQLAlchemy outbox dispatcher; live path is `RedisStreamNotificationDispatcher` (`bootstrap_features.py:570`) | **Delete** | Two dispatchers mislead; git history retains it if outbox ever wanted |
| `conftest.py` (root, 53 L) | Env defaults + rate-limiter cleanup for the root `test_*.py` scripts (still present) | **Delete after R2** | Deleting now would break those scripts |
| `infrastructure/database/backfill_identities.py` (136 L) | Idempotent `backfill_legacy_users()` — legacy `users` → `user_accounts`/`user_identities`/`user_roles` | **Activate (dormant)** | Cutover tool for R11; wire into the R11 migration or move to `scripts/` |
| `infrastructure/redis/sentinel.py` (78 L) | Redis Sentinel HA adapter with direct-connection fallback | **Activate (dormant)** | `config/settings.py:101` documents `sentinel://`; `pyproject.toml:193` references it — only wiring is missing |

---

## 3. Consolidated Findings Register

Every numbered finding across the source reports, with its severity, so nothing is lost. Cross-domain severities (counting a finding once at its highest severity):

**HIGH (14):**
1. Legacy vs central auth duality (E7) — BACKEND B4, DEPENDENCY §6, CALL_FLOW C2, DATABASE §8
2. Tenant ContextVar cross-tenant leak risk in workers (E3) — BACKEND B5, SECURITY S6, CALL_FLOW C4, SYSTEM_HEALTH H3
3. Admin role-flag authz (E19) — SECURITY S2, SYSTEM_HEALTH H10
4. N+1 joins / no relationships on legacy tables (E11) — DATABASE §8, PERFORMANCE P2
5. No application cache (E27) — PERFORMANCE P1, BACKEND B6, SYSTEM_HEALTH H4
6. Sparse composite indexes (E9) — DATABASE §8, PERFORMANCE P3, SYSTEM_HEALTH H6
7. God-function composition root (E33) — CODE_QUALITY §7, BACKEND B1, ARCHITECTURE §10.1, SYSTEM_HEALTH H1
8. `SqlalchemyBookRepo` monolith (E35) — CODE_QUALITY §7
9. Telegram bot 0% tested (E38) — FRONTEND F1, CALL_FLOW C5, SYSTEM_HEALTH H9
10. Runtime DI cycle unenforced (E1) — BACKEND B2, ARCHITECTURE §6.3
11. `Result`/`AppError` hub blast radius (E42) — ARCHITECTURE §3.1, KNOWLEDGE G1
12. 3× rate limiter duplication (E14) — API §9, SECURITY S7, DEPENDENCY §6, SYSTEM_HEALTH H7
13. Unbounded harvest fan-out (E29) — PERFORMANCE P5, CALL_FLOW C7
14. Refresh-token reuse-detection untested (E24) — CALL_FLOW C3

**MEDIUM (16):** E2 string-DI; E6 enforcement tooling unproven; E10 no ondelete FKs; E12 no versioning; E13 pagination duplication; E15 under-documented errors; E20 HS256; E22 path traversal; E23 legacy weak hashing; E28 OFFSET pagination; E31 backup unverified at scale; E34 anemic domain; E36 large orchestrators; E39 two persistence idioms; E45/E46 frontend coverage; E32 startup import explosion.

**LOW (11):** E4/E5 dead files (7 delete, 2 dormant-activate — see §2.8); E16 compliance 6-in-1; E17 admin scattered; E18 billing stubs; E21 no auth audit; E25 fixture secrets; E26 no dependabot; E30 public rate limit; E37 duplicate test infra; E40 single Base; E41 static clocks; E43 linear migrations; E44 no alerting; E47 no Storybook.

---

## 4. Root-Cause Analysis

Five root causes explain most of the surface area:

1. **In-flight auth migration (E7/E23/E39/E2)** — the legacy→central user cutover creates dual tables, dual repos, dual idioms, and dual behaviors. It is the *single riskiest* surface in the codebase and is a prerequisite to fully fixing E19 (admin authz ties into the central user domain).
2. **Single un-decomposed composition root (E33/E1/E2/E32/E42)** — every flow, entrypoint, and context funnels through `setup_features()`. This one function makes boot fragile, DI type-unsafe, and parallel development conflict-prone. It also hides the runtime DI cycle.
3. **Tenant isolation implemented as ContextVar discipline (E3)** — safety depends on every worker loop remembering to push/pop; a forgotten push silently leaks data across tenants.
4. **Persistence idiom mismatch (E8/E9/E10/E11/E39)** — legacy tables were built with hand-written SQL, no relationships, no cascades, sparse indexes. This yields N+1 queries, orphan risk, and duplicated query code.
5. **Duplication without enforcement (E13/E14/E37/E44/E6)** — rate limiters, pagination, and test suites were each re-implemented, and there is no CI to prevent acyclicity/duplication regression.

---

## 5. Remediation Plan

Sequenced by (impact × risk-to-fix), copied and consolidated from REFACTORING_PLAN.md. Each `R#` carries its severity and source.

### Phase 0 — Housekeeping (safe, do first)
| # | Task | Source | Severity | Effort |
|---|---|---|---|---|
| R1 | Delete 6 confirmed-dead modules: `audit.py`, `chat.py`, `export_code.py`, `tenant_schema.py`, `repo_comparison_job.py`, `sqlalchemy_notification_dispatcher.py` (E4); delete root `conftest.py` only after R2 | DEPENDENCY §4, §2.8 | low | S |
| R2 | Fold root `test_*.py` scripts into `tests/` with markers (E37) | CODE_QUALITY §5 | low | S |
| R3 | Split `compliance_router.py` 6-in-1 into 6 files (E16) | API §9 | low | S |
| R4 | Enforce in CI: import-linter (`ops/importlinter.ini`), dead-code scan, secret scan (E6/E25/E44) | DEPENDENCY §8, SECURITY S9 | low | S |

### Phase 1 — Isolation refactors (no behavior change)
| # | Task | Source | Severity |
|---|---|---|---|
| R5 | Shared `PaginationParams` + `Page[T]` envelope (E13) | API §9 | medium |
| R25 | Activate `sentinel.py` — wire `create_sentinel_client()` into the Redis client factory when `REDIS_URL` starts with `sentinel://` (dormant, §2.8) | §2.8, config/settings.py:101 | low |
| R6 | Consolidate 3 rate limiters into one parametrized limiter (E14) | API §9, SECURITY S7 | medium |
| R7 | Slice `sqlalchemy_book_repo.py` into catalog/content/search repos (E35) | CODE_QUALITY §7 | high |
| R8 | Split `setup_features()` (846 L) into per-domain `wire_*()` (E33); requires R9 | CODE_QUALITY §7, BACKEND B1 | high |
| R9 | Replace string-DI with typed resolver (E1/E2) | BACKEND B3 | medium |
| R10 | Split long handlers: `categories_handler.py` (600 L), admin TG handlers (E36) | FRONTEND F6 | low |

### Phase 2 — Capability refactors (behavior change)
| # | Task | Source | Severity |
|---|---|---|---|
| R11 | Finish legacy→central user cutover; drop `users`/`users_profiles` in one alembic revision (E7/E23/E39); delete legacy repo (E39). Use `backfill_identities.py` (`backfill_legacy_users()`) as the idempotent prod re-run tool (dormant → activate, §2.8) | DEPENDENCY §6, DATABASE §5 | high |
| R12 | Redis-backed TTL application cache for roles/permissions/catalog hot rows (E27) | PERFORMANCE P1 | high |
| R13 | ORM relationships + `selectin` eager loading on legacy tables; `ondelete` FKs (E8/E10/E11) | DATABASE §3, PERFORMANCE P2 | high |
| R14 | Composite indexes on hot columns (E9) | DATABASE §4, PERFORMANCE P3 | high |
| R15 | Keyset pagination on large tables (E28) | PERFORMANCE P4 | medium |
| R16 | Shared `asyncio.Semaphore` across harvest/download fan-out (E29) | PERFORMANCE P5 | medium |
| R17 | Permission-scoped admin authorization `user:delete`/`book:moderate` (E19) | SECURITY S2 | high |
| R18 | Tenant-guard wrapper on every worker loop (E3) | SECURITY S6, BACKEND B5 | high |

### Phase 3 — Hardening
| # | Task | Source | Severity |
|---|---|---|---|
| R19 | Migrate JWT to ES256 or enforce 256-bit HS256 secret rotation (E20) | SECURITY S1 | medium |
| R20 | Path-traversal guards on backup/content routes; stream large archives (E22/E31) | SECURITY S4, PERFORMANCE P8 | medium |
| R21 | Auth-event audit rows: login success/failure, TOTP reset, API-key revoke (E21/E24) | SECURITY S5, CALL_FLOW C3 | low |
| R22 | Telegram bot handler tests, 0% → target (E38) | FRONTEND F1 | high |
| R23 | API versioning `/v1/` with shim (E12/E48) | API §9, SECURITY S8 | medium |
| R24 | Verify read-replica routing separation with a test (E32-adjacent pool risk) | PERFORMANCE P6 | low |

### Dependency ordering
```
R1–R4 (parallel, safe)
   └─ R8 requires R9
R5, R6, R7, R10, R25 (parallel)
   └─ R8 (isolated by R9)
   └─ R11 (after R8; touches bootstrap; activates backfill_identities)
R12, R13, R14, R15, R16 (parallel after R8)
   └─ R17 (after R11)
R18–R24 (hardening; R22 independent; R23 depends on R5 + R17)
```

### Expected outcomes
- `setup_features()` 846 L → per-domain wiring modules (<120 L each).
- One user domain; legacy tables dropped in a single migration (backfilled via `backfill_identities.py`).
- N+1 eliminated; hot queries index-backed; RBAC/catalog cache hits.
- One rate limiter, one pagination envelope, one auth model, permission-scoped admin.
- Redis Sentinel HA wired for failover (R25).
- Tenant-safe worker loops; auth events auditable; API versioned.

---

## 6. Success Metrics & Verification

- `mypy` clean, `ruff` clean, import-linter contract passes in CI (R4).
- Backend test suite (108 files) green after each phase; Telegram coverage added (R22).
- `setup_features` boot time reduced ≥30% via lazy loading (R32, PERFORMANCE P9).
- Graph regeneration (`graphify . --mode deep --directed --wiki --graphml`) shows 0 cycles and stable `Result`/`AppError` hubs after refactors; compare `topology_signature` (VISUALS §2).
- Migration chain re-verified linear after the cutover revision (E43 policy).

---

## 7. Residual Risks After Remediation (accepted)

| Risk | Accepted rationale |
|---|---|
| `Result`/`AppError` remains a 280-module fan-in hub | Deliberate error strategy; freeze public API, forbid new `domain` imports (ARCHITECTURE §7) |
| Single-schema multi-tenancy (no per-tenant DDL) | Documented design; `tenant_schema.py` deleted (DATABASE §1, §2.8) |
| Billing surface unverified | Confirm wiring or remove stub (API §9) |
| No dependabot/alerting in-repo | May live in external platform; verify before investing |

---

## 8. Source Report Index

| Report | Content |
|---|---|
| ARCHITECTURE_REPORT | Layer model, acyclicity, god objects, high coupling, violations |
| BACKEND_ARCHITECTURE_REPORT | Layer walkthrough, composition root, findings B1–B7 |
| API_REPORT | 143 endpoints, 29 routers, paging, versioning, rate limiting, errors |
| DATABASE_REPORT | 44 tables, UUID strategy, FKs, indexes, cascades, migrations |
| DEPENDENCY_REPORT | 650-module import graph, fan-in/out, dead modules, duplication, hidden coupling |
| PERFORMANCE_REPORT | Async boundaries, pooling, caching, N+1, throttling, startup |
| SECURITY_REPORT | Auth, JWT, RBAC, secrets, CORS, input validation, threats S1–S9 |
| CODE_QUALITY_REPORT | LOC, function length, duplication, naming, smells, recommendations |
| CALL_FLOW_REPORT | 12 traced flows, worker topology, findings C1–C8 |
| SYSTEM_HEALTH_REPORT | Topology, CI, quality gates, debt register, scorecard, priorities |
| KNOWLEDGE_GRAPH_REPORT | Graph stats, communities, hyperedges, recommendations G1–G4 |
| FRONTEND_ARCHITECTURE_REPORT | Contract, Telegram surface, frontend quality gates, F1–F7 |
| REFACTORING_PLAN | Full phased plan R1–R24 with sequencing and metrics |
| VISUALS | Graph artifacts, regeneration, viewer commands |
