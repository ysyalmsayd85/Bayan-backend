"""Redis-backed quota enforcer for tier-based resource limits.

SaaS Transformation — Phase 1, S4 (Tier Enforcement & Quota Checks)

Stores per-tenant usage counters in Redis sorted sets (sliding window for
rate metrics) and plain counters for cumulative metrics (books, users).
Falls back to an in-memory store when Redis is unavailable.
"""

from __future__ import annotations

import logging
from collections import OrderedDict

from redis.asyncio import Redis
from redis.exceptions import RedisError

from application.ports.external.quota_port import QuotaPort
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_REDIS_PREFIX = "bayan:quota:"

_INCR_LUA = """
local key = KEYS[1]
local delta = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local new_val = redis.call('INCRBY', key, delta)
if new_val == delta then
    redis.call('EXPIRE', key, ttl)
end
return new_val
"""

_DEFAULT_QUOTA_TTL = 86400  # 24 hours


class _MemoryStore:
    """Single-threaded / asyncio-safe in-memory fallback for quota counters.

    Not safe for concurrent threads: no ``threading.Lock`` protects the
    counters.  Memory bounded: at most ``_MAX_KEYS`` distinct keys are
    tracked; oldest entries are evicted when the limit is reached.
    """

    _MAX_KEYS = 10_000

    def __init__(self) -> None:
        self._counters: OrderedDict[str, int] = OrderedDict()

    def get(self, key: str) -> int:
        return self._counters.get(key, 0)

    def increment(self, key: str, delta: int = 1) -> int:
        if key not in self._counters and len(self._counters) >= self._MAX_KEYS:
            self._counters.popitem(last=False)
        self._counters[key] = self._counters.get(key, 0) + delta
        self._counters.move_to_end(key)
        return self._counters[key]


class RedisQuotaEnforcer(QuotaPort):
    """Redis-backed quota enforcer.

    Counter key pattern: ``bayan:quota:{tenant_id}:{metric}``
    """

    def __init__(self, redis: Redis | None = None) -> None:
        self._redis = redis
        self._mem = _MemoryStore()
        self._incr_lua_sha: str | None = None

    def _key(self, tenant_id: TenantId, metric: str) -> str:
        return f"{_REDIS_PREFIX}{tenant_id}:{metric}"

    def _limit_value(self, tier: TenantTier, limit_attr: str) -> int:
        return getattr(tier, limit_attr, 0)

    async def _ensure_lua_loaded(self) -> str | None:
        if self._incr_lua_sha is not None:
            return self._incr_lua_sha
        if self._redis is None:
            return None
        try:
            self._incr_lua_sha = await self._redis.script_load(_INCR_LUA)
            return self._incr_lua_sha
        except RedisError as exc:
            logger.warning("[QuotaEnforcer] Failed to load Lua script: %s", exc)
            return None

    async def check_quota(
        self,
        tenant_id: TenantId,
        tier: TenantTier,
        metric: str,
        limit_attr: str,
    ) -> Result[bool, AppError]:
        limit = self._limit_value(tier, limit_attr)
        if limit <= 0:
            return Ok(False)

        usage = await self.get_usage(tenant_id, metric)
        return Ok(usage < limit)

    async def get_usage(
        self,
        tenant_id: TenantId,
        metric: str,
    ) -> int:
        key = self._key(tenant_id, metric)
        if self._redis is not None:
            try:
                raw = await self._redis.get(key)
                return int(raw) if raw is not None else 0
            except RedisError as exc:
                logger.warning("[QuotaEnforcer] Redis error reading %s: %s", key, exc)
        return self._mem.get(key)

    async def increment(
        self,
        tenant_id: TenantId,
        metric: str,
        delta: int = 1,
    ) -> Result[None, AppError]:
        key = self._key(tenant_id, metric)
        if self._redis is not None:
            try:
                lua_sha = await self._ensure_lua_loaded()
                if lua_sha is not None:
                    await self._redis.evalsha(lua_sha, 1, key, str(delta), str(_DEFAULT_QUOTA_TTL))
                else:
                    current = await self._redis.incrby(key, delta)
                    if current == delta:
                        await self._redis.expire(key, _DEFAULT_QUOTA_TTL)
                return Ok(None)
            except RedisError as exc:
                logger.warning("[QuotaEnforcer] Redis increment error: %s", exc)
                return Err(AppError.UNAVAILABLE)
        self._mem.increment(key, delta)
        return Ok(None)
