# SYSTEM_HEALTH_REPORT.md

**Project:** Bayan backend
**Method:** Repo-wide health snapshot derived from graph analysis (`.graphify/graph.json`), CI config (`.github/workflows/`), ops tooling (`ops/`), docs assessment (`docs/SYSTEM_ASSESSMENT.md`), and static scans from the sibling reports. This is a **static/readiness** report, not a runtime uptime report.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Deployment Topology (`INFERRED`)

| Process | Entrypoint | Stack | Purpose |
|---|---|---|---|
| API | `entrypoints/api_main.py` | FastAPI + uvicorn | HTTP + WS API |
| Bot | `entrypoints/bot_main.py` | aiogram | Telegram bot |
| Workers | `entrypoints/worker_main.py` | asyncio | ingestion, daily download, discovery, notifications, admin jobs |
| DB | Postgres (asyncpg) | engine pool + read replica | persistence |
| Cache/Streams | Redis | rate-limit, notifications | infra |
| Objects | R2/S3 (boto3) | storage | book content/backups |

## 2. CI/CD (`EXTRACTED`)

- Workflows present: `backend.yml`, `ci.yml`, `frontend.yml`.
- Backend CI: ruff lint, ruff format, mypy, trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files; husky + lint-staged for frontend (`docs/SYSTEM_ASSESSMENT.md` §"Active hooks").
- **Gap (`AMBIGUOUS`):** no evidence of dependabot/renovate, release tagging, or deploy pipeline in-repo.

## 3. Quality Gates

| Gate | Status | Confidence |
|---|---|---|
| Import-linter layer contract (presentation→application→domain→shared; domain zero third-party deps) | **Configured** in `ops/importlinter.ini` | `EXTRACTED` |
| Backend test suite | 108 test files in `tests/` | `EXTRACTED` |
| Telegram bot test coverage | 0% | `EXTRACTED` |
| Frontend coverage (external repo) | 60% statements, passes threshold | `EXTRACTED` |
| Type checks (backend) | mypy configured in CI | `EXTRACTED` |
| Graph acyclicity | 0 import cycles (AST-verified) | `EXTRACTED` |
| Dead code | 9 dead modules | `EXTRACTED` |

## 4. Known Gaps / Technical Debt Register (rollup)

| Domain | High | Medium | Low |
|---|---|---|---|
| Architecture | 846-line `setup_features`; legacy/central auth duality; tenant ContextVar leak risk | runtime DI cycle; string-DI | 9 dead modules |
| DB | sparse indexes; no cascades on legacy tables | N+1 joins; keyset pagination | single-schema tenancy by design |
| API | — | no versioning; 3× rate limiters; pagination duplication | compliance_router 6-in-1 |
| Security | admin role-flag authz; HS256 | path traversal risk; no auth-event audit | test-fixture secrets only |
| Performance | no app cache; hand-written joins | OFFSET pagination; unbounded harvest fan-out | public rate limit |
| Frontend | Telegram untested | 40% uncovered | Storybook/visual-regression missing |

## 5. Observability (`EXTRACTED`/`INFERRED`)

- `ops/prometheus/`, `ops/grafana/` configs committed; `prometheus-client`, `opentelemetry-*`, `sentry-sdk` in requirements → metrics/tracing/error tracking wired in `setup_metrics`/`setup_observability`.
- Admin metrics/monitoring routes exist (`admin_metrics_routes.py`, `admin_monitoring_reports.py`, `admin_system_health.py`) (`EXTRACTED`).
- Health endpoints: `presentation/api/routers/health.py` (liveness/readiness) (`EXTRACTED`).
- **Gap (`INFERRED`):** no evidence of alerting rules committed for the prometheus config beyond defaults.

## 6. Data Safety

- Alembic 38-revision linear chain, deterministic IDs (`EXTRACTED`).
- No backup/restore job verified against large datasets (PERFORMANCE P8) (`AMBIGUOUS`).
- Secret hygiene clean in prod code (SECURITY §4) (`EXTRACTED`).

## 7. Health Scorecard

| Dimension | Score (0-10) | Rationale |
|---|---|---|
| Architecture | 8.5 | clean hexagonal, acyclic; god-function debt |
| Testing | 7.5 | strong unit coverage; bot untested |
| Security | 7 | good posture; admin authz + JWT gaps |
| Performance | 6 | no cache, sparse indexes |
| Maintainability | 7 | consistent naming; duplication + monoliths |
| Observability | 8 | metrics/tracing/sentry + dashboards |
| Data integrity | 7 | good migrations; no cascades/relationships legacy |

## 8. Top 10 Remediation Priorities (see REFACTORING_PLAN.md for sequencing)

1. Split `setup_features()` composition root.
2. Finish legacy→central user auth cutover.
3. Add tenant guard to worker loops.
4. Add application cache (roles/permissions/catalog).
5. Consolidate rate limiters → one limiter.
6. Add composite indexes + relationships for legacy tables.
7. Adopt keyset pagination.
8. Permission-scoped admin authorization.
9. Delete 9 dead modules.
10. Add Telegram bot tests + auth-event audit rows.

## 9. Findings Register (severity / impact / recommendation)

| # | Finding | Severity | Impact | Recommendation |
|---|---|---|---|---|
| H1 | 846-line `setup_features()` composition root | high | single choke point for all wiring; merge conflicts | Split per domain (R8) |
| H2 | Legacy/central auth duality | high | divergent auth behavior, dual-write risk | Cut over, drop legacy (R11) |
| H3 | Tenant ContextVar unguarded in workers | high | potential cross-tenant leak | Guard wrapper (R18) |
| H4 | No application cache | high | redundant DB load per request | Redis TTL cache (R12) |
| H5 | Hand-written joins, no relationships (legacy) | high | N+1, duplicated query code | ORM relationships + eager load (R13) |
| H6 | Sparse composite indexes | high | full scans on hot columns | Add indexes (R14) |
| H7 | 3× rate limiter implementations | medium | drift risk, uneven protection | Consolidate (R6) |
| H8 | No API versioning | medium | breaking-change coordination across clients | Version API (R23) |
| H9 | Telegram bot 0% tested | high | silent regressions on secondary channel | Add tests (R22) |
| H10 | Admin role-flag authz | high | over-privileged admin routes | Permission-scoped checks (R17) |

*Confidence: health/readiness metrics `EXTRACTED`; severity/impact judgments `INFERRED`.*
