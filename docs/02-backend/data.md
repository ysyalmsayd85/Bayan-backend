# Backend — Data (Postgres + ingestion)

> **Verified against:** `800f0f2`, 2026-10-10. Guide halves of `DATABASE_SYSTEM_REPORT.md`
> kept; its fixed-bugs log (§3) and stale counts stay archived.

## 1. Platform

Postgres 15 (local compose; report's Neon-only note is stale) · SQLAlchemy 2.0 async/`asyncpg`
· **56** Alembic revisions (latest `0052` push-subs → `0056` legacy-timestamp align) ·
pool 5/5 per worker · optional `DATABASE_READ_URL` replica · Arabic FTS (`arabic_ext`+unaccent,
`plainto_tsquery` in book repo — carried from report §4) · OTEL-instrumented SQL.

## 2. Tables (53 unique `__tablename__`, current)

Core: `tenants`. Auth: `user_accounts, user_profiles, user_identities, user_preferences,
user_sessions, login_events, user_totp, recovery_codes`. RBAC: `roles, permissions,
role_permissions, user_roles`. Content: `categories, books, book_requests, discover_seasonal`.
Library: `saved_books, collections, collection_books, recently_viewed`. Social: `reviews,
review_helpful`. Compliance: `content_reports, self_pub_submissions`. Chat: `conversations,
chat_messages, chat_message_reactions`. Reader: `reader_bookmarks, reader_notes,
reader_note_anchors, reading_progress, book_contents`. Gamification: `user_gamification,
daily_checkins, achievements, user_achievements`. Notify: `notifications,
notification_preferences, notification_outbox, push_subscriptions`. Ops: `api_keys,
admins, admin_audit_log, billing_events, book_ingestion_jobs, daily_download_queue,
banned_users, user_downloads`.

## 3. Ingestion pipeline (all components verified present)

`upload-urls` → job (`CreateIngestionJobsUseCase`, `book_ingestion_jobs`) → process
(parse→classify→dedup→publish; `ProcessIngestionJobsUseCase`, archive via
`ProcessArchiveJobUseCase`) → `published` / `needs_review` / `duplicate` (hash) / `failed`.
Models: `infrastructure/database/ingestion_models.py`; repo:
`adapters/sqlalchemy_ingestion_job_repo.py`; daily external harvest: `HarvestBookUseCase`
(worker-driven). Admin API: `admin_books_router.py` (Phase 2 catalog).

## 4. Stale in the old report (do not cite)

36 migrations (56 now) · 42 tables (53 now; `users_logs` only in legacy/deprecation refs) ·
Neon-only platform · fixed-bugs §3 (history, not guide). ERD tooling: `scripts/generate_erd.py`
exists — regenerate rather than trusting any checked-in diagram.
