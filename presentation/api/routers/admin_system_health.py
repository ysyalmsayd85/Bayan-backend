"""presentation/api/routers/admin_system_health.py.

System health checks, metrics, config, and cache management.
Extracted from admin_metrics_routes.py in Stage 2.3.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from redis.exceptions import RedisError, ResponseError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from config.branding import APP_NAME, VERSION
from infrastructure.database.engine import get_async_session_factory
from presentation.api.auth import require_admin_permission
from presentation.api.schemas.admin_system import (
    CacheInfoOut,
    CacheOperationOut,
    ServiceHealthOut,
    SystemConfigOut,
    SystemHealthOut,
    SystemMetricsOut,
)

logger = logging.getLogger("bayan.api.admin_metrics.health")

router = APIRouter(
    tags=["admin-system"],
)

_MODULE_START_TIME: float = time.monotonic()


def _get_sanitized_config() -> dict[str, object]:
    """Return safe subset of config (no secrets)."""
    from config.settings import get_settings

    settings = get_settings()
    return {
        "app_name": APP_NAME,
        "version": VERSION,
        "storage_backend": settings.STORAGE_BACKEND,
        "llm_primary_model": settings.LLM_PRIMARY_MODEL,
        "llm_fallback_model": settings.GEMINI_FALLBACK_MODEL,
    }


# ── Health & Metrics ──────────────────────────────────────────────────────


@router.get(
    "/health",
    response_model=SystemHealthOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.monitoring"))],
)
async def system_health(request: Request) -> SystemHealthOut:
    """System health check with DB, Redis, and service status."""
    redis = getattr(request.app.state, "redis", None)

    db_ok = True
    redis_ok = True
    db_latency_ms: float | None = None
    redis_latency_ms: float | None = None

    try:
        factory = get_async_session_factory()
        t0 = time.monotonic()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        db_latency_ms = round((time.monotonic() - t0) * 1000, 2)
    except (OperationalError, ConnectionError, TimeoutError) as exc:
        db_ok = False
        logger.warning("DB health check failed: %s", exc)

    if redis is not None:
        try:
            t0 = time.monotonic()
            await redis.ping()
            redis_latency_ms = round((time.monotonic() - t0) * 1000, 2)
        except (RedisError, ConnectionError, TimeoutError) as exc:
            redis_ok = False
            logger.warning("Redis health check failed: %s", exc)
    else:
        redis_ok = False

    uptime_seconds = round(time.monotonic() - _MODULE_START_TIME, 2)

    services = [
        ServiceHealthOut(name="database", status="healthy" if db_ok else "unhealthy", latency_ms=db_latency_ms),
        ServiceHealthOut(name="redis", status="healthy" if redis_ok else "unhealthy", latency_ms=redis_latency_ms),
    ]

    overall = "healthy" if db_ok and redis_ok else "degraded"

    return SystemHealthOut(
        status=overall,
        timestamp=datetime.now(UTC).isoformat(),
        uptime_seconds=uptime_seconds,
        services=services,
    )


@router.get(
    "/metrics",
    response_model=SystemMetricsOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.monitoring"))],
)
async def system_metrics(request: Request) -> SystemMetricsOut:
    """System resource metrics — CPU, memory, disk, Redis, process."""
    redis = getattr(request.app.state, "redis", None)

    # CPU & memory — psutil is optional, so degrade to nulls instead of 500.
    cpu_percent: float | None = None
    memory_used_mb: float | None = None
    memory_total_mb: float | None = None
    memory_percent: float | None = None
    with contextlib.suppress(Exception):
        import psutil

        cpu_percent = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        memory_used_mb = round(mem.used / (1024**2), 2)
        memory_total_mb = round(mem.total / (1024**2), 2)
        memory_percent = mem.percent

    # Disk
    disk_used_gb: float | None
    disk_free_gb: float | None
    disk_percent: float | None
    try:
        usage = shutil.disk_usage(os.path.abspath(os.sep))
        disk_used_gb = round(usage.used / (1024**3), 2)
        disk_free_gb = round(usage.free / (1024**3), 2)
        disk_percent = round((usage.used / usage.total) * 100, 1)
    except OSError:
        disk_used_gb = disk_free_gb = disk_percent = None

    # DB pool
    db_pool_size = db_pool_checked_in = db_pool_checked_out = None
    with contextlib.suppress(Exception):
        from infrastructure.database.engine import get_async_session_factory

        factory = get_async_session_factory()
        async with factory() as session:
            pool = session.get_bind().pool
            db_pool_size = getattr(pool, "size", lambda: None)()
            db_pool_checked_in = getattr(pool, "checkedin", lambda: None)()
            db_pool_checked_out = getattr(pool, "checkedout", lambda: None)()

    # Redis
    redis_connected_clients = None
    redis_used_memory_human = None
    redis_keyspace_hits = redis_keyspace_misses = None
    if redis is not None:
        with contextlib.suppress(Exception):
            info = await redis.info("server")
            redis_used_memory_human = info.get("used_memory_human")
            stats = await redis.info("stats")
            redis_keyspace_hits = stats.get("keyspace_hits")
            redis_keyspace_misses = stats.get("keyspace_misses")
            clients = await redis.info("clients")
            redis_connected_clients = clients.get("connected_clients")

    # Process
    process_threads: int | None = None
    process_resident_mb: float | None = None
    with contextlib.suppress(Exception):
        import psutil

        proc = psutil.Process()
        proc_info = proc.memory_full_info() if hasattr(proc, "memory_full_info") else proc.memory_info()
        process_threads = proc.num_threads()
        process_resident_mb = round(proc_info.rss / (1024**2), 2)

    return SystemMetricsOut(
        cpu_percent=cpu_percent,
        memory_used_mb=memory_used_mb,
        memory_total_mb=memory_total_mb,
        memory_percent=memory_percent,
        disk_used_gb=disk_used_gb,
        disk_free_gb=disk_free_gb,
        disk_percent=disk_percent,
        db_pool_size=db_pool_size,
        db_pool_checked_in=db_pool_checked_in,
        db_pool_checked_out=db_pool_checked_out,
        redis_connected_clients=redis_connected_clients,
        redis_used_memory_human=redis_used_memory_human,
        redis_keyspace_hits=redis_keyspace_hits,
        redis_keyspace_misses=redis_keyspace_misses,
        process_threads=process_threads,
        process_resident_mb=process_resident_mb,
    )


# ── Config & Cache ────────────────────────────────────────────────────────


@router.get(
    "/config",
    response_model=SystemConfigOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.monitoring"))],
)
async def system_config() -> SystemConfigOut:
    """Return sanitized system configuration."""
    from config.settings import get_settings

    settings = get_settings()
    return SystemConfigOut(
        app_name=APP_NAME,
        version=VERSION,
        environment=settings.ENVIRONMENT,
        storage_backend=settings.STORAGE_BACKEND,
        database_type="postgresql",
        redis_configured=bool(settings.REDIS_URL),
        llm_primary_model=settings.LLM_PRIMARY_MODEL,
        llm_fallback_model=settings.GEMINI_FALLBACK_MODEL,
        cors_origins_count=len(settings.cors_origins),
        rate_limit_enabled=True,
        api_docs_exposed=settings.EXPOSE_API_DOCS,
    )


@router.get(
    "/cache",
    response_model=CacheInfoOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.monitoring"))],
)
async def cache_info(request: Request) -> CacheInfoOut:
    """Return Redis cache information."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return CacheInfoOut(keys_total=0, memory_used_human="N/A", hit_rate=None, top_keys=[])

    try:
        info = await redis.info("memory")
        keys = await redis.dbsize()
        memory_used_human = info.get("used_memory_human", "N/A")
        stats = await redis.info("stats")
        hits = stats.get("keyspace_hits", 0)
        misses = stats.get("keyspace_misses", 0)
        hit_rate = round(hits / (hits + misses), 4) if (hits + misses) > 0 else None
        return CacheInfoOut(keys_total=keys, memory_used_human=memory_used_human, hit_rate=hit_rate, top_keys=[])
    except (RedisError, ConnectionError) as exc:
        logger.error("cache_info failed: %s", exc)
        return CacheInfoOut(keys_total=0, memory_used_human="N/A", hit_rate=None, top_keys=[])


@router.post(
    "/cache/flush",
    response_model=CacheOperationOut,
    dependencies=[Depends(require_admin_permission("admin.maintenance", "admin.system"))],
)
async def cache_flush(request: Request) -> CacheOperationOut:
    """Flush the entire Redis cache."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail={"detail": "Redis is not available.", "code": "REDIS_UNAVAILABLE"})

    try:
        await redis.flushdb()
        logger.warning("Redis cache flushed by admin")
        return CacheOperationOut(success=True, message="Cache flushed.")
    except (RedisError, ResponseError) as exc:
        logger.warning("cache_flush failed (recoverable): %s", exc)
        return CacheOperationOut(success=False, message=f"Cache flush unavailable: {exc}")


@router.post(
    "/cache/flush-pattern",
    response_model=CacheOperationOut,
    dependencies=[Depends(require_admin_permission("admin.maintenance", "admin.system"))],
)
async def cache_flush_pattern(
    pattern: str = "*",
    request: Request = None,
) -> CacheOperationOut:
    if request is None:
        raise HTTPException(
            status_code=503, detail={"detail": "Request object not available.", "code": "SERVICE_UNAVAILABLE"}
        )
    """Flush Redis keys matching a pattern."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail={"detail": "Redis is not available.", "code": "REDIS_UNAVAILABLE"})

    try:
        count = 0
        async for key in redis.scan_iter(match=pattern, count=100):
            await redis.delete(key)
            count += 1
        logger.warning("Redis pattern flush: %d keys deleted (pattern=%s)", count, pattern)
        return CacheOperationOut(success=True, message=f"Flushed {count} keys matching '{pattern}'.")
    except (RedisError, ResponseError) as exc:
        logger.warning("cache_flush_pattern failed (recoverable): %s", exc)
        return CacheOperationOut(success=False, message=f"Cache pattern flush unavailable: {exc}")
