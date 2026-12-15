"""infrastructure/database/engine.py — Single SQLAlchemy async engine.

SAAS TRANSFORMATION — Phase 1, S2, S8
─────────────────────────────────────
Unified async engine used by ALL repository adapters.  Replaces the
previous dual-pool architecture (asyncpg pool for legacy repos +
separate auth-domain engine).  Pool sizing accounts for multiple
Uvicorn workers: total steady = workers × pool_size.

S2: Provides ``set_tenant_schema`` — a session-factory wrapper that
sets the Postgres ``search_path`` so schema-per-tenant isolation is
transparent to repository code.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from shared.errors import TenantNotAllowedError
from shared.tenant_context import TenantContext
from shared.tracing import get_tracer

_DB_TRACER = get_tracer("bayan.database")

logger = logging.getLogger(__name__)

_engine = None
_read_engine = None
_async_session_factory = None
_read_session_factory = None

# Multi-worker pool sizing (4 workers × 5 steady = 20 total steady).
# Max burst per worker: pool_size + max_overflow = 15.
# Total possible connections: 4 × 15 = 60.


# M-10: pool sizing is config-driven via DB_POOL_MIN / DB_POOL_MAX so
# operators can tune steady-state per worker without a code edit. Falls
# back to 5/5 when settings are unavailable (e.g. early import).
def _read_pool_config() -> tuple[int, int]:
    try:
        from config.settings import get_settings

        settings = get_settings()
        pool_size = int(settings.DB_POOL_MIN or 5)
        max_overflow = int(settings.DB_POOL_MAX or 5)
        return pool_size, max_overflow
    except Exception:  # pragma: no cover — settings may be unavailable at import
        return 5, 5


_POOL_SIZE, _MAX_OVERFLOW = _read_pool_config()
# M-11: bound how long a request can wait for a free connection before failing
# fast with 503 instead of hanging indefinitely.
_POOL_TIMEOUT = 30


def init_db_engine(database_url: str, *, echo: bool = False, read_url: str | None = None) -> None:
    """Create the async SQLAlchemy engines and session factories.

    Must be called once at application startup (from bootstrap.py).

    Parameters
    ----------
    database_url:
        Primary (write) database DSN.
    echo:
        When *True*, log all SQL statements.
    read_url:
        Optional read-replica DSN.  When provided, a separate engine is
        created for read-only queries.  Falls back to the primary engine
        when *None*.
    """
    global _engine, _async_session_factory, _read_engine, _read_session_factory

    if _engine is not None:
        logger.warning("[DB Engine] init_db_engine called more than once — skipping.")
        return
    logger.info(
        "[DB Engine] Creating new engine for %s ...",
        database_url.split("@")[-1] if "@" in database_url else database_url,
    )

    from infrastructure.env_helpers import to_async_dsn

    sanitized_url = to_async_dsn(database_url)
    _engine = create_async_engine(
        sanitized_url,
        echo=echo,
        pool_size=_POOL_SIZE,
        max_overflow=_MAX_OVERFLOW,
        pool_timeout=_POOL_TIMEOUT,
        pool_pre_ping=True,
        pool_recycle=3600,
    )
    _instrument_db_engine(_engine)
    _attach_default_search_path(_engine)

    _async_session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    # Read replica engine (optional)
    if read_url:
        logger.info(
            "[DB Engine] Creating read-replica engine for %s ...",
            read_url.split("@")[-1] if "@" in read_url else read_url,
        )
        from infrastructure.env_helpers import to_async_dsn

        sanitized_read_url = to_async_dsn(read_url)
        _read_engine = create_async_engine(
            sanitized_read_url,
            echo=echo,
            pool_size=_POOL_SIZE * 2,
            max_overflow=_MAX_OVERFLOW * 2,
            pool_timeout=_POOL_TIMEOUT,
            pool_pre_ping=True,
            pool_recycle=3600,
        )
        _instrument_db_engine(_read_engine)
        _attach_default_search_path(_read_engine)
        _read_session_factory = async_sessionmaker(
            bind=_read_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    else:
        _read_engine = _engine
        _read_session_factory = _async_session_factory

    logger.info(
        "[DB Engine] Async SQLAlchemy engine created (pool_size=%d, max_overflow=%d).",
        _POOL_SIZE,
        _MAX_OVERFLOW,
    )


async def warm_db_connections() -> None:
    """Pre-warm all pool_size connections by running a trivial query.

    Without this, the first `pool_size` sessions each pay a ~50ms asyncpg
    TCP-connection cost on first use.  Warming them at startup eliminates
    this cold-start penalty for the initial burst of requests.
    """
    factory = get_async_session_factory()
    tasks = []
    for _ in range(_POOL_SIZE):

        async def _warm() -> None:
            try:
                async with factory() as session:
                    await session.execute(text("SELECT 1"))
            except (OperationalError, ConnectionError, TimeoutError) as exc:
                logger.warning("[DB Engine] Connection warm-up failed (non-fatal): %s", exc)

        tasks.append(_warm())
    await asyncio.gather(*tasks)
    logger.info(
        "[DB Engine] Pre-warmed %d connections (pool_size=%d).",
        _POOL_SIZE,
        _POOL_SIZE,
    )


async def log_pool_status() -> None:
    """Log connection pool utilization metrics.

    Intended to be called periodically (e.g., every 60 seconds) by a
    background task.  Exposes pool stats for monitoring and alerting.
    """
    if _engine is None:
        return
    pool = _engine.pool
    checked_in = pool.checkedin()  # type: ignore[attr-defined]
    checked_out = pool.checkedout()  # type: ignore[attr-defined]
    overflow = pool.overflow()  # type: ignore[attr-defined]
    total = pool.size()  # type: ignore[attr-defined]
    utilization = (checked_out / (total + pool._max_overflow)) * 100 if (total + pool._max_overflow) > 0 else 0  # type: ignore[attr-defined]

    log_fn = logger.warning if utilization > 80 else logger.info
    log_fn(
        "[DB Pool] checked_in=%d checked_out=%d overflow=%d size=%d utilization=%.1f%%",
        checked_in,
        checked_out,
        overflow,
        total,
        utilization,
    )

    if _read_engine is not None and _read_engine is not _engine:
        rpool = _read_engine.pool
        r_checked_in = rpool.checkedin()  # type: ignore[attr-defined]
        r_checked_out = rpool.checkedout()  # type: ignore[attr-defined]
        r_overflow = rpool.overflow()  # type: ignore[attr-defined]
        r_total = rpool.size()  # type: ignore[attr-defined]
        r_util = (r_checked_out / (r_total + rpool._max_overflow)) * 100 if (r_total + rpool._max_overflow) > 0 else 0  # type: ignore[attr-defined]
        logger.info(
            "[DB Pool Read] checked_in=%d checked_out=%d overflow=%d size=%d utilization=%.1f%%",
            r_checked_in,
            r_checked_out,
            r_overflow,
            r_total,
            r_util,
        )


def get_pool_stats() -> dict:
    """Return pool stats as a dict for the admin health endpoint."""
    if _engine is None:
        return {}
    pool = _engine.pool
    return {
        "checked_in": pool.checkedin(),  # type: ignore[attr-defined]
        "checked_out": pool.checkedout(),  # type: ignore[attr-defined]
        "overflow": pool.overflow(),  # type: ignore[attr-defined]
        "size": pool.size(),  # type: ignore[attr-defined]
        "max_overflow": pool._max_overflow,  # type: ignore[attr-defined]
    }


async def close_db_engine() -> None:
    """Dispose write/read engines exactly once and reset all globals."""
    global _engine, _async_session_factory
    global _read_engine, _read_session_factory

    write_engine = _engine
    read_engine = _read_engine

    # Reset references regardless of disposal outcome.
    _engine = None
    _async_session_factory = None
    _read_engine = None
    _read_session_factory = None

    engines = []
    if write_engine is not None:
        engines.append(("write", write_engine))

    if read_engine is not None and read_engine is not write_engine:
        engines.append(("read", read_engine))

    errors: list[Exception] = []

    for label, engine in engines:
        try:
            await engine.dispose()
            logger.info("[DB Engine] %s engine disposed.", label.capitalize())
        except Exception as exc:
            errors.append(exc)
            logger.exception("[DB Engine] Failed to dispose %s engine.", label)

    if errors:
        raise RuntimeError(
            f"Failed to dispose {len(errors)} database engine(s)."
        ) from errors[0]


def get_async_engine():
    """Return the process-wide async engine.

    Raises
    ------
    RuntimeError
        If ``init_db_engine()`` has not been called yet.
    """
    if _engine is None:
        raise RuntimeError("Database engine not initialised. Call init_db_engine(dsn) first.")
    return _engine


# SECURITY: Allowlist of known tenant schemas to prevent SQL injection
# in get_tenant_session().  All schemas must be present here before they can be
# used as a tenant scope.
#
# P1-4: the allowlist is **config-driven** (TENANT_SCHEMA_ALLOWLIST) instead of
# a hardcoded constant, so a new tenant schema can be admitted via config/env
# without a code edit.  The runtime set starts from config and is extended at
# runtime by register_tenant_schema() during tenant provisioning.
_runtime_tenant_schemas: set[str] = set()


def tenant_schema_allowlist() -> frozenset[str]:
    """Return the effective tenant schema allowlist (config + runtime-added).

    The base set comes from ``TENANT_SCHEMA_ALLOWLIST``; any schemas added at
    runtime via :func:`register_tenant_schema` (tenant provisioning) are merged
    in.  Read lazily so it always reflects the current config.
    """
    try:
        from config.settings import get_settings

        base = frozenset(get_settings().TENANT_SCHEMA_ALLOWLIST)
    except Exception:  # pragma: no cover - settings unavailable at import time
        base = frozenset({"public", "tenant_default"})
    return base | frozenset(_runtime_tenant_schemas)


def tenant_schema_prefix() -> str:
    """Return the tenant-schema name prefix (config-driven)."""
    try:
        from config.settings import get_settings

        return get_settings().TENANT_SCHEMA_PREFIX
    except Exception:  # pragma: no cover
        return "tenant_"


def default_tenant_schema() -> str:
    """Return the schema used when no tenant is explicitly scoped."""
    try:
        from config.settings import get_settings

        return get_settings().TENANT_DEFAULT_SCHEMA
    except Exception:  # pragma: no cover
        return "public"


def _validate_schema_name(schema_name: str) -> None:
    """Validate *schema_name* against the config-driven allowlist.

    Raises
    ------
    TenantNotAllowedError
        When *schema_name* is not in the allowlist (default-deny / fail-closed).
    """
    if schema_name not in tenant_schema_allowlist():
        raise TenantNotAllowedError(
            f"Unknown tenant schema: {schema_name!r}.",
            schema_name=schema_name,
            allowed=sorted(tenant_schema_allowlist()),
        )


def register_tenant_schema(schema_name: str) -> None:
    """Register a new tenant schema at runtime after creation.

    Must be called by the tenant provisioning flow after ``CREATE SCHEMA``.
    The name is validated for SQL injection before being admitted.
    """
    from infrastructure.database.tenant_schema import validate_tenant_slug

    existing = set(tenant_schema_allowlist())
    if schema_name in existing:
        return
    # Admit public-style or tenant_{slug} schema names only.
    if schema_name == default_tenant_schema():
        _runtime_tenant_schemas.add(schema_name)
        return
    prefix = tenant_schema_prefix()
    if schema_name.startswith(prefix):
        validate_tenant_slug(schema_name[len(prefix) :])
        _runtime_tenant_schemas.add(schema_name)
        return
    raise ValueError(f"Invalid tenant schema: {schema_name!r}")


def resolve_tenant_schema(tenant_id: object | None) -> str | None:
    """Resolve the Postgres schema that should scope the current operation.

    P1-4 default-conservative policy:

    - ``None`` / default tenant → the configured default schema (``public``),
      i.e. the legacy logical-tenancy mode (``tenant_id`` column filtering).
    - Any other tenant → ``None`` (no explicit schema scope).  Callers that do
      opt into schema-per-tenant must set the schema via ``TenantContext`` and
      rely on :func:`assert_active_schema_allowed` (fail-closed) to reject
      unknown scopes.

    Parameters
    ----------
    tenant_id:
        The currently active tenant.  Used only to detect the default tenant.

    Returns
    -------
    str | None
        The schema name to scope to, or ``None`` to leave the active schema
        unchanged (logical tenancy).
    """
    from shared.constants import DEFAULT_TENANT_ID

    if tenant_id is None or str(tenant_id) == str(DEFAULT_TENANT_ID):
        return default_tenant_schema()
    return None


def assert_active_schema_allowed() -> None:
    """Fail-closed DB-level guard: raise if an active tenant schema is unknown.

    Call from an engine event (before_cursor_execute) so that even a raw
    SQLAlchemy session executes nothing while a non-allowlisted tenant schema
    is active.  When no tenant schema is active (legacy ``public`` logical
    tenancy) this is a no-op — preserving existing behaviour.
    """
    active_schema = TenantContext.get_schema_name()
    if active_schema is not None:
        _validate_schema_name(active_schema)


def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide async session factory for writes.

    Raises
    ------
    RuntimeError
        If ``init_db_engine()`` has not been called yet.
    """
    if _async_session_factory is None:
        raise RuntimeError("Database engine not initialised. Call init_db_engine(dsn) first.")
    return _async_session_factory


def get_read_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the async session factory for read-only queries.

    When no read replica is configured, this returns the primary session
    factory.  Raises ``RuntimeError`` if the engine has not been initialised.
    """
    if _read_session_factory is None:
        raise RuntimeError("Database engine not initialised. Call init_db_engine(dsn) first.")
    return _read_session_factory


def assert_pool_budget(
    pool_size: int = _POOL_SIZE,
    max_overflow: int = _MAX_OVERFLOW,
    workers: int = 4,
    max_connections: int = 100,
    headroom: int = 10,
) -> None:
    """Raise ``RuntimeError`` if the combined pool budget exceeds the DB ceiling.

    Each uvicorn worker creates its own connection pool, so the total
    steady-state connections = workers * (pool_size + max_overflow).
    The check ensures this stays safely under ``max_connections`` with
    the configured ``headroom``.

    Call once at boot after the engine is initialised.
    """
    total = workers * (pool_size + max_overflow)
    ceiling = max_connections - headroom
    if total > ceiling:
        raise RuntimeError(
            f"Connection pool budget exceeded: {total} requested "
            f"({workers} workers × {pool_size + max_overflow} per worker), "
            f"ceiling is {ceiling} (max_connections={max_connections}, "
            f"headroom={headroom}).  Reduce pool_size / max_overflow or "
            f"increase max_connections / lower API_WORKERS."
        )


async def get_tenant_session() -> AsyncSession:
    """Create a new session with the tenant-scoped ``search_path`` applied.

    Reads the schema name from ``TenantContext.get_schema_name()`` and sets
    ``SET search_path TO {schema}, public`` on the underlying connection so
    that all subsequent queries resolve against the tenant's isolated schema.

    Falls back to the default ``public`` schema when no tenant is active.

    SECURITY (C-002): The schema name is validated against an allowlist before
    being interpolated into SQL.  Unknown schema names raise ``ValueError``.

    Usage::

        async with get_tenant_session() as session:
            result = await session.execute(...)
    """
    factory = get_async_session_factory()
    session = factory()
    schema_name = TenantContext.get_schema_name()
    if schema_name is not None:
        _validate_schema_name(schema_name)
        await session.execute(text(f'SET search_path TO "{schema_name}", public'))
    return session


async def get_read_session() -> AsyncSession:
    """Create a read-only session using the read-replica engine.

    When no ``DATABASE_READ_URL`` is configured, this falls back to the
    primary engine.  Useful for read-heavy queries that can tolerate
    replication lag.
    """
    factory = get_read_session_factory()
    session = factory()
    schema_name = TenantContext.get_schema_name()
    if schema_name is not None:
        _validate_schema_name(schema_name)
        await session.execute(text(f'SET search_path TO "{schema_name}", public'))
    return session


def _attach_default_search_path(engine: object) -> None:
    """Pin the default schema at the start of every transaction.

    Managed Postgres behind a transaction-mode pooler (e.g. Neon's pooled
    endpoint via PgBouncer) does not guarantee that the session ``search_path``
    from the startup packet persists, so unqualified DDL/DML can fail with
    ``no schema has been selected to create in`` (or ``relation does not
    exist``).  Re-asserting the default schema on each transaction keeps the
    statement on the same backend as the queries that follow under transaction
    pooling.  Tenant sessions still override this afterwards via
    ``SET search_path TO "<tenant>", public``.
    """
    from infrastructure.database.schema_pinning import set_search_path_sql

    dialect = getattr(engine, "dialect", None)
    if dialect is not None and getattr(dialect, "name", "") != "postgresql":
        return

    try:
        statement = set_search_path_sql(default_tenant_schema())
    except ValueError as exc:
        logger.warning("[DB Engine] Refusing to pin default schema: %s", exc)
        return

    sync_engine = getattr(engine, "sync_engine", engine)

    @event.listens_for(sync_engine, "begin")
    def _pin_default_search_path(conn) -> None:
        conn.exec_driver_sql(statement)


def _instrument_db_engine(engine: object) -> None:
    """Attach OTel span creation around every SQL statement on *engine*.

    Uses SQLAlchemy's ``before_cursor_execute`` / ``after_cursor_execute``
    events to wrap each query in a child span tagged with the statement
    text and connection metadata.  Spans are automatically closed on
    success or error.
    """
    sync_engine = getattr(engine, "sync_engine", engine)

    @event.listens_for(sync_engine, "before_cursor_execute")
    def _before_execute(conn, cursor, statement, parameters, context, executemany):
        # P1-4 DB-level guard (fail-closed): refuse to execute any statement
        # while an active tenant schema is outside the config-driven allowlist.
        assert_active_schema_allowed()
        operation = context.operation if context and hasattr(context, "operation") else "query"
        stmt_str = (statement or "")[:2000]
        span = _DB_TRACER.start_span(
            f"db.{operation}",
            attributes={
                "db.system": "postgresql",
                "db.statement": stmt_str,
                "db.operation": operation,
            },
        )
        conn._otel_current_span = span

    @event.listens_for(sync_engine, "after_cursor_execute")
    def _after_execute(conn, cursor, statement, parameters, context, executemany):
        span = getattr(conn, "_otel_current_span", None)
        if span is not None:
            span.end()
            conn._otel_current_span = None

    @event.listens_for(sync_engine, "handle_error")
    def _handle_error(context):
        conn = getattr(context, "connection", None)
        if conn is None:
            return
        span = getattr(conn, "_otel_current_span", None)
        if span is not None:
            exc = getattr(context, "original_exception", None)
            if exc is not None:
                span.record_exception(exc)
            span.set_status(otel_error_status())
            span.end()
            conn._otel_current_span = None


def otel_error_status() -> object:
    try:
        from opentelemetry.trace.status import Status, StatusCode

        return Status(StatusCode.ERROR)
    except ImportError:
        return None
