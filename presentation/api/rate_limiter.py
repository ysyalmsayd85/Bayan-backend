"""presentation/api/rate_limiter.py.

Redis-backed sliding-window rate limiter for the Bayan API.

Uses an atomic Lua script for correct sliding-window accounting across
all processes. Falls back to an in-memory store when Redis is unavailable.
Configured via RATE_LIMIT_REQUESTS (default 60), RATE_LIMIT_WINDOW_SECONDS
(default 60), and TRUSTED_PROXY_COUNT (default 0) environment variables.

Rate-limit topology (what covers which route):
  * ``RateLimiter`` (via ``setup_rate_limiter`` in ``app.py``): catch-all
    per-IP / per-API-key limiter over the whole API surface (excluding
    health/docs paths).
  * ``per_user_request_limiter``: per-user limiter wired as a FastAPI
    dependency on sensitive per-user endpoints (book requests, chat sends,
    translation).
  * ``check_auth_rate_limit`` (``presentation/api/auth_rate_limiter.py``):
    per-IP limiter on auth endpoints (login, register, 2FA, OTP,
    verify/reset password, admin actions) — called inside the auth/OTP and
    admin handlers.
  * ``ws_connect_allowed_by_ip`` / ``ws_connect_allowed_by_user``
    (this module): per-IP and per-user WebSocket *handshake* budgets checked
    by the WS endpoint before a socket is accepted (R11).
  * ``check_health_metrics_rate_limit`` (this module): per-IP limiter on the
    health/metrics read paths (``/health``, ``/health/ready``, ``/health/deep``,
    ``/``, ``/metrics``) which are exempt from the catch-all limiter but still
    bounded (R30).
  * ``RedisRateLimiter`` (``infrastructure/adapters/redis_rate_limiter.py``):
    the ``RateLimiterPort`` implementation used by domain services
    (e.g. telegraph/tenant-tier API limits).

The per-path middleware in ``presentation/api/middleware/rate_limit_middleware.py``
was removed: it was never wired in ``app.py`` and duplicated ``RateLimiter``.
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError, ResponseError

from config.settings import get_settings
from presentation.api.auth import get_current_user
from shared.ids import UserId

logger = logging.getLogger("bayan.api.rate_limiter")

_DEFAULT_REQUESTS = int(os.environ.get("RATE_LIMIT_REQUESTS", "60"))
_DEFAULT_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "60"))
_REDIS_PREFIX = "ratelimit:"

_PROD_ENV_CACHE: bool | None = None


def _is_production() -> bool:
    """Whether the app is running in production.

    Cached after first call; used to decide fail-closed behavior when Redis
    (the canonical rate-limit store) is unavailable.
    """
    global _PROD_ENV_CACHE
    if _PROD_ENV_CACHE is None:
        try:
            _PROD_ENV_CACHE = get_settings().ENVIRONMENT.lower() == "production"
        except Exception:
            _PROD_ENV_CACHE = False
    return _PROD_ENV_CACHE


_SLIDING_WINDOW_LUA = """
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
    """Thread-safe in-memory fallback rate limit store.

    Memory bounded: at most ``_MAX_KEYS`` distinct keys are tracked; oldest
    entries are evicted when the limit is reached.  Per-key buckets use
    ``collections.deque`` for O(1) ``popleft()`` instead of ``list.pop(0)``.
    """

    _MAX_KEYS = 10_000

    def __init__(self) -> None:
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def is_allowed(self, key: str, max_requests: int, window: int) -> bool:
        now = time.monotonic()
        cutoff = now - window
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= self._MAX_KEYS:
                self._buckets.popitem(last=False)  # evict oldest
            bucket = self._buckets[key] = deque()
        self._buckets.move_to_end(key)
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return False
        bucket.append(now)
        return True


class RateLimiter:
    """FastAPI middleware for endpoint rate limiting.

    Uses an atomic Lua script for sliding-window rate limiting in Redis,
    falling back to process-local in-memory storage.
    """

    def __init__(
        self,
        max_requests: int = _DEFAULT_REQUESTS,
        window_seconds: int = _DEFAULT_WINDOW,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._mem = _MemoryStore()
        self._trusted_proxy_count: int = 0
        self._fail_closed: bool = False
        self._lua_script = None
        self._lua_loaded = False
        try:
            settings = get_settings()
            self._trusted_proxy_count = settings.TRUSTED_PROXY_COUNT
            self._fail_closed = settings.ENVIRONMENT.lower() == "production"
        except Exception:
            self._trusted_proxy_count = 0
            self._fail_closed = False

    def _client_key(self, request: Request) -> str:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer bayan_sk_"):
            api_key = auth.removeprefix("Bearer ").strip()
            key_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16]
            return f"{_REDIS_PREFIX}apikey:{key_hash}"
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded and self._trusted_proxy_count > 0:
            parts = [p.strip() for p in forwarded.split(",") if p.strip()]
            client_ip = parts[-self._trusted_proxy_count - 1] if len(parts) > self._trusted_proxy_count else parts[0]
        else:
            # F-09: when TRUSTED_PROXY_COUNT == 0 the header is client-supplied
            # and must be ignored entirely — using it lets an attacker pick any
            # IP (or bypass limits outright). Trust request.client.host instead.
            client_ip = request.client.host if request.client else "unknown"
        return f"{_REDIS_PREFIX}{client_ip}"

    async def _redis_is_allowed(self, redis: object, key: str) -> bool:
        try:
            if not self._lua_loaded:
                self._lua_script = await redis.script_load(_SLIDING_WINDOW_LUA)  # type: ignore[attr-defined]
                self._lua_loaded = True
            now = time.time()
            member = f"{now}:{secrets.token_hex(8)}"
            result = await redis.evalsha(  # type: ignore[attr-defined]
                self._lua_script,
                1,
                key,
                str(self.max_requests),
                str(self.window_seconds),
                str(now),
                member,
            )
            return result == 1
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10: never silently fall back to process-local state under
            # multi-worker. In production a Red is-down means rate limits are
            # unenforceable — fail-closed (reject) rather than let every worker
            # open its own window.
            if self._fail_closed:
                logger.error("Redis rate-limit error — FAILING CLOSED (429): %s", exc)
                return False
            logger.warning("Redis rate-limit error, falling back to memory: %s", exc)
            return self._mem.is_allowed(key, self.max_requests, self.window_seconds)

    async def __call__(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.url.path in (
            "/health",
            "/health/ready",
            "/health/deep",
            "/",
            "/metrics",
            "/docs",
            "/openapi.json",
            "/redoc",
        ):
            # Health/metrics/system paths are WORKLOAD-BOUNDED by the dedicated
            # ``check_health_metrics_rate_limit`` dependency (R30), not by this
            # catch-all limiter — orchestrator probes and Prometheus scrapes must
            # not consume the per-client API budget, nor be exempted entirely.
            return await call_next(request)

        key = self._client_key(request)

        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            allowed = await self._redis_is_allowed(redis, key)
        elif self._fail_closed:
            # Production expects Redis to be configured; its absence (or loss)
            # must not degrade silently to a per-process limiter.
            logger.error("Rate limiter: no Redis configured in production — FAILING CLOSED (429).")
            allowed = False
        else:
            allowed = self._mem.is_allowed(key, self.max_requests, self.window_seconds)

        if not allowed:
            logger.warning("Rate limit exceeded for %s", key)
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down."},
                headers={"Retry-After": str(self.window_seconds)},
            )

        return await call_next(request)


def setup_rate_limiter(app: FastAPI) -> None:
    """Wire the rate limiter middleware into *app*."""
    limiter = RateLimiter()
    app.middleware("http")(limiter)
    from config.settings import get_settings

    env = get_settings().ENVIRONMENT.lower()
    if env == "production" and limiter.max_requests > 1000:
        logger.critical(
            "RATE_LIMIT_REQUESTS=%d is too permissive for ENV=%s — set a sane limit (≤ 1000) in production.",
            limiter.max_requests,
            env,
        )
    logger.info(
        "Rate limiter active: %d requests per %d seconds (env=%s)",
        limiter.max_requests,
        limiter.window_seconds,
        env,
    )


_PER_USER_WINDOW = 60
_PER_USER_MAX = 5
_PREFIX = "ratelimit:request"
_PER_USER_MEM_STORE = _MemoryStore()

# Module-level Lua SHA cache — loaded once per process lifetime.
_per_user_lua_sha: str | None = None

_PER_USER_LUA = """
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


async def per_user_request_limiter(
    request: Request,
    current_user: UserId = Depends(get_current_user),
) -> None:
    """Limit sensitive endpoints (e.g. book requests) per user.

    5 attempts per 60 s window, keyed on ``user_id`` so a single user
    cannot spam the endpoint from different IPs.  Falls back to in-process
    memory when Redis is unavailable.  Uses atomic Lua sliding-window.
    """
    key = f"{_PREFIX}:{current_user}"
    redis = getattr(request.app.state, "redis", None)
    if redis is not None:
        try:
            global _per_user_lua_sha
            if _per_user_lua_sha is None:
                _per_user_lua_sha = await redis.script_load(_PER_USER_LUA)
            now = time.time()
            member = f"{now}:{secrets.token_hex(8)}"
            result = await redis.evalsha(
                _per_user_lua_sha,
                1,
                key,
                str(_PER_USER_MAX),
                str(_PER_USER_WINDOW),
                str(now),
                member,
            )
            if result == 0:
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please slow down.",
                )
            return
        except HTTPException:
            raise
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10: fail-closed on Redis loss in production (per-process memory
            # under multi-worker would let a client bypass the window).
            if _is_production():
                logger.error("per_user_request_limiter: Redis error — FAILING CLOSED (429): %s", exc)
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please slow down.",
                ) from exc
            logger.warning("per_user_request_limiter: Redis error, fallback to memory: %s", exc)

    if not _PER_USER_MEM_STORE.is_allowed(key, _PER_USER_MAX, _PER_USER_WINDOW):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please slow down.",
        )


# ── WebSocket connect throttling (R11) ─────────────────────────────────────
# A single WebSocket handshake can be cheaper to overwhelm than HTTP (each
# connect holds a long-lived socket), so adds are also budgeted per-IP and
# per-user, independently of the HTTP catch-all limiter. The same atomic
# sliding-window script and fail-closed semantics as ``per_user_request_limiter``
# are reused so a Redis blip degrades exactly like the HTTP path.
_WS_CONNECT_WINDOW = 60  # seconds
_WS_CONNECT_IP_MAX = 20  # handshakes per minute per IP
_WS_CONNECT_USER_MAX = 10  # handshakes per minute per user
_WS_PREFIX = "ratelimit:ws"
_WS_MEM_STORE = _MemoryStore()


async def _ws_connect_allowed(redis: object | None, key: str, max_allowed: int) -> bool:
    """Return True if a WebSocket handshake is within the connect budget."""
    if redis is not None:
        try:
            global _per_user_lua_sha
            if _per_user_lua_sha is None:
                _per_user_lua_sha = await redis.script_load(_PER_USER_LUA)
            now = time.time()
            member = f"{now}:{secrets.token_hex(8)}"
            result = await redis.evalsha(
                _per_user_lua_sha,
                1,
                key,
                str(max_allowed),
                str(_WS_CONNECT_WINDOW),
                str(now),
                member,
            )
            return result == 1
        except HTTPException:
            raise
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10: fail-closed on Redis loss in production (per-process memory
            # under multi-worker would let a client reopen sockets past the cap).
            if _is_production():
                logger.error("WS connect limiter: Redis error — FAILING CLOSED: %s", exc)
                return False
            logger.warning("WS connect limiter: Redis error, fallback to memory: %s", exc)
    return _WS_MEM_STORE.is_allowed(key, max_allowed, _WS_CONNECT_WINDOW)


async def ws_connect_allowed_by_ip(redis: object | None, client_ip: str) -> bool:
    """Budget WebSocket handshakes per client IP (R11)."""
    return await _ws_connect_allowed(redis, f"{_WS_PREFIX}:ip:{client_ip}", _WS_CONNECT_IP_MAX)


async def ws_connect_allowed_by_user(redis: object | None, user_id: str) -> bool:
    """Budget WebSocket handshakes per authenticated user (R11)."""
    return await _ws_connect_allowed(redis, f"{_WS_PREFIX}:user:{user_id}", _WS_CONNECT_USER_MAX)


# ── Health/metrics read-path limiting (R30) ─────────────────────────────────
# Public probes (/health, /health/ready, /health/deep, /) and the metrics
# endpoint must be reachable to prove liveness, but they are NOT exempt from
# all limiting: a generous per-IP budget stops an abusive client from hammering
# gossip-scoped checks while never blocking legitimate LBs/Prometheus scrapes.
# The budget (200/min) is an order of magnitude above any real probe cadence.
#
# Fail-closed in production matches §2.9/R14 policy (Redis loss ⇒ health also
# 429s rather than silently degrading). In dev it falls back to the in-memory
# store so local tooling keeps working without Redis.
_HEALTH_METRICS_WINDOW = 60  # seconds
_HEALTH_METRICS_MAX = 200  # requests/min per IP
_HEALTH_METRICS_PREFIX = "ratelimit:health"
_HEALTH_METRICS_MEM_STORE = _MemoryStore()


def _client_ip(request: Request) -> str:
    """Resolve the client IP with the same proxy rules as the catch-all limiter.

    F-09: when TRUSTED_PROXY_COUNT == 0 the ``X-Forwarded-For`` header is
    client-supplied and must be ignored entirely; fall back to the TCP peer.
    """
    try:
        settings = get_settings()
        trusted_proxy_count = settings.TRUSTED_PROXY_COUNT
    except Exception:
        trusted_proxy_count = 0

    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded and trusted_proxy_count > 0:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        idx = max(0, len(parts) - trusted_proxy_count - 1)
        return parts[idx]
    return request.client.host if request.client else "unknown"


async def check_health_metrics_rate_limit(request: Request) -> None:
    """Cap per-IP volume on health/metrics read paths (R30).

    Used as a FastAPI dependency on ``/health``, ``/health/ready``,
    ``/health/deep``, ``/`` and ``/metrics`` so those paths are bounded but
    exempt from the general API catch-all limiter (which targets the /api/v1
    surface and unauthenticated endpoints).
    """
    redis = getattr(request.app.state, "redis", None)
    key = f"{_HEALTH_METRICS_PREFIX}:{_client_ip(request)}"

    if redis is not None:
        try:
            global _per_user_lua_sha
            if _per_user_lua_sha is None:
                _per_user_lua_sha = await redis.script_load(_PER_USER_LUA)
            now = time.time()
            member = f"{now}:{secrets.token_hex(8)}"
            result = await redis.evalsha(
                _per_user_lua_sha,
                1,
                key,
                str(_HEALTH_METRICS_MAX),
                str(_HEALTH_METRICS_WINDOW),
                str(now),
                member,
            )
            if result == 0:
                raise HTTPException(
                    status_code=429,
                    detail="Too many health/metrics requests. Please slow down.",
                    headers={"Retry-After": str(_HEALTH_METRICS_WINDOW)},
                )
            return
        except HTTPException:
            raise
        except (RedisError, ResponseError, ConnectionError) as exc:
            # F-10 / R14: fail closed in production rather than letting every
            # worker open its own window.
            if _is_production():
                logger.error("Health/metrics limiter: Redis error — FAILING CLOSED (429): %s", exc)
                raise HTTPException(
                    status_code=429,
                    detail="Too many health/metrics requests. Please slow down.",
                    headers={"Retry-After": str(_HEALTH_METRICS_WINDOW)},
                ) from exc
            logger.warning("Health/metrics limiter: Redis error, fallback to memory: %s", exc)
    elif _is_production():
        logger.error("Health/metrics limiter: no Redis configured in production — FAILING CLOSED (429).")
        raise HTTPException(
            status_code=429,
            detail="Too many health/metrics requests. Please slow down.",
            headers={"Retry-After": str(_HEALTH_METRICS_WINDOW)},
        )

    if not _HEALTH_METRICS_MEM_STORE.is_allowed(key, _HEALTH_METRICS_MAX, _HEALTH_METRICS_WINDOW):
        raise HTTPException(
            status_code=429,
            detail="Too many health/metrics requests. Please slow down.",
            headers={"Retry-After": str(_HEALTH_METRICS_WINDOW)},
        )
