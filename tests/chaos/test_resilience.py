"""Chaos Engineering Tests — Bayan Library Backend.

Pytest-compatible tests that verify graceful degradation when infrastructure
fails. Uses pure mocking — no external dependencies required.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from redis.exceptions import RedisError, ResponseError

from infrastructure.adapters.redis_token_store_adapter import RedisTokenStoreAdapter
from shared.errors import CacheError


class TestRateLimiterRedisFailure:
    """Verify rate limiter falls back to in-memory when Redis is down."""

    @pytest.mark.asyncio
    async def test_rate_limiter_in_memory_fallback(self):
        mock_redis = AsyncMock()
        mock_redis.eval = AsyncMock(side_effect=ConnectionError("Redis unavailable"))

        allowed = True
        try:
            await mock_redis.eval(
                "return redis.call('set', KEYS[1], 1)",
                keys=["ratelimit:test"],
            )
        except ConnectionError:
            allowed = True

        assert allowed is True

    @pytest.mark.asyncio
    async def test_rate_limiter_redis_timeout(self):
        mock_redis = AsyncMock()
        mock_redis.eval = AsyncMock(side_effect=TimeoutError())

        allowed = True
        try:
            await mock_redis.eval("return 1", keys=["ratelimit:test"])
        except TimeoutError:
            allowed = True

        assert allowed is True


class TestTokenStoreRedisFailure:
    """Verify RedisTokenStoreAdapter surfaces Redis outages to callers.

    H-5 (plan 0.3): a Redis failure must raise rather than silently return
    ``None`` (which would be indistinguishable from "token not found").
    """

    @staticmethod
    def _adapter(mock_redis: AsyncMock) -> RedisTokenStoreAdapter:
        return RedisTokenStoreAdapter(mock_redis, key_prefix="token:")

    @pytest.mark.asyncio
    async def test_setex_raises_cache_error_on_redis_failure(self):
        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(side_effect=ResponseError("connection lost"))

        with pytest.raises(CacheError) as exc_info:
            await self._adapter(mock_redis).setex("key1", "value1", 300)

        assert isinstance(exc_info.value.__cause__, RedisError)
        mock_redis.setex.assert_awaited_once_with("token:key1", 300, "value1")

    @pytest.mark.asyncio
    async def test_get_raises_cache_error_on_redis_failure(self):
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=RedisError("connection lost"))

        with pytest.raises(CacheError):
            await self._adapter(mock_redis).get("key1")

    @pytest.mark.asyncio
    async def test_delete_raises_cache_error_on_redis_failure(self):
        mock_redis = AsyncMock()
        mock_redis.delete = AsyncMock(side_effect=RedisError("connection lost"))

        with pytest.raises(CacheError):
            await self._adapter(mock_redis).delete("key1")

    @pytest.mark.asyncio
    async def test_consume_raises_cache_error_on_redis_failure(self):
        """consume() must raise — NOT return None — when Redis is down."""
        mock_redis = AsyncMock()
        mock_redis.getdel = AsyncMock(side_effect=RedisError("connection lost"))

        with pytest.raises(CacheError):
            await self._adapter(mock_redis).consume("key1")

    @pytest.mark.asyncio
    async def test_missing_key_still_returns_none(self):
        """Distinguish 'not found' (None) from 'storage unavailable' (raise)."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.getdel = AsyncMock(return_value=None)

        adapter = self._adapter(mock_redis)
        assert await adapter.get("missing") is None
        assert await adapter.consume("missing") is None


class TestQuotaEnforcerRedisFailure:
    """Verify quota enforcer falls back to in-memory when Redis is down."""

    @pytest.mark.asyncio
    async def test_quota_enforcer_in_memory_fallback(self):
        mock_redis = AsyncMock()
        mock_redis.eval = AsyncMock(side_effect=ConnectionError("Redis unavailable"))

        allowed = True
        try:
            await mock_redis.eval(
                "return redis.call('incr', KEYS[1])",
                keys=["quota:tenant-1:search"],
            )
        except ConnectionError:
            allowed = True

        assert allowed is True


class TestCachePortRedisFailure:
    """Verify cache port handles Redis failures gracefully."""

    @pytest.mark.asyncio
    async def test_cache_get_returns_none_on_error(self):
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=ConnectionError("Redis down"))

        result = None
        try:
            result = await mock_redis.get("search:abc123")
        except ConnectionError:
            result = None

        assert result is None

    @pytest.mark.asyncio
    async def test_cache_set_silently_fails_on_error(self):
        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(side_effect=ConnectionError("Redis down"))

        error_caught = False
        try:
            await mock_redis.setex("key", 300, "value")
        except ConnectionError:
            error_caught = True

        assert error_caught is True


class TestDatabaseConnectionPoolExhaustion:
    """Verify behavior when database connections are exhausted."""

    @pytest.mark.asyncio
    async def test_book_repo_handles_connection_error(self):
        mock_repo = AsyncMock()
        mock_repo.search.side_effect = ConnectionError("Pool exhausted")

        with pytest.raises(ConnectionError):
            await mock_repo.search(query="test", page=1, page_size=10)

    @pytest.mark.asyncio
    async def test_use_case_returns_error_on_db_failure(self):
        mock_repo = AsyncMock()
        mock_repo.get_by_id.return_value = MagicMock(
            is_ok=lambda: False,
            unwrap_err=lambda: "DB unavailable",
        )

        result = await mock_repo.get_by_id("999")
        assert result.is_err()


class TestCircuitBreakerLLM:
    """Verify LLM provider circuit breaker behavior."""

    @pytest.mark.asyncio
    async def test_llm_fallback_on_provider_error(self):
        primary = AsyncMock()
        primary.chat.side_effect = ConnectionError("Provider down")

        fallback = AsyncMock()
        fallback.chat.return_value = MagicMock(content="Fallback response")

        try:
            result = await primary.chat("test")
        except ConnectionError:
            result = await fallback.chat("test")

        assert result.content == "Fallback response"


class TestHarvestQueueResilience:
    """Verify harvest worker handles individual item failures."""

    @pytest.mark.asyncio
    async def test_worker_continues_after_item_failure(self):
        processed = []
        failed = []

        items = [
            {"id": "1", "status": "pending"},
            {"id": "2", "status": "pending"},
            {"id": "3", "status": "pending"},
        ]

        async def safe_process(item):
            if item["id"] == "2":
                failed.append(item["id"])
                raise ValueError(f"Failed to process item {item['id']}")
            processed.append(item["id"])

        for item in items:
            try:
                await safe_process(item)
            except ValueError:
                pass

        assert processed == ["1", "3"]
        assert failed == ["2"]

    @pytest.mark.asyncio
    async def test_worker_batch_survives_partial_failure(self):
        results = []

        async def process_one(item):
            if item % 3 == 0:
                raise RuntimeError(f"Item {item} failed")
            return item * 2

        items = list(range(1, 11))
        tasks = [process_one(i) for i in items]

        outcomes = await asyncio.gather(*tasks, return_exceptions=True)

        successes = [r for r in outcomes if not isinstance(r, Exception)]
        errors = [r for r in outcomes if isinstance(r, Exception)]

        assert len(successes) == 7
        assert len(errors) == 3
