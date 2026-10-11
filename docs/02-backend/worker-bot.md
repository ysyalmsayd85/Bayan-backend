# Backend — Worker & bot processes

> **Verified against:** `800f0f2`, 2026-10-10. Line numbers re-traced (Aug audit's drifted).

## 1. Worker (`entrypoints/worker_main.py`, :9090)

Concurrent loops fanned out at `:635+`, all honoring `_shutdown_event`: harvest
(`_run_worker_loop :249` — polls `daily_download_queue` + PG `LISTEN/NOTIFY` `:108`,
hash-dedup add) · account-purge · provider-OAuth-refresh · session-cleanup ·
content-extraction (PDF/epub → `book_contents`) · `pg_dump` backup (`_run_backup_loop :412`).
DI container built via `infrastructure/bootstrap*.py` (same root as the API).
Jobs live in `infrastructure/jobs/` (`account_purge_job`, `provider_refresh_job`,
`session_cleanup_job`, `content_extraction_job`, …). Aug audit's unwired
`repo_comparison_job.py`: **zero references at HEAD** — confirm before any action.

## 2. Bot (`entrypoints/bot_main.py`, :8080)

aiogram polling → `Dispatcher` → 13 handlers (`presentation/telegram/handlers/`:
start/help/search/categories/book_action/chat/download/callbacks/admin/admin_users/
admin_upload/admin_queue/channel_listener) → **same application use cases as HTTP**.
Seeders: `infrastructure/admin_seeder.py` (Telegram `ADMIN_ID`) +
`web_admin_seeder.py` (`SUPER_ADMIN_EMAILS`) — know which identity plane you need.

## 3. API process (`entrypoints/api_main.py`, :8000)

Uvicorn → `create_app` (`presentation/api/app.py`); lifecycle in `entrypoints/_lifecycle.py`.
Full middleware/guard chain: `docs/01-architecture.md` §3. `start_server.py` is a dev
launcher; compose runs the entrypoints directly (`start_api_and_bot.sh`).
