"""presentation/api/observability.py — Structured observability for the Bayan API.

Provides correlation ID injection, request logging, trace context
propagation, and idempotency-key caching for the FastAPI application.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from shared.logging_config import clear_request_id, set_request_id
from shared.tracing import inject_trace_context

logger = logging.getLogger("bayan.api.observability")

_CORRELATION_HEADER = "X-Correlation-ID"
_TRACE_HEADER = "X-Trace-ID"

# F-15: idempotency-cache hygiene. 24h → 30 min, and bodies over 10 KB are
# never cached (token payloads / large documents must not be stored).
_IDEMPOTENCY_CACHE_TTL = 1800
_IDEMPOTENCY_BODY_CAP = 10 * 1024

# F-15: never cache responses that mint credentials.
_TOKEN_SENSITIVE_PREFIXES = ("/auth", "/users/me/2fa")


def _is_token_sensitive_path(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in _TOKEN_SENSITIVE_PREFIXES)


def _generate_correlation_id() -> str:
    return uuid.uuid4().hex[:16]


def _generate_trace_id() -> str:
    return uuid.uuid4().hex[:32]


async def correlation_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Inject a correlation ID into every request/response.

    Reads ``X-Correlation-ID`` from the request if present, otherwise generates
    one.  Attaches it to ``request.state.correlation_id`` and echoes it back
    in the response header.  Also scopes it into the logging MDC contextvar so
    every log record emitted during this request carries the request-ID.
    """
    correlation_id = request.headers.get(_CORRELATION_HEADER) or _generate_correlation_id()
    request.state.correlation_id = correlation_id
    set_request_id(correlation_id)

    try:
        response = await call_next(request)
    finally:
        clear_request_id()
    response.headers[_CORRELATION_HEADER] = correlation_id
    return response


async def request_logging_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Log every request with method, path, status, origin, and correlation ID."""
    correlation_id = getattr(request.state, "correlation_id", "-")
    origin = request.headers.get("origin", request.headers.get("referer", "-"))
    response = await call_next(request)
    logger.info(
        "[%s] %s %s → %s  origin=%s",
        correlation_id,
        request.method,
        request.url.path,
        response.status_code,
        origin,
    )
    return response


async def idempotency_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Idempotency key check for POST/PUT/PATCH endpoints.

    When the client sends an ``Idempotency-Key`` header, the middleware checks
    Redis for a cached response.  If found, returns the cached response without
    processing the request.  Otherwise processes the request and caches the
    result keyed by the idempotency key.

    F-15 hygiene: TTL is 30 minutes (not 24 h), responses larger than 10 KB
    are not cached, token-minting/credential endpoints (``/auth/*`` and
    ``/users/me/2fa/*``) are never cached, and responses carrying a
    ``Set-Cookie`` are excluded as a belt-and-braces guard.
    """
    if request.method not in ("POST", "PUT", "PATCH"):
        return await call_next(request)

    idempotency_key = request.headers.get("Idempotency-Key", "").strip()
    if not idempotency_key:
        return await call_next(request)

    if _is_token_sensitive_path(request.url.path):
        return await call_next(request)

    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return await call_next(request)

    # M-005: Include user identity and tenant in the idempotency cache key so
    # that different users sending the same Idempotency-Key header do not
    # receive each other's cached responses. user_id is populated by the auth
    # dependency (auth_deps.get_current_user).
    user_part = getattr(request.state, "user_id", "anon")
    tenant_part = getattr(request.state, "tenant_id", "default")
    cache_key = f"idempotency:{tenant_part}:{user_part}:{idempotency_key}"

    try:
        cached = await redis.get(cache_key)
        if cached is not None:
            data = json.loads(cached)
            return JSONResponse(content=data["body"], status_code=data["status"])
    except Exception:
        logger.warning("Idempotency cache read failed for key %s", idempotency_key, exc_info=True)

    response = await call_next(request)

    if response.status_code < 500 and "set-cookie" not in response.headers:
        body = bytes(response.body)

        try:
            if len(body) <= _IDEMPOTENCY_BODY_CAP:
                await redis.setex(
                    cache_key,
                    _IDEMPOTENCY_CACHE_TTL,
                    json.dumps({"status": response.status_code, "body": json.loads(body)}),
                )
        except Exception:
            logger.warning("Idempotency cache write failed for key %s", idempotency_key, exc_info=True)

        # Starlette re-sends self.body at ASGI send time, so rebuilding the
        # response body object after we consumed it keeps streaming intact.
        response.body = body

    return response


async def clear_idempotency_cache_for_user(
    redis: Any,
    user_part: str,
    tenant_part: str,
) -> None:
    """Evict every idempotency-cache entry owned by *user_part* (F-15).

    Called on logout so an old ``Idempotency-Key`` cannot replay a cached
    post-logout response.  Uses SCAN so we never block Redis for the whole
    keyspace.
    """
    pattern = f"idempotency:{tenant_part}:{user_part}:*"
    cursor = 0
    try:
        while True:
            cursor, keys = await redis.scan(cursor, match=pattern, count=100)
            if keys:
                await redis.delete(*keys)
            if cursor == 0:
                break
    except Exception:
        logger.warning(
            "Idempotency cache eviction failed for user %s",
            user_part,
            exc_info=True,
        )


async def trace_context_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Propagate W3C trace context across service boundaries.

    Injects ``traceparent`` / ``tracestate`` headers into outgoing requests
    made during this request's lifecycle.  Echoes ``X-Trace-ID`` in the
    response for correlation.
    """
    # Build carrier dict from incoming request headers.
    carrier = dict(request.headers)

    # Inject OpenTelemetry trace context into the carrier.
    inject_trace_context(carrier)

    # Store for downstream use cases/adapters.
    request.state.carrier = carrier

    trace_id = carrier.get("traceparent", _generate_trace_id())
    request.state.trace_id = trace_id

    response = await call_next(request)
    response.headers[_TRACE_HEADER] = trace_id
    return response


def setup_observability(app: FastAPI) -> None:
    """Wire observability middleware into the FastAPI application."""
    app.middleware("http")(correlation_middleware)
    app.middleware("http")(request_logging_middleware)
    app.middleware("http")(idempotency_middleware)
    app.middleware("http")(trace_context_middleware)
    logger.info(
        "Observability middleware active: correlation IDs, request logging, "
        "idempotency keys, trace context propagation."
    )
