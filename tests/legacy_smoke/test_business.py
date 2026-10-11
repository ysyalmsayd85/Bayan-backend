"""Business Logic Test Suite — Bayan Library.

Tests:
  BUS-01  Same user requests same book twice → no duplicate queue entry
  BUS-02  Insert book w/o category → CategoryService assigns correct category
  BUS-03  Dispatch notification → dual-write to Redis Stream + notification_outbox
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

_env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.isfile(_env_path):
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith("#"):
                continue
            _key, _, _value = _line.partition("=")
            os.environ.setdefault(_key.strip(), _value.strip())
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-123")

from sqlalchemy import text

logging.basicConfig(level=logging.WARNING, format="%(levelname)s:%(name)s:%(message)s")

DB_DSN = "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test"


@dataclass
class TestResult:
    test_id: str
    description: str
    passed: bool
    detail: str = ""
    evidence: list[str] = field(default_factory=list)
    __test__ = False  # dataclass — not a pytest test class


results: list[TestResult] = []


def record(
    test_id: str,
    description: str,
    passed: bool,
    detail: str = "",
    evidence: list[str] | None = None,
) -> TestResult:
    tr = TestResult(
        test_id=test_id,
        description=description,
        passed=passed,
        detail=detail,
        evidence=evidence or [],
    )
    results.append(tr)
    status = "PASS" if passed else "FAIL"
    print(f"  [{test_id}] {status} — {detail[:200]}")
    return tr


async def db_execute(sql: str, params: dict | None = None) -> list[dict]:
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(DB_DSN)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text(sql), params or {})
            rows = [dict(r._mapping) for r in result.fetchall()] if result.returns_rows else []
            await conn.commit()
            return rows
    finally:
        await engine.dispose()


async def get_redis():
    from redis.asyncio import Redis

    r = Redis.from_url("redis://localhost:6379/0")
    return r


async def cleanup_user(user_id: int) -> None:
    await db_execute("DELETE FROM notifications WHERE user_id = :uid", {"uid": str(user_id)})
    await db_execute("DELETE FROM book_requests WHERE user_id = :uid", {"uid": user_id})
    await db_execute("DELETE FROM users_profiles WHERE user_id = :uid", {"uid": user_id})
    await db_execute("DELETE FROM user_accounts WHERE id = :uid", {"uid": str(user_id)})


async def cleanup_book(book_id: int) -> None:
    await db_execute("DELETE FROM notification_outbox WHERE book_id = :bid", {"bid": book_id})
    await db_execute("DELETE FROM daily_download_queue WHERE book_id = :bid", {"bid": book_id})
    await db_execute("DELETE FROM book_requests WHERE book_id = :bid", {"bid": book_id})
    await db_execute("DELETE FROM books WHERE id = :bid", {"bid": book_id})


# ═══════════════════════════════════════════════════════════════════════════
# BUS-01: Same user requests same book twice
# ═══════════════════════════════════════════════════════════════════════════


async def test_bus01_duplicate_book_request() -> TestResult:
    evidence: list[str] = []
    tag = f"bus01-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC).replace(tzinfo=None)

    # Create test user in users_profiles (BIGINT id) and user_accounts
    user_id = int(datetime.now(UTC).timestamp() * 1000) % 2_000_000_000
    await db_execute(
        "INSERT INTO user_accounts (id, tenant_id, display_name, status) VALUES (:uid, :tenant, :name, :status)",
        {"uid": str(user_id), "tenant": "default", "name": f"Test User {tag}", "status": "active"},
    )
    await db_execute(
        "INSERT INTO users_profiles (user_id, username, first_name, is_banned, tenant_id) VALUES (:uid, :uname, :fname, :banned, :tenant)",
        {
            "uid": user_id,
            "uname": f"test_user_{tag}",
            "fname": f"Test User {tag}",
            "banned": False,
            "tenant": "00000000000000000000000000000000",
        },
    )
    evidence.append(f"Created user: user_id={user_id}")

    # Create test book (book_id auto-generated)
    book_row = await db_execute(
        """INSERT INTO books (title, author, category_id, description, tenant_id)
           VALUES (:title, :author, :cat, :desc, :tenant)
           RETURNING id""",
        {"title": f"Test Book {tag}", "author": "Test Author", "cat": 1, "desc": "test", "tenant": "default"},
    )
    book_id = book_row[0]["id"]
    evidence.append(f"Created book: id={book_id}")

    # ── First request: INSERT into book_requests + daily_download_queue ──
    req_id_1 = uuid.uuid4().hex
    queue_id_1 = uuid.uuid4().hex
    await db_execute(
        """INSERT INTO book_requests (id, user_id, book_id, status, requested_at, tenant_id)
           VALUES (:rid, :uid, :bid, :status, :now, :tenant)""",
        {"rid": req_id_1, "uid": user_id, "bid": book_id, "status": "pending", "now": now, "tenant": "default"},
    )
    evidence.append(f"First request inserted: id={req_id_1[:8]}...")

    await db_execute(
        """INSERT INTO daily_download_queue (id, book_id, source, status, retries, tenant_id)
           VALUES (:qid, :bid, :src, :status, :retries, :tenant)""",
        {
            "qid": queue_id_1,
            "bid": book_id,
            "src": "user_request",
            "status": "queued",
            "retries": 0,
            "tenant": "default",
        },
    )
    evidence.append(f"First queue entry inserted: id={queue_id_1[:8]}...")

    rows_before = await db_execute(
        "SELECT COUNT(*) AS cnt FROM book_requests WHERE user_id = :uid AND book_id = :bid",
        {"uid": user_id, "bid": book_id},
    )
    queue_before = await db_execute(
        "SELECT COUNT(*) AS cnt FROM daily_download_queue WHERE book_id = :bid",
        {"bid": book_id},
    )
    evidence.append(
        f"Before second request: book_requests={rows_before[0]['cnt']}, queue_entries={queue_before[0]['cnt']}"
    )

    # ── Second request: same user + same book → should be blocked ──
    req_id_2 = uuid.uuid4().hex
    try:
        await db_execute(
            """INSERT INTO book_requests (id, user_id, book_id, status, requested_at, tenant_id)
               VALUES (:rid, :uid, :bid, :status, :now, :tenant)""",
            {"rid": req_id_2, "uid": user_id, "bid": book_id, "status": "pending", "now": now, "tenant": "default"},
        )
        duplicate_allowed = True
        evidence.append("Second request INSERT succeeded (no constraint violation)")
    except Exception as e:
        duplicate_allowed = False
        evidence.append(f"Second request INSERT blocked by constraint: {e}")

    # ── Verify state after second attempt ──
    rows_after = await db_execute(
        "SELECT id, status FROM book_requests WHERE user_id = :uid AND book_id = :bid ORDER BY requested_at",
        {"uid": user_id, "bid": book_id},
    )
    queue_after = await db_execute(
        "SELECT id, status FROM daily_download_queue WHERE book_id = :bid",
        {"bid": book_id},
    )
    evidence.append(f"After second request: book_requests={len(rows_after)}, queue_entries={len(queue_after)}")

    for r in rows_after:
        evidence.append(f"  book_request id={r['id'][:8]}... status={r['status']}")
    for q in queue_after:
        evidence.append(f"  queue id={q['id'][:8]}... status={q['status']}")

    passed = not duplicate_allowed and len(rows_after) <= 1 and len(queue_after) <= 1

    await cleanup_user(user_id)
    await cleanup_book(book_id)

    return record(
        "BUS-01",
        "Same user requests same book twice — no duplicate queue entry",
        passed,
        f"Duplicate blocked={not duplicate_allowed}, book_requests={len(rows_after)}, queue={len(queue_after)}",
        evidence,
    )


# ═══════════════════════════════════════════════════════════════════════════
# BUS-02: Insert book without category → CategoryService assigns correct one
# ═══════════════════════════════════════════════════════════════════════════


async def test_bus02_auto_categorize() -> TestResult:
    evidence: list[str] = []

    from domain.services.auto_categorize import (
        CAT_HISTORY_GEOGRAPHY,
        guess_category_result,
    )

    # Test with Arabic title that contains "تاريخ" (History)
    arabic_title = "تاريخ الأندلس"  # "History of Andalusia"
    result_ar = guess_category_result(arabic_title)
    evidence.append(f"Arabic title: '{arabic_title}'")
    evidence.append(f"  category_id={result_ar.category_id}, confident={result_ar.confident}")
    if result_ar.matched_pattern:
        evidence.append(f"  matched_pattern='{result_ar.matched_pattern[:60]}...'")

    # Test with English title — won't match Arabic keywords
    english_title = "History of Andalusia"
    result_en = guess_category_result(english_title)
    evidence.append(f"English title: '{english_title}'")
    evidence.append(f"  category_id={result_en.category_id}, confident={result_en.confident}")

    # Additional Arabic titles that should match other categories
    additional_cases = [
        ("مقدمة في البرمجة", 8, "Computing & Technology"),  # برمجة → CAT_COMPUTING_TECHNOLOGY
        ("رواية بوليسية", 1, "Arabic Literature"),  # رواية → CAT_LITERATURE_ARABIC
        ("تفسير القرآن الكريم", 3, "Islamic Studies"),  # تفسير|قرآن → CAT_ISLAMIC_STUDIES
        ("فيزياء الكم", 4, "Natural Sciences"),  # فيزياء → CAT_NATURAL_SCIENCES
        ("صحة القلب والغذاء", 7, "Medicine & Health"),  # صحة|غذاء → CAT_MEDICINE_HEALTH
        ("كتاب في الاقتصاد والاستثمار", 6, "Economics & Business"),  # اقتصاد → CAT_ECONOMICS_BUSINESS
    ]
    evidence.append("\nAdditional test cases:")
    all_extra_ok = True
    for title, expected_id, label in additional_cases:
        r = guess_category_result(title)
        ok = r.category_id == expected_id
        if not ok:
            all_extra_ok = False
        evidence.append(f"  '{title}' ({label}) → id={r.category_id} (expected={expected_id}) {'✅' if ok else '❌'}")

    passed = result_ar.category_id == CAT_HISTORY_GEOGRAPHY and result_ar.confident is True and all_extra_ok

    return record(
        "BUS-02",
        "CategoryService assigns correct category via keyword classifier",
        passed,
        f"History→ID={result_ar.category_id}, confident={result_ar.confident}, extra_ok={all_extra_ok}",
        evidence,
    )


# ═══════════════════════════════════════════════════════════════════════════
# BUS-03: Dispatch notification → dual-write to Redis Stream + outbox
# ═══════════════════════════════════════════════════════════════════════════


async def test_bus03_notification_dual_write() -> TestResult:
    evidence: list[str] = []
    tag = f"bus03-{uuid.uuid4().hex[:8]}"

    # Create test user in both user_accounts and users_profiles
    user_id = int(datetime.now(UTC).timestamp() * 1000) % 2_000_000_000
    await db_execute(
        "INSERT INTO user_accounts (id, tenant_id, display_name, status) VALUES (:uid, :tenant, :name, :status)",
        {"uid": str(user_id), "tenant": "default", "name": f"Notif User {tag}", "status": "active"},
    )
    await db_execute(
        "INSERT INTO users_profiles (user_id, username, first_name, is_banned, tenant_id) VALUES (:uid, :uname, :fname, :banned, :tenant)",
        {
            "uid": user_id,
            "uname": f"notif_user_{tag}",
            "fname": f"Notif User {tag}",
            "banned": False,
            "tenant": "00000000000000000000000000000000",
        },
    )
    evidence.append(f"Created user: user_id={user_id}")

    book_row = await db_execute(
        """INSERT INTO books (title, author, category_id, description, tenant_id)
           VALUES (:title, :author, :cat, :desc, :tenant)
           RETURNING id""",
        {
            "title": f"Notif Book {tag}",
            "author": "Notif Author",
            "cat": 1,
            "desc": "test notification",
            "tenant": "default",
        },
    )
    book_id = book_row[0]["id"]
    evidence.append(f"Created book: id={book_id}")

    # Build a NotificationIntent
    from application.use_cases.notify_user_use_case import NotificationIntent
    from shared.ids import BookId, UserId

    intent = NotificationIntent(
        user_id=UserId(str(user_id)),
        book_id=BookId(book_id),
        title=f"Notif Book {tag}",
        author="Notif Author",
        file_url="https://example.com/book.pdf",
        legacy_file_id=None,
        requested_lang="ar",
        found_lang="ar",
        tenant_id="default",
    )

    # Dispatch via RedisStreamNotificationDispatcher
    from redis.asyncio import Redis
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from infrastructure.adapters.redis_stream_dispatcher import RedisStreamNotificationDispatcher

    engine = create_async_engine(DB_DSN)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    redis = Redis.from_url("redis://localhost:6379/0")

    dispatcher = RedisStreamNotificationDispatcher(redis=redis, session_factory=session_factory)
    result = await dispatcher.dispatch([intent])
    dispatch_ok = result.is_ok()

    evidence.append(
        f"\nDispatcher returned Ok({result.unwrap()})"
        if dispatch_ok
        else f"\nDispatcher returned Err: {result.unwrap_err()}"
    )

    # ── Verify Redis Stream ──
    stream_key = "notifications:tenant:default"
    stream_len = await redis.xlen(stream_key)
    evidence.append(f"\nRedis Stream '{stream_key}' length: {stream_len}")

    # Read back the most recent message
    raw = await redis.xrevrange(stream_key, count=1)
    if raw:
        msg_id, msg_data = raw[0]
        payload = {
            k.decode() if isinstance(k, bytes) else k: v.decode() if isinstance(v, bytes) else v
            for k, v in msg_data.items()
        }
        evidence.append(f"  Last message ID: {msg_id.decode() if isinstance(msg_id, bytes) else msg_id}")
        evidence.append(f"  Payload: user_id={payload.get('user_id')}, book_id={payload.get('book_id')}")
        evidence.append(f"           title={payload.get('title')}, author={payload.get('author')}")
        evidence.append(f"           file_url={payload.get('file_url')}")
        redis_user_id = payload.get("user_id")
        redis_book_id = payload.get("book_id")
        payload.get("title")
    else:
        redis_user_id = redis_book_id = None
        evidence.append("  (no messages in stream)")

    # ── Verify Postgres notification_outbox ──
    pg_rows = await db_execute(
        """SELECT id, user_id, book_id, title, author, file_url, status
           FROM notification_outbox
           WHERE user_id = :uid AND book_id = :bid
           ORDER BY created_at DESC""",
        {"uid": user_id, "bid": book_id},
    )
    evidence.append(f"\nPostgres notification_outbox: {len(pg_rows)} row(s)")
    for r in pg_rows:
        evidence.append(f"  id={r['id'][:8]}... user_id={r['user_id']} book_id={r['book_id']} status={r['status']}")

    pg_matched = any(r["user_id"] == user_id and r["book_id"] == book_id for r in pg_rows)

    redis_matched = (
        redis_user_id is not None and str(redis_user_id) == str(user_id) and str(redis_book_id) == str(book_id)
    )

    evidence.append(f"\nRedis match: {redis_matched} (user_id={redis_user_id}, book_id={redis_book_id})")
    evidence.append(f"Postgres match: {pg_matched}")

    # ── Cleanup postgres row ──
    for r in pg_rows:
        await db_execute("DELETE FROM notification_outbox WHERE id = :rid", {"rid": r["id"]})

    # Cleanup test data
    await cleanup_user(user_id)
    await cleanup_book(book_id)
    await redis.aclose()
    await engine.dispose()

    passed = dispatch_ok and redis_matched and pg_matched

    return record(
        "BUS-03",
        "Notification dual-write to Redis Stream + notification_outbox",
        passed,
        f"Dispatch={dispatch_ok}, Redis={redis_matched}, Postgres={pg_matched}",
        evidence,
    )


# ═══════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════


async def main() -> int:
    print("=" * 72)
    print("  Bayan Library — Business Logic Test Suite")
    print("=" * 72)

    print("\n── BUS-01: Same user requests same book twice ────────────────")
    await test_bus01_duplicate_book_request()

    print("\n── BUS-02: Auto-categorization ────────────────────────────────")
    await test_bus02_auto_categorize()

    print("\n── BUS-03: Notification dual-write ───────────────────────────")
    await test_bus03_notification_dual_write()

    # ── Summary ──
    print("\n" + "=" * 72)
    print("  RESULTS SUMMARY")
    print("=" * 72)
    passed = sum(1 for r in results if r.passed)
    total = len(results)
    for r in results:
        icon = "✅" if r.passed else "❌"
        print(f"  {icon} [{r.test_id}] {r.description}")
        print(f"       {r.detail}")
    print(f"\n  {passed}/{total} tests passed")
    verdict = "PASS" if passed == total else "FAIL"
    print(f"  FINAL VERDICT: {verdict}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code)
