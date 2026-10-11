"""Tenant scoping of the Redis Stream notification dispatcher.

Verifies the A2 remediation: ``NotificationIntent`` carries a ``tenant_id``
and ``RedisStreamNotificationDispatcher`` routes each intent to a per-tenant
stream (``notifications:tenant:{tenant_id}``) instead of collapsing every
tenant onto the default stream.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.notify_user_use_case import NotificationIntent
from infrastructure.adapters.redis_stream_dispatcher import RedisStreamNotificationDispatcher
from shared.ids import BookId, UserId

pytestmark = pytest.mark.asyncio


def _make_intent(tenant_id: str | None, user_id: int) -> NotificationIntent:
    return NotificationIntent(
        user_id=UserId(str(user_id)),
        book_id=BookId(99999),
        title="Test Book",
        author="Test Author",
        file_url="https://example.com/test.pdf",
        legacy_file_id=None,
        requested_lang="ar",
        found_lang="ar",
        tenant_id=tenant_id,
    )


def _dispatcher(redis: AsyncMock) -> RedisStreamNotificationDispatcher:
    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()
    mock_session_factory = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=mock_session), __aexit__=AsyncMock())
    )
    return RedisStreamNotificationDispatcher(redis=redis, session_factory=mock_session_factory)


class TestTenantIsolation:
    async def test_two_tenants_use_distinct_stream_keys(self) -> None:
        """Intents for two tenants must be written to two separate streams."""
        redis = AsyncMock()
        dispatcher = _dispatcher(redis)

        tenant_a = _make_intent(tenant_id="tenant-a", user_id=1)
        tenant_b = _make_intent(tenant_id="tenant-b", user_id=2)
        result = await dispatcher.dispatch([tenant_a, tenant_b])

        assert result.is_ok()
        streams_written = {call.args[0] for call in redis.xadd.call_args_list}
        assert streams_written == {"notifications:tenant:tenant-a", "notifications:tenant:tenant-b"}

    async def test_distinct_stream_keys_are_not_collapsed(self) -> None:
        """Regression: previously both intents landed on the default stream."""
        redis = AsyncMock()
        dispatcher = _dispatcher(redis)

        tenant_a = _make_intent(tenant_id="tenant-a", user_id=1)
        tenant_b = _make_intent(tenant_id="tenant-b", user_id=2)
        await dispatcher.dispatch([tenant_a, tenant_b])

        payloads_per_stream: dict[str, list] = {}
        for call in redis.xadd.call_args_list:
            payloads_per_stream.setdefault(call.args[0], []).append(call.args[1])

        assert len(payloads_per_stream) == 2
        assert "notifications:tenant:default" not in payloads_per_stream

    async def test_null_tenant_falls_back_to_default(self) -> None:
        """An intent with no tenant_id still routes to the default stream."""
        redis = AsyncMock()
        dispatcher = _dispatcher(redis)

        intent = _make_intent(tenant_id=None, user_id=42)
        await dispatcher.dispatch([intent])

        stream = redis.xadd.call_args.args[0]
        assert stream == "notifications:tenant:default"

    async def test_tenant_isolation_double_write_posts_tenant_id(self) -> None:
        """The Postgres outbox write must carry the intent's tenant_id."""
        redis = AsyncMock()

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))
        mock_session.add = MagicMock()
        mock_session.commit = AsyncMock()

        cm = AsyncMock()
        cm.__aenter__.return_value = mock_session
        mock_session_factory = MagicMock(return_value=cm)

        dispatcher = RedisStreamNotificationDispatcher(redis=redis, session_factory=mock_session_factory)

        intent = _make_intent(tenant_id="tenant-x", user_id=9)
        await dispatcher.dispatch([intent])

        outbox_rows = [c.args[0] for c in mock_session.add.call_args_list]
        outbox_rows = [row for row in outbox_rows if type(row).__name__ == "NotificationOutboxModel"]
        assert outbox_rows, "expected at least one NotificationOutboxModel row"
        assert all(getattr(row, "tenant_id", None) == "tenant-x" for row in outbox_rows)
