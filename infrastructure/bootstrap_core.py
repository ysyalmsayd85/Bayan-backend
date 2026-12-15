"""infrastructure/bootstrap_core.py.

Core infrastructure setup: database engine, cache, file storage.
Extracted from bootstrap.py to reduce the 1870-line monolith.

The orchestrator (bootstrap.py) owns Redis + HTTP session creation.
This module wires DB engine, cache adapter, and file storage.

Phase markers preserved from original bootstrap.py for traceability.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import aiohttp
from redis.asyncio import Redis

from application.ports.external.cache_port import CachePort
from application.ports.external.file_storage_port import FileStoragePort
from config.branding import APP_SLUG
from config.settings import get_settings
from infrastructure.adapters.local_storage_adapter import LocalStorageAdapter
from infrastructure.adapters.r2_storage_adapter import R2StorageAdapter
from infrastructure.adapters.redis_cache_adapter import RedisCacheAdapter
from infrastructure.database.engine import (
    assert_pool_budget,
    init_db_engine,
    warm_db_connections,
)
from infrastructure.env_helpers import optional_env as _optional_env
from infrastructure.env_helpers import to_async_dsn

logger = logging.getLogger(__name__)


@dataclass
class CoreResult:
    """Container for core infrastructure instances."""

    cache: CachePort
    file_storage: FileStoragePort


async def setup_core(
    redis_client: Redis,
    http_session: aiohttp.ClientSession,
) -> CoreResult:
    """Wire core infrastructure adapters using pre-created I/O resources.

    Parameters
    ----------
    redis_client:
        Shared Redis client created by the orchestrator.
    http_session:
        Shared aiohttp session created by the orchestrator.

    Returns
    -------
    CoreResult
        Cache and file storage adapters.

    """
    logger.info("[Bootstrap] Wiring core infrastructure adapters …")

    # ── Cache Adapter ────────────────────────────────────────────────────
    cache = RedisCacheAdapter(redis_client=redis_client, key_prefix=APP_SLUG)

    # Wire the distributed cache into the @enforce_quota decorator
    from application.use_cases.decorators import set_cache_port as _set_cache_port
    from application.use_cases.decorators import set_tenant_cache_ttl as _set_tenant_cache_ttl

    _set_cache_port(cache)
    _set_tenant_cache_ttl(60)

    # ── Object storage backend selection ──────────────────────────────────
    settings = get_settings()
    file_storage: FileStoragePort
    if settings.STORAGE_BACKEND == "r2":
        file_storage = R2StorageAdapter.from_settings(settings)
        logger.info(
            "[Bootstrap] Object storage: Cloudflare R2 (bucket=%s).",
            settings.R2_BUCKET,
        )
    else:
        storage_path = _optional_env("STORAGE_PATH", "./data/storage")
        file_storage = LocalStorageAdapter(base_path=storage_path)
        logger.info("[Bootstrap] Object storage: local filesystem (%s).", storage_path)

    # ── Database Engine ───────────────────────────────────────────────────
    logger.info("[Bootstrap] Initialising database engine …")

    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("Required environment variable DATABASE_URL is not set")
    async_dsn = to_async_dsn(db_url)

    read_url_raw = os.environ.get("DATABASE_READ_URL", "")
    read_dsn = to_async_dsn(read_url_raw) if read_url_raw else None

        try:
        init_db_engine(async_dsn, echo=False, read_url=read_dsn)

        assert_pool_budget(
            pool_size=5,
            max_overflow=5,
            workers=int(os.environ.get("API_WORKERS", "1")),
        )

        await warm_db_connections()

        from infrastructure.database.engine import get_async_session_factory
        from infrastructure.database.seed_rbac import seed_rbac

        session_factory = get_async_session_factory()
        async with session_factory() as session:
            await seed_rbac(session)

    except BaseException:
        from infrastructure.database.engine import close_db_engine

        try:
            await close_db_engine()
        except Exception:
            logger.exception("[Bootstrap] Failed to rollback database initialization.")

        _set_cache_port(None)
        raise
    return CoreResult(cache=cache, file_storage=file_storage)
