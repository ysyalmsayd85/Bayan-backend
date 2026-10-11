# API_REPORT.md

**Project:** Bayan backend
**Method:** Route decorator scan (`presentation/api/routers/*.py`, `presentation/api/*.py`, entrypoints) + `scripts/generate_openapi.py` + dependency-injection inspection + graph edges from `.graphify/graph.json`.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. API Overview

- **143 HTTP endpoints** across **29 router files** (`EXTRACTED`). No duplicate `(method, path)` pairs — routing table is collision-free (`EXTRACTED`).
- Method split (`EXTRACTED`): GET 60 · POST 60 · PUT 6 · PATCH 1 · DELETE 16.
- Additional non-HTTP surface: WebSocket router (`websocket_router.py`), Telegram bot entrypoint (separate surface), 4+ async job workers (`worker_main.py`).
- OpenAPI generation is scripted (`scripts/generate_openapi.py`), which means the spec is derivable from the live app rather than hand-maintained (`EXTRACTED`).

## 2. Router Inventory

| Router file | Surface | Notes |
|---|---|---|
| `auth_router.py` | login/register/refresh/OTP | argon2 + JWT (see SECURITY_REPORT) |
| `session_router.py` | session management, revoke | session-table-backed |
| `rbac_router.py` | roles/permissions | RBAC assignment |
| `users_router.py` | profile, preferences, settings | user_accounts-backed |
| `books_router.py` | catalog CRUD, search, content | fan-in hotspot, paginated |
| `library_router.py` | saved/collections | per-user |
| `reviews_router.py` | reviews, helpful votes | composite uniqueness |
| `requests_router.py` | book requests | status workflow |
| `discover_router.py` | discover/seasonal | content recommendation |
| `chat_router.py` | conversations/messages | chat surface |
| `reader_router.py` | bookmarks/notes/recent | reader progress |
| `notification_router.py` | prefs/feed | notification surface |
| `compliance_router.py` | 6 routers in one file (report/review_report/selfpub/my_reports/admin_report/admin_selfpub) | largest single file, 6 router instances (`EXTRACTED`) |
| `gamification_router.py` | achievements/checkins | gamification |
| `api_key_router.py` | API key CRUD | machine access |
| `billing_router.py` | billing stubs | low confidence in production wiring (`AMBIGUOUS`) |
| `admin_*.py` (8 files) | books, users, metrics, monitoring, reports, health, ops, backup | admin surface split across 8 files — consistent but scattered (`INFERRED`) |
| `websocket_router.py` | WS endpoints | notification stream |
| `health.py` | liveness/readiness | ops |

## 3. Paging & Sorting

- Pagination is **query-param + slice based** across routers (`page`/`limit`/`offset` pattern repeated per route, `INFERRED`).
- **Duplicate pagination scaffolding:** each read router re-implements `page`/`limit` parsing + response envelope instead of a shared `PaginationParams` dependency. This is a concrete DRY violation visible in graph clusters (all book/library/request routers import the same `PaginationParams`-like helpers but via different modules) (`EXTRACTED`, cross-ref DEPENDENCY_REPORT §6).

## 4. Versioning

- **No API versioning** (`INFERRED`): routes are flat (`/books`, `/auth/...`), no `/v1/` prefix, no header-based versioning. Backward-compatible changes depend on additive-only discipline.
- Impact: a breaking schema change forces coordinated deploy of all mobile/web/desktop clients (`AMBIGUOUS` — actual client contracts unknown from this repo alone).

## 5. Rate Limiting

- Rate limiting is present but **implemented 3 separate times**: `rate_limiter.py` (generic), `auth_rate_limiter.py`, `admin_rate_limiter.py` (auth file even comments "consistent with rate_limiter.py") (`EXTRACTED`). Auth endpoints get aggressive limits; admin/metrics routes get separate limits; everything else has none (`INFERRED`).

## 6. Error Handling Strategy

- App errors flow through `shared/errors.py` `AppError` hierarchy (fan-in 279, `EXTRACTED`); routers raise domain errors and a global FastAPI exception handler maps them to HTTP status codes (`INFERRED`, confirmed by graph `AppError` → routers edges).
- **Problem:** not every router declares `response_model` or error responses, so the OpenAPI spec under-documents failure contracts (`INFERRED`). `scripts/generate_openapi.py` output is therefore thinner than the actual error surface.

## 7. Security

- All user-facing routers require auth via `Depends(CurrentUser)` / session dependency (`EXTRACTED`). Admin routers additionally require role checks; API-key routers verify `X-Api-Key`. Details in SECURITY_REPORT.md.

## 8. Reliability

- **No timeouts observed on blocking third-party calls inside sync route handlers** (`AMBIGUOUS` — some adapters are sync; see PERFORMANCE_REPORT §4). Recommendation: wrap external calls (LLM, scraping, storage) with explicit timeout/semaphore.
- **No global error retry policy** on 5xx from upstream scrapers (`INFERRED`).

## 9. Recommendations

| Issue | Severity | Recommendation |
|---|---|---|
| No API versioning | medium | Introduce `/v1/` prefix via router include + alias old routes in a shim |
| Pagination duplication | medium | Extract shared `PaginationParams` + `Page[T]` envelope |
| 3× rate limiter code | high | One parametrized limiter reused by auth/admin/public |
| `compliance_router.py` 6-in-1 | low | Split into 6 files matching admin split convention |
| Under-documented error contracts | medium | Standardize `response_model` + `responses` on all routes |
| Billing surface unverified | low | Confirm wiring or remove stub |
| Admin routers scattered across 8 files | low | Consolidate into `admin/` package with submodules |
