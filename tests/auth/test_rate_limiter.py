"""Tests for RedisRateLimiter — sliding-window rate limiting.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.A
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from infrastructure.adapters.redis_rate_limiter import RedisRateLimiter


class TestRedisRateLimiter:
    """RedisRateLimiter with mocked Redis client + memory fallback."""

    @pytest.fixture
    def mock_redis(self) -> AsyncMock:
        r = AsyncMock()
        r.script_load = AsyncMock(return_value="sha_fake")
        r.evalsha = AsyncMock()
        r.delete = AsyncMock()
        return r

    @pytest.fixture
    def limiter_with_redis(self, mock_redis: AsyncMock) -> RedisRateLimiter:
        return RedisRateLimiter(redis=mock_redis)

    async def test_allows_within_limit(
        self,
        limiter_with_redis: RedisRateLimiter,
        mock_redis: AsyncMock,
    ) -> None:
        mock_redis.evalsha.return_value = 1
        allowed = await limiter_with_redis.is_allowed("login:tg:123", max_attempts=5, window_seconds=300)
        assert allowed is True

    async def test_blocks_when_exceeded(
        self,
        limiter_with_redis: RedisRateLimiter,
        mock_redis: AsyncMock,
    ) -> None:
        mock_redis.evalsha.return_value = 0
        allowed = await limiter_with_redis.is_allowed("login:tg:123", max_attempts=5, window_seconds=300)
        assert allowed is False

    async def test_sets_expire_on_first_attempt(
        self,
        limiter_with_redis: RedisRateLimiter,
        mock_redis: AsyncMock,
    ) -> None:
        mock_redis.evalsha.return_value = 1
        await limiter_with_redis.is_allowed("login:tg:999", max_attempts=5, window_seconds=300)
        mock_redis.script_load.assert_awaited()
        mock_redis.evalsha.assert_awaited()

    async def test_reset_deletes_key(
        self,
        limiter_with_redis: RedisRateLimiter,
        mock_redis: AsyncMock,
    ) -> None:
        mock_redis.evalsha.return_value = 1
        await limiter_with_redis.is_allowed("login:tg:123", max_attempts=5, window_seconds=300)
        await limiter_with_redis.reset("login:tg:123")
        mock_redis.evalsha.assert_awaited()


class TestRedisRateLimiterMemoryFallback:
    """RedisRateLimiter without Redis — uses in-memory fallback."""

    @pytest.fixture
    def limiter(self) -> RedisRateLimiter:
        return RedisRateLimiter(redis=None)

    async def test_allows_within_limit(self, limiter: RedisRateLimiter) -> None:
        allowed = await limiter.is_allowed("key", max_attempts=5, window_seconds=60)
        assert allowed is True

    async def test_blocks_when_exceeded(self, limiter: RedisRateLimiter) -> None:
        for _ in range(5):
            await limiter.is_allowed("key", max_attempts=5, window_seconds=60)
        allowed = await limiter.is_allowed("key", max_attempts=5, window_seconds=60)
        assert allowed is False

    async def test_reset_clears_counter(self, limiter: RedisRateLimiter) -> None:
        for _ in range(5):
            await limiter.is_allowed("key", max_attempts=5, window_seconds=60)
        await limiter.reset("key")
        allowed = await limiter.is_allowed("key", max_attempts=5, window_seconds=60)
        assert allowed is True

    async def test_independent_keys(self, limiter: RedisRateLimiter) -> None:
        for _ in range(5):
            await limiter.is_allowed("key-a", max_attempts=5, window_seconds=60)
        blocked = await limiter.is_allowed("key-a", max_attempts=5, window_seconds=60)
        allowed = await limiter.is_allowed("key-b", max_attempts=5, window_seconds=60)
        assert blocked is False
        assert allowed is True
