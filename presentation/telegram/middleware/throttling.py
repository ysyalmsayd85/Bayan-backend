"""presentation/telegram/middleware/throttling.py — Per-user rate limiting for aiogram handlers.

Uses Redis (sliding-window via Lua) with in-memory fallback.
Applied per-router so each handler type has its own limit.
"""

from __future__ import annotations

import contextlib
import logging
import random
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_REDIS_PREFIX = "tg_ratelimit:"
_LUA_SCRIPT = """
local key = KEYS[1]
local max_requests = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)

local current = redis.call('ZCARD', key)
if current >= max_requests then
    return 0
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, window)
return 1
"""


class _MemoryStore:
    _MAX_KEYS = 10_000

    def __init__(self) -> None:
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def is_allowed(self, key: str, max_requests: int, window: int) -> bool:
        now = time.monotonic()
        cutoff = now - window
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= self._MAX_KEYS:
                self._buckets.popitem(last=False)
            bucket = self._buckets[key] = deque()
        self._buckets.move_to_end(key)
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return False
        bucket.append(now)
        return True


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(
        self,
        max_requests: int = 10,
        window_seconds: int = 60,
        bucket: str = "default",
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._bucket = bucket
        self._mem = _MemoryStore()
        self._lua_sha: str | None = None

    @staticmethod
    def _get_user(event: TelegramObject) -> User | None:
        if isinstance(event, (Message, CallbackQuery)):
            return event.from_user
        return None

    async def _redis_is_allowed(self, redis: Any, key: str) -> bool:
        try:
            if self._lua_sha is None:
                self._lua_sha = await redis.script_load(_LUA_SCRIPT)
            now = time.time()
            member = f"{now}:{random.random()}"  # non-crypto dedup token
            result = await redis.evalsha(
                self._lua_sha,
                1,
                key,
                str(self.max_requests),
                str(self.window_seconds),
                str(now),
                member,
            )
            return result == 1
        except RedisError as exc:
            # NOTE: redis.exceptions.ConnectionError is a subclass of RedisError.
            # Previous bare-ConnectionError / Telegram-exception clauses never
            # matched, so this fallback was dead code. Now it triggers correctly.
            logger.warning("Redis rate-limit error, fallback to memory: %s", exc)
            return self._mem.is_allowed(key, self.max_requests, self.window_seconds)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = self._get_user(event)
        if user is None:
            return await handler(event, data)

        key = f"{_REDIS_PREFIX}{self._bucket}:{user.id}"

        redis: Any | None = None
        bot = data.get("bot")
        if bot is not None and hasattr(bot, "resolve"):
            with contextlib.suppress(Exception):
                from redis.asyncio import Redis as _RedisType

                redis = bot.resolve(_RedisType)

        allowed: bool
        if redis is not None:
            allowed = await self._redis_is_allowed(redis, key)
        else:
            allowed = self._mem.is_allowed(key, self.max_requests, self.window_seconds)

        if not allowed:
            logger.info("Throttled user_id=%d (limit=%d/%ds)", user.id, self.max_requests, self.window_seconds)
            return None

        return await handler(event, data)
