# PERFORMANCE_REPORT.md

**Project:** Bayan backend
**Method:** Static scan of async/sync boundaries, blocking calls, connection pooling, in-memory structures, and pagination paths across `entrypoints/`, `infrastructure/`, `application/`, `presentation/`. Cross-referenced with graph evidence (`.graphify/graph.json`).
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Async Architecture

- Pure `asyncio` event loop throughout the API/worker surface (`EXTRACTED`): `create_async_engine` + `asyncpg` driver for Postgres.
- The only `asyncio.run(...)` calls are the top-level entrypoint mains (`entrypoints/worker_main.py:580`, `entrypoints/bot_main.py:286`) — correct, not a violation (`EXTRACTED`).
- **No `requests.`/`urllib`/`time.sleep` blocking calls in the async codebase** (`EXTRACTED`). 8 `await asyncio.sleep(...)` sites exist for backoff/lease pacing — acceptable (`EXTRACTED`).
- LLM/scrape adapters are async clients (httpx/aiohttp/curl-cffi async) (`INFERRED` — the sync adapters listed in DEPENDENCY_REPORT §6 are wrapped by async callers; verify each is truly async on the hot path).

## 2. Connection Pooling

- `create_async_engine` with explicit `pool_size`, `max_overflow=15` burst, `pool_recycle=3600` (`EXTRACTED`, `engine.py:70-76`).
- A separate read replica engine exists (`_read_engine`, `engine.py:89`) (`EXTRACTED`) — good read/write separation, but verify traffic routing actually sends reads to the replica and that nothing writes via the read pool (`AMBIGUOUS`).
- Pool sizing math is documented inline (steady = workers × pool_size) (`EXTRACTED`).

## 3. Caching

- **No application-level cache layer found** (`EXTRACTED` — no `lru_cache`/`cachetools`/`TTLCache` in `infrastructure/` or `application/`).
- Hot, low-volatility data (config, book catalog aggregates, gamification thresholds, RBAC roles-per-user) is recomputed per request (`INFERRED`). This is the single biggest easy win: add TTL cache for roles/permissions and frequently-read catalog rows.
- Redis exists in the stack (notifications, rate limiting) and is underutilized for caching (`INFERRED`).

## 4. Blocking I/O in Async Paths

- No obvious blocking calls in the async paths (`EXTRACTED`). File I/O (book content storage, backup/restore) is via `aiofiles`/boto3 async where present (`INFERRED`).
- **Watch item (`AMBIGUOUS`):** `admin_backup_routes.py` + backup jobs must confirm they stream (not buffer) large archives in memory.

## 5. In-Memory Structures

- Job queues are DB-backed (`book_ingestion_jobs`, `daily_download_queue`) not in-memory `Queue` (`EXTRACTED`). Good for multi-worker durability.
- No unbounded in-memory collections found on request paths (`INFERRED`).

## 6. N+1 & Query Risks (DB hot spots)

| Path | Risk | Evidence | Severity |
|---|---|---|---|
| Legacy catalog adapters | per-row join via hand-written selects | 0 `relationship()` in legacy models (DATABASE_REPORT §3) | high |
| Sparse indexes | full scans on filtered columns | 4 model files declare indexes (DATABASE_REPORT §4) | high |
| Pagination slicing | `OFFSET` pagination on large tables | page/limit pattern (API_REPORT §3) | medium — keyset pagination recommended |
| Book search | depends on tsvector index presence | books index exists; verify FTS plan | medium |
| Download queue | lease-based polling; verify polling interval vs DB churn | 8 asyncio.sleep sites | low |

## 7. Concurrency & Throttling

- **Semaphore present in exactly one use case** (`run_daily_discovery_use_case.py`) (`EXTRACTED`) — concurrent harvest/download fan-out in other use cases (e.g. `harvest_book_use_case.py`) may be unbounded (`INFERRED`).
- **Rate limiters only on auth + admin** (SECURITY_REPORT S7). High-traffic public reads (search, book detail) have no limiter — acceptable for catalog reads, risky for content endpoints (`INFERRED`).

## 8. Startup / Cold Start

- Composition root `infrastructure/bootstrap_features.py` runs a 846-line `setup_features()` at startup (CODE_QUALITY_REPORT F2) and imports every use case → measure boot time; lazy-import heavy LLM/scrape adapters if needed (`INFERRED`).

## 9. Findings Summary

| # | Finding | Severity | Recommendation |
|---|---|---|---|
| P1 | No app-level cache | high | Add TTL cache for roles/permissions/catalog hot rows; Redis-backed |
| P2 | Hand-written joins on legacy tables | high | Add ORM relationships + eager loading (DATABASE §3) |
| P3 | Sparse composite indexes | high | Add missing composite indexes (DATABASE §4) |
| P4 | OFFSET pagination | medium | Keyset pagination on large tables |
| P5 | Unbounded harvest fan-out | medium | Shared asyncio.Semaphore across harvest/download use cases |
| P6 | Read-replica routing unverified | medium | Assert read/write pool separation in tests |
| P7 | No public rate limit | low | Optional per-IP limiter on content endpoints |
| P8 | Backup streaming unverified | medium | Test backup/restore with large archive sizes |
| P9 | Startup import explosion | low | Lazy-load heavy adapters in bootstrap |
