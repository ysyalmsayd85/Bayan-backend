"""infrastructure/adapters/redis_cache_adapter.py.

────────────────────────────────────────────────────────────────────────────────
Infrastructure Adapter – Redis Cache.

Failure contract (updated)
────────────────────────────
┌────────────────────────────────┬──────────────────────────────────┐
│ Exception                      │ Result                           │
├────────────────────────────────┼──────────────────────────────────┤
│ asyncio.TimeoutError           │ Err(AppError.UNAVAILABLE)        │
│ redis.ConnectionError          │ Err(AppError.UNAVAILABLE)        │
│ redis.TimeoutError             │ Err(AppError.UNAVAILABLE)        │
│ redis.AuthenticationError      │ Err(AppError.INVALID_INPUT)      │
│ redis.ResponseError (WRONGTYPE)│ Err(AppError.INTERNAL)           │
│ redis.RedisError (other)       │ Err(AppError.INTERNAL)           │
│ ValueError (bad args)          │ Err(AppError.INVALID_ARGUMENT)   │
│ Any other Exception            │ Err(AppError.INTERNAL)           │
└────────────────────────────────┴──────────────────────────────────┘
"""

from __future__ import annotations

import asyncio
import logging
from typing import Final

import redis.asyncio as aioredis
from redis.exceptions import (
    AuthenticationError as RedisAuthError,
)
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
)
from redis.exceptions import (
    RedisError,
)
from redis.exceptions import (
    ResponseError as RedisResponseError,
)
from redis.exceptions import (
    TimeoutError as RedisTimeoutError,
)

from application.ports.external.cache_port import CachePort
from shared.errors import AppError
from shared.result import Result

logger = logging.getLogger(__name__)

_DEFAULT_OP_TIMEOUT: Final[float] = 3.0  # seconds


class RedisCacheAdapter(CachePort):
    """Async cache adapter backed by Redis.

    Parameters
    ----------
    ──────────
    redis_url:
        Redis connection URL, e.g. ``"redis://localhost:6379/0"``.
        Ignored when *redis_client* is provided.
    redis_client:
        Pre-existing ``redis.asyncio.Redis`` instance (from bootstrap).
        When provided the adapter **reuses** the caller's connection pool
        instead of creating a new one — this avoids duplicate pools.
    key_prefix:
        Optional namespace prepended to every key as ``"{prefix}:{key}"``.
    op_timeout_seconds:
        Hard timeout (via ``asyncio.wait_for``) per Redis command.

    """

    def __init__(
        self,
        redis_url: str = "",
        *,
        redis_client: aioredis.Redis | None = None,
        key_prefix: str = "",
        op_timeout_seconds: float = _DEFAULT_OP_TIMEOUT,
    ) -> None:
        """Initialize the Redis cache adapter."""
        if op_timeout_seconds <= 0:
            raise ValueError("RedisCacheAdapter: op_timeout_seconds must be > 0")

        if redis_client is not None:
            self._client = redis_client
        else:
            if not redis_url:
                raise ValueError("RedisCacheAdapter: provide redis_url or redis_client")
            self._client = aioredis.from_url(
                redis_url,
                decode_responses=True,
                max_connections=20,
                socket_keepalive=True,
                socket_connect_timeout=5,
            )
        self._prefix: str = key_prefix
        self._timeout: float = op_timeout_seconds

    # ──────────────────────────────────────────────────────────────────────
    # CachePort implementation
    # ──────────────────────────────────────────────────────────────────────

    async def get(self, key: str) -> Result[str | None, AppError]:
        """Retrieve the string value stored under *key*.

        Returns ``Ok(None)`` on cache-miss (key absent or TTL elapsed).
        """
        if not key:
            return Result.err(AppError.INVALID_ARGUMENT)

        full_key = self._full_key(key)
        try:
            value: str | None = await asyncio.wait_for(
                self._client.get(full_key),  # type: ignore[arg-type]
                timeout=self._timeout,
            )
        except TimeoutError:
            logger.warning("RedisCacheAdapter.get: timeout on key=%r", full_key)
            return Result.err(AppError.UNAVAILABLE)
        except RedisAuthError as exc:
            logger.error("RedisCacheAdapter.get: auth error — %s", exc)
            return Result.err(AppError.INVALID_INPUT)
        except (RedisConnectionError, RedisTimeoutError) as exc:
            logger.warning("RedisCacheAdapter.get: connection error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except RedisResponseError as exc:
            # PHASE 10 FIX: AppError.CACHE_ERROR does not exist → INTERNAL
            logger.error("RedisCacheAdapter.get: response error — %s", exc)
            return Result.err(AppError.INTERNAL)
        except RedisError as exc:
            logger.error("RedisCacheAdapter.get: redis error — %s", exc)
            return Result.err(AppError.INTERNAL)
        except Exception as exc:
            logger.exception("RedisCacheAdapter.get: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)

        return Result.ok(value)

    async def set(
        self,
        key: str,
        value: str,
        ttl_seconds: int,
    ) -> Result[None, AppError]:
        """Store *value* under *key* with an absolute TTL of *ttl_seconds*."""
        if not key:
            return Result.err(AppError.INVALID_ARGUMENT)
        if not value:
            return Result.err(AppError.INVALID_ARGUMENT)
        if ttl_seconds <= 0:
            logger.warning(
                "RedisCacheAdapter.set: invalid ttl_seconds=%d for key=%r",
                ttl_seconds,
                key,
            )
            return Result.err(AppError.INVALID_ARGUMENT)

        full_key = self._full_key(key)
        try:
            await asyncio.wait_for(
                self._client.set(full_key, value, ex=ttl_seconds),
                timeout=self._timeout,
            )
        except TimeoutError:
            logger.warning("RedisCacheAdapter.set: timeout on key=%r", full_key)
            return Result.err(AppError.UNAVAILABLE)
        except RedisAuthError as exc:
            logger.error("RedisCacheAdapter.set: auth error — %s", exc)
            return Result.err(AppError.INVALID_INPUT)
        except (RedisConnectionError, RedisTimeoutError) as exc:
            logger.warning("RedisCacheAdapter.set: connection error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except RedisResponseError as exc:
            logger.error("RedisCacheAdapter.set: response error — %s", exc)
            return Result.err(AppError.INTERNAL)
        except RedisError as exc:
            logger.error("RedisCacheAdapter.set: redis error — %s", exc)
            return Result.err(AppError.INTERNAL)
        except Exception as exc:
            logger.exception("RedisCacheAdapter.set: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)

        return Result.ok(None)

    async def delete(self, key: str) -> Result[None, AppError]:
        """Remove *key* from the cache.  Idempotent: absent key → ``Ok(None)``."""
        if not key:
            return Result.err(AppError.INVALID_ARGUMENT)

        full_key = self._full_key(key)
        try:
            await asyncio.wait_for(
                self._client.delete(full_key),
                timeout=self._timeout,
            )
        except TimeoutError:
            logger.warning("RedisCacheAdapter.delete: timeout on key=%r", full_key)
            return Result.err(AppError.UNAVAILABLE)
        except RedisAuthError as exc:
            logger.error("RedisCacheAdapter.delete: auth error — %s", exc)
            return Result.err(AppError.INVALID_INPUT)
        except (RedisConnectionError, RedisTimeoutError) as exc:
            logger.warning("RedisCacheAdapter.delete: connection error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except RedisResponseError as exc:
            logger.error("RedisCacheAdapter.delete: response error — %s", exc)
            return Result.err(AppError.INTERNAL)
        except RedisError as exc:
            logger.error("RedisCacheAdapter.delete: redis error — %s", exc)
            return Result.err(AppError.INTERNAL)
        except Exception as exc:
            logger.exception("RedisCacheAdapter.delete: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)

        return Result.ok(None)

    # ──────────────────────────────────────────────────────────────────────
    # Lifecycle
    # ──────────────────────────────────────────────────────────────────────

    async def close(self) -> None:
        """Gracefully close the underlying Redis connection pool."""
        await self._client.aclose()

    # ──────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────

    def _full_key(self, key: str) -> str:
        """Return the namespaced Redis key."""
        return f"{self._prefix}:{key}" if self._prefix else key
