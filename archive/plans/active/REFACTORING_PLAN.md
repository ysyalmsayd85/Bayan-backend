# REFACTORING_PLAN.md

**Project:** Bayan backend
**Inputs:** ARCHITECTURE, CALL_FLOW, DEPENDENCY, DATABASE, API, SECURITY, PERFORMANCE, CODE_QUALITY, FRONTEND_ARCHITECTURE, BACKEND_ARCHITECTURE, KNOWLEDGE_GRAPH, SYSTEM_HEALTH reports. Each item cites the finding source and confidence.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived.

---

## Sequencing Strategy

Order by (impact × risk-to-fix). Do **safe structural removals** first, then **isolation refactors** (no behavior change), then **capability refactors** (behavior change), then **hardening**.

### Phase 0 — Housekeeping (low risk, do first)

| # | Task | Source | Risk | Effort |
|---|---|---|---|---|
| R1 | Delete 9 dead modules (DEPENDENCY §4): `audit.py`, `chat.py`, `export_code.py`, `backfill_identities.py`, `tenant_schema.py`, `repo_comparison_job.py`, `sentinel.py`, `sqlalchemy_notification_dispatcher.py`, root `conftest.py` | DEPENDENCY §4 | trivial (0 fan-in) | S |
| R2 | Remove duplicate root `test_*.py` scripts or convert to pytest markers | CODE_QUALITY §5 | low | S |
| R3 | Split `compliance_router.py` 6-in-1 into 6 files | API §9, CODE_QUALITY §7 | low | S |
| R4 | Add CI jobs: import-linter (config already in `ops/importlinter.ini`), dead-code scan, secret scan | DEPENDENCY §8, SECURITY S9 | low | S |

### Phase 1 — Isolation refactors (no behavior change, medium value)

| # | Task | Source | Notes |
|---|---|---|---|
| R5 | Extract shared `PaginationParams` + `Page[T]` envelope; adopt across routers | API §9 | removes per-router duplication |
| R6 | Consolidate 3 rate limiters into one parametrized limiter | API §9, SECURITY S7 | keep auth/admin limits identical |
| R7 | Slice `sqlalchemy_book_repo.py` (657 L) into catalog/content/search repos | CODE_QUALITY §7.2 | behind existing ports |
| R8 | Split `setup_features()` (846 L) into per-domain `wire_*()` functions | CODE_QUALITY §7.1, BACKEND §10 B1 | largest single refactor; requires DI-by-object not string (`dependencies.py:108`) first |
| R9 | Replace string-based DI with typed resolver | BACKEND B3 | prerequisite to R8 |
| R10 | Split long handlers: `categories_handler.py` (600 L), admin TG handlers | FRONTEND F6 | |

### Phase 2 — Capability refactors (behavior change, high value)

| # | Task | Source | Notes |
|---|---|---|---|
| R11 | Finish legacy→central user cutover; drop `users`/`users_profiles` legacy tables in one alembic revision | DEPENDENCY §6, DATABASE §5 | dual-write gate until 100% migrated |
| R12 | Add application cache (roles/permissions, catalog hot rows) Redis-backed TTL | PERFORMANCE P1 | enables R13’s query load drop |
| R13 | Add ORM relationships + `selectin` eager loading to legacy tables; adopt `ondelete` FKs | DATABASE §3, PERFORMANCE P2 | kills N+1 hand-joins |
| R14 | Add composite indexes on hot columns (book_requests status+created_at, review_helpful, reader_notes, daily_download_queue, notifications) | DATABASE §4, PERFORMANCE P3 | run via alembic |
| R15 | Keyset pagination on large tables | PERFORMANCE P4, API §9 | |
| R16 | Shared `asyncio.Semaphore` across harvest/download fan-out | PERFORMANCE P5 | |
| R17 | Permission-scoped admin authorization (`user:delete`, `book:moderate`) | SECURITY S2 | replace role-flag checks |

### Phase 3 — Hardening

| # | Task | Source |
|---|---|---|
| R18 | Tenant guard wrapper on every worker loop (ContextVar push/pop + assertion) | SECURITY S6, BACKEND B5 |
| R19 | Migrate JWT to ES256 or enforce 256-bit HS256 secret rotation | SECURITY S1 |
| R20 | Path-traversal guards on backup/content routes; stream large archives | SECURITY S4, PERFORMANCE P8 |
| R21 | Auth-event audit rows (login success/failure, TOTP reset, API-key revoke) | SECURITY S5 |
| R22 | Add Telegram bot handler tests (0% → target) | FRONTEND F1 |
| R23 | API versioning (`/v1/`) with shim | API §9, SECURITY S8 |
| R24 | Verify read-replica routing separation with a test | PERFORMANCE P6 |

---

## Dependency Ordering

```
R1-R4 (parallel, safe)
   └─ R8 requires R9
R5,R6,R7,R10 (parallel)
   └─ R8 (isolated by R9)
   └─ R11 (after R8; touches bootstrap)
R12,R13,R14,R15,R16 (parallel after R8)
   └─ R17 (after R11)
R18-R24 (hardening; R22 independent, R23 depends on R5+R17)
```

## Expected Outcomes

- `setup_features()` 846 L → per-domain wiring modules (<120 L each).
- Legacy/central tables merged → single user domain.
- N+1 joins eliminated; hot queries index-backed.
- One rate limiter, one pagination envelope, one auth model.
- Worker loops tenant-safe; admin fully permission-scoped.

## Success Metrics

- `mypy` clean, `ruff` clean, import-linter contract passes in CI.
- Backend test suite (108 files) still green after each phase.
- Boot time of `setup_features` reduced ≥30% via lazy loading (PERFORMANCE P9).

---

## Severity / Impact / Recommendation Register

Each `R#` below carries forward the finding's severity and impact from its source report, and the action above is the recommendation.

| # | Severity | Impact | Source (report §) |
|---|---|---|---|
| R1 | low | removes dead code; reduces review surface | DEPENDENCY §4 |
| R2 | low | removes duplicate suites; single test source of truth | CODE_QUALITY §5 |
| R3 | low | better navigability; no behavior change | API §9 |
| R4 | low | keeps acyclicity + no-secret invariants enforced | DEPENDENCY §8, SECURITY S9 |
| R5 | medium | removes per-router duplication; consistent contract | API §9 |
| R6 | medium | uniform rate limiting across endpoints | API §9, SECURITY S7 |
| R7 | high | kills N+1 in catalog; smaller adapter | CODE_QUALITY §7 |
| R8 | high | unblocks all parallel feature work; lower merge conflict | CODE_QUALITY §7.1 |
| R9 | medium | type-safe DI; fails at compile not runtime | BACKEND B3 |
| R10 | low | splits monolith handlers | FRONTEND F6 |
| R11 | high | single user domain; removes dual-write risk | DEPENDENCY §6, DATABASE §5 |
| R12 | high | big DB-load reduction on hot reads | PERFORMANCE P1 |
| R13 | high | eliminates N+1 hand-joins | DATABASE §3, PERFORMANCE P2 |
| R14 | high | removes full scans on hot columns | DATABASE §4, PERFORMANCE P3 |
| R15 | medium | stable pagination on large tables | PERFORMANCE P4 |
| R16 | medium | bounded external call concurrency | PERFORMANCE P5 |
| R17 | high | least-privilege admin authorization | SECURITY S2 |
| R18 | high | prevents cross-tenant leakage | SECURITY S6, BACKEND B5 |
| R19 | medium | stronger token signing posture | SECURITY S1 |
| R20 | medium | closes path-traversal; verifies backup at scale | SECURITY S4, PERFORMANCE P8 |
| R21 | low | auditability of auth events | SECURITY S5 |
| R22 | high | covers untested Telegram surface | FRONTEND F1 |
| R23 | medium | safe API evolution across clients | API §9, SECURITY S8 |
| R24 | low | confirms read/write pool separation | PERFORMANCE P6 |

*Severity/impact are carried from the source report's findings tables (which are `EXTRACTED` for structural facts, `INFERRED` for judgments).*
