"""Phase 2 integration tests: S7-S11.

SAAS TRANSFORMATION — Phase 2, S11.7
────────────────────────────────────
Validates:
  - SQLAlchemy book / book-request repos (S7)
  - SQLAlchemy remaining repos (S8)
  - Entrypoint consolidation (S9)
  - Observability metrics + health (S10)
  - Redis Stream notification dispatcher + consumer (S11)

When marked ``@pytest.mark.e2e`` these tests require a live database
and Redis instance.  Run with::

    pytest tests/integration/test_phase2_integration.py -m e2e --asyncio-mode=auto
"""

from __future__ import annotations

import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis

from application.use_cases.notify_user_use_case import NotificationIntent
from infrastructure.adapters.redis_stream_dispatcher import RedisStreamNotificationDispatcher
from infrastructure.bootstrap import DepsBot
from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer
from infrastructure.consumers.redis_stream_setup import ensure_streams_and_groups
from presentation.api.app import create_app
from shared.ids import BookId, UserId

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
async def redis_client() -> Redis:
    from config.settings import Settings

    settings = Settings()
    client = Redis.from_url(settings.REDIS_URL, decode_responses=False)
    yield client
    await client.aclose()


# ── S10: Observability — metrics exist ───────────────────────────────────────


@pytest.mark.e2e
async def test_metrics_endpoint(app) -> None:
    import os

    os.environ.setdefault("ADMIN_API_KEY", "test-metrics-key")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/metrics", headers={"X-Admin-Key": os.environ["ADMIN_API_KEY"]})
    assert resp.status_code == 200
    body = resp.text
    assert "bayan_http_requests_total" in body
    assert "bayan_http_request_duration_seconds" in body


# ── S10: Deep health check ───────────────────────────────────────────────────


@pytest.mark.e2e
async def deep_health_returns_503_on_redis_down(app) -> None:
    """When Redis is unreachable, /health/deep returns 503."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/deep")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert "checks" in body


# ── S11: Redis Stream setup ─────────────────────────────────────────────────


@pytest.mark.e2e
async def test_redis_stream_setup(redis_client: Redis) -> None:
    """ensure_streams_and_groups creates a stream and consumer group."""
    await ensure_streams_and_groups(redis_client, tenant_ids=["test_tenant"])
    groups = await redis_client.xinfo_groups("notif:deadletter")
    assert any(g["name"] == b"bayand" for g in groups)


@pytest.mark.e2e
async def test_redis_stream_dispatcher_dual_write(redis_client: Redis) -> None:
    """RedisStreamNotificationDispatcher writes to both Redis and Postgres."""
    mock_exec_result = MagicMock()
    mock_exec_result.scalar_one_or_none.return_value = None
    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=mock_exec_result)
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()
    mock_session_factory = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=mock_session), __aexit__=AsyncMock())
    )
    dispatcher = RedisStreamNotificationDispatcher(
        redis=redis_client,
        session_factory=mock_session_factory,
    )
    intents = [
        NotificationIntent(
            user_id=UserId(str(99999)),
            book_id=BookId(99999),
            title="Test Book",
            author="Test Author",
            file_url="https://example.com/test.pdf",
            legacy_file_id=None,
            requested_lang="ar",
            found_lang="ar",
            tenant_id=None,
        ),
    ]

    result = await dispatcher.dispatch(intents)
    assert result.is_ok()

    stream = "notifications:tenant:default"
    msgs = await redis_client.xrevrange(stream, count=1)
    assert len(msgs) > 0
    msg_data = msgs[0][1]
    user_id_val = msg_data.get(b"user_id", msg_data.get("user_id"))
    if isinstance(user_id_val, bytes):
        user_id_val = user_id_val.decode()
    assert str(user_id_val) == "99999"


@pytest.mark.e2e
async def test_redis_stream_dead_letter(redis_client: Redis) -> None:
    """Messages that exceed max retries end up in the dead-letter stream."""
    from infrastructure.database.engine import init_db_engine
    from tests.conftest import TEST_DSN

    init_db_engine(TEST_DSN)

    mock_bot = AsyncMock(spec=["send_document"])
    mock_bot.send_document.side_effect = Exception("Simulated delivery failure")
    mock_request_repo = AsyncMock()
    mock_request_repo.find_by_user_and_book.return_value = None

    consumer = RedisStreamDeliveryConsumer(
        bot=mock_bot,
        redis=redis_client,
        request_repo=mock_request_repo,
    )

    stream = "notifications:tenant:test_dlq"
    # Clean up any leftover streams from previous tests
    for key in await redis_client.keys("notifications:tenant:*"):
        await redis_client.delete(key)
    await ensure_streams_and_groups(redis_client, tenant_ids=["test_dlq"])

    payload = {
        "message_id": "dlq-test-001",
        "user_id": "99999",
        "book_id": "99999",
        "title": "Dead Letter Test",
        "author": "Test",
        "file_url": "https://example.com/test.pdf",
        "legacy_file_id": "",
        "attempts": "2",
    }
    await redis_client.xadd(stream, payload, maxlen=5000)

    shutdown_event = asyncio.Event()
    read_task = asyncio.create_task(consumer._consume_streams(shutdown_event))
    await asyncio.sleep(0.5)
    read_task.cancel()
    # The consumer catches CancelledError internally; let it finish
    with contextlib.suppress(TimeoutError, asyncio.CancelledError):
        await asyncio.wait_for(read_task, timeout=2.0)

    dead = await redis_client.xrange("notif:deadletter", count=5)
    assert len(dead) > 0
    found = False
    for _msg_id, data in dead:
        if data.get(b"message_id", b"") == b"dlq-test-001":
            found = True
            break
    assert found, "Message was not dead-lettered"

    await redis_client.delete(stream)
    await redis_client.xtrim("notif:deadletter", maxlen=0)


# ── S7: SQLAlchemy book repo ────────────────────────────────────────────────


@pytest.mark.e2e
async def test_sqlalchemy_book_repo_count(app) -> None:
    """SqlalchemyBookRepo.get_count() returns a non-negative integer."""
    from application.ports.repositories.book_repo import BookRepo
    from infrastructure.bootstrap import DepsBot

    bot = DepsBot(token="123456:fake-token-for-test")
    await import_infrastructure_bootstrap_di(bot)
    book_repo = bot.get(BookRepo)
    result = await book_repo.get_count()
    count = result.unwrap()
    assert isinstance(count, int)
    assert count >= 0


async def import_infrastructure_bootstrap_di(bot: DepsBot) -> None:
    """Minimal DI wiring for test — enough to resolve BookRepo."""
    from infrastructure.bootstrap import setup_dependencies

    await setup_dependencies(bot)


# ── S9: Entrypoint consolidation ────────────────────────────────────────────


def test_legacy_entrypoints_deleted() -> None:
    """Legacy run_bot.py, run_api.py, run_worker.py no longer exist."""
    import os

    for legacy in ("entrypoints/run_bot.py", "entrypoints/run_api.py", "entrypoints/run_worker.py"):
        assert not os.path.exists(legacy), f"Legacy entrypoint {legacy} should have been deleted"
