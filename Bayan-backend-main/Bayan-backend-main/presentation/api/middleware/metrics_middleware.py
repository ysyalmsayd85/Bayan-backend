"""presentation/api/middleware/metrics_middleware.py — Prometheus metrics for the API.

Records per-endpoint request count, latency histogram, and error rate.
Exposes a ``/metrics`` endpoint in Prometheus text format.

Metrics
-------
* ``bayan_http_requests_total`` — counter (method, path, status)
* ``bayan_http_request_duration_seconds`` — histogram (method, path)
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Gauge, Histogram, generate_latest

from presentation.api.auth import require_admin

logger = logging.getLogger("bayan.api.metrics")

# ── Prometheus metrics ────────────────────────────────────────────────────────

REQUESTS_TOTAL = Counter(
    "bayan_http_requests_total",
    "Total HTTP requests",
    labelnames=["method", "path", "status"],
)

REQUESTS_DURATION = Histogram(
    "bayan_http_request_duration_seconds",
    "HTTP request latency in seconds",
    labelnames=["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

TENANT_COUNT = Gauge("bayan_tenant_count", "Total number of active tenants")

AUTH_REFRESH_TOTAL = Counter(
    "bayan_auth_refresh_total",
    "Total auth refresh attempts",
    labelnames=["result"],
)

AUTH_REFRESH_REUSE_DETECTED_TOTAL = Counter(
    "bayan_auth_refresh_reuse_detected_total",
    "Total refresh-token reuse (theft) detections",
)

# Paths tracked individually; all others collapse to "other".
_METRICS_PATHS: set[str] = {
    "/health",
    "/health/ready",
    "/health/deep",
    "/metrics",
    "/admin/stats",
    "/requests",
    "/docs",
    "/openapi.json",
    "/auth/telegram",
    "/auth/google",
    "/auth/refresh",
    "/auth/logout",
    "/auth/register",
    "/auth/verify-email",
    "/billing/tiers",
    "/billing/select",
    "/billing/current",
    "/roles",
    "/roles/permissions",
    "/roles/assign",
    "/roles/revoke",
    "/sessions",
}


def _normalise_path(path: str) -> str:
    """Return a known metric label or 'other' for unrecognised paths."""
    # Strip numeric IDs (e.g. /books/42 → /books/{id})
    parts = path.strip("/").split("/")
    for i, part in enumerate(parts):
        if part.isdigit():
            parts[i] = "{id}"
    normalised = "/" + "/".join(parts)
    if normalised in _METRICS_PATHS:
        return normalised
    return "other"


async def metrics_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Record request count and latency for every HTTP call."""
    start = time.monotonic()
    response = await call_next(request)
    elapsed = time.monotonic() - start

    status = str(response.status_code)
    path = _normalise_path(request.url.path)

    REQUESTS_TOTAL.labels(method=request.method, path=path, status=status).inc()
    REQUESTS_DURATION.labels(method=request.method, path=path).observe(elapsed)

    return response


async def metrics_endpoint(request: Request) -> PlainTextResponse:
    """Serve Prometheus metrics in text format."""
    return PlainTextResponse(generate_latest(), media_type="text/plain; version=0.0.4")


def setup_metrics(app: FastAPI) -> None:
    """Wire metrics middleware and /metrics route into the FastAPI app.

    L-004 / F11: The /metrics Prometheus endpoint is ALWAYS protected by
    admin auth.  When ``ADMIN_API_KEY`` is not configured, ``require_admin``
    fails closed (503), so an unauthenticated deployment never exposes
    metric detail.  Detailed system metrics (CPU/memory/disk/Redis/process)
    live behind ``/admin/system/metrics`` (``require_admin_any``) in
    ``admin_system_health.py`` — the public endpoint is counts/latency only.
    The middleware still collects metrics regardless of auth status.
    """
    app.middleware("http")(metrics_middleware)
    app.add_api_route(
        "/metrics",
        metrics_endpoint,
        tags=["system"],
        dependencies=[Depends(require_admin)],
    )
    logger.info("[Metrics] Middleware installed: request count, latency histogram, error rate.")
