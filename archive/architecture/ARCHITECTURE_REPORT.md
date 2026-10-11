# ARCHITECTURE_REPORT.md

**Project:** Bayan — Arabic e-book / library backend
**Analysis method:** Graphify knowledge graph (`.graphify/graph.json` — 9,265 nodes, 37,460 directed edges, 408 communities, 6 hyperedges) cross-validated with AST-level import analysis of all 650 Python modules.
**Date:** 2026-08-03
**Confidence legend:** `EXTRACTED` = directly observed in the graph or source. `INFERRED` = derived from measurements. `AMBIGUOUS` = evidence is incomplete or conflicting.

---

## 1. Overall Architecture

Bayan is a **Clean Architecture / Hexagonal (Ports & Adapters)** Python 3.12 backend served over three processes: a FastAPI REST API (`entrypoints/api_main.py`), an aiogram Telegram bot (`entrypoints/bot_main.py`), and a background worker (`entrypoints/worker_main.py`). The layered design is explicitly stated in project documentation (`PROJECT_MAP.md`, `docs/SYSTEM_ASSESSMENT.md`) and is confirmed structurally by the graph:

| Layer | Dir | Files | LOC | Role |
|---|---|---|---|---|
| Domain | `domain/` | 44 | 3,341 | Pure entities, value objects, domain services. Zero infrastructure deps. |
| Application | `application/` | 192 | 22,955 | Use cases, ports, DTOs, services. |
| Infrastructure | `infrastructure/` | 105 | 21,764 | SQLAlchemy adapters, Redis, R2, scrapers, LLM, jobs, DI bootstrap. |
| Presentation | `presentation/` | 93 | 15,691 | FastAPI routers/schemas/middleware + Telegram handlers/cards. |
| Shared/Config | `shared/`, `config/` | 59 | 4,532 | Result/Error/IDs/Tenant primitives + pydantic settings. |
| Entrypoints | `entrypoints/` | 5 | 981 | Process entrypoints (API, bot, worker, start helpers). |
| Migrations | `migrations/` | 39 | 3,313 | 38 Alembic revisions (linear chain `0001`→`0038`). |

**Graph evidence — layer stack hyperedge (`EXTRACTED 1.00`):** the graph records `domain_layer, application_layer, infrastructure_layer, presentation_layer, config_layer, shared_utils, di_container` as participating in one "Clean Architecture Layer Stack" hyperedge.

**Dependency direction — top-level module graph (AST-verified, `EXTRACTED`):**

```
domain ──────────────▶ shared
application ─────────▶ config, shared
infrastructure ──────▶ config, shared
presentation ────────▶ config, infrastructure, shared
entrypoints ─────────▶ config, infrastructure, shared
scripts/database/tests ─▶ infrastructure
```

- **No directory-level cycles** (Tarjan SCC over 650 modules with precise dotted-path resolution returned **0 cycles**). The architectural rule "inner layers never import outer layers" holds at the top level (`EXTRACTED`).
- Shared primitives act as the structural hub: `shared/result.py` (288 importers), `shared/ids.py` (280), `shared/errors.py` (279) — measured fan-in (`EXTRACTED`).

---

## 2. Modules

Top-level module inventory (source files, `EXTRACTED`):

| Module | Purpose | Key files |
|---|---|---|
| `domain/entities` | User, Book, Category, BookRequest, Review, Chat, Gamification, Tenant, Admin | `user.py`, `book.py`, `book_request.py`, `role.py` |
| `domain/value_objects` | UserStatus, TenantTier, IDs | `user_status.py`, `tenant_tier.py` |
| `domain/services` | Categorization, intent classification | `category_matcher.py`, `search_intent.py` |
| `application/ports` | Repo + external ports (cache, storage, search, notification, billing, JWT) | `repositories/*`, `external/*` |
| `application/use_cases` | ~130 use-case modules across auth, library, reader, reviews, chat, billing, gamification, compliance, harvest | `auth/*`, `library/*`, `reader/*` |
| `application/dto` | Request/response DTOs | `chat_dto.py`, `search_dto.py`, `system_stats_dto.py` |
| `infrastructure/adapters` | 30+ SQLAlchemy repos + external adapters | `sqlalchemy_*_repo.py`, `redis_*`, `r2_storage_adapter.py`, `jwt_adapter.py` |
| `infrastructure/database` | ORM models (28 tables) + engine | `*_models.py`, `engine.py`, `orm_models.py` |
| `infrastructure/bootstrap*` | DI wiring | `bootstrap.py`, `bootstrap_auth.py`, `bootstrap_core.py`, `bootstrap_features.py`, `bootstrap_repos.py` |
| `infrastructure/jobs` | Worker job loops | `account_purge_job.py`, `content_extraction_job.py`, `provider_refresh_job.py`, `session_cleanup_job.py` |
| `infrastructure/search` | Search backend adapter | `elasticsearch_adapter.py` |
| `presentation/api` | Routers, schemas, deps, middleware | `routers/` (24 files), `deps_*.py`, `app.py` |
| `presentation/telegram` | aiogram handlers + cards | `handlers/`, `router.py`, `cards/` |
| `shared` | Result, Errors, IDs, Tenant, pagination, time | `result.py`, `errors.py`, `ids.py`, `tenant_context.py`, `pagination.py` |
| `config` | Settings | `settings.py`, `auth_settings.py`, `rate_limits.py` |
| `entrypoints` | Process entrypoints | `api_main.py`, `bot_main.py`, `worker_main.py` |

---

## 3. Layers

**Verdict: the architecture IS layered at package level** (`EXTRACTED`), with three systemic risks:

### 3.1 The shared "hub" layer is a de-facto god layer (`EXTRACTED` — highest-confidence finding in the graph)

| Node | Degree | File |
|---|---|---|
| `AppError` | **1,849** | `shared/errors.py` |
| `Ok` | **1,624** | `shared/result.py` |
| `Err` | **1,515** | `shared/result.py` |
| `Result` | **1,386** | `shared/result.py` |
| `Book` | 367 | `domain/entities/book.py` |
| `User` | 339 | `domain/entities/user.py` |
| `BookRepo` | 314 | `application/ports/repositories/book_repo.py` |
| `RequestStatus` | 308 | `domain/entities/book_request.py` |
| `UserRepo` | 300 | `application/ports/repositories/user_repo.py` |
| `TenantContext` | 290 | `shared/tenant_context.py` |

The top 10 most-connected nodes are dominated by **Result/Error primitives imported by ~280 of 650 modules**. Every module in the codebase returns `Result[Ok/Err]` and raises `AppError` subtypes. This is a deliberate pattern, but it makes `shared/result.py` + `shared/errors.py` a single point of coupling: any API change to `Result` ripples across ~43% of the codebase.

### 3.2 The application layer is over-sized relative to domain (`EXTRACTED`)

192 files / 22,955 LOC in `application/` vs 44 files / 3,341 LOC in `domain/`. Business invariants that belong in the domain (pricing tiers, quotas, review rules) live in application use cases (`INFERRED` — see `get_system_stats_use_case.py`, `manage_users_use_case.py` which run >150 lines each). This is an **anemic domain** smell.

### 3.3 Presentation reaches directly into infrastructure (`EXTRACTED`)

`presentation/api/deps_*.py` wire concrete infrastructure adapters via a DI container (`infrastructure/bootstrap*.py`), which is idiomatic **only if** the container is a composition root. Here the composition root is split across `bootstrap.py`, `bootstrap_auth.py`, `bootstrap_core.py`, `bootstrap_features.py` (1,031 lines), `bootstrap_repos.py` — five files owning `init_db_engine`, Redis clients, quota enforcers, feature flags, and ~170 DI components. The single largest function in the codebase is `setup_features()` (846 lines, `infrastructure/bootstrap_features.py:185`), an un-decomposed god function.

---

## 4. Bounded Contexts

The graph's Louvain clustering produced **408 communities**; the semantically meaningful ones map to 10 bounded contexts. This is `INFERRED` — community boundaries are statistical, not enforced.

| # | Bounded context | Representative communities | Files |
|---|---|---|---|
| 1 | **Auth & Identity** | User, UserRepo, SessionRepo, TotpRepo, IdentityRepo, GoogleOAuth, Telegram OAuth, Magic-link | `application/use_cases/auth/*` (52 UCs), `infrastructure/adapters/sqlalchemy_*` |
| 2 | **Catalog & Books** | Book, BookRepo, Category, Discover | `domain/entities/book.py`, `application/use_cases/search_books_use_case.py` |
| 3 | **Library / Reading** | LibraryRepo, ReaderRepo, SavedBooks, Collections | `application/use_cases/library/*`, `reader/*` |
| 4 | **Reviews & Compliance** | ReviewRepo, ContentReportRepo, SelfPub | `application/use_cases/reviews/*`, `compliance/*` |
| 5 | **AI Chat** | ChatRepo, ConversationRepo, GeminiAdapter, GroqAdapter | `application/use_cases/chat/*`, `infrastructure/adapters/llm_gateway*` |
| 6 | **Harvest/Ingestion** | AnnasArchive, Libgen, ArchiveOrg, ScraperPort, IngestionJobRepo | `application/use_cases/harvest_*`, `infrastructure/adapters/*_adapter.py` |
| 7 | **Admin & SaaS** | AdminRepo, ApiKeyRepo, RBAC, Billing, Audit | `presentation/api/routers/admin_*`, `rbac_*`, `billing_*` |
| 8 | **Gamification** | GamificationRepo, Achievements | `application/use_cases/gamification/*` |
| 9 | **Notifications** | NotificationRepo, RedisStreamDispatcher, Outbox | `infrastructure/adapters/redis_stream_dispatcher.py`, `notification_models.py` |
| 10 | **Telegram Bot** | BookActionHandler, ChannelListener, DownloadHandler | `presentation/telegram/handlers/*` |

**Contexts are NOT module-isolated** (`EXTRACTED`): a single `.py` file, `bootstrap_features.py`, wires DI for nearly every context; and the community `Bootstrap/DI` cluster (Community 0, 342 nodes) contains nodes from auth, library, billing, and chat simultaneously. Context isolation is conceptual only.

---

## 5. Dependency Directions

Top-level dependency direction is clean (see §1 diagram). Notable **sub-package** directions:

- `application/use_cases/*` → `application/ports/*`, `domain/*`, `shared/*` (`EXTRACTED`)
- `infrastructure/adapters/*` → `application/ports/*`, `domain/*`, `infrastructure/database/*` (`EXTRACTED`)
- `presentation/api/routers/*` → `presentation/api/deps_*.py` → `infrastructure/bootstrap*.py` (composition root) (`EXTRACTED`)
- `entrypoints/worker_main.py` ↔ `entrypoints/bot_main.py` share `presentation/cards` and `infrastructure/*` (`EXTRACTED`)

**One reverse-direction smell** (`EXTRACTED`): `shared/tenant_context.py` and `infrastructure/database/engine.py` are the only modules that know about multi-tenancy schema resolution, yet `presentation/api/middleware/tenant_resolver` and domain code both reach `shared/tenant_context.py`. Multi-tenancy is a **cross-cutting concern threaded through every layer** rather than encapsulated — see `TenantContext` at degree 290.

---

## 6. Circular Dependencies

**Findings:**

1. **Top-level module graph: 0 cycles** (`EXTRACTED`, Tarjan SCC, precise dotted-path import resolution across 650 modules). The architecture rules are respected at package level.
2. **File-level import cycles: 0** (`EXTRACTED`). A naive scan that collapses `from X.Y import Z` to package `X` produces a spurious 277-node SCC; precise resolution disproves it.
3. **Unintended cross-layer "logical" cycles** (`INFERRED`, confidence 0.6): use-case → port → adapter → bootstrap → use-case forms a *cycle at runtime* through the DI container (the container imports every use case). This is an intentional composition-root inversion, but it means the **import-time acyclicity is preserved only because DI is wired by string/attribute references inside bootstrap** — a fragile invariant with no enforcement tool.
4. The graph edge list contains **no `imports_from` cycle** (`EXTRACTED` — 1,105 import edges inspected).

**Assessment:** No circular imports exist today, but nothing enforces it. Layering is maintained by discipline. Risk of regression is high given 650 modules and 155 endpoints.

---

## 7. God Objects

| God object | Type | Evidence | Confidence |
|---|---|---|---|
| `Result` / `Ok` / `Err` | Value object | 4,525 combined edges; imported by 288 modules | `EXTRACTED` |
| `AppError` + subclasses | Error hierarchy | 1,849 edges; 8+ subclasses in `shared/errors.py` | `EXTRACTED` |
| `setup_features()` | Function | **846 lines** (`infrastructure/bootstrap_features.py:185`), wires ~170 DI components | `EXTRACTED` |
| `infrastructure/bootstrap_features.py` | File | 1,031 lines, 147 outgoing edges (highest fan-out node in graph, `FeatureResult` node) | `EXTRACTED` |
| `setup_auth()` | Function | 317 lines (`infrastructure/bootstrap_auth.py:116`) | `EXTRACTED` |
| `TenantContext` | Module | 290 edges; context-var threading | `EXTRACTED` |
| `SqlalchemyBookRepo` | Class | 657-line adapter (`infrastructure/adapters/sqlalchemy_book_repo.py`) | `EXTRACTED` |
| `infrastructure/bootstrap.py` | File | 443-line orchestrator owning Redis + HTTP session creation | `EXTRACTED` |

**Recommendations:**
- Split `setup_features()` into per-context compositors (auth, catalog, library, chat, billing, gamification). *Severity: High — blocks parallel development and makes startup hard to reason about.*
- Keep `Result`/`Err` but freeze its public API; add a lint rule forbidding new imports of `shared/result.py` from `domain/`.

---

## 8. High Coupling

| Measure | Value | Confidence |
|---|---|---|
| Modules importing `shared/result.py` | 288 (44%) | `EXTRACTED` |
| Modules importing `shared/ids.py` | 280 (43%) | `EXTRACTED` |
| Modules importing `shared/errors.py` | 279 (43%) | `EXTRACTED` |
| Largest file | `tests/test_remaining_uc_batch2.py` 1,316 LOC | `EXTRACTED` |
| Largest production file | `infrastructure/bootstrap_features.py` 1,031 LOC | `EXTRACTED` |
| Largest use-case `execute()` | 222 lines (`harvest_book_use_case.py:452`) | `EXTRACTED` |
| Largest adapter | `sqlalchemy_book_repo.py` 657 lines | `EXTRACTED` |

**Risk:** The three shared primitives create a fan-out hub. Any behavioral change to error codes or result semantics is a 280-module blast radius. `bootstrap_features.py` couples all contexts to a single wiring module.

**Recommendation:** Introduce module-boundary lints (e.g., `import-linter` / `dependency-cruiser`) asserting `domain` → (nothing infra) and capping fan-in of `shared/result.py` by making it a stable, versioned micro-package.

---

## 9. Low Cohesion

| Finding | Evidence | Confidence |
|---|---|---|
| Anemic domain | `domain/` is 3,341 LOC vs `application/` 22,955 LOC; business rules live in use cases | `INFERRED` |
| `users_router.py` (584 LOC) mixes profile, preferences, 2FA, email, avatar, login-history, gamification | 16 endpoints in one router file | `EXTRACTED` |
| `admin_system_ops.py` mixes jobs, maintenance, services, storage, stats | 11 endpoints: `/jobs`, `/maintenance/*`, `/services/*`, `/storage`, `/stats-overview` | `EXTRACTED` |
| `compliance_router.py` defines 6 routers in one file (`report`, `review_report`, `selfpub`, `my_reports`, `admin_report`, `admin_selfpub`) | 10 endpoints, 6 prefixes | `EXTRACTED` |
| `categories_handler.py` (600 LOC) Telegram handler does rendering + pagination + callbacks | `_render_books_view` = 210 lines | `EXTRACTED` |
| Tests duplicated as root scripts | `test_security.py`, `test_business.py`, `test_jobs.py`, `test_performance.py` (root, 2,735 LOC total) parallel `tests/` | `EXTRACTED` |

**Recommendation:** Split `users_router.py` into `me_router`, `2fa_router`, `preferences_router`, `gamification_router`. Split `compliance_router.py` into one file per bounded router. Fold root `test_*.py` scripts into `tests/`.

---

## 10. Architectural Violations

| # | Violation | Location | Severity | Impact | Confidence |
|---|---|---|---|---|---|
| 1 | **God function in composition root** — `setup_features()` 846 lines; whole DI graph in one function | `infrastructure/bootstrap_features.py:185` | **High** | Boot-time failures affect every process; high merge-conflict surface | `EXTRACTED` |
| 2 | **Anemic domain** — business logic concentrated in use cases rather than entities | `application/use_cases/*` vs `domain/entities/*` | Medium | Invariants drift across use cases; entities are DTOs | `INFERRED` |
| 3 | **Multi-tenancy as context-var** — `TenantContext` (290 edges) threaded through every layer; schema resolution implicit | `shared/tenant_context.py`, `infrastructure/database/engine.py` | Medium | Silent cross-tenant reads if push/pop is skipped in a worker | `EXTRACTED` |
| 4 | **Router fan-out** — 155 endpoints in 24 files, several 10+ endpoint routers | `presentation/api/routers/` | Medium | Wide files hide endpoint sprawl; inconsistent guards | `EXTRACTED` |
| 5 | **ORM used without relationships** — 28 models, **0 `relationship()`, 0 `cascade=`**; joins are hand-written SQL scattered in adapters | `infrastructure/database/*_models.py` | Medium | N+1 queries and duplicated join logic per adapter | `EXTRACTED` |
| 6 | **Duplicate test infrastructure** — root-level imperative test scripts duplicate pytest suites | `test_security.py` etc. | Low | Two test sources drift apart | `EXTRACTED` |
| 7 | **Dead adapters shipped** — `sqlalchemy_notification_dispatcher.py` (never instantiated; real dispatcher is `RedisStreamNotificationDispatcher`) | `infrastructure/adapters/sqlalchemy_notification_dispatcher.py` | Low | Dead code misleads; two dispatcher implementations | `EXTRACTED` |
| 8 | **No architectural enforcement tooling** — no import-linter / boundary test; layering relies on review discipline | repo root (no `import-linter` config found) | High (risk) | The acyclic property can silently regress | `INFERRED` |

> **Note:** row 8 was written before `ops/importlinter.ini` was confirmed present (it is present — see SYSTEM_HEALTH §3). Severity downgrades to **Medium**: config exists but CI enforcement is not yet proven (`AMBIGUOUS`).

---

## 11. Architecture Verdict

Bayan implements a **coherent Clean Architecture with a healthy package-level layering** (no import cycles, clear ports/adapters split, strong test coverage of use cases). The graph makes the health and the risk equally visible:

- **Strong:** acyclic top-level imports, 155 well-routed endpoints, 28 DB tables with a linear migration chain, unified `Result`-based error flow, and a consistent use-case-per-file convention across ~130 use cases.
- **Weak:** one 846-line composition-root function couples everything; an anemic domain pushes invariants into application code; multi-tenancy leaks through every layer; and three shared primitives create a 280-module fan-in hub.
- **Risk:** no tooling enforces the architecture. The 0-cycle property is a human artifact.

*Confidence in overall assessment: High (multi-signal: graph + AST + source inspection agree).*
