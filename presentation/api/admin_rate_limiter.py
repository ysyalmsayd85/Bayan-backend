"""Admin-specific rate limiting for sensitive admin endpoints.

Provides a FastAPI dependency that can be applied at the router or
endpoint level.  Wraps the same sliding-window algorithm used by
``auth_rate_limiter.py`` with stricter limits appropriate for admin
actions (backup, restore, vault operations, etc.).
"""

from __future__ import annotations

import logging
import random
import time

from fastapi import HTTPException, Request
from redis.exceptions import RedisError, ResponseError

from config.auth_settings import get_auth_settings
from presentation.api.rate_limiter import _is_production, _MemoryStore

logger = logging.getLogger("bayan.api.admin_rate_limiter")

_ADMIN_RATE_LIMIT_PREFIX = "ratelimit:admin"

_auth_settings = get_auth_settings()

# Read from settings rather than hardcoding. A single /admin page load costs
# ~6 admin reads, so the previous fixed (30, 60) budget meant the console could
# rate-limit itself; see ADMIN_RATE_LIMIT_* in config/auth_settings.py. The
# defaults there reproduce the old values.
_STANDARD_WINDOW = _auth_settings.ADMIN_RATE_LIMIT_WINDOW_SECONDS

_ADMIN_LIMITS: dict[str, tuple[int, int]] = {
    "read": (_auth_settings.ADMIN_RATE_LIMIT_READ_ATTEMPTS, _STANDARD_WINDOW),
    "write": (_auth_settings.ADMIN_RATE_LIMIT_WRITE_ATTEMPTS, _STANDARD_WINDOW),
    "sensitive": (_auth_settings.ADMIN_RATE_LIMIT_SENSITIVE_ATTEMPTS, _STANDARD_WINDOW),
    "backup": (_auth_settings.ADMIN_RATE_LIMIT_BACKUP_ATTEMPTS, _STANDARD_WINDOW),
}

_ADMIN_MEM_STORE = _MemoryStore()

_ADMIN_LIMITS_LUA = """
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

_admin_lua_sha: str | None = None


def _client_ip(request: Request) -> str:
    """Get client IP with proxy handling (matches auth_rate_limiter logic).

    SECURITY FIX (H-2): When TRUSTED_PROXY_COUNT == 0 the X-Forwarded-For
    header is entirely client-controlled — trusting it lets an attacker rotate
    IPs to evade the rate limit.  Ignore the header and fall back to the
    TCP peer address, exactly like ``auth_rate_limiter.py``.
    """
    try:
        from config.settings import get_settings

        settings = get_settings()
        trusted_proxy_count = settings.TRUSTED_PROXY_COUNT
    except Exception:
        trusted_proxy_count = 0

    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded and trusted_proxy_count > 0:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        idx = max(0, len(parts) - trusted_proxy_count - 1)
        return parts[idx]
    if request.client:
        return request.client.host
    return "unknown"


async def check_admin_rate_limit(
    request: Request,
    tier: str = "write",
) -> None:
    """Check rate limit for an admin endpoint.

    Args:
        request: The incoming FastAPI request.
        tier: One of ``"read"``, ``"write"``, ``"sensitive"``, or ``"backup"``.
              Each tier has a different max-requests / window pair defined in
              ``_ADMIN_LIMITS``.

    Raises:
        HTTPException 429 if the limit is exceeded.
    """
    max_attempts, window = _ADMIN_LIMITS.get(tier, (20, _STANDARD_WINDOW))
    client_ip = _client_ip(request)
    key = f"{_ADMIN_RATE_LIMIT_PREFIX}:{tier}:{client_ip}"

    redis = getattr(request.app.state, "redis", None)
    if redis is not None:
        try:
            global _admin_lua_sha
            if _admin_lua_sha is None:
                _admin_lua_sha = await redis.script_load(_ADMIN_LIMITS_LUA)
            now = time.time()
            member = f"{now}:{random.random()}"
            result = await redis.evalsha(
                _admin_lua_sha,
                1,
                key,
                str(max_attempts),
                str(window),
                str(now),
                member,
            )
            if result == 0:
                raise HTTPException(
                    status_code=429,
                    detail="Too many admin requests. Please slow down.",
                    headers={"Retry-After": str(window)},
                )
            return
        except HTTPException:
            raise
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10 (R14): never silently fall back to process-local state under
            # multi-worker. In production a Redis outage means the admin window
            # is unenforceable — fail closed (429) rather than let every worker
            # open its own limiter.
            if _is_production():
                logger.error("Admin rate limit Redis error — FAILING CLOSED (429): %s", exc)
                raise HTTPException(
                    status_code=429,
                    detail="Too many admin requests. Please slow down.",
                    headers={"Retry-After": str(window)},
                ) from exc
            logger.warning("Admin rate limit Redis error, fallback to memory: %s", exc)
    elif _is_production():
        # Production expects Redis to be configured; its absence must not
        # degrade silently to a per-process admin limiter.
        logger.error("Admin rate limit: no Redis configured in production — FAILING CLOSED (429).")
        raise HTTPException(
            status_code=429,
            detail="Too many admin requests. Please slow down.",
            headers={"Retry-After": str(window)},
        )

    if not _ADMIN_MEM_STORE.is_allowed(key, max_attempts, window):
        raise HTTPException(
            status_code=429,
            detail="Too many admin requests. Please slow down.",
            headers={"Retry-After": str(window)},
        )
