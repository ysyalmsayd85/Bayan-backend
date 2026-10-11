# Bayan Library — Database & Ingestion System Report

## 1. Database Architecture Overview

**Platform:** PostgreSQL (Neon)
**ORM:** SQLAlchemy 2.0 (async) with asyncpg driver
**Migrations:** Alembic (36 migrations: 0001–0036)
**Extensions:** `pg_trgm`, `unaccent`, custom `arabic_ext` FTS config
**Pool:** `pool_size=5`, `max_overflow=5` per worker, configurable read-replica

### 42 Database Tables

| # | Table | Type | Purpose |
|---|-------|------|---------|
| 1 | `tenants` | Core | Multi-tenant root |
| 2 | `user_accounts` | Auth | Central user identity (VARCHAR(36) UUID PK) |
| 3 | `user_profiles` | Auth | Extended user profiles |
| 4 | `user_identities` | Auth | External OAuth providers |
| 5 | `user_preferences` | Auth | User preferences (JSONB) |
| 6 | `user_sessions` | Auth | JWT session management |
| 7 | `login_events` | Auth | Auth audit trail |
| 8 | `user_totp` | Auth | 2FA secrets |
| 9 | `recovery_codes` | Auth | 2FA recovery codes |
| 10 | `roles` | RBAC | Role definitions |
| 11 | `permissions` | RBAC | Permission codes |
| 12 | `role_permissions` | RBAC | M2M role ↔ permission |
| 13 | `user_roles` | RBAC | M2M user ↔ role |
| 14 | `categories` | Content | 48 Arabic book categories (hierarchical) |
| 15 | `books` | Content | Core book catalog (SERIAL PK, FTS vector) |
| 16 | `book_requests` | Content | User book requests |
| 17 | `discover_seasonal` | Content | Seasonal discovery collections |
| 18 | `saved_books` | User Library | User saved books |
| 19 | `collections` | User Library | User collections |
| 20 | `collection_books` | User Library | M2M collection ↔ book |
| 21 | `recently_viewed` | User Library | Reading history |
| 22 | `notifications` | Notifications | User notifications |
| 23 | `notification_preferences` | Notifications | Per-type notification opt-in |
| 24 | `user_gamification` | Gamification | Points, streaks |
| 25 | `daily_checkins` | Gamification | Daily login tracking |
| 26 | `achievements` | Gamification | Achievement definitions |
| 27 | `user_achievements` | Gamification | Earned achievements |
| 28 | `reviews` | Reviews | Book reviews & ratings |
| 29 | `review_helpful` | Reviews | Review helpfulness votes |
| 30 | `content_reports` | Compliance | Content moderation reports |
| 31 | `self_pub_submissions` | Compliance | Self-publishing submissions |
| 32 | `conversations` | Chat | AI chat sessions |
| 33 | `chat_messages` | Chat | Chat message history |
| 34 | `api_keys` | API | Developer API keys |
| 35 | `reader_bookmarks` | Reader | Reading bookmarks |
| 36 | `reader_notes` | Reader | Reading notes/annotations |
| 37 | `book_contents` | Reader | Extracted book text (JSONB) |
| 38 | `book_ingestion_jobs` | **Ingestion** | Bulk book import pipeline |
| 39 | `notification_outbox` | Legacy | Telegram notification delivery queue |
| 40 | `admins` | Legacy | Legacy admin system (BIGINT PK) |
| 41 | `admin_audit_log` | Legacy | Admin action audit |
| 42 | `daily_download_queue` | Legacy | Daily harvest queue |
| (Legacy) | `users` | Legacy | Legacy Telegram user table |
| (Legacy) | `users_profiles` | Legacy | Legacy Telegram profile table |
| (Legacy) | `banned_users` | Legacy | Legacy ban tracking |
| (Legacy) | `users_logs` | Legacy | Legacy user activity log |

---

## 2. Ingestion (Book Import) System — "Immigration System"

The ingestion pipeline is the system that brings external books into the Bayan platform. It serves as the library's "immigration" system — managing the entry of books into the catalog.

### Pipeline Stages

```
File Upload → Create Job → Process (Parse → Classify → Dedup → Publish)
                                            ↓
                                      Needs Review (admin approval)
                                            ↓
                                      Published / Duplicate / Failed
```

### Key Components

| Component | File | Purpose |
|-----------|------|---------|
| `BookIngestionJobModel` | `infrastructure/database/ingestion_models.py` | ORM model (book_ingestion_jobs table) |
| `CreateIngestionJobsUseCase` | `application/use_cases/create_ingestion_jobs_use_case.py` | Creates pending jobs from uploaded files |
| `ProcessIngestionJobsUseCase` | `application/use_cases/process_ingestion_jobs_use_case.py` | Main processing pipeline |
| `ProcessArchiveJobUseCase` | `application/use_cases/process_archive_job_use_case.py` | Archive (zip/tar) extraction |
| `SqlalchemyIngestionJobRepo` | `infrastructure/adapters/sqlalchemy_ingestion_job_repo.py` | DB adapter |
| `HarvestBookUseCase` | `application/use_cases/harvest_book_use_case.py` | Daily external book harvesting |

### Job Status Lifecycle

```
pending → processing → published (auto-approved)
                      → needs_review (low confidence)
                      → duplicate (hash match)
                      → failed (parsing/storage error)
```

---

## 3. Issues Found & Fixed

### Bug #1: Dead computation in archive processor
**File:** `application/use_cases/process_archive_job_use_case.py:338`
**Issue:** The division result of `total_uncompressed_estimate / compressed_size` was computed but never assigned or used.
**Fix:** Removed the orphaned division expression.
**Status:** ✅ FIXED

### Bug #2: Missing `search_vector` column in ORM BookModel
**File:** `infrastructure/database/book_models.py`
**Issue:** The `BookModel` ORM class lacked the `search_vector` column that exists in both the SQL schema (`neon_database.sql`) and the PostgreSQL database (created by migrations 0033/0036). This caused SQLAlchemy to not map the column at the ORM level.
**Fix:** Added `search_vector: Mapped[str | None]` with `TSVECTOR` type mapping.
**Status:** ✅ FIXED

### Bug #3: Silent error swallowing in migration 0033
**File:** `migrations/versions/0033_neon_schema_unification.py`
**Issue:** All DDL operations used bare `except: pass`, silently swallowing any errors during migration. This could mask legitimate failures (e.g., missing extensions, constraint violations) and make debugging difficult.
**Fix:** Replaced all bare `except: pass` with `except Exception as exc: logger.warning(...)` to log error details while maintaining idempotent behavior.
**Status:** ✅ FIXED

### Bug #4: ORM model instances missing timestamps after commit
**File:** `infrastructure/adapters/sqlalchemy_ingestion_job_repo.py:save_batch`
**Issue:** `BookIngestionJobModel` instances were created without explicit `created_at`/`updated_at` values, relying solely on `server_default=CURRENT_TIMESTAMP`. With `expire_on_commit=False`, the ORM never refreshes these instances after commit, resulting in `None` for both fields in the returned dict.
**Fix:** Set `created_at` and `updated_at` explicitly to `datetime.now(UTC)` before committing.
**Status:** ✅ FIXED

---

## 4. Verified Architecture — No Issues

These were examined and confirmed correct:

### FTS Configuration Consistency
- Migration 0033 creates the FTS trigger with `'simple'` text search config
- Migration 0036 (later) upgrades it to `'arabic_ext'` with unaccent preprocessing
- `neon_database.sql` reference schema also uses `'arabic_ext'`
- **Verdict:** Correct — final state after full migration is `arabic_ext` ✓

### Legacy BIGINT vs VARCHAR(36) Type Mismatches
- Legacy tables (`notification_outbox`, `admins`, `users_profiles`, `banned_users`) use `BIGINT` (Telegram user IDs)
- New auth tables (`user_accounts`) use `VARCHAR(36)` UUIDs
- Migration 0034 handles this with explicit `::text` casts and validated backfill
- **Verdict:** Intentional design for Telegram backward compatibility ✓

### Application-layer search queries
- `sqlalchemy_book_repo.py` uses `plainto_tsquery('arabic_ext', ...)` — consistent with migration 0036
- **Verdict:** Correct ✓

### Harvest pipeline retry logic
- Properly distinguishes retryable (transient) vs terminal errors
- `_MAX_RETRIES = 3` with proper escalation to REJECTED
- C-1 fix ensures notification intents are not silently dropped
- **Verdict:** Correct ✓

---

## 5. Database Requirements Summary

### Functional Requirements
1. **Multi-tenant isolation** — Schema-per-tenant via `search_path`, validated against allowlist
2. **User auth & security** — 2FA (TOTP), recovery codes, session management, login audit
3. **RBAC** — Role-based access with fine-grained permissions
4. **Library catalog** — 48 Arabic categories, full-text search (Arabic-aware), dedup by hash
5. **User library** — Saved books, collections, recently viewed, reading history
6. **Reader** — Bookmarks, notes, extracted text content
7. **Reviews & ratings** — With helpfulness voting
8. **Notifications** — Per-type preferences, notification outbox for Telegram delivery
9. **Gamification** — Streaks, points, achievements, daily checkins
10. **Content compliance** — Reports, self-publishing submissions with approval workflow
11. **Chat** — AI assistant conversation history
12. **Book ingestion** — Bulk import pipeline with classification, dedup, archive extraction
13. **Daily discovery** — Seasonal collections, external book harvesting
14. **API management** — API keys with scopes and expiry

### Non-Functional Requirements
1. **Connection pooling** — `pool_size=5`, `max_overflow=5` per worker
2. **Read replicas** — Optional `DATABASE_READ_URL` for read-heavy queries
3. **Connection warm-up** — Pre-warm at startup to avoid cold-start latency
4. **Pool monitoring** — Periodic status logging with utilization alerts (>80%)
5. **Pool budget assertion** — Prevent exceeding database `max_connections`
6. **OpenTelemetry tracing** — Every SQL statement instrumented
7. **Tenant schema validation** — Allowlist prevents SQL injection in `search_path`
8. **Migration idempotency** — All migrations safe for re-execution
9. **Arabic FTS** — Diacritic-removing text search via `unaccent` + `arabic_ext`
10. **Dual-write migration** — Legacy tables coexist during phased auth migration
