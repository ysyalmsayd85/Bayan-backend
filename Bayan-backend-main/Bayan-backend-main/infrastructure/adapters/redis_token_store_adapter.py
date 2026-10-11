"""Redis-backed ephemeral token store.

BAYAN AUTH MIGRATION — Phase 5, Batch 5.A
──────────────────────────────────────────
Implements ``TokenStorePort`` using Redis with automatic TTL.
Used for magic link tokens, link tokens, and verification codes.
"""

from __future__ import annotations

import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

from application.ports.external.token_store_port import TokenStorePort
from shared.errors import CacheError

logger = logging.getLogger(__name__)


class RedisTokenStoreAdapter(TokenStorePort):
    """Redis-backed implementation of ``TokenStorePort``.

    All keys are prefixed with ``"token:"`` to isolate from other
    Redis data in the same instance.

    Errors
    ------
    ``CacheError`` is raised on storage failures so callers can
    distinguish *not found* (``None``) from *storage unavailable*
    (exception).  The original ``RedisError`` is preserved as the
    cause chain.  Callers that do not handle ``CacheError`` will see
    it propagate as a 500-level error, which is the correct behavior
    when Redis is down.
    """

    def __init__(self, redis: Redis, *, key_prefix: str = "token:") -> None:
        self._redis = redis
        self._prefix = key_prefix

    def _prefixed(self, key: str) -> str:
        return f"{self._prefix}{key}"

    async def setex(
        self,
        key: str,
        value: str,
        ttl_seconds: int,
    ) -> None:
        prefixed = self._prefixed(key)
        try:
            await self._redis.setex(prefixed, ttl_seconds, value)
            logger.debug("[TokenStore] SETEX %s (TTL=%ds)", prefixed, ttl_seconds)
        except RedisError as exc:
            logger.error("[TokenStore] Failed to SETEX %s: %s", prefixed, exc)
            raise CacheError("Token store unavailable: failed to store token", code="token_store.setex") from exc

    async def get(self, key: str) -> str | None:
        prefixed = self._prefixed(key)
        try:
            value = await self._redis.get(prefixed)
            if value is not None:
                return str(value) if not isinstance(value, str) else value
            return None
        except RedisError as exc:
            logger.error("[TokenStore] Failed to GET %s: %s", prefixed, exc)
            raise CacheError("Token store unavailable: failed to read token", code="token_store.get") from exc

    async def delete(self, key: str) -> None:
        prefixed = self._prefixed(key)
        try:
            await self._redis.delete(prefixed)
        except RedisError as exc:
            logger.error("[TokenStore] Failed to DELETE %s: %s", prefixed, exc)
            raise CacheError("Token store unavailable: failed to delete token", code="token_store.delete") from exc

    async def consume(self, key: str) -> str | None:
        """Atomically retrieve and delete a key (H-004).

        Uses Redis GETDEL to prevent race conditions on one-time tokens.
        """
        prefixed = self._prefixed(key)
        try:
            value = await self._redis.getdel(prefixed)
            if value is not None:
                return str(value) if not isinstance(value, str) else value
            return None
        except RedisError as exc:
            logger.error("[TokenStore] Failed to CONSUME %s: %s", prefixed, exc)
            raise CacheError("Token store unavailable: failed to consume token", code="token_store.consume") from exc
