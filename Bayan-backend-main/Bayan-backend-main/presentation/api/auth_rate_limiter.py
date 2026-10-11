"""Auth-specific rate limiting for authentication endpoints.

C-004: Per-IP and per-user rate limiting on login, register, 2FA, and verification
endpoints. Uses the existing _MemoryStore for in-memory sliding window, with
Redis support when available.
"""

from __future__ import annotations

import base64
import json
import logging
import secrets
import time

from fastapi import HTTPException, Request
from redis.exceptions import RedisError, ResponseError

from config import get_auth_settings
from config.settings import get_settings
from presentation.api.rate_limiter import _is_production, _MemoryStore

logger = logging.getLogger("bayan.api.auth_rate_limiter")

_AUTH_RATE_LIMIT_PREFIX = "ratelimit:auth"

# Per-endpoint limits: (max_attempts, window_seconds)
# L-011/F-7: login and register limits read from AuthSettings at startup;
# other endpoints use the defaults below.
_auth_settings = get_auth_settings()
_login_attempts = _auth_settings.AUTH_RATE_LIMIT_ATTEMPTS
_login_window = _auth_settings.AUTH_RATE_LIMIT_WINDOW_MINUTES * 60  # convert to seconds

_register_attempts = _auth_settings.AUTH_REGISTER_RATE_LIMIT_ATTEMPTS
_register_window = _auth_settings.AUTH_REGISTER_RATE_LIMIT_WINDOW_MINUTES * 60
_2fa_attempts = _auth_settings.AUTH_2FA_RATE_LIMIT_ATTEMPTS
_2fa_window = _auth_settings.AUTH_2FA_RATE_LIMIT_WINDOW_MINUTES * 60

_refresh_attempts = _auth_settings.AUTH_REFRESH_RATE_LIMIT_ATTEMPTS
_refresh_window = _auth_settings.AUTH_REFRESH_RATE_LIMIT_WINDOW_MINUTES * 60

_AUTH_LIMITS = {
    "login": (_login_attempts, _login_window),
    # F-7: was hardcoded (3, 3600), which capped any single test run at three
    # accounts per IP per hour. Defaults in AuthSettings keep that limit.
    "register": (_register_attempts, _register_window),
    "2fa": (_2fa_attempts, _2fa_window),
    "verify-email": (5, 600),  # 5 attempts per 10 minutes
    "forgot-password": (3, 3600),  # 3 requests per hour
    "reset-password": (5, 900),  # 5 attempts per 15 minutes
    "email-confirm": (5, 600),  # 5 attempts per 10 minutes
    "admin-action": (10, 60),  # 10 admin actions per minute
    # F6: previously unthrottled auth endpoints
    "telegram-login": (10, 60),  # 10 per minute per IP
    "google-login": (10, 60),  # 10 per minute per IP
    "resend-verification": (3, 3600),  # 3 per hour per email (strict)
    "link-email": (5, 3600),  # 5 per hour per user
    "export-data": (3, 3600),  # 3 per hour per user (tight)
    # F-7 follow-up: was hardcoded (60, 900). Reads from AuthSettings now so a
    # browser test suite can run; defaults keep the previous values.
    "refresh": (_refresh_attempts, _refresh_window),
    "otp-send": (5, 900),  # 5 OTP sends per 15 min
    "otp-verify": (5, 900),  # 5 OTP verifies per 15 min
}

_AUTH_MEM_STORE = _MemoryStore()

_AUTH_LIMITS_LUA = """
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

_auth_lua_sha: str | None = None


def _client_ip(request: Request) -> str:
    """Get client IP with proper proxy handling.

    SECURITY FIX: Now uses TRUSTED_PROXY_COUNT from settings to prevent
    IP spoofing via X-Forwarded-For header manipulation.

    When TRUSTED_PROXY_COUNT > 0, the IP at position N from the end of
    the X-Forwarded-For chain is used (where N is the proxy count).
    This matches the logic in rate_limiter.py for consistency.
    """
    try:
        settings = get_settings()
        trusted_proxy_count = settings.TRUSTED_PROXY_COUNT
    except Exception:
        trusted_proxy_count = 0

    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded and trusted_proxy_count > 0:
        # Parse all IPs from X-Forwarded-For
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        # Use the IP at position TRUSTED_PROXY_COUNT from the end
        idx = max(0, len(parts) - trusted_proxy_count - 1)
        return parts[idx]
    # F-09: when TRUSTED_PROXY_COUNT == 0 the header is client-supplied.
    # Trusting the first X-Forwarded-For entry lets an attacker spoof any IP —
    # or teach the limiter to "forget" their real one — so ignore it entirely.
    if request.client:
        return request.client.host
    return "unknown"


def refresh_session_subject(refresh_token: str) -> str | None:
    """Return a stable per-session key from a refresh token's ``sid`` claim.

    The payload is **not verified** here — verification is the refresh use
    case's job.  The value is used only as a rate-limit bucket granule; a
    fabricated ``sid`` cannot bypass the per-IP bucket that is always enforced
    alongside it.
    """
    try:
        parts = refresh_token.split(".")
        if len(parts) != 3:
            return None
        payload = parts[1]
        padded = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
        sid = claims.get("sid") or claims.get("sub")
        return str(sid) if sid not in (None, "") else None
    except Exception:
        return None


async def _enforce_key(
    request: Request,
    key: str,
    max_attempts: int,
    window: int,
) -> None:
    """Enforce ``max_attempts`` per fixed ``window`` for a single rate-limit key.

    Raises :class:`HTTPException` (429) when the bucket is exhausted.  Uses the
    Redis sliding window (member-per-hit, EVAL-sha) when available; falls back
    to the in-process store.  Fails closed (429) on Redis errors in production.
    """
    redis = getattr(request.app.state, "redis", None)
    if redis is not None:
        try:
            global _auth_lua_sha
            if _auth_lua_sha is None:
                _auth_lua_sha = await redis.script_load(_AUTH_LIMITS_LUA)
            now = time.time()
            member = f"{now}:{secrets.token_hex(8)}"
            result = await redis.evalsha(
                _auth_lua_sha,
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
                    detail="Too many attempts. Please try again later.",
                    headers={"Retry-After": str(window)},
                )
            return
        except HTTPException:
            raise
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10: fail-closed on Redis loss in production — per-process memory
            # under multi-worker would reopen the window per worker.
            if _is_production():
                logger.error("Auth rate limit Redis error — FAILING CLOSED (429): %s", exc)
                raise HTTPException(
                    status_code=429,
                    detail="Too many attempts. Please try again later.",
                    headers={"Retry-After": str(window)},
                ) from exc
            logger.warning("Auth rate limit Redis error, fallback to memory: %s", exc)

    if not _AUTH_MEM_STORE.is_allowed(key, max_attempts, window):
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please try again later.",
            headers={"Retry-After": str(window)},
        )


async def check_auth_rate_limit(
    request: Request,
    endpoint: str,
    subject: str | None = None,
) -> None:
    """Check rate limit for an auth endpoint. Raises 429 if exceeded.

    Two buckets are enforced per call:

    * **per-IP** (always) — the baseline that no caller can exceed, so a
      fabricated/absent ``subject`` can never bypass the limit;
    * **per-subject** (when ``subject`` is given) — per-email / per-user /
      per-session granularity on top of the IP bucket.

    Different endpoints never share keys, so buckets don't interfere.
    """
    max_attempts, window = _AUTH_LIMITS.get(endpoint, (5, 900))
    client_ip = _client_ip(request)
    await _enforce_key(
        request,
        f"{_AUTH_RATE_LIMIT_PREFIX}:{endpoint}:ip:{client_ip}",
        max_attempts,
        window,
    )
    if subject:
        await _enforce_key(
            request,
            f"{_AUTH_RATE_LIMIT_PREFIX}:{endpoint}:sub:{subject}",
            max_attempts,
            window,
        )
