"""Unit tests for RedisQueueAdapter — B-11 regression test.

The critical assertion: ``close()`` must NEVER delete the ``harvest:queue``
stream.  Historically ``close()`` issued ``DEL harvest:queue``, destroying
all pending/undelivered jobs on shutdown.  This test locks in the fix.
"""

from __future__ import annotations

import pytest

from application.ports.external.queue_port import SourceKind
from infrastructure.adapters.redis_queue_adapter import RedisQueueAdapter
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Ok


class _FakeRedis:
    """Minimal redis.asyncio-compatible fake (streams only)."""

    def __init__(self) -> None:
        self._streams: dict[str, list[dict]] = {}
        self.deleted_keys: list[str] = []

    async def xadd(self, key: str, fields: dict, maxlen: int | None = None) -> str:
        self._streams.setdefault(key, []).append(fields)
        return f"id-{len(self._streams[key])}"

    async def delete(self, *keys: str) -> int:
        self.deleted_keys.extend(keys)
        for key in keys:
            self._streams.pop(key, None)
        return len(keys)

    def stream_len(self, key: str) -> int:
        return len(self._streams.get(key, []))


async def test_close_does_not_delete_stream() -> None:
    redis = _FakeRedis()
    adapter = RedisQueueAdapter(redis=redis, stream_key="harvest:queue")

    result = await adapter.enqueue_harvest(
        book_id=BookId("100"),
        source=SourceKind.USER_REQUEST,
        priority=1,
    )
    assert isinstance(result, Ok)
    assert redis.stream_len("harvest:queue") == 1

    await adapter.close()

    assert redis.stream_len("harvest:queue") == 1, "close() must not delete the harvest stream"
    assert "harvest:queue" not in redis.deleted_keys


async def test_close_is_idempotent_and_harmless() -> None:
    redis = _FakeRedis()
    adapter = RedisQueueAdapter(redis=redis, stream_key="harvest:queue")

    await adapter.close()
    await adapter.close()

    assert redis.deleted_keys == []


async def test_enqueue_then_close_keeps_job_for_later_worker() -> None:
    redis = _FakeRedis()
    adapter = RedisQueueAdapter(redis=redis, stream_key="harvest:queue")

    result = await adapter.enqueue_harvest(
        book_id=BookId("200"),
        source=SourceKind.DAILY_DISCOVERY,
        priority=2,
    )
    assert isinstance(result, Ok)

    await adapter.close()

    # The job must still be present — a worker connecting later can consume it.
    assert redis.stream_len("harvest:queue") == 1


async def test_stream_survives_worker_shutdown_cycle() -> None:
    """Simulates a worker enqueuing then crashing — the stream persists."""
    redis = _FakeRedis()
    adapter = RedisQueueAdapter(redis=redis, stream_key="harvest:queue")
    await adapter.enqueue_harvest(
        book_id=BookId("300"),
        source=SourceKind.RETRY,
        priority=1,
    )
    await adapter.close()

    # A new worker reconnects to the same stream.
    adapter2 = RedisQueueAdapter(redis=redis, stream_key="harvest:queue")
    result2 = await adapter2.enqueue_harvest(
        book_id=BookId("301"),
        source=SourceKind.RECOMMENDATION_ENGINE,
        priority=1,
    )
    assert isinstance(result2, Ok)

    assert redis.stream_len("harvest:queue") == 2
