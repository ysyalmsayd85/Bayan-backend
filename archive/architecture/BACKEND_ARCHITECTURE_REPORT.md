# BACKEND_ARCHITECTURE_REPORT.md

**Project:** Bayan backend
**Method:** Layer walkthrough of `entrypoints/`, `presentation/`, `application/`, `domain/`, `infrastructure/`, `shared/`, `config/` with Graphify graph evidence (`.graphify/graph.json`: 9,265 nodes / 37,460 edges / 408 communities / 6 hyperedges) and AST import analysis.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Layer Model (Hexagonal / Clean Architecture)

| Layer | Contents | Depends on | Import fan-out allowed |
|---|---|---|---|
| `entrypoints/` | `server.py`, `bot_main.py`, `worker_main.py`, job runners | everything | composition root |
| `presentation/` | FastAPI routers (29 files, 143 routes), Telegram handlers, Pydantic schemas, cards | application, infrastructure, shared | inner layers only |
| `application/` | use_cases (60+), ports (repositories/interfaces), admin | domain, shared, config | — |
| `domain/` | entities, value objects | shared | — |
| `infrastructure/` | database (13 model modules + engine), adapters (scrapers, LLM, storage, auth), jobs, redis, events | config, shared | — |
| `shared/` | result, errors, ids, tenant_context, time_utils, text_normalize | none (leaf) | — |
| `config/` | settings (pydantic-settings) | — | leaf-ish |

`EXTRACTED` — no upward imports at top level; layer boundaries hold structurally.

## 2. Dependency Direction (verified acyclic)

`entrypoints → presentation → application → domain → shared` and `infrastructure → config/shared`; `application → config/shared` only. AST-level Tarjan over 650 modules found **0 file-level import cycles** (`EXTRACTED`).

**Runtime DI cycle (INFERRED, 0.6):** `application` ports are implemented in `infrastructure`, wired by `bootstrap_features.py` (which imports all use cases). The dependency graph is acyclic on disk but forms a runtime cycle through the composition root. Breaking the composition root breaks everything — hence the bootstrap god-function priority (CODE_QUALITY_REPORT §7.1).

## 3. Composition Root

- `infrastructure/bootstrap_features.py` `setup_features()` (846 lines) wires all repos, use cases, workers, adapters, and feature flags into one function (`EXTRACTED`).
- DI is convention-based string resolution (`resolve_dep(container, Port, "Name")` in `presentation/api/dependencies.py:108`) (`EXTRACTED`) → routers are coupled to container internals by naming convention (DEPENDENCY_REPORT §7).

## 4. Domain Model

- `domain/` holds entities and value objects (User, Book, Review, Conversation, ...) (`EXTRACTED`).
- **Domain purity:** domain entities avoid SQLAlchemy (`EXTRACTED` — no ORM imports in `domain/`); persistence maps entities ↔ models in adapters.
- Result/error style: functions return `Result[T]` (`shared/result.py`, 288 importers) and raise/return `AppError` subclasses (`shared/errors.py`, 279 importers) (`EXTRACTED`).

## 5. Presentation Layer

- FastAPI routers (143 endpoints) + WebSocket + Pydantic schemas + Telegram bot (`EXTRACTED`).
- Router-to-use-case calls flow through dependencies resolved from the container; no router instantiates adapters directly (`EXTRACTED` — graph shows routers → `dependencies.py` → ports).
- Telegram: 13 handlers behind middleware; bot surface is separate from HTTP (`EXTRACTED`).

## 6. Application Layer

- 60+ use cases in `application/use_cases/`; ports in `application/ports/` (`EXTRACTED`). Use cases orchestrate ports + shared services; large orchestrators noted (harvest, index_channel_document) (CODE_QUALITY §1).
- Admin feature area lives in `application/admin/` (manage_users_use_case.py 577 lines) (`EXTRACTED`).

## 7. Infrastructure Layer

- DB: `create_async_engine` pool (pool_size + overflow 15, recycle 3600), read replica engine (`EXTRACTED`, engine.py:70/89).
- Adapters: scrapers (BaseScraperAdapter family — graph Community 27), LLM gateways (groq/gemini), storage (r2/boto3), auth (argon2/joserfc), notifications (Redis stream) (`EXTRACTED`).
- Jobs: `infrastructure/jobs/`; worker loops in `worker_main.py` (`EXTRACTED`).

## 8. Runtime Processes (deployment view, `INFERRED`)

1. `entrypoints/server.py` — FastAPI/uvicorn HTTP+WS API.
2. `entrypoints/bot_main.py` — aiogram Telegram bot.
3. `entrypoints/worker_main.py` — async job workers (ingestion, daily download, discovery, notifications, admin jobs).
4. Side infra: Postgres (asyncpg), Redis (streams/rate-limit/cache), R2/S3 (objects), LLM providers.

All three processes share the same bootstrap (`setup_features`) and config (`EXTRACTED`).

## 9. Strengths

- Clean, consistent layering with disciplined naming (`EXTRACTED`).
- Acyclic import graph + no runtime blocking calls in async paths (PERFORMANCE §1).
- Port/adapter split with real seams for test doubles (`EXTRACTED`).
- Migration chain linear and deterministic (DATABASE §6).

## 10. Architecture Findings

| # | Finding | Severity | Confidence |
|---|---|---|---|
| B1 | God-function composition root (846-line `setup_features`) | high | `EXTRACTED` |
| B2 | Runtime DI cycle hidden inside composition root | medium | `INFERRED` |
| B3 | String-based DI resolution couples routers to container | medium | `EXTRACTED` |
| B4 | Legacy vs central auth duality | high | `EXTRACTED` |
| B5 | Tenant resolution via ContextVar (cross-tenant leak risk in workers) | high | `INFERRED` |
| B6 | No application-level cache (perf P1) | high | `INFERRED` |
| B7 | 9 dead modules add conceptual load | low | `EXTRACTED` |

### Impact & remediation

| # | Impact | Recommendation |
|---|---|---|
| B1 | Every new feature must be threaded through one function; high merge-conflict surface | Split into per-domain `wire_*()` functions (REFACTORING R8) |
| B2 | On-disk acyclicity hides a runtime cycle; boot-order bugs surface only at startup | Type the DI container; add boot-time wiring test (R9) |
| B3 | Renaming a port silently breaks routers at runtime | Replace string resolution with typed resolver (R9) |
| B4 | Two user domains diverge; auth behavior is dual-path | Finish cutover, drop legacy tables (R11) |
| B5 | Worker forgetting tenant push can cross-tenant leak | Tenant-guard wrapper per worker loop (R18) |
| B6 | Roles/permissions/catalog recomputed per request | Redis-backed TTL cache (R12) |
| B7 | Dead code inflates review and onboarding | Delete (R1) |

Full remediation in REFACTORING_PLAN.md.
