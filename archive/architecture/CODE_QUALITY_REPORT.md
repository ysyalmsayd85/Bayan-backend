# CODE_QUALITY_REPORT.md

**Project:** Bayan backend
**Method:** LOC analysis (650 Python modules, ~104.6k LOC in production+scripts per `wc -l`), function-length inspection, duplication scan (DEPENDENCY_REPORT §6), test-suite mapping, and graph cluster evidence (`.graphify/graph.json`).
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Module Size

Production-facing files > 500 lines (`EXTRACTED`):

| File | LOC | Issue |
|---|---|---|
| `infrastructure/bootstrap_features.py` | 1,031 | composition root; contains a single 846-line function |
| `infrastructure/adapters/sqlalchemy_book_repo.py` | 657 | one adapter, many query concerns |
| `application/use_cases/harvest_book_use_case.py` | 674 | orchestrator + partial inline logic |
| `application/use_cases/index_channel_document_use_case.py` | 582 | indexing pipeline in one use case |
| `application/admin/manage_users_use_case.py` | 577 | admin operations |
| `presentation/api/routers/users_router.py` | 584 | many endpoints in one file |
| `presentation/telegram/handlers/categories_handler.py` | 600 | TG handler monolith |
| `entrypoints/worker_main.py` | 583 | wiring every worker loop |

Plus test/script monoliths: `tests/test_remaining_uc_batch2.py` (1,316), `tests/test_auth_uc_batch1.py` (1,205), `scripts/verify_contract.py` (1,052), root `test_security.py` (844).

## 2. Function Length

- `bootstrap_features.py` **`setup_features()` spans line 185 → EOF (≈846 lines)** and is the only def in the file (`EXTRACTED`). It conditionally wires dozens of features, repos, workers, and adapters in a single function body.
- `harvest_book_use_case.py`, `index_channel_document_use_case.py`, and `manage_users_use_case.py` each contain several 100+ line functions (`INFERRED` — LOC/file high, no sub-module split).
- 2,102 defs across prod modules (`EXTRACTED`).

## 3. Code Duplication

Full list in DEPENDENCY_REPORT §6. Highlights (`EXTRACTED`):
- Two user repo adapters (legacy + central).
- Three rate-limit implementations.
- Root-level `test_*.py` scripts duplicate `tests/` coverage.
- Hand-written join queries across legacy adapters.
- Pagination scaffolding repeated per router (API_REPORT §9).

## 4. Naming & Consistency

- Module/package naming is consistent and descriptive (`shared`, `domain`, `application`, `infrastructure`, `presentation`, `entrypoints`) (`EXTRACTED`). Adapters match `*_adapter.py`, repos match `*_repo.py`, use cases match `*_use_case.py` (`EXTRACTED`).
- **Inconsistency:** `sqlalchemy_user_repo.py` vs `sqlalchemy_user_account_repo.py` (legacy vs central) — confusing for new contributors (`EXTRACTED`).
- `ratelimit` code appears under three names (`rate_limiter`, `auth_rate_limiter`, `admin_rate_limiter`) (`EXTRACTED`).

## 5. Test Coverage Mapping

- Rich test suite: `tests/` has unit (domain entities, use cases, repositories, auth batches, chat, profile) + root `test_*.py` scripts (security, jobs, performance, business) (`EXTRACTED`).
- Root-level scripts duplicate pytest roles but are standalone runners (used for manual QA) (`EXTRACTED`). Risk: two suites drift out of sync; prefer consolidating into pytest markers (`INFERRED`).

## 6. Code Smells

| Smell | Location | Severity |
|---|---|---|
| God function (846 lines) | `bootstrap_features.py:185` | high |
| Monolithic adapter | `sqlalchemy_book_repo.py` | high |
| Hand-written SQL vs ORM | legacy adapters | high |
| Dead modules (9) | DEPENDENCY_REPORT §4 | medium |
| Duplicate rate limiters | 3 files | medium |
| 6 routers in 1 file | `compliance_router.py` | low |
| No application cache (perf) | PERFORMANCE P1 | high |
| Legacy/central table duality | DEPENDENCY §6 | high |

## 7. Recommendations

1. **Split `setup_features()`** into per-domain `wire_*()` functions or an application-composition package (high priority; blocks refactor).
2. **Slice `sqlalchemy_book_repo.py`** into `BookCatalogRepo` + `BookContentRepo` + `BookSearchRepo` behind ports.
3. **Finish legacy→central user cutover** and delete the legacy repo + tables in one migration.
4. **Delete the 9 dead modules.**
5. **Consolidate rate limiters and pagination** into shared utilities.
6. **Add import-linter / boundary CI** to lock the acyclic structure.
7. **Split `compliance_router.py`** to match the `admin/` split convention.
