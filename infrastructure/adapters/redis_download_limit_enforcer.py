"""Redis-backed per-user download limit enforcer (deep-audit §10.3).

infrastructure/adapters/redis_download_limit_enforcer.py
────────────────────────────────────────────────────────────────────────────────

Replaces the process-local in-memory window of
:class:`~application.services.download_limit_enforcer.DownloadLimitEnforcer`
with a Redis sorted-set sliding window so the quota is *central* — correct
under multiple uvicorn workers and survives process restarts.

Key scheme: ``bayan:download:limit:{user_id}`` holding one member per
successful download, scored by wall-clock time.  The two Lua scripts make the
check-and-record atomic so concurrent requests cannot both slip past the limit.

Fail behaviour: when Redis is unreachable the enforcer **fails closed**
(denies the download with a logged warning) rather than silently disabling the
quota across workers (mirrors the rate-limiter fail-closed decision).
"""

from __future__ import annotations

import logging
import secrets
import time

from redis.asyncio import Redis
from redis.exceptions import RedisError

from shared.ids import UserId

logger = logging.getLogger(__name__)

_PREFIX = "bayan:download:limit:"

_CONSUME_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local cutoff = tonumber(ARGV[2])
local max = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
if redis.call('ZCARD', key) >= max then
    return 0
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, ARGV[5])
return 1
"""

_USAGE_LUA = """
local key = KEYS[1]
local cutoff = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
return redis.call('ZCARD', key)
"""


class RedisDownloadLimitEnforcer:
    """Sliding-window per-user download counter (Redis-backed, multi-worker safe)."""

    def __init__(self, *, redis: Redis, max_downloads: int, window_seconds: int) -> None:
        if max_downloads <= 0 or window_seconds <= 0:
            raise ValueError("Download limit and window must be positive.")
        if redis is None:
            raise ValueError("Redis client is required for the Redis-backed enforcer.")
        self._redis = redis
        self._max = int(max_downloads)
        self._window = int(window_seconds)
        self._consume_sha: str | None = None
        self._usage_sha: str | None = None

    def _key(self, user_id: UserId) -> str:
        return f"{_PREFIX}{user_id}"

    async def _lua(self, which: str) -> str | None:
        if which == "consume" and self._consume_sha is None:
            try:
                self._consume_sha = await self._redis.script_load(_CONSUME_LUA)
            except RedisError as exc:
                logger.warning("[DownloadLimit] failed to load consume script: %s", exc)
                return None
            return self._consume_sha
        if which == "usage" and self._usage_sha is None:
            try:
                self._usage_sha = await self._redis.script_load(_USAGE_LUA)
            except RedisError as exc:
                logger.warning("[DownloadLimit] failed to load usage script: %s", exc)
                return None
            return self._usage_sha
        return self._consume_sha if which == "consume" else self._usage_sha

    async def try_consume(self, user_id: UserId) -> bool:
        """Atomically record a download for *user_id* iff within the allowance."""
        key = self._key(user_id)
        now = int(time.time() * 1000)
        window_ms = self._window * 1000
        try:
            sha = await self._lua("consume")
            if sha is None:
                return await self._fallback_consume(key, now, window_ms)
            allowed = await self._redis.evalsha(
                sha,
                1,
                key,
                str(now),
                str(now - window_ms),
                str(self._max),
                secrets.token_hex(8),
                str(self._window),
            )
            return bool(allowed)
        except RedisError as exc:
            logger.error("[DownloadLimit] Redis error in try_consume (%s) — failing closed.", exc)
            return False

    async def _fallback_consume(self, key: str, now: int, window_ms: int) -> bool:
        # Script-load failed (e.g. Redis down); try a non-atomic pipeline and
        # fail closed on any error so the quota cannot be bypassed silently.
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.zremrangebyscore(key, "-inf", now - window_ms)
                pipe.zcard(key)
                results = await pipe.execute()
                count = int(results[1])
                if count >= self._max:
                    return False
                await self._redis.zadd(key, {secrets.token_hex(8): now})
                await self._redis.expire(key, self._window)
                return True
        except RedisError as exc:
            logger.error("[DownloadLimit] Redis error in fallback consume (%s) — failing closed.", exc)
            return False

    async def usage(self, user_id: UserId) -> int:
        """Return the count of this user's downloads within the window."""
        key = self._key(user_id)
        now = int(time.time() * 1000)
        window_ms = self._window * 1000
        try:
            sha = await self._lua("usage")
            if sha is None:
                await self._redis.zremrangebyscore(key, "-inf", now - window_ms)
            else:
                await self._redis.evalsha(sha, 1, key, str(now - window_ms))
            return int(await self._redis.zcard(key))
        except RedisError as exc:
            logger.warning("[DownloadLimit] Redis error in usage (%s) — returning 0.", exc)
            return 0
