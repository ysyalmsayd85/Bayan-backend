"""Test fixtures — integration test DB and repo instances (SQLAlchemy)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

# Hermetic test env: ignore the developer's local .env both for pydantic
# (BAYAN_ENV_FILE="" → env_file=None in config/settings.py +
# config/auth_settings.py) and for os.environ (skip load_dotenv below).
# CI parity: tests then see only explicit env + the setdefaults that follow.
# Dev/prod servers leave BAYAN_ENV_FILE unset and keep reading ".env".
os.environ.setdefault("BAYAN_ENV_FILE", "")

# Load .env into os.environ so that _require_env() in bootstrap.py picks it up.
# Skipped when BAYAN_ENV_FILE is empty (pytest default) to keep default-
# assumption tests hermetic; set BAYAN_ENV_FILE=.env explicitly to opt back in.
_env_path = Path(__file__).resolve().parent.parent / ".env"
if os.getenv("BAYAN_ENV_FILE") and _env_path.exists():
    try:
        from dotenv import load_dotenv

        load_dotenv(_env_path, override=False)
    except ImportError:
        pass

# Set defaults for required env vars so tests can run without a .env file
os.environ.setdefault("BOT_TOKEN", "test-bot-token-123456")
os.environ.setdefault("ADMIN_ID", "12345")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test")
os.environ.setdefault("GROQ_API_KEY", "test-groq-key")
os.environ.setdefault("AUDIT_HMAC_KEY", "test-audit-hmac-key-32-chars-minimum!!")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-1234567890")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-32-chars-minimum!!")
import contextlib
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio

# Clear Pydantic settings cache so env vars set after conftest load are picked up
from config.settings import get_settings

get_settings.cache_clear()

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo
from infrastructure.adapters.sqlalchemy_category_repo import SqlalchemyCategoryRepo
from infrastructure.database.engine import close_db_engine, get_async_session_factory, init_db_engine
from infrastructure.database.models import Base
from shared.ids import mk_tenant_id

logger = logging.getLogger(__name__)

TEST_DSN = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test",
)

# Default tenant ID for tests that don't otherwise specify one.
DEFAULT_TEST_TENANT = mk_tenant_id("00000000-0000-0000-0000-000000000001")

_BASE_DIR = Path(__file__).resolve().parent.parent
_SEED_PATH = _BASE_DIR / "database" / "seeds" / "initial_data.sql"


def _split_sql_statements(sql: str) -> list[str]:
    """Split SQL text into individual statements, respecting string literals and dollar-quoting."""
    statements = []
    current = []
    i = 0
    while i < len(sql):
        c = sql[i]
        # Line comment
        if c == "-" and i + 1 < len(sql) and sql[i + 1] == "-":
            end = sql.find("\n", i)
            if end == -1:
                end = len(sql)
            i = end
            continue
        # Single-quoted string
        if c == "'":
            current.append(c)
            i += 1
            while i < len(sql):
                current.append(sql[i])
                if sql[i] == "'":
                    if i + 1 < len(sql) and sql[i + 1] == "'":
                        i += 1
                        current.append(sql[i])
                    else:
                        break
                i += 1
            i += 1
            continue
        # Dollar-quoted string (e.g. $$...$$ or $func$...$func$)
        if c == "$":
            end = sql.find("$", i + 1)
            if end != -1:
                tag = sql[i : end + 1]
                close = sql.find(tag, end + 1)
                if close != -1:
                    current.append(sql[i : close + len(tag)])
                    i = close + len(tag)
                    continue
        if c == ";":
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
            i += 1
            continue
        current.append(c)
        i += 1
    stmt = "".join(current).strip()
    if stmt:
        statements.append(stmt)
    return statements


def _ensure_all_orm_tables(sync_dsn: str) -> None:
    """Create any ORM-model tables (e.g. tenants, user_accounts) that the
    migration chain does not cover, using a sync engine.  Alembic runs first
    (see ``db_setup``); this is a safety net for ORM-only tables."""
    import infrastructure.database.api_key_models
    import infrastructure.database.auth_models
    import infrastructure.database.book_models
    import infrastructure.database.chat_models
    import infrastructure.database.compliance_models
    import infrastructure.database.gamification_models
    import infrastructure.database.ingestion_models
    import infrastructure.database.notification_models
    import infrastructure.database.orm_models
    import infrastructure.database.reader_models
    import infrastructure.database.review_models
    import infrastructure.database.tenant_models

    sync_engine = create_engine(sync_dsn.replace("+asyncpg", ""))
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()


async def _run_migrations(database_url: str) -> bool:
    """Run ``alembic upgrade head`` against *database_url* (async DSN).

    Returns True on success, False on failure.  This is the sole schema
    source for test databases — every table, index and FTS object comes from
    the Alembic migration chain (0033 unification + 0036/0041 FTS).

    ``alembic.command.upgrade`` drives ``migrations/env.py`` and needs a
    dedicated event loop (env.py shells out to ``asyncio.run``), so it runs
    in a worker thread.
    """
    previous_db_url = os.environ.get("DATABASE_URL")
    if previous_db_url is not None:
        os.environ["DATABASE_URL"] = database_url
    try:
        import asyncio

        from alembic import command
        from alembic.config import Config as AlembicConfig

        alembic_cfg = AlembicConfig(str(_BASE_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", database_url)

        def _upgrade() -> None:
            command.upgrade(alembic_cfg, "head")

        await asyncio.to_thread(_upgrade)
        return True
    except Exception as exc:
        logger.warning("alembic upgrade head failed for test DB: %s", exc)
        return False
    finally:
        if previous_db_url is not None:
            os.environ["DATABASE_URL"] = previous_db_url


async def _seed_categories(session_factory: async_sessionmaker) -> None:
    """Load the 48-category seed data (idempotent; no-op if file missing)."""
    if not _SEED_PATH.exists():
        logger.warning("Seed file %s not found — skipping category seed.", _SEED_PATH)
        return
    async with session_factory() as session:
        raw = _SEED_PATH.read_text(encoding="utf-8")
        for statement in _split_sql_statements(raw):
            with contextlib.suppress(Exception):
                await session.execute(text(statement))
        await session.commit()


async def _try_init() -> bool:
    """Attempt DB connection; return True if available."""
    try:
        init_db_engine(TEST_DSN, echo=False)
        factory = get_async_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("Database unavailable — skipping integration tests: %s", exc)
        return False


@pytest_asyncio.fixture
async def session_factory() -> AsyncGenerator[async_sessionmaker | None, None]:
    """Function-scoped SQLAlchemy session factory for integration tests."""
    available = await _try_init()
    if not available:
        yield None
        return
    yield get_async_session_factory()
    await close_db_engine()


@pytest.fixture(autouse=True)
def clear_categories() -> None:
    """Truncate books + categories (and FK dependents) before each test.

    Previously named ``clear_books`` but it only truncated ``categories``
    (books were removed only transitively via the ``books.category_id``
    foreign key).  Now both are truncated explicitly so book data is truly
    isolated per test.

    Uses a synchronous psycopg2 connection to avoid event-loop conflicts
    with module-scoped async fixtures.
    """
    sync_dsn = TEST_DSN.replace("+asyncpg", "")
    try:
        import psycopg2

        conn = psycopg2.connect(sync_dsn)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("TRUNCATE books, categories RESTART IDENTITY CASCADE")
        conn.close()
    except Exception as exc:
        logger.warning("clear_categories sync failed: %s", exc)


async def _seed_default_tenant(session_factory: async_sessionmaker) -> None:
    """Ensure the default tenant row exists (idempotent)."""
    async with session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO tenants (id, name, slug, tier, status, settings) "
                "VALUES ('00000000000000000000000000000000', 'Default', '_default', "
                "'enterprise', 'active', '{}') ON CONFLICT (id) DO NOTHING"
            )
        )
        await session.commit()


@pytest_asyncio.fixture(autouse=True)
async def db_setup(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    """Apply migrations + seed (no-op if no DB).

    ``alembic upgrade head`` is the sole schema source — every table, index and
    FTS object comes from the migration chain.  ORM ``create_all`` runs as a
    safety net for ORM-only tables (e.g. tenants, user_accounts).
    """
    if session_factory is not None:
        try:
            migrations_ok = await _run_migrations(TEST_DSN)
            if not migrations_ok:
                logger.warning("alembic unavailable — ORM create_all covers the test schema")
            _ensure_all_orm_tables(TEST_DSN)
            await _seed_categories(session_factory)
            await _seed_default_tenant(session_factory)
        except RuntimeError as exc:
            if "different loop" in str(exc):
                logger.warning("db_setup skipped — event loop mismatch (e2e test)")
            else:
                raise
    yield


@pytest_asyncio.fixture
async def book_repo(session_factory: async_sessionmaker) -> SqlalchemyBookRepo:
    """Build a SqlalchemyBookRepo from the shared session factory."""
    return SqlalchemyBookRepo(session_factory)


@pytest_asyncio.fixture
async def category_repo(session_factory: async_sessionmaker) -> SqlalchemyCategoryRepo:
    """Build a SqlalchemyCategoryRepo from the shared session factory."""
    return SqlalchemyCategoryRepo(session_factory)
