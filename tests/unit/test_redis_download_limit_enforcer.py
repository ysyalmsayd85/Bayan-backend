"""Unit tests for RedisDownloadLimitEnforcer — central sliding-window quota.

Uses an in-memory fake Redis (sorted-set semantics) so the tests run without a
live Redis while still exercising the enforcer's full command surface.
"""

from __future__ import annotations

import time

import pytest
from redis.exceptions import RedisError

from infrastructure.adapters.redis_download_limit_enforcer import RedisDownloadLimitEnforcer
from shared.ids import UserId, mk_user_id


class _FakePipe:
    def __init__(self, store: _FakeRedis) -> None:
        self._store = store
        self._ops: list[tuple[str, tuple]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def zremrangebyscore(self, key: str, min_score: str, max_score: str):
        self._ops.append(("zremrangebyscore", (key, min_score, max_score)))
        return self

    def zcard(self, key: str):
        self._ops.append(("zcard", (key,)))
        return self

    async def execute(self):
        results = []
        for op, args in self._ops:
            if op == "zremrangebyscore":
                results.append(await self._store.zremrangebyscore(*args))
            elif op == "zcard":
                results.append(await self._store.zcard(*args))
        self._ops = []
        return results


class _FakeRedis:
    """Minimal redis.asyncio-compatible fake (sorted sets only)."""

    def __init__(self, *, fail: bool = False) -> None:
        self._zsets: dict[str, set[tuple[str, float]]] = {}
        self.fail = fail
        self.scripts: dict[str, str] = {}

    def _raise(self) -> None:
        if self.fail:
            raise RedisError("simulated redis outage")

    async def script_load(self, script: str) -> str:
        self._raise()
        sha = f"sha:{len(self.scripts)}"
        self.scripts[sha] = script
        return sha

    async def _apply(self, script: str, key: str, *args: str) -> int | None:
        if "ZREMRANGEBYSCORE" in script and "ZCARD" in script and "ZADD" in script:
            now, cutoff, max_count, member, ttl = int(args[0]), int(args[1]), int(args[2]), args[3], int(args[4])
            await self.zremrangebyscore(key, "-inf", cutoff)
            if await self.zcard(key) >= max_count:
                return 0
            await self.zadd(key, {member: now})
            await self.expire(key, ttl)
            return 1
        if "ZCARD" in script:
            cutoff = int(args[0])
            await self.zremrangebyscore(key, "-inf", cutoff)
            return await self.zcard(key)
        return None

    async def evalsha(self, sha: str, numkeys: int, key: str, *args: str) -> int:
        self._raise()
        script = self.scripts.get(sha)
        result = await self._apply(script, key, *args) if script else None
        if result is None:
            raise RedisError(f"unknown script {sha}")
        return result

    def pipeline(self, transaction: bool = True) -> _FakePipe:
        return _FakePipe(self)

    async def zremrangebyscore(self, key: str, min_score: str, max_score: str) -> int:
        self._raise()
        zset = self._zsets.get(key)
        if not zset:
            return 0
        lo = float(min_score) if min_score != "-inf" else float("-inf")
        hi = float(max_score) if max_score != "+inf" else float("inf")
        removed = {(m, s) for m, s in zset if lo <= s <= hi}
        zset.difference_update(removed)
        return len(removed)

    async def zcard(self, key: str) -> int:
        self._raise()
        return len(self._zsets.get(key, set()))

    async def zadd(self, key: str, mapping: dict[str, float]) -> int:
        self._raise()
        zset = self._zsets.setdefault(key, set())
        before = len(zset)
        zset.update((member, score) for member, score in mapping.items())
        return len(zset) - before

    def zset_score(self, key: str, member: str) -> float | None:
        for m, s in self._zsets.get(key, set()):
            if m == member:
                return s
        return None

    async def expire(self, key: str, ttl: int) -> bool:
        self._raise()
        self._zsets.setdefault(key, set())
        return True


def _enforcer(redis: _FakeRedis) -> RedisDownloadLimitEnforcer:
    return RedisDownloadLimitEnforcer(redis=redis, max_downloads=2, window_seconds=60)


def _key(user_id: UserId) -> str:
    return f"bayan:download:limit:{user_id}"


async def test_allows_up_to_limit() -> None:
    enforcer = _enforcer(_FakeRedis())
    user = UserId(mk_user_id())
    assert await enforcer.try_consume(user) is True
    assert await enforcer.try_consume(user) is True
    assert await enforcer.try_consume(user) is False


async def test_users_are_isolated() -> None:
    enforcer = _enforcer(_FakeRedis())
    a, b = UserId(mk_user_id()), UserId(mk_user_id())
    assert await enforcer.try_consume(a) is True
    assert await enforcer.try_consume(a) is True
    assert await enforcer.try_consume(a) is False
    assert await enforcer.try_consume(b) is True


async def test_window_prunes_stale_entries() -> None:
    redis = _FakeRedis()
    enforcer = _enforcer(redis)
    user = UserId(mk_user_id())
    # Seed an entry far older than the 60s window — usage must ignore it.
    await redis.zadd(_key(user), {"stale": time.time() * 1000 - 200_000})
    count = await enforcer.usage(user)
    assert count == 0


async def test_usage_reports_window_count() -> None:
    enforcer = _enforcer(_FakeRedis())
    user = UserId(mk_user_id())
    assert await enforcer.usage(user) == 0
    await enforcer.try_consume(user)
    await enforcer.try_consume(user)
    assert await enforcer.usage(user) == 2


async def test_fails_closed_on_redis_error() -> None:
    enforcer = _enforcer(_FakeRedis(fail=True))
    user = UserId(mk_user_id())
    assert await enforcer.try_consume(user) is False
    assert await enforcer.usage(user) == 0


async def test_fallback_pipeline_allows_until_limit() -> None:
    class _BrokenLoad(_FakeRedis):
        async def script_load(self, script: str) -> str:
            raise RedisError("script load refused")

    redis = _BrokenLoad()
    enforcer = RedisDownloadLimitEnforcer(redis=redis, max_downloads=1, window_seconds=60)
    user = UserId(mk_user_id())
    assert await enforcer.try_consume(user) is True
    assert await enforcer.try_consume(user) is False


async def test_fallback_catches_pipeline_error() -> None:
    enforcer = RedisDownloadLimitEnforcer(redis=_FakeRedis(fail=True), max_downloads=1, window_seconds=60)
    user = UserId(mk_user_id())
    assert await enforcer.try_consume(user) is False


def test_validation() -> None:
    with pytest.raises(ValueError):
        RedisDownloadLimitEnforcer(redis=_FakeRedis(), max_downloads=0, window_seconds=60)
    with pytest.raises(ValueError):
        RedisDownloadLimitEnforcer(redis=_FakeRedis(), max_downloads=1, window_seconds=0)
    with pytest.raises(ValueError):
        RedisDownloadLimitEnforcer(redis=None, max_downloads=1, window_seconds=60)  # type: ignore[arg-type]
