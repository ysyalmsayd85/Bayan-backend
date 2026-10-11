"""Redis-backed rate limiter for auth attempts.

Implements ``RateLimiterPort`` using an atomic Lua sliding-window script.
Falls back to an in-memory store when Redis is unavailable.
"""

from __future__ import annotations

import logging
import secrets
import time
from collections import OrderedDict, deque

from redis.asyncio import Redis
from redis.exceptions import RedisError, ResponseError
from sqlalchemy.exc import OperationalError

from application.ports.external.rate_limiter_port import RateLimiterPort
from application.ports.repositories.tenant_repo import TenantRepo
from domain.value_objects.tenant_tier import TenantTier
from shared.ids import TenantId
from shared.result import Ok

logger = logging.getLogger(__name__)

_REDIS_PREFIX = "ratelimit:auth:"

_PROD_ENV_CACHE: bool | None = None


def _is_production() -> bool:
    """Whether the app runs in production (cached).

    Used to choose fail-closed behaviour when the canonical Redis store is
    unavailable — a per-process memory fallback under multi-worker is only
    acceptable for development.
    """
    global _PROD_ENV_CACHE
    if _PROD_ENV_CACHE is None:
        try:
            from config.settings import get_settings

            _PROD_ENV_CACHE = get_settings().ENVIRONMENT.lower() == "production"
        except Exception:
            _PROD_ENV_CACHE = False
    return _PROD_ENV_CACHE


_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local max_attempts = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)

local current = redis.call('ZCARD', key)
if current >= max_attempts then
    return 0
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, window)
return 1
"""

_RESET_LUA = """
local key = KEYS[1]
redis.call('DEL', key)
return 1
"""


class _MemoryFallbackStore:
    """Single-threaded / asyncio-safe in-memory fallback for rate limiting.

    Not safe for concurrent threads: no ``threading.Lock`` protects the
    buckets.  Memory bounded: at most ``_MAX_KEYS`` distinct keys are
    tracked; oldest entries are evicted when the limit is reached.
    Per-key buckets use ``collections.deque`` for O(1) ``popleft()``
    instead of ``list.pop(0)``.
    """

    _MAX_KEYS = 10_000

    def __init__(self) -> None:
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def is_allowed(self, key: str, max_attempts: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= self._MAX_KEYS:
                self._buckets.popitem(last=False)  # evict oldest
            bucket = self._buckets[key] = deque()
        self._buckets.move_to_end(key)
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_attempts:
            return False
        bucket.append(now)
        return True

    def reset(self, key: str) -> None:
        self._buckets.pop(key, None)


class RedisRateLimiter(RateLimiterPort):
    """Redis-backed rate limiter with in-memory fallback.

    Uses an atomic Lua script implementing a sliding-window log to
    ensure correct counting across multiple processes.
    """

    def __init__(
        self,
        redis: Redis | None = None,
        tenant_repo: TenantRepo | None = None,
    ) -> None:
        self._redis = redis
        self._mem = _MemoryFallbackStore()
        self._lua_sha: str | None = None
        self._reset_lua_sha: str | None = None
        self._tenant_repo = tenant_repo

    def _prefixed(self, key: str) -> str:
        return f"{_REDIS_PREFIX}{key}"

    async def _ensure_lua_loaded(self) -> str | None:
        if self._lua_sha is not None:
            return self._lua_sha
        if self._redis is None:
            return None
        try:
            self._lua_sha = await self._redis.script_load(_SLIDING_WINDOW_LUA)
            self._reset_lua_sha = await self._redis.script_load(_RESET_LUA)
            return self._lua_sha
        except (RedisError, ResponseError, ConnectionError) as exc:
            logger.warning("[RateLimiter] Failed to load Lua script: %s", exc)
            return None

    async def is_allowed(
        self,
        key: str,
        max_attempts: int,
        window_seconds: int,
    ) -> bool:
        if self._redis is None:
            return self._mem.is_allowed(key, max_attempts, window_seconds)

        prefixed = self._prefixed(key)
        lua_sha = await self._ensure_lua_loaded()
        if lua_sha is None:
            # F-10: fail-closed on Redis loss in production — per-process memory
            # under multi-worker would reopen the window per worker.
            if _is_production():
                logger.error("[RateLimiter] Redis unavailable in production — FAILING CLOSED (deny).")
                return False
            return self._mem.is_allowed(key, max_attempts, window_seconds)

        try:
            now = time.time()
            member = f"{now}:{secrets.token_hex(8)}"
            result = await self._redis.evalsha(
                lua_sha,
                1,
                prefixed,
                str(max_attempts),
                str(window_seconds),
                str(now),
                member,
            )
            return result == 1
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10: fail-closed on Redis loss in production (see above).
            if _is_production():
                logger.error("[RateLimiter] Redis error — FAILING CLOSED (deny): %s", exc)
                return False
            logger.warning(
                "[RateLimiter] Redis error, falling back to memory: %s",
                exc,
            )
            return self._mem.is_allowed(key, max_attempts, window_seconds)

    async def reset(self, key: str) -> None:
        if self._redis is not None:
            prefixed = self._prefixed(key)
            try:
                if self._reset_lua_sha is not None:
                    await self._redis.evalsha(self._reset_lua_sha, 1, prefixed)
                else:
                    await self._redis.delete(prefixed)
                return
            except (RedisError, ResponseError, ConnectionError) as exc:
                logger.warning("[RateLimiter] Redis reset error: %s", exc)
        self._mem.reset(key)

    async def is_allowed_for_tenant(
        self,
        tenant_id: TenantId,
        key: str,
        window_seconds: int = 60,
    ) -> bool:
        """Check rate limit using the tenant's tier-specific ``api_rate_per_minute``.

        Resolves the tenant's current ``TenantTier`` via ``TenantRepo``,
        reads the tier's ``api_rate_per_minute`` property as the limit,
        and delegates to ``is_allowed``.

        Falls back to ``FREE``-tier limits (10/min) when the tenant
        cannot be resolved.
        """
        max_per_minute: int = TenantTier.FREE.api_rate_per_minute
        if self._tenant_repo is not None:
            try:
                result = await self._tenant_repo.get_by_id(tenant_id)
                if isinstance(result, Ok):
                    tenant = result.unwrap()
                    max_per_minute = tenant.tier.api_rate_per_minute
                else:
                    logger.warning(
                        "[RateLimiter] Tenant lookup failed for %s — using FREE limit",
                        tenant_id,
                    )
            except (OperationalError, ConnectionError) as exc:
                logger.warning(
                    "[RateLimiter] Tenant lookup error for %s — using FREE limit: %s",
                    tenant_id,
                    exc,
                )
        return await self.is_allowed(key, max_per_minute, window_seconds)
