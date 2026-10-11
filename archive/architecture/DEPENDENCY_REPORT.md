# DEPENDENCY_REPORT.md

**Project:** Bayan backend
**Method:** Graphify import graph (`.graphify/graph.json`, `imports_from`/`uses`/`inherits` edges) + AST-level precise dotted-path import resolution across all 650 Python modules + `requirements.txt`/`pyproject.toml` inspection.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Module Dependencies

### Top-level module dependency graph (`EXTRACTED` — AST-verified, acyclic)

```
                  ┌──────────┐
                  │  shared  │ ◀─────────────── hub (result, errors, ids, tenant)
                  └────┬─────┘
                       ▲
          ┌────────────┼──────────────┬─────────────┐
          │            │              │             │
    ┌─────┴────┐ ┌─────┴─────┐ ┌──────┴─────┐ ┌────┴───────┐
    │  domain  │ │config     │ │ application│ │infrastructure
    └──────────┘ └───────────┘ └────────────┘ └────────────┘
                                     ▲              ▲
                                     │              │
                               ┌─────┴──────────────┴───┐
                               │      presentation      │
                               └───────────┬────────────┘
                                           │
                                      ┌────┴────┐
                                      │entrypoints│
                                      └─────────┘
```

- `domain → shared` only. `application → config, shared`. `infrastructure → config, shared`. `presentation → config, infrastructure, shared`. `entrypoints → config, infrastructure, shared`. **No upward imports** (inner → outer) exist at top level (`EXTRACTED`).

### Fan-in leaders (`EXTRACTED` — highest coupling)

| Module | Imported by | Percent of 650 | Role |
|---|---|---|---|
| `shared/result.py` | 288 | 44% | Result/Ok/Err |
| `shared/ids.py` | 280 | 43% | ID generators/newtypes |
| `shared/errors.py` | 279 | 43% | AppError hierarchy |
| `shared/time_utils.py` | 59 | 9% | clocks |
| `shared/tenant_context.py` | 43 | 7% | tenant ContextVar |
| `application/ports/repositories/user_repo.py` | 43 | 7% | User port |
| `application/ports/repositories/book_repo.py` | 36 | 6% | Book port |
| `presentation/api/dependencies.py` | 33 | 5% | DI hub |
| `config/settings.py` | 29 | 4% | settings |

### Fan-out leaders (`EXTRACTED`)

| Module | Out-edges | Role |
|---|---|---|
| `infrastructure/bootstrap_features.py` | 147 (`FeatureResult`) | Composition root |
| `presentation/api/deps_core.py` | 60+ | DI providers |
| `application/use_cases/harvest_book_use_case.py` | 45+ | Orchestrates 4 harvest sub-modules |
| `entrypoints/worker_main.py` | 30+ | Wires all job loops |

### Port → Adapter mapping (`EXTRACTED`)

Each `application/ports/repositories/*` port has exactly one primary SQLAlchemy adapter in `infrastructure/adapters/`, e.g.:
- `BookRepo` → `sqlalchemy_book_repo.py`
- `UserRepo` → `sqlalchemy_user_account_repo.py` / `sqlalchemy_user_repo.py`
- `SessionRepo` → `sqlalchemy_session_repo.py`
- `AdminRepo` → `sqlalchemy_admin_repo.py`
- `ReviewRepo` → `sqlalchemy_review_repo.py`
- `ChatRepo`/`ConversationRepo` → `sqlalchemy_chat_repo.py` / `sqlalchemy_conversation_repo.py`

**Exception — split port:** `UserRepo` has **two** adapters (`sqlalchemy_user_repo.py` legacy + `sqlalchemy_user_account_repo.py` central) (`EXTRACTED`). This is intentional during the auth migration (per module docstrings) but is the single riskiest dual-write surface in the codebase (`INFERRED`).

---

## 2. Package Dependencies

Runtime dependency set from `requirements.txt` (97 pinned entries; dev extras moved out of prod per `pyproject.toml` — see prior fix). Key families (`EXTRACTED`):

| Family | Packages | Used by |
|---|---|---|
| Web | fastapi, uvicorn, httptools, h11, anyio | `presentation/api` |
| DB | sqlalchemy, asyncpg, alembic | `infrastructure/database` |
| Bot | aiogram, aiohttp, aiodns | `presentation/telegram`, workers |
| Auth | authlib, argon2-cffi, cryptography, joserfc, email-validator | auth adapters |
| AI/LLM | groq, google-genai, openai(-ish), curl-cffi | `infrastructure/adapters/{groq,gemini,llm_gateway}` |
| Storage | boto3, botocore, r2 helpers | `r2_storage_adapter.py` |
| Scraping | beautifulsoup4, aiofiles, httpx, defusedxml | harvest adapters |
| Ops | prometheus-client, opentelemetry-\*, sentry-sdk | `setup_metrics`/`setup_observability` |

- `psycopg2-binary` was **removed from production deps** in the recent fix (`pyproject.toml`, `uv.lock`) — confirmed not present in the frozen prod set (`EXTRACTED`).
- Docker/ops also declares `redis` (via `Redis` in `redis.asyncio`), `docker-compose.yml` services (Redis, Postgres) (`EXTRACTED`).

---

## 3. Circular Imports

- **Top-level: 0 cycles.** File-level: **0 cycles** (`EXTRACTED` — Tarjan SCC over 650 modules, precise dotted-path resolution).
- A naive package-prefix scan produces a spurious 277-node SCC; precise resolution disproves it (`EXTRACTED`).
- **Runtime cycle via DI (`INFERRED`, confidence 0.6):** use-case → port → adapter → bootstrap → use-case. The composition root (`bootstrap_features.py`) imports every use case, so a *runtime* dependency cycle exists but is not visible to import analysis. Fragile — see architecture report.
- `entrypoints/bot_main.py` and `entrypoints/worker_main.py` are the only entrypoints that reference each other's shared deps indirectly through `presentation/` — **not** an import cycle (`EXTRACTED`).

---

## 4. Unused Modules

Modules with **zero import fan-in**, non-test, non-entrypoint, non-migration (`EXTRACTED`):

| Module | LOC | Status |
|---|---|---|
| `infrastructure/database/backfill_identities.py` | 136 | Dead — never imported |
| `infrastructure/database/tenant_schema.py` | 183 | Dead — never imported (tenant wiring is inline in `engine.py`/`bootstrap`) |
| `infrastructure/jobs/repo_comparison_job.py` | 41 | Dead — never imported, not wired into worker |
| `infrastructure/redis/sentinel.py` | 78 | Dead — never imported |
| `infrastructure/adapters/sqlalchemy_notification_dispatcher.py` | 76 | Dead — never instantiated; active path is `RedisStreamNotificationDispatcher` (`bootstrap_features.py:570`) |
| `audit.py` (root) | 422 | Dead — never imported |
| `chat.py` (root) | 66 | Dead — never imported |
| `export_code.py` (root) | 43 | Dead — never imported |
| `conftest.py` (root) | 53 | Dead (root-level; `tests/conftest.py` is the live one) |

Plus standalone CLI scripts that are run directly (not imported — expected): `simulate_endpoints.py`, `test_security.py`, `test_business.py`, `test_jobs.py`, `test_performance.py`, `run_security_audit.py`, `scripts/generate_erd.py`, `scripts/generate_openapi.py`, `scripts/sync_schema.py`, `run_server_bg.py`.

---

## 5. Dead Packages

No entire third-party package is unused (`EXTRACTED` — every major requirement maps to at least one adapter). `requirements.txt` includes transitive pins; `pyproject.toml` is the authoritative top-level list. No orphaned packages found.

---

## 6. Duplicate Functionality

| Duplication | Locations | Confidence |
|---|---|---|
| **Two user repo adapters** (legacy `users_profiles` vs central `user_accounts`) | `sqlalchemy_user_repo.py` + `sqlalchemy_user_account_repo.py` | `EXTRACTED` |
| **Two notification dispatchers** (one dead) | `sqlalchemy_notification_dispatcher.py` (dead) + `redis_stream_dispatcher.py` (live) | `EXTRACTED` |
| **Rate limit logic** implemented 3× | `rate_limiter.py` (generic), `auth_rate_limiter.py`, `admin_rate_limiter.py` (auth file states "matches logic in rate_limiter.py for consistency") | `EXTRACTED` |
| **Root-level test scripts** duplicate pytest suites | `test_security.py`, `test_business.py`, `test_jobs.py`, `test_performance.py` vs `tests/` | `EXTRACTED` |
| **Text normalization** previously duplicated; consolidated | `shared/text_normalize.py` (referenced in `search_books_use_case.py` docstring as DRY fix) | `EXTRACTED` (fix verified) |
| **6 routers in one file** | `compliance_router.py` (`report`, `review_report`, `selfpub`, `my_reports`, `admin_report`, `admin_selfpub`) | `EXTRACTED` |
| **Scraper boilerplate** | `annas_archive_adapter.py`, `libgen_adapter.py`, `archive_org_adapter.py`, `foulabook_adapter.py` share `BaseScraperAdapter` (graph Community 27 `BaseScraperAdapter`) | `EXTRACTED` (shared base mitigates) |

---

## 7. Hidden Coupling

| Hidden coupling | Evidence | Confidence |
|---|---|---|
| **Tenant context-var threading** — `shared/tenant_context.py` (290 graph edges) read inside repos, use cases, and jobs with no explicit parameter | schema resolution happens via `ContextVar` (`tenant_context.py:40`), invisible at call sites | `EXTRACTED` |
| **DI by string name** — `resolve_dep(container, Port, "Name")` (`presentation/api/dependencies.py:108`) couples routers to container internals by convention | refactor of `bootstrap_features.py` silently breaks DI | `EXTRACTED` |
| **Shared `Base`/`BaseModel`** — every ORM model inherits one `Base` (`infrastructure/database/models.py`), so schema changes are global | `BaseModel` node has 196 in-edges (graph) | `EXTRACTED` |
| **`utc_now`/`FakeClock`** — `shared/time_utils.py` injected by module attribute in tests and prod (graph: `FakeClock` 192 edges) | clock seams are static, not dependency-injected | `EXTRACTED` |
| **SQL spelled by hand in adapters** — 0 ORM `relationship()` means join logic is duplicated per adapter (see DATABASE_REPORT) | 28 models, 0 relationships | `EXTRACTED` |

---

## 8. Dependency Graph

See `VISUALS.md` for exports. Key graph metrics (`EXTRACTED`):

- **9,265 nodes, 37,460 directed edges, 408 communities, 6 hyperedges.**
- Edge mix: `uses` 25,551 · `method` 3,115 · `rationale_for` 2,679 · `contains` 2,646 · `calls` 1,675 · `imports_from` 1,105 · `inherits` 391 · `references` 188.
- Confidence: INFERRED 25,622 · EXTRACTED 11,836 · AMBIGUOUS 2.
- The graph's community structure mirrors modules: 408 communities ≈ per-file/per-domain clusters (Community 0 = errors, 1 = user mappers, 2 = UserRepo adapters, 3 = BookRepo, etc.), confirming low semantic overlap between most files and high intra-file cohesion.

**Recommendations summary:**
1. Delete the 6 dead modules (`EXTRACTED`).
2. Merge the duplicate rate-limit implementations into one parametrized limiter.
3. Retire the legacy `sqlalchemy_user_repo.py` once the auth migration completes.
4. Add import-linter/boundary tests to keep the acyclic property enforced.
