"""presentation/api/app.py — Bayan API application factory.

Usage
-----
    python -m entrypoints.api_main
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response
from redis.asyncio import Redis
from starlette.middleware.gzip import GZipMiddleware

from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from config.branding import APP_NAME, VERSION
from infrastructure.bootstrap import (
    FakeBot,
    setup_dependencies,
    teardown_worker_dependencies,
)
from presentation.api.middleware.metrics_middleware import setup_metrics
from presentation.api.middleware.tenant_resolver import TenantResolverMiddleware
from presentation.api.middleware.tracing_middleware import setup_tracing_middleware
from presentation.api.observability import setup_observability
from presentation.api.rate_limiter import check_health_metrics_rate_limit, setup_rate_limiter
from presentation.api.routers import api_router
from presentation.api.routers.health import health_deep, health_liveness, health_readiness, root
from shared.logging_config import configure_logging
from shared.telemetry import init_telemetry, shutdown_telemetry

# Single canonical logging config (shared with bot/worker entrypoints) so the
# API honours the same LOG_LEVEL / LOG_FORMAT env-vars and rotating-file setup.
configure_logging()


logger = logging.getLogger("bayan.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Wire the composition root on startup; release resources on shutdown."""
    logger.info("[API] ── Starting %s v%s ──", APP_NAME, VERSION)

    init_telemetry(service_name="bayan-api")
    container: Any = FakeBot()

    try:
        await setup_dependencies(container)
    except Exception:
        logger.critical("[API] Dependency wiring failed — cannot start.", exc_info=True)
        raise

    app.state.deps = container
    app.state.redis = container.resolve(Redis) if hasattr(container, "resolve") else None
    app.state.queue_repo = container.resolve(DailyQueueRepo)
    logger.info("[API] ── Composition root ready ──")

    # A3: run the API-side WebSocket push consumer so notifications written to
    # the per-tenant Redis streams reach connected clients in this process.
    ws_consumer_task: asyncio.Task[None] | None = None
    redis_client = app.state.redis
    if redis_client is not None:
        try:
            from infrastructure.consumers.redis_stream_setup import (
                WS_CONSUMER_GROUP,
                ensure_streams_and_groups,
            )
            from presentation.api.websocket_consumer import WebSocketPushConsumer

            await ensure_streams_and_groups(redis_client, groups=[WS_CONSUMER_GROUP])
            consumer = WebSocketPushConsumer(redis_client)
            _ws_shutdown = asyncio.Event()
            app.state.ws_shutdown = _ws_shutdown
            ws_consumer_task = asyncio.create_task(
                consumer.run(_ws_shutdown),
                name="api_websocket_push_consumer",
            )
            logger.info("[API] WebSocket push consumer started.")
        except Exception:
            logger.warning("[API] WebSocket push consumer could not start (non-fatal).", exc_info=True)

    try:
        yield
    finally:
        logger.info("[API] ── Tearing down ──")
        shutdown_telemetry()
        try:
            from presentation.api.websocket import manager as ws_manager

            if ws_consumer_task is not None:
                app_state_shutdown: asyncio.Event | None = getattr(app.state, "ws_shutdown", None)
                if app_state_shutdown is not None:
                    app_state_shutdown.set()
                ws_consumer_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await asyncio.wait_for(ws_consumer_task, timeout=5.0)

            await ws_manager.shutdown()
        except Exception:
            logger.debug("[API] WebSocket shutdown error (non-fatal).", exc_info=True)
        try:
            await asyncio.wait_for(
                teardown_worker_dependencies(container),
                timeout=30.0,
            )
        except TimeoutError:
            logger.warning("[API] Teardown timed out after 30s — forcing shutdown.")
        except Exception:
            logger.error("[API] Teardown error (non-fatal).", exc_info=True)
        logger.info("[API] ── Shutdown complete ──")


def create_app() -> FastAPI:
    """Build and return a fully-configured FastAPI application instance."""
    from config.settings import get_settings

    _settings = get_settings()

    docs_enabled = _settings.EXPOSE_API_DOCS
    app = FastAPI(
        title=f"{APP_NAME} API",
        version=VERSION,
        description=f"Centralized API core for {APP_NAME}.",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    logger.info("[API] Trusted hosts: %s", _settings.trusted_hosts)

    _cors_origins = _settings.cors_origins
    if _cors_origins:
        logger.info("[API] CORS allowed origins: %s", _cors_origins)
    else:
        logger.warning(
            "[API] No CORS origins configured — cross-origin requests will be denied. "
            "Set CORS_ORIGINS or RAILWAY_FRONTEND_URL to allow specific origins."
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        # Superset of every request header the API actually reads from the
        # frontend.  A header omitted here makes the browser's preflight fail
        # with 400 and silently blocks the real request (auth included).
        allow_headers=[
            "Accept",
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Admin-Key",
            "X-Correlation-ID",
            "X-Download-Token",
            "X-Tenant-ID",
            "X-Trace-ID",
        ],
    )

    # R30: GZip response compression. Sits inside CORS so CORS headers are
    # added before the body is compressed. Responses under 500 bytes are left
    # uncompressed (probes, single-value JSON, 204s).
    app.add_middleware(GZipMiddleware, minimum_size=500)

    @app.middleware("http")
    async def _add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    # D10: Unified error format — every 404 carries nested detail + code.
    @app.exception_handler(404)
    async def _not_found_handler(_request: Request, _exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"detail": "Not Found", "code": "NOT_FOUND"}},
        )

    setup_rate_limiter(app)
    setup_metrics(app)
    setup_observability(app)
    setup_tracing_middleware(app)
    app.add_middleware(TenantResolverMiddleware)

    # R9: reject requests whose HTTP `Host` header is not on the allowlist
    # (settings.trusted_hosts). Added LAST so it is the OUTERMOST middleware
    # and runs before any other processing — a forged/differing Host dies with
    # a 400 at the very edge of the stack.
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=_settings.trusted_hosts,
    )

    app.include_router(api_router, prefix="/api/v1")

    # Local-mode browser upload target: only mounted when files live on the
    # local filesystem (STORAGE_BACKEND=local) so this endpoint never exists
    # in R2/production deployments.
    if _settings.STORAGE_BACKEND == "local":
        from presentation.api.routers.local_storage_router import router as _local_storage_router

        app.include_router(_local_storage_router, prefix="/api/v1")
        logger.info("[API] Local-mode storage upload router mounted (STORAGE_BACKEND=local).")

    # R30: health/metrics/system read paths are bounded by the dedicated
    # per-IP limiter (they are exempt from the catch-all API limiter).
    app.add_api_route(
        "/health", health_liveness, tags=["system"], dependencies=[Depends(check_health_metrics_rate_limit)]
    )
    app.add_api_route(
        "/health/ready",
        health_readiness,
        tags=["system"],
        dependencies=[Depends(check_health_metrics_rate_limit)],
    )
    app.add_api_route(
        "/health/deep",
        health_deep,
        tags=["system"],
        dependencies=[Depends(check_health_metrics_rate_limit)],
    )
    app.add_api_route("/", root, tags=["system"], dependencies=[Depends(check_health_metrics_rate_limit)])

    return app
