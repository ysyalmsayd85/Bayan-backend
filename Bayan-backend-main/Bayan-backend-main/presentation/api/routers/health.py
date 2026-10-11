"""Liveness, readiness & deep probes using SQLAlchemy.

Deep health (/health/deep) includes per-component latency and a disk
space check.  Returns 503 when any critical check fails.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text

from config.branding import APP_SLUG
from infrastructure.adapters.llm_gateway import LlmGateway
from infrastructure.database.engine import get_async_session_factory

logger = logging.getLogger(__name__)

LIVENESS_OK: dict[str, str] = {"status": "ok", "service": f"{APP_SLUG}-api"}

_CHECK_TIMEOUT = 5.0


async def _check_database() -> dict[str, object]:
    """Return per-component result and latency for the database check."""
    start = time.monotonic()
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        elapsed = int((time.monotonic() - start) * 1000)
        return {"status": "ok", "latency_ms": elapsed}
    except Exception as e:
        return {"status": f"error: {type(e).__name__}", "latency_ms": -1}


async def _check_redis(request: Request) -> dict[str, object]:
    """Return per-component result and latency for the Redis check."""
    start = time.monotonic()
    try:
        redis: Redis | None = getattr(request.app.state, "redis", None)
        if redis is None:
            raise RuntimeError("redis client not available")
        await redis.ping()
        elapsed = int((time.monotonic() - start) * 1000)
        return {"status": "ok", "latency_ms": elapsed}
    except Exception as e:
        return {"status": f"error: {type(e).__name__}", "latency_ms": -1}


def _check_llm(request: Request) -> dict[str, object]:
    """Check if the LLM gateway is wired in the DI container."""
    deps = getattr(request.app.state, "deps", None)
    if deps is not None and hasattr(deps, "resolve"):
        with contextlib.suppress(Exception):
            deps.resolve(LlmGateway)
            return {"status": "ok"}
    return {"status": "not_wired"}


def _check_disk() -> dict[str, object]:
    """Check available disk space on the filesystem."""
    try:
        usage = shutil.disk_usage(os.path.abspath(os.sep))
        free_bytes = usage.free
        free_gb = free_bytes / (1024**3)
        return {
            "status": "ok" if free_gb > 0.5 else "low",
            "free_bytes": free_bytes,
        }
    except Exception as e:
        return {"status": f"error: {type(e).__name__}"}


async def root() -> dict[str, str]:
    from config.settings import get_settings

    docs_path = "/docs" if get_settings().EXPOSE_API_DOCS else ""
    return {
        "service": f"{APP_SLUG}-api",
        "docs": docs_path,
        "health": "/health",
        "ready": "/health/ready",
        "deep": "/health/deep",
    }


async def health_liveness() -> dict[str, str]:
    return dict(LIVENESS_OK)


async def health_readiness(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}
    healthy = True

    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await asyncio.wait_for(
                session.execute(text("SELECT 1")),
                timeout=_CHECK_TIMEOUT,
            )
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unreachable"
        healthy = False

    redis: Redis | None = getattr(request.app.state, "redis", None)
    try:
        if redis is None:
            raise RuntimeError("redis client not available")
        await asyncio.wait_for(redis.ping(), timeout=_CHECK_TIMEOUT)
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "unreachable"
        healthy = False

    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text("SELECT COUNT(*) FROM daily_download_queue WHERE status = 'queued'"),
            )
            count = result.scalar() or 0
            checks["queue_depth"] = str(count)
    except Exception:
        checks["queue_depth"] = "unavailable"

    status_code = 503 if not healthy else 200
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if healthy else "unhealthy",
            "service": f"{APP_SLUG}-api",
            "checks": checks,
        },
    )


async def health_deep(request: Request) -> JSONResponse:
    deep: dict[str, object] = {}
    healthy = True

    import asyncio as _asyncio

    async def _run_checks() -> None:
        nonlocal healthy

        db_result = await _check_database()
        deep["database"] = db_result
        if db_result.get("status") != "ok":
            healthy = False

        redis_result = await _check_redis(request)
        deep["redis"] = redis_result
        if redis_result.get("status") != "ok":
            healthy = False

        llm_result = _check_llm(request)
        deep["llm"] = llm_result
        if str(llm_result.get("status", "")).startswith("error"):
            healthy = False

        disk_result = _check_disk()
        deep["disk"] = disk_result
        if disk_result.get("status") == "error":
            healthy = False

    try:
        await _asyncio.wait_for(_run_checks(), timeout=_CHECK_TIMEOUT)
    except TimeoutError:
        deep["timeout"] = True
        healthy = False

    status_code = 503 if not healthy else 200
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if healthy else "unhealthy",
            "service": f"{APP_SLUG}-api",
            "checks": deep,
        },
    )
