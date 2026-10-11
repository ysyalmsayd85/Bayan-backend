"""Unit tests for the WebSocket push consumer (remediation A3).

The consumer reads ``notifications:tenant:*`` Redis streams and pushes each
message to connected WebSocket clients via ``ConnectionManager.send_personal``.
These tests exercise the consumer with a mocked Redis client and a fake
websocket manager, without requiring a live Redis or Postgres.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from presentation.api.websocket_consumer import WebSocketPushConsumer


class _FakeManager:
    """Records pushes per user, mimicking ConnectionManager's public API."""

    def __init__(self) -> None:
        self.connected: set[str] = set()
        self.pushed: list[tuple[str, dict]] = []

    def is_connected(self, user_id: str) -> bool:
        return user_id in self.connected

    async def send_personal(self, user_id: str, data: dict) -> None:
        self.pushed.append((user_id, data))


def _make_consumer(redis: AsyncMock, manager: _FakeManager) -> WebSocketPushConsumer:
    return WebSocketPushConsumer(redis=redis, websocket_manager=manager)


def _claim_message(redis: AsyncMock, *messages: dict) -> None:
    """Configure the redis mock to return one batch containing the messages."""
    redis.xreadgroup.return_value = [("notifications:tenant:tenant-a", [(f"1-{i}", m) for i, m in enumerate(messages)])]

    async def _scan(cursor: int = 0, **kwargs):
        return (0, ["notifications:tenant:tenant-a"])

    redis.scan.side_effect = _scan


class TestPushToOneConnectedUser:
    @pytest.mark.asyncio
    async def test_pushes_to_connected_user(self) -> None:
        manager = _FakeManager()
        manager.connected.add("u1")
        redis = AsyncMock()
        _claim_message(redis, {"user_id": "u1", "book_id": "1", "title": "Book", "author": "A"})
        consumer = _make_consumer(redis, manager)

        await consumer._consume_streams(AsyncMock())

        assert len(manager.pushed) == 1
        user_id, payload = manager.pushed[0]
        assert user_id == "u1"
        assert payload["book_id"] == "1"
        assert payload["title"] == "Book"
        assert payload["type"] == "book_available"
        # A success should XACK the message.
        redis.xack.assert_awaited_once_with("notifications:tenant:tenant-a", "bayand-ws", "1-0")

    @pytest.mark.asyncio
    async def test_skips_unconnected_user_but_acks(self) -> None:
        manager = _FakeManager()  # nothing connected
        redis = AsyncMock()
        _claim_message(redis, {"user_id": "u1", "book_id": "1", "title": "Book", "author": "A"})
        consumer = _make_consumer(redis, manager)

        await consumer._consume_streams(AsyncMock())

        assert manager.pushed == []
        redis.xack.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_delivers_payload_expected_by_ws_clients(self) -> None:
        """The push payload should be a JSON-serialisable dict with intent fields."""
        import json

        manager = _FakeManager()
        manager.connected.add("u9")
        redis = AsyncMock()
        _claim_message(
            redis,
            {
                "message_id": "abc123",
                "user_id": "u9",
                "book_id": "42",
                "title": "الكتاب",
                "author": "المؤلف",
                "file_url": "https://r2.example/b.epub",
                "legacy_file_id": "",
                "requested_lang": "ar",
                "found_lang": "ar",
            },
        )
        consumer = _make_consumer(redis, manager)

        await consumer._consume_streams(AsyncMock())

        _, payload = manager.pushed[0]
        assert "abc123" in payload["message_id"]
        assert payload["book_id"] == "42"
        assert payload["tenant_id"] == "tenant-a"
        json.dumps(payload)  # must be serialisable for send_text


class TestDiscoveryAndGroupSetup:
    @pytest.mark.asyncio
    async def test_creates_group_when_no_group_error(self) -> None:
        import redis as redis_lib

        manager = _FakeManager()
        redis = AsyncMock()

        async def _scan(cursor: int = 0, **kwargs):
            return (0, ["notifications:tenant:tenant-a"])

        redis.scan.side_effect = _scan
        redis.xreadgroup.side_effect = redis_lib.exceptions.ResponseError("NOGROUP ...")
        consumer = _make_consumer(redis, manager)

        await consumer._consume_streams(AsyncMock())

        redis.xgroup_create.assert_awaited_once()
        args = redis.xgroup_create.await_args.args
        assert "notifications:tenant:tenant-a" in args
        assert "bayand-ws" in args


class TestSplitTransportIsolation:
    def test_ws_uses_dedicated_group(self) -> None:
        """The WS consumer must use its own group, never the Telegram group."""
        import presentation.api.websocket_consumer as m

        assert m._WS_GROUP != "bayand"
        assert m._WS_GROUP == "bayand-ws"

    def test_setup_accepts_multiple_groups(self) -> None:
        """ensure_streams_and_groups creates the WS group independently."""
        import asyncio

        import redis as redis_lib

        from infrastructure.consumers.redis_stream_setup import ensure_streams_and_groups

        redis = AsyncMock()
        busy = redis_lib.exceptions.ResponseError("BUSYGROUP")
        redis.xgroup_create.side_effect = busy
        tenant_ids = ["t1"]

        # Should not raise even when the group already exists.
        asyncio.run(ensure_streams_and_groups(redis, tenant_ids=tenant_ids, groups=["bayand-ws"]))

        created = [a.args[1] for a in redis.xgroup_create.await_args_list]
        assert created.count("bayand-ws") == 2  # dead-letter stream + tenant stream


class TestAppWiring:
    def test_api_lifespan_starts_ws_consumer(self) -> None:
        """The API app must start the WebSocket push consumer on startup."""
        import inspect

        from presentation.api.app import lifespan

        src = inspect.getsource(lifespan)
        assert "WebSocketPushConsumer" in src
        assert "ensure_streams_and_groups" in src
