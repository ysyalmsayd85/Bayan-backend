"""Shared environment variable helpers for bootstrap modules.

Extracted from bootstrap.py, bootstrap_core.py, bootstrap_auth.py,
bootstrap_features.py, and bootstrap_repos.py to eliminate duplication
(Stage 3.6).
"""

from __future__ import annotations

import os
from typing import overload


def require_env(name: str) -> str:
    """Return the value of *name* or raise RuntimeError if missing."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name} is not set")
    return value


@overload
def optional_env(name: str, default: None = None) -> str | None: ...


@overload
def optional_env(name: str, default: str) -> str: ...


def optional_env(name: str, default: str | None = None) -> str | None:
    """Return the value of *name* or *default* if missing or empty."""
    value = os.environ.get(name)
    if not value:
        return default
    return value


def to_async_dsn(url: str, *, async_driver: str = "asyncpg") -> str:
    """Return a SQLAlchemy DSN that uses an asyncio-compatible driver.

    SQLAlchemy's PostgreSQL dialect defaults to the *synchronous* ``psycopg2``
    driver whenever the DSN carries no explicit driver — e.g. the
    ``postgresql://...`` (or ``postgres://...``) strings that Railway injects
    as ``DATABASE_URL``.  Passing such a URL to ``create_async_engine()`` or
    ``async_engine_from_config()`` raises::

        InvalidRequestError: The asyncio extension requires an async driver
        to be used. The loaded 'psycopg2' is not async.

    This helper rewrites the dialect driver to ``asyncpg`` (leaving every
    other part of the URL untouched) so the DSN always matches the async
    engine API used throughout the codebase.  Non-PostgreSQL DSNs (e.g.
    ``sqlite+aiosqlite``) pass through unchanged.
    """
    from sqlalchemy.engine.url import make_url

    parsed = make_url(url)
    backend, _, driver = parsed.drivername.partition("+")
    if backend in ("postgres", "postgresql") and driver != async_driver:
        parsed = parsed.set(drivername=f"postgresql+{async_driver}")
    return parsed.render_as_string(hide_password=False)
