"""Alembic environment configuration — async SQLAlchemy.

BAYAN AUTH MIGRATION
────────────────────
All tables are managed by Alembic migrations under ``migrations/``.

Usage:
    alembic upgrade head    # apply pending migrations
    alembic downgrade -1    # rollback one revision
    alembic revision --autogenerate -m "description"
"""

from __future__ import annotations

import asyncio
import logging
import os
from functools import partial
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import infrastructure.database.api_key_models
import infrastructure.database.auth_models
import infrastructure.database.billing_models
import infrastructure.database.book_models
import infrastructure.database.chat_models
import infrastructure.database.compliance_models
import infrastructure.database.gamification_models
import infrastructure.database.ingestion_models
import infrastructure.database.notification_models
import infrastructure.database.orm_models
import infrastructure.database.push_models
import infrastructure.database.reader_models
import infrastructure.database.review_models
import infrastructure.database.tenant_models  # noqa: F401
from infrastructure.database.models import Base
from infrastructure.database.schema_pinning import resolve_migration_schema, set_search_path_sql
from infrastructure.env_helpers import to_async_dsn

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Allow DATABASE_URL env var to override alembic.ini sqlalchemy.url.
# Railway injects a driverless DSN (e.g. ``postgresql://...``); SQLAlchemy
# would resolve that to the sync psycopg2 dialect, which async_engine_from_config
# below rejects.  Normalise the DSN to the asyncpg dialect before use.
db_url = os.environ.get("DATABASE_URL")
if db_url:
    config.set_main_option("sqlalchemy.url", to_async_dsn(db_url))

target_metadata = Base.metadata

logger = logging.getLogger("alembic.env")


def _pin_search_path(connection: Connection, schema: str) -> None:
    """Force ``search_path`` to *schema* on the migration connection.

    Migrations previously relied on the *ambient* connection ``search_path``.
    On managed Postgres behind a transaction-mode pooler (e.g. Neon's pooled
    endpoint, PgBouncer) the session ``search_path`` is not guaranteed, so an
    unqualified ``CREATE TABLE alembic_version`` could fail with
    ``no schema has been selected to create in``.  The statement is executed
    inside the migration transaction so it and the DDL that follows run on the
    same backend even under transaction pooling.  Raises a clear error if the
    schema does not exist, instead of surfacing the opaque
    ``InvalidSchemaName``.
    """
    connection.exec_driver_sql(set_search_path_sql(schema))
    current_schema = connection.exec_driver_sql("SELECT current_schema()").scalar()
    active_path = connection.exec_driver_sql("SHOW search_path").scalar()
    logger.info(
        "Alembic migration schema=%r current_schema=%r search_path=%r",
        schema,
        current_schema,
        active_path,
    )
    if current_schema is None:
        raise RuntimeError(
            f"Postgres has no usable schema for search_path={schema!r} "
            f"(resolved to {active_path!r}). Create the schema first "
            "(e.g. CREATE SCHEMA IF NOT EXISTS) or point "
            "BAYAN_MIGRATION_SCHEMA/TENANT_DEFAULT_SCHEMA at an existing schema."
        )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema=resolve_migration_schema(),
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection, *, schema: str) -> None:
    """Run migrations on the given connection."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema=schema,
    )

    with context.begin_transaction():
        _pin_search_path(connection, schema)
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine and run migrations."""
    configuration = config.get_section(config.config_ini_section, {})
    assert configuration is not None

    schema = resolve_migration_schema()
    # Sanitize DSN to remove unsupported asyncpg params
    db_url_conf = configuration.get("sqlalchemy.url") if configuration else None
    if db_url_conf:
        configuration = dict(configuration)
        configuration["sqlalchemy.url"] = to_async_dsn(db_url_conf)
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(partial(do_run_migrations, schema=schema))

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' (async) mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
