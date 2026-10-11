"""Tests for presentation/api/rate_limiter.py — RateLimiter and per-user limiter."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from presentation.api.rate_limiter import (
    _MemoryStore,
    per_user_request_limiter,
)
from shared.ids import UserId


@pytest.fixture(autouse=True)
def _reset_per_user_store() -> None:
    """Clear the module-level memory bucket between tests."""
    from presentation.api import rate_limiter as rl

    rl._PER_USER_MEM_STORE._buckets.clear()


class TestMemoryStore:
    """Tests for _MemoryStore (in-memory rate limit fallback)."""

    def test_is_allowed_first_request(self) -> None:
        store = _MemoryStore()
        assert store.is_allowed("key", 5, 60) is True

    def test_is_allowed_within_limit(self) -> None:
        store = _MemoryStore()
        for _ in range(5):
            assert store.is_allowed("key", 5, 60) is True
        assert store.is_allowed("key", 5, 60) is False

    def test_is_allowed_resets_after_window(self) -> None:
        store = _MemoryStore()
        for _ in range(5):
            assert store.is_allowed("key", 5, 600) is True
        assert store.is_allowed("key", 5, 600) is False
        store._buckets["key"].clear()
        assert store.is_allowed("key", 5, 600) is True

    def test_is_allowed_different_keys(self) -> None:
        store = _MemoryStore()
        for _ in range(5):
            assert store.is_allowed("key1", 5, 60) is True
        assert store.is_allowed("key1", 5, 60) is False
        for _ in range(5):
            assert store.is_allowed("key2", 5, 60) is True


class TestPerUserRequestLimiter:
    """Tests for per_user_request_limiter dependency."""

    pytestmark = pytest.mark.asyncio

    async def test_allows_first_request(self) -> None:
        request = MagicMock()
        request.app.state.redis = None
        await per_user_request_limiter(request, current_user=UserId("1"))

    async def test_allows_within_limit(self) -> None:
        request = MagicMock()
        request.app.state.redis = None
        for _ in range(5):
            await per_user_request_limiter(request, current_user=UserId("1"))

    async def test_blocks_excess(self) -> None:
        request = MagicMock()
        request.app.state.redis = None
        for _ in range(5):
            await per_user_request_limiter(request, current_user=UserId("1"))
        with pytest.raises(HTTPException) as exc:
            await per_user_request_limiter(request, current_user=UserId("1"))
        assert exc.value.status_code == 429

    async def test_different_users_separate_limits(self) -> None:
        request = MagicMock()
        request.app.state.redis = None
        for _ in range(5):
            await per_user_request_limiter(request, current_user=UserId("1"))
        await per_user_request_limiter(request, current_user=UserId("2"))

    async def test_redis_backend(self) -> None:
        request = MagicMock()
        redis_mock = AsyncMock()
        redis_mock.script_load = AsyncMock(return_value="sha_fake")
        redis_mock.evalsha = AsyncMock(return_value=1)
        request.app.state.redis = redis_mock
        await per_user_request_limiter(request, current_user=UserId("1"))

    async def test_redis_blocks_excess(self) -> None:
        request = MagicMock()
        redis_mock = AsyncMock()
        redis_mock.script_load = AsyncMock(return_value="sha_fake")
        redis_mock.evalsha = AsyncMock(return_value=0)
        request.app.state.redis = redis_mock
        with pytest.raises(HTTPException) as exc:
            await per_user_request_limiter(request, current_user=UserId("1"))
        assert exc.value.status_code == 429

    async def test_redis_failure_fails_closed_in_production(self, monkeypatch) -> None:
        # F-10: production must not silently fall back to per-process memory
        # (multi-worker bypass). Redis outage → 429.
        from presentation.api import rate_limiter as rl

        monkeypatch.setattr(rl, "_is_production", lambda: True)
        rl._per_user_lua_sha = None
        request = MagicMock()
        redis_mock = AsyncMock()
        redis_mock.script_load = AsyncMock(side_effect=ConnectionError("redis down"))
        redis_mock.evalsha = AsyncMock(side_effect=ConnectionError("redis down"))
        request.app.state.redis = redis_mock
        with pytest.raises(HTTPException) as exc:
            await per_user_request_limiter(request, current_user=UserId("99"))
        assert exc.value.status_code == 429

    async def test_redis_failure_falls_back_in_non_production(self, monkeypatch) -> None:
        from presentation.api import rate_limiter as rl

        monkeypatch.setattr(rl, "_is_production", lambda: False)
        rl._per_user_lua_sha = None
        request = MagicMock()
        redis_mock = AsyncMock()
        redis_mock.script_load = AsyncMock(side_effect=ConnectionError("redis down"))
        redis_mock.evalsha = AsyncMock(side_effect=ConnectionError("redis down"))
        request.app.state.redis = redis_mock
        await per_user_request_limiter(request, current_user=UserId("99"))
