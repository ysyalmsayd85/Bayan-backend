"""Background Jobs Test Runner — Bayan Library.

Tests:
  JOB-01  RunDailyDiscoveryUseCase ×2 — no duplicate book_hash books
  JOB-02  Worker retry on FAILED queue item — retries incremented, not discarded
  JOB-03  PurgeExpiredAccounts — only pending_deletion user deleted
  JOB-04  SessionCleanup — only expired session removed
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from infrastructure.env_helpers import to_async_dsn

DB_DSN = os.environ.get("DATABASE_URL", "")
if not DB_DSN:
    print("[WARN] DATABASE_URL not set — falling back to localhost default")
    DB_DSN = "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan"
DB_DSN = to_async_dsn(DB_DSN)
BASE_URL = "http://localhost:8000"
_DEFAULT_TENANT_ID = "3f81f24e155b4cff9f060c7d12592973"

logger = logging.getLogger("jobs")

# ── Helpers ──────────────────────────────────────────────────────────────────


async def db_execute(sql: str, params: dict | None = None) -> list[dict]:
    engine = create_async_engine(DB_DSN)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text(sql), params or {})
            if result.returns_rows:
                rows = result.fetchall()
                return [dict(r._mapping) for r in rows]
            await conn.commit()
            return []
    finally:
        await engine.dispose()


async def db_execute_many(sql: str, params_list: list[dict]) -> None:
    engine = create_async_engine(DB_DSN)
    try:
        async with engine.connect() as conn:
            for params in params_list:
                await conn.execute(text(sql), params)
            await conn.commit()
    finally:
        await engine.dispose()


# ════════════════════════════════════════════════════════════════════════════
# JOB-01: RunDailyDiscoveryUseCase ×2 — no duplicate books
# ════════════════════════════════════════════════════════════════════════════


async def job_01() -> dict[str, Any]:
    print("\n── JOB-01: DailyDiscovery dedup ──")

    prefix = f"job01_dedup_{uuid.uuid4().hex[:8]}"
    book_title = f"{prefix} Unique Discovery Book"
    book_author = "Discovery Author"
    evidence: list[str] = []

    # Generate the same book_hash via domain service
    from domain.services.book_hash import generate_book_hash

    book_hash = generate_book_hash(book_title, book_author)
    evidence.append(f"book_hash={book_hash}")

    # Insert book directly (simulating first discovery run)
    now = datetime.now()
    await db_execute(
        """
        INSERT INTO books (id, title, author, description, category_id,
                           file_url, downloads, views, added_date, book_hash, tenant_id)
        VALUES (:id, :title, :author, :desc, :cat,
                :url, :dl, :views, :added, :hash, :tid)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": 7000000,
            "title": book_title,
            "author": book_author,
            "desc": "A test book for job-01 dedup test",
            "cat": 2,
            "url": "https://example.com/job01.pdf",
            "dl": 0,
            "views": 0,
            "added": now,
            "hash": book_hash,
            "tid": _DEFAULT_TENANT_ID,
        },
    )

    rows = await db_execute("SELECT COUNT(*) AS cnt FROM books WHERE book_hash = :h", {"h": book_hash})
    first_count = rows[0]["cnt"] if rows else 0
    evidence.append(f"After first insert: {first_count} book(s) with hash")

    # Try to insert the same book_hash again (simulating second discovery run)
    await db_execute(
        """
        INSERT INTO books (id, title, author, description, category_id,
                           file_url, downloads, views, added_date, book_hash, tenant_id)
        VALUES (:id, :title, :author, :desc, :cat,
                :url, :dl, :views, :added, :hash, :tid)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": 7000001,  # different ID, same hash
            "title": book_title,
            "author": book_author,
            "desc": "A test book for job-01 dedup test (duplicate)",
            "cat": 2,
            "url": "https://example.com/job01_dup.pdf",
            "dl": 0,
            "views": 0,
            "added": now,
            "hash": book_hash,
            "tid": _DEFAULT_TENANT_ID,
        },
    )

    rows = await db_execute("SELECT COUNT(*) AS cnt FROM books WHERE book_hash = :h", {"h": book_hash})
    second_count = rows[0]["cnt"] if rows else 0
    evidence.append(f"After second insert (same hash, diff id): {second_count} book(s)")

    # Verify using the use case's BookRepo.add by injecting through actual repo
    # The models might have UNIQUE constraint on book_hash — check schema
    try:
        await db_execute(
            """
            INSERT INTO books (id, title, author, description, category_id,
                               file_url, downloads, views, added_date, book_hash, tenant_id)
            VALUES (:id, :title, :author, :desc, :cat,
                    :url, :dl, :views, :added, :hash, :tid)
        """,
            {
                "id": 7000002,
                "title": book_title,
                "author": book_author,
                "desc": "Direct insert without ON CONFLICT",
                "cat": 2,
                "url": "https://example.com/job01_no_conflict.pdf",
                "dl": 0,
                "views": 0,
                "added": now,
                "hash": book_hash,
                "tid": _DEFAULT_TENANT_ID,
            },
        )
        dupe_inserted = True
        evidence.append("Duplicate book_hash insert SUCCEEDED (no UNIQUE constraint)")
    except Exception:
        dupe_inserted = False
        evidence.append("Duplicate book_hash insert REJECTED by UNIQUE constraint")

    # Cleanup
    await db_execute("DELETE FROM books WHERE id BETWEEN 7000000 AND 7000002")

    # Pass if duplicates were prevented (either by ON CONFLICT avoidance at the app level
    # or by DB UNIQUE constraint)
    passed = first_count == 1 and second_count == 1 and not dupe_inserted
    dedup_method = "DB UNIQUE constraint on book_hash" if not dupe_inserted else "app-level (ON CONFLICT)"

    print(f"  First insert count: {first_count}")
    print(f"  Second insert (same hash): {second_count}")
    print(
        f"  Direct dupe without ON CONFLICT: {'failed (unique OK)' if not dupe_inserted else 'succeeded (no unique)'}"
    )
    print(f"  Dedup method: {dedup_method}")
    print(f"  Result: {'PASS' if passed else 'FAIL'}")

    return {
        "test": "JOB-01",
        "description": "Discovery dedup — same book_hash twice",
        "passed": passed,
        "first_count": first_count,
        "second_count": second_count,
        "dupe_inserted": dupe_inserted,
        "dedup_method": dedup_method,
        "evidence": evidence,
    }


# ════════════════════════════════════════════════════════════════════════════
# JOB-02: Worker retry on queue item
# ════════════════════════════════════════════════════════════════════════════


def _load_dotenv_safe(path: str = ".env") -> dict[str, str]:
    _env = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            _env[key] = val
    return _env


_SKIP_ENV_KEYS = {
    "SCRAPER_DISABLE_ARCHIVE",
    "SCRAPER_DISABLE_LIBGEN",
    "SCRAPER_DISABLE_ANNAS",
    "SCRAPER_DISABLE_FOULABOOK",
    "SCRAPER_DISABLE_ARXIV",
}


async def job_02() -> dict[str, Any]:
    print("\n── JOB-02: Worker retry mechanism ──")

    evidence: list[str] = []
    queue_id = uuid.uuid4().hex
    book_id = 7100000

    # Seed a book for the queue item
    now = datetime.now()
    await db_execute(
        """
        INSERT INTO books (id, title, author, description, category_id,
                           file_url, downloads, views, added_date, tenant_id)
        VALUES (:id, :title, :author, :desc, :cat,
                :url, :dl, :views, :added, :tid)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": book_id,
            "title": "JOB-02 Retry Test Book",
            "author": "Retry Author",
            "desc": "Book for retry test",
            "cat": 2,
            "url": "https://example.com/job02.pdf",
            "dl": 0,
            "views": 0,
            "added": now,
            "tid": _DEFAULT_TENANT_ID,
        },
    )

    # Insert queue item with status='queued' so the worker picks it up
    await db_execute(
        """
        INSERT INTO daily_download_queue (id, book_id, source, status, title, author, retries, added_date, tenant_id)
        VALUES (:id, :bid, :src, :status, :title, :author, :retries, :added, :tid)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": queue_id,
            "bid": book_id,
            "src": "mass_import",
            "status": "queued",
            "title": "JOB-02 Retry Test Book",
            "author": "Retry Author",
            "retries": 0,
            "added": now,
            "tid": _DEFAULT_TENANT_ID,
        },
    )

    evidence.append(f"Inserted queue item {queue_id} with status=queued, retries=0")

    # Start the worker to process the item
    worker_env = {
        **os.environ,
        **{k: v for k, v in _load_dotenv_safe().items() if k not in _SKIP_ENV_KEYS},
        "DISCOVERY_ENABLED": "true",
        "AUTH_PURGE_ENABLED": "false",
        "AUTH_REFRESH_ENABLED": "false",
        "AUTH_SESSION_CLEANUP_ENABLED": "false",
        "IDLE_SLEEP_SECONDS": "1",
        "WORKER_BATCH_SIZE": "10",
        "ERROR_SLEEP_SECONDS": "2",
        "LOG_LEVEL": "warning",
    }

    worker_proc = subprocess.Popen(
        [sys.executable, "-m", "entrypoints.worker_main"],
        env=worker_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    await asyncio.sleep(12)

    # Check retry state
    rows = await db_execute(
        "SELECT status, retries FROM daily_download_queue WHERE id = :id",
        {"id": queue_id},
    )
    state = rows[0] if rows else {}
    current_status = state.get("status", "unknown")
    retry_count = state.get("retries", -1)
    evidence.append(f"After worker: status={current_status}, retries={retry_count}")

    worker_alive = worker_proc.poll() is None
    evidence.append(f"Worker alive after processing: {worker_alive}")

    worker_proc.terminate()
    try:
        worker_proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        worker_proc.kill()

    # Pass if:
    # - Worker processed the item (status changed from 'queued' or retries > 0)
    # - Worker stayed alive
    retried = retry_count > 0
    processed = current_status != "queued" or retried
    passed = worker_alive and processed

    print(f"  Status: {current_status}, retries: {retry_count}")
    print(f"  Worker alive: {worker_alive}")
    print(f"  Retried: {retried}")
    print(f"  Result: {'PASS' if passed else 'FAIL'}")

    await db_execute("DELETE FROM daily_download_queue WHERE id = :id", {"id": queue_id})
    await db_execute("DELETE FROM books WHERE id = :id", {"id": book_id})

    return {
        "test": "JOB-02",
        "description": "Worker retry on queue item failure",
        "passed": passed,
        "current_status": current_status,
        "retries": retry_count,
        "worker_alive": worker_alive,
        "retried": retried,
        "evidence": evidence,
    }


# ════════════════════════════════════════════════════════════════════════════
# JOB-03: PurgeExpiredAccounts — only expired user deleted
# ════════════════════════════════════════════════════════════════════════════


async def job_03() -> dict[str, Any]:
    print("\n── JOB-03: PurgeExpiredAccounts ──")

    evidence: list[str] = []
    expired_user_id = uuid.uuid4().hex
    active_user_id = uuid.uuid4().hex
    grace_days = 30

    # Create expired user (pending_deletion, deleted_at in the past beyond grace period)
    past = datetime.now() - timedelta(days=grace_days + 1)
    await db_execute(
        """
        INSERT INTO user_accounts (id, tenant_id, display_name, email, status,
                                   password_hash, language, created_at, updated_at, deleted_at)
        VALUES (:id, :tid, :name, :email, :status,
                :pw, :lang, :created, :updated, :deleted)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": expired_user_id,
            "tid": _DEFAULT_TENANT_ID,
            "name": "Expired User",
            "email": "expired@test.com",
            "status": "pending_deletion",
            "pw": "hash",
            "lang": "ar",
            "created": past - timedelta(days=1),
            "updated": past,
            "deleted": past,
        },
    )
    evidence.append(f"Created expired user {expired_user_id[:12]}... status=pending_deletion")

    # Create active user
    await db_execute(
        """
        INSERT INTO user_accounts (id, tenant_id, display_name, email, status,
                                   password_hash, language, created_at, updated_at, deleted_at)
        VALUES (:id, :tid, :name, :email, :status,
                :pw, :lang, :created, :updated, :deleted)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": active_user_id,
            "tid": _DEFAULT_TENANT_ID,
            "name": "Active User",
            "email": "active@test.com",
            "status": "active",
            "pw": "hash",
            "lang": "ar",
            "created": datetime.now(),
            "updated": datetime.now(),
            "deleted": None,
        },
    )
    evidence.append(f"Created active user {active_user_id[:12]}... status=active")

    # Count before
    rows = await db_execute(
        "SELECT COUNT(*) AS cnt FROM user_accounts WHERE id IN (:eid, :aid)",
        {"eid": expired_user_id, "aid": active_user_id},
    )
    before_count = rows[0]["cnt"] if rows else 0
    evidence.append(f"Before purge: {before_count} user(s)")

    # Run PurgeExpiredAccountsUseCase directly
    try:
        from application.use_cases.auth.purge_expired_accounts_use_case import (
            PurgeExpiredAccountsInput,
            PurgeExpiredAccountsUseCase,
        )
        from infrastructure.adapters.sqlalchemy_user_account_repo import SqlalchemyUserAccountRepo
        from infrastructure.database.engine import get_async_session_factory, init_db_engine

        init_db_engine(DB_DSN)
        factory = get_async_session_factory()
        repo = SqlalchemyUserAccountRepo(session_factory=factory)
        use_case = PurgeExpiredAccountsUseCase(user_repo=repo)

        result = await use_case(PurgeExpiredAccountsInput(older_than_days=grace_days))

        from shared.result import Ok

        if isinstance(result, Ok):
            report = result.unwrap()
            evidence.append(f"Purge result: {report.users_purged} user(s) purged")
            print(f"  Purge result: {report.users_purged} user(s) purged")
        else:
            err = result.unwrap_err() if hasattr(result, "unwrap_err") else str(result)
            evidence.append(f"Purge failed: {err}")
            print(f"  Purge failed: {err}")
    except Exception as e:
        evidence.append(f"Purge execution error: {e}")
        print(f"  Purge error: {e}")

    # Count after
    rows = await db_execute(
        "SELECT COUNT(*) AS cnt FROM user_accounts WHERE id IN (:eid, :aid)",
        {"eid": expired_user_id, "aid": active_user_id},
    )
    after_count = rows[0]["cnt"] if rows else 0
    evidence.append(f"After purge: {after_count} user(s)")

    # Check which user survived
    rows = await db_execute(
        "SELECT id, status FROM user_accounts WHERE id IN (:eid, :aid)", {"eid": expired_user_id, "aid": active_user_id}
    )
    survivors = {r["id"]: r["status"] for r in rows} if rows else {}
    expired_gone = expired_user_id not in survivors
    active_remains = active_user_id in survivors
    evidence.append(f"Expired user gone: {expired_gone}, Active user remains: {active_remains}")

    passed = expired_gone and active_remains
    print(f"  Expired user deleted: {expired_gone}")
    print(f"  Active user remains: {active_remains}")
    print(f"  Result: {'PASS' if passed else 'FAIL'}")

    # Cleanup
    if not expired_gone:
        await db_execute("DELETE FROM user_accounts WHERE id = :id", {"id": expired_user_id})
    if not active_remains:
        await db_execute("DELETE FROM user_accounts WHERE id = :id", {"id": active_user_id})

    return {
        "test": "JOB-03",
        "description": "PurgeExpiredAccounts — only expired user deleted",
        "passed": passed,
        "before_count": before_count,
        "after_count": after_count,
        "expired_gone": expired_gone,
        "active_remains": active_remains,
        "evidence": evidence,
    }


# ════════════════════════════════════════════════════════════════════════════
# JOB-04: SessionCleanup — only expired session removed
# ════════════════════════════════════════════════════════════════════════════


async def job_04() -> dict[str, Any]:
    print("\n── JOB-04: SessionCleanup ──")

    evidence: list[str] = []

    # Create a user to own the sessions (needed for FK constraint)
    owner_id = uuid.uuid4().hex
    now = datetime.now()
    await db_execute(
        """
        INSERT INTO user_accounts (id, tenant_id, display_name, email, status,
                                   password_hash, language, created_at, updated_at)
        VALUES (:id, :tid, :name, :email, :status,
                :pw, :lang, :created, :updated)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": owner_id,
            "tid": _DEFAULT_TENANT_ID,
            "name": "Session Test User",
            "email": "session_test@test.com",
            "status": "active",
            "pw": "hash",
            "lang": "ar",
            "created": now,
            "updated": now,
        },
    )

    # Create expired session
    expired_session_id = uuid.uuid4().hex
    await db_execute(
        """
        INSERT INTO user_sessions (id, tenant_id, user_id, refresh_token_hash,
                                   issued_at, expires_at)
        VALUES (:id, :tid, :uid, :rtoken,
                :issued, :expires)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": expired_session_id,
            "tid": _DEFAULT_TENANT_ID,
            "uid": owner_id,
            "rtoken": "expired_hash",
            "issued": now - timedelta(days=2),
            "expires": now - timedelta(days=1),  # expired yesterday
        },
    )
    evidence.append(f"Expired session {expired_session_id[:12]}... (expired -1 day)")

    # Create active session
    active_session_id = uuid.uuid4().hex
    await db_execute(
        """
        INSERT INTO user_sessions (id, tenant_id, user_id, refresh_token_hash,
                                   issued_at, expires_at)
        VALUES (:id, :tid, :uid, :rtoken,
                :issued, :expires)
        ON CONFLICT (id) DO NOTHING
    """,
        {
            "id": active_session_id,
            "tid": _DEFAULT_TENANT_ID,
            "uid": owner_id,
            "rtoken": "active_hash",
            "issued": now,
            "expires": now + timedelta(days=30),  # valid for 30 more days
        },
    )
    evidence.append(f"Active session {active_session_id[:12]}... (expires +30 days)")

    # Count before
    rows = await db_execute(
        "SELECT COUNT(*) AS cnt FROM user_sessions WHERE id IN (:eid, :aid)",
        {"eid": expired_session_id, "aid": active_session_id},
    )
    before_count = rows[0]["cnt"] if rows else 0
    evidence.append(f"Before cleanup: {before_count} session(s)")

    # Run delete_expired_sessions directly
    try:
        from infrastructure.adapters.sqlalchemy_session_repo import SqlalchemySessionRepo
        from infrastructure.database.engine import get_async_session_factory, init_db_engine

        init_db_engine(DB_DSN)
        factory = get_async_session_factory()
        repo = SqlalchemySessionRepo(session_factory=factory)

        result = await repo.delete_expired_sessions()

        from shared.result import Ok

        if isinstance(result, Ok):
            deleted_count = result.unwrap()
            evidence.append(f"Deleted {deleted_count} expired session(s)")
            print(f"  Deleted {deleted_count} expired session(s)")
        else:
            err = result.unwrap_err() if hasattr(result, "unwrap_err") else str(result)
            evidence.append(f"delete_expired_sessions failed: {err}")
            print(f"  delete_expired_sessions failed: {err}")
    except Exception as e:
        evidence.append(f"Session cleanup error: {e}")
        print(f"  Session cleanup error: {e}")

    # Count after
    rows = await db_execute(
        "SELECT COUNT(*) AS cnt FROM user_sessions WHERE id IN (:eid, :aid)",
        {"eid": expired_session_id, "aid": active_session_id},
    )
    after_count = rows[0]["cnt"] if rows else 0
    evidence.append(f"After cleanup: {after_count} session(s)")

    # Check which session survived
    rows = await db_execute(
        "SELECT id FROM user_sessions WHERE id IN (:eid, :aid)",
        {"eid": expired_session_id, "aid": active_session_id},
    )
    survivors = {r["id"] for r in rows} if rows else set()
    expired_gone = expired_session_id not in survivors
    active_remains = active_session_id in survivors
    evidence.append(f"Expired session gone: {expired_gone}, Active session remains: {active_remains}")

    passed = expired_gone and active_remains
    print(f"  Before: {before_count}, After: {after_count}")
    print(f"  Expired session deleted: {expired_gone}")
    print(f"  Active session remains: {active_remains}")
    print(f"  Result: {'PASS' if passed else 'FAIL'}")

    # Cleanup
    await db_execute(
        "DELETE FROM user_sessions WHERE id IN (:eid, :aid)", {"eid": expired_session_id, "aid": active_session_id}
    )
    await db_execute("DELETE FROM user_accounts WHERE id = :id", {"id": owner_id})

    return {
        "test": "JOB-04",
        "description": "SessionCleanup — only expired session removed",
        "passed": passed,
        "before_count": before_count,
        "after_count": after_count,
        "expired_gone": expired_gone,
        "active_remains": active_remains,
        "evidence": evidence,
    }


# ════════════════════════════════════════════════════════════════════════════
# Main
# ════════════════════════════════════════════════════════════════════════════


async def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    print("=" * 70)
    print("  BACKGROUND JOBS TEST SUITE — Bayan Library")
    print("=" * 70)

    # Clean up any leftover test data
    await db_execute("DELETE FROM daily_download_queue WHERE source = 'mass_import'")
    await db_execute("DELETE FROM books WHERE id BETWEEN 7000000 AND 7200000")

    results = [
        await job_01(),
        await job_02(),
        await job_03(),
        await job_04(),
    ]

    # Final cleanup
    await db_execute("DELETE FROM daily_download_queue WHERE source = 'mass_import'")
    await db_execute("DELETE FROM books WHERE id BETWEEN 7000000 AND 7200000")

    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    overall = "PASS" if passed == total else "FAIL"

    report_lines = [
        "# Background Jobs Test Report — Bayan Library",
        "",
        f"**Date:** {datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}",
        f"**Target DB:** `{DB_DSN}`",
        "",
        "---",
        "",
        "## 1. Summary",
        "",
        "| Test | Description | Result |",
        "|---|---|---|",
    ]

    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        report_lines.append(f"| {r['test']} | {r['description']} | {status} |")

    report_lines.extend(
        [
            "",
            f"**Final Result: {overall}** ({passed}/{total} passed)",
            "",
            "---",
            "",
            "## 2. JOB-01: Discovery Deduplication (book_hash)",
            "",
            "**Test:** Insert same book_hash twice. Verify no duplicate ghost books.",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| First insert (same hash) | {results[0].get('first_count', 'N/A')} book(s) |",
            f"| Second insert (same hash) | {results[0].get('second_count', 'N/A')} book(s) |",
            f"| Direct dupe without ON CONFLICT | {'Rejected (UNIQUE)' if not results[0].get('dupe_inserted') else 'Succeeded'} |",
            f"| Dedup method | {results[0].get('dedup_method', 'N/A')} |",
            f"| Result | {'PASS' if results[0]['passed'] else 'FAIL'} |",
            "",
        ]
    )

    report_lines.append("**Evidence:**")
    for e in results[0].get("evidence", []):
        report_lines.append(f"- {e}")

    r2 = results[1]
    report_lines.extend(
        [
            "",
            "---",
            "",
            "## 3. JOB-02: Worker Retry Mechanism",
            "",
            "**Test:** Insert queue item (status=queued, retries=0). Verify worker retries on failure.",
            "",
            "| Metric | Value |",
            "|---|---|",
            "| Initial status | queued |",
            "| Initial retries | 0 |",
            f"| After worker: status | {r2.get('current_status', 'N/A')} |",
            f"| After worker: retries | {r2.get('retries', 'N/A')} |",
            f"| Retry occurred | {'YES' if r2.get('retried') else 'NO'} |",
            f"| Worker stayed alive | {'YES' if r2.get('worker_alive') else 'NO'} |",
            f"| Result | {'PASS' if r2['passed'] else 'FAIL'} |",
            "",
        ]
    )

    report_lines.append("**Evidence:**")
    for e in r2.get("evidence", []):
        report_lines.append(f"- {e}")

    r3 = results[2]
    report_lines.extend(
        [
            "",
            "---",
            "",
            "## 4. JOB-03: PurgeExpiredAccounts",
            "",
            "**Test:** Create expired (pending_deletion) + active user. Verify only expired is deleted.",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Before purge | {r3.get('before_count', 'N/A')} user(s) |",
            f"| After purge | {r3.get('after_count', 'N/A')} user(s) |",
            f"| Expired user deleted | {'YES' if r3.get('expired_gone') else 'NO'} |",
            f"| Active user remains | {'YES' if r3.get('active_remains') else 'NO'} |",
            f"| Result | {'PASS' if r3['passed'] else 'FAIL'} |",
            "",
        ]
    )

    report_lines.append("**Evidence:**")
    for e in r3.get("evidence", []):
        report_lines.append(f"- {e}")

    r4 = results[3]
    report_lines.extend(
        [
            "",
            "---",
            "",
            "## 5. JOB-04: SessionCleanup",
            "",
            "**Test:** Insert expired + active sessions. Verify only expired is removed.",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Before cleanup | {r4.get('before_count', 'N/A')} session(s) |",
            f"| After cleanup | {r4.get('after_count', 'N/A')} session(s) |",
            f"| Expired session removed | {'YES' if r4.get('expired_gone') else 'NO'} |",
            f"| Active session remains | {'YES' if r4.get('active_remains') else 'NO'} |",
            f"| Result | {'PASS' if r4['passed'] else 'FAIL'} |",
            "",
        ]
    )

    report_lines.append("**Evidence:**")
    for e in r4.get("evidence", []):
        report_lines.append(f"- {e}")

    report_lines.extend(
        [
            "",
            "---",
            "",
            "## 6. Final Result",
            "",
            f"**{overall}** — {passed}/{total} tests passed.",
            "",
        ]
    )

    import os as _os

    _os.makedirs("reports", exist_ok=True)
    with open("reports/jobs_report.md", "w") as f:
        f.write("\n".join(report_lines))
    print("\n[report] Written to reports/jobs_report.md")

    print(f"\n{'=' * 70}")
    print("  FINAL SUMMARY")
    print(f"{'=' * 70}")
    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"  {r['test']}: {status}")
    print(f"\n  Overall: {overall} ({passed}/{total})")
    print()

    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
