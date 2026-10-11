# Bayan Library — Internal Connections Report

## 1. Architecture Overview

The backend uses **Port/Adapter (Hexagonal) Architecture** with a **punq DI container**.
The composition root is `infrastructure/bootstrap.py`, orchestrating 4 sub-bootstrap modules:

```
bootstrap.py
  ├── bootstrap_core.py      — DB engine, cache, file storage
  ├── bootstrap_repos.py     — SQLAlchemy repository adapters
  ├── bootstrap_auth.py      — Auth infrastructure + auth use cases
  └── bootstrap_features.py  — Feature use cases, scrapers, LLM, remaining wiring
```

3 entrypoints consume the container:
- `entrypoints/api_main.py` — FastAPI (uses `FakeBot` as container holder)
- `entrypoints/bot_main.py` — Telegram bot (uses `DepsBot` as container holder)
- `entrypoints/worker_main.py` — Background worker (uses `FakeBot`)

---

## 2. Port-to-Adapter Mapping

### External Ports

| Port | Adapter | Registered in DI | Status |
|------|---------|------------------|--------|
| `CachePort` | `RedisCacheAdapter` | ✅ Yes | Correct |
| `FileStoragePort` | `R2StorageAdapter` / `LocalStorageAdapter` | ✅ Yes (was: duplicate instances) | **Fixed** |
| `ScraperPort` | `ScraperAdapter` (5-source facade) | ✅ Yes | Correct |
| `LLMPort` | `LlmGateway` (Groq + Gemini) | ➡ Via concrete class | Correct |
| `JwtPort` | `JwtAdapter` | ✅ Yes | Correct |
| `EmailPort` | `SmtpEmailAdapter` | ❌ Direct construction | Minor (used directly in auth) |
| `BillingPort` | `MockBillingAdapter` | ✅ Yes | **No production adapter** |
| `QuotaPort` | `RedisQuotaEnforcer` | ✅ Yes (was: double creation) | **Fixed** |
| `TelegramPort` | `TelegramNotifyAdapter` | ✅ Yes (FakeBot: skipped) | Correct |
| `DiscoveryPort` | `OpenLibraryDiscoveryAdapter` | ✅ Yes | Correct |
| `OAuthPort` | `GoogleOAuthAdapter` | ❌ Direct construction | Minor (used directly) |
| `IdentityResolverPort` | `SqlalchemyIdentityResolver` | ✅ Yes | Correct |
| `TokenStorePort` | `RedisTokenStoreAdapter` | ❌ Direct construction | Minor (used directly) |
| `NotificationDispatchPort` | `RedisStreamNotificationDispatcher` | ✅ **Now registered** | **Fixed** |
| `RateLimiterPort` | `RedisRateLimiter` | ✅ **Now wired** | **Activated** — available for auth use cases |
| `SearchPort` | `ElasticsearchAdapter` | ✅ **Now wired** | **Activated** — configurable via `ELASTICSEARCH_HOSTS` |
| `QueuePort` | `RedisQueueAdapter` | ✅ **Now wired** | **Activated** — Redis stream-based harvest job queue |

### Repository Ports (all have SQLAlchemy adapters, all registered)

| Port | Adapter | Status |
|------|---------|--------|
| `BookRepo` | `SqlalchemyBookRepo` | Correct |
| `AdminRepo` | `SqlalchemyAdminRepo` | Correct |
| `DailyQueueRepo` | `SqlalchemyDailyQueueRepo` | Correct |
| `CategoryRepo` | `SqlalchemyCategoryRepo` | Correct |
| `TenantRepo` | `SqlalchemyTenantRepo` | Correct |
| `BookRequestRepo` | `SqlalchemyBookRequestRepo` | Correct |
| `AuditRepo` | `SqlalchemyAuditRepo` | Correct |
| `LibraryRepo` | `SqlalchemyLibraryRepo` | Correct |
| `IngestionJobRepo` | `SqlalchemyIngestionJobRepo` | Correct |
| `ApiKeyRepo` | `SqlalchemyApiKeyRepo` | Correct |
| `UserRepo` | `SqlalchemyUserAccountRepo` | **Fixed** (was: dual registration) |
| `ChatRepo` | `SqlalchemyChatRepo` | Correct |
| `ConversationRepo` | `SqlalchemyConversationRepo` | Correct |
| `ReaderRepo` | `SqlalchemyReaderRepo` | Correct |
| `ReviewRepo` | `SqlalchemyReviewRepo` | Correct |
| `NotificationRepo` | `SqlalchemyNotificationRepo` | Correct |
| `GamificationRepo` | `SqlalchemyGamificationRepo` | Correct |
| `ContentReportRepo` | `SqlalchemyContentReportRepo` | Correct |
| `SelfPubRepo` | `SqlalchemySelfPubRepo` | Correct |
| `IdentityRepo` | `SqlalchemyIdentityRepo` | Correct |
| `SessionRepo` | `SqlalchemySessionRepo` | Correct |
| `RoleRepo` | `SqlalchemyRoleRepo` | Correct |
| `LoginEventRepo` | `SqlalchemyLoginEventRepo` | Correct |
| `TotpRepo` | `SqlalchemyTotpRepo` | Correct |
| `RecoveryCodeRepo` | `SqlalchemyRecoveryCodeRepo` | Correct |

---

## 3. Issues Found & Fixed

### Critical Fixes

| # | Issue | File | Fix | Status |
|---|-------|------|-----|--------|
| 1 | **UserRepo dual registration** | `bootstrap_repos.py:158`, `bootstrap_features.py:935` | Legacy `SqlalchemyUserRepo` was registered under `UserRepo` port, then immediately overwritten by `SqlalchemyUserAccountRepo` in features bootstrap. Removed from repos_map to have a single registration point (`bootstrap_features.py`). | ✅ Fixed |
| 2 | **FileStoragePort double instantiation** | `bootstrap_core.py`, `bootstrap_features.py:296-304` | Two `R2StorageAdapter`/`LocalStorageAdapter` instances were created (core + features), wasting resources and creating confusion. Refactored: core creates it, features reuses it via `file_storage` parameter. | ✅ Fixed |
| 3 | **QuotaPort double creation** | `bootstrap_auth.py:284`, `bootstrap_features.py:410` | Two `RedisQuotaEnforcer` instances created (auth + features), second overwriting the first in DI. Features now uses `auth_result.quota_port` directly. | ✅ Fixed |
| 4 | **NotificationDispatchPort not registered in DI** | `bootstrap_features.py` (missing) | `RedisStreamNotificationDispatcher` was created but never registered under its port protocol. Only injectable by concrete class. Added `register_instance(NotificationDispatchPort, ...)`. | ✅ Fixed |

### Dead Codes Activated

| # | Port | Action | Status |
|---|------|--------|--------|
| 5 | **SearchPort** (`ElasticsearchAdapter`) | Fixed `search()` method signature, made `ElasticsearchAdapter(SearchPort)` explicit, wired into DI. Activated via `ELASTICSEARCH_HOSTS` env var. | ✅ Activated |
| 6 | **QueuePort** (`RedisQueueAdapter`) | Created new `RedisQueueAdapter` implementing `QueuePort` using Redis streams. Wired into DI. | ✅ Activated |
| 7 | **RateLimiterPort** (`RedisRateLimiter`) | The adapter existed but was never registered in DI. Now wired into container alongside search and queue ports. | ✅ Activated |

### Medium-Impact Items

| # | Issue | Status |
|---|-------|--------|
| 8 | **set_cache_port() global state** — architectural debt in decorator pattern | 📝 Documented |
| 9 | **Consumers not in DI** — require aiogram Bot instance only available in bot_main.py | 📝 Documented (intentional) |

### Previous Database/Ingestion Fixes (from Report 1)

| # | Issue | File | Fix | Status |
|---|-------|------|-----|--------|
| 8 | Dead computation in archive processor | `process_archive_job_use_case.py:338` | Orphaned division expression removed | ✅ Fixed |
| 9 | Missing `search_vector` in ORM | `book_models.py` | Added `TSVECTOR` column mapping | ✅ Fixed |
| 10 | Silent error swallowing in migration 0033 | `0033_neon_schema_unification.py` | Replaced bare `except: pass` with logged warnings | ✅ Fixed |
| 11 | Missing timestamps in save_batch | `sqlalchemy_ingestion_job_repo.py` | Set `created_at`/`updated_at` explicitly | ✅ Fixed |

---

## 4. Critical Path Verification

### API Request Flow
```
HTTP Request → FastAPI Router → deps_*.py resolve from DI → Use Case → Repository/Port → SQLAlchemy/Redis
```

All routers in `presentation/api/routers/__init__.py` (30+ routers) resolve use cases through `deps_core.py`, `deps_auth.py`, and `deps_features.py` which pull from the DI container. This flow is correct.

### Background Worker Flow
```
worker_main.py → resolve from DI → HarvestBookUseCase / RunDailyDiscoveryUseCase / etc → Repos
```

All resolved with try/except for graceful degradation. Correct.

### Telegram Bot Flow
```
bot_main.py → aiogram Dispatcher → handlers → resolve from DI → Use Cases
```

Telegram handlers use `DepsBot.resolve()` to pull from DI. Correct.

### Outbox Delivery Flow
```
notification_outbox → OutboxDeliveryConsumer (manual) → Bot.send_document
Redis Stream → RedisStreamDeliveryConsumer (manual) → Bot.send_document
```

Both consumers constructed manually in `bot_main.py` (outside DI) because they require the `aiogram Bot` instance which is only available in the Telegram bot process. Consumers resolve repos from DI. Functional.

---

## 5. Dependency Graph

```
Settings ──→ bootstrap.py ──→ bootstrap_core.py ──→ bootstrap_repos.py
                                      │                     │
                                      │                     ▼
                                      │            bootstrap_auth.py
                                      │                     │
                                      ▼                     ▼
                              bootstrap_features.py ←──────┘
                                      │
                                      ▼
                           DI Container (punq)
                                      │
                    ┌─────────────────┼──────────────────┐
                    ▼                 ▼                  ▼
              api_main.py      bot_main.py        worker_main.py
              (FakeBot)         (DepsBot)           (FakeBot)
```

No circular dependencies detected. Container wiring order is:
1. Core I/O → 2. Repos → 3. Auth → 4. Features

---

## 6. Key Observations

- **Clean Architecture**: Port/Adapter pattern is consistently followed across the codebase
- **All ports activated**: `SearchPort`, `QueuePort`, `RateLimiterPort`, and `NotificationDispatchPort` are now fully wired in the DI container
- **Graceful degradation**: Worker resolves dependencies with try/except, allowing partial operation
- **Testability**: Container-based DI enables straightforward unit testing with FakeBot
- **New config options**: `ELASTICSEARCH_HOSTS`, `ELASTICSEARCH_INDEX`, `QUEUE_HARVEST_STREAM_KEY` added to settings
- **Mock billing**: `MockBillingAdapter` is hardcoded — no production billing adapter exists yet
- **Global state leak**: `set_cache_port()` on the decorator module is architectural debt
- **Redis type registration**: Uses `type(redis_client).__mro__[0]` — fragile, but works with current redis-py
- **Scoped containers**: `create_scope()` exists in DiContainer but is never used — per-request scoping not leveraged
