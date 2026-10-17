"""Shared environment variable helpers for bootstrap modules.

Extracted from bootstrap.py, bootstrap_core.py, bootstrap_auth.py,
bootstrap_features.py, and bootstrap_repos.py to eliminate duplication
(Stage 3.6).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, overload

if TYPE_CHECKING:
    from sqlalchemy.engine.url import URL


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


def _clean_postgres_query_params(parsed: URL) -> dict[str, Any]:
    """Remove query parameters unsupported by the installed asyncpg version.

    Neon and some providers add parameters like ``channel_binding`` which are
    not accepted by asyncpg's ``connect()`` in some versions. Also normalize
    SSL-related query params to forms supported by asyncpg.
    """

    # Get query dict
    query = dict(parsed.query) if parsed.query else {}

    # Remove unsupported params
    unsupported = [
        "channel_binding",
        "channelBinding",
        "channel-binding",
    ]
    for key in unsupported:
        query.pop(key, None)
        query.pop(key.lower(), None)
        query.pop(key.upper(), None)

    # Normalize sslmode if present
    if "sslmode" in query:
        sslmode = query.pop("sslmode")
        query.setdefault("ssl", sslmode)
    elif "ssl_mode" in query:
        sslmode = query.pop("ssl_mode")
        query.setdefault("ssl", sslmode)

    # Keep common asyncpg ssl params if present
    # ssl, sslcert, sslkey, sslrootcert, sslcrl, sslpassword are passed through
    return query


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
    other part of the URL untouched) and sanitizes query parameters that are
    unsupported by asyncpg (e.g., ``channel_binding``).
    """
    from sqlalchemy.engine.url import make_url

    parsed = make_url(url)
    backend, _, driver = parsed.drivername.partition("+")
    if backend in ("postgres", "postgresql"):
        if driver != async_driver:
            parsed = parsed.set(drivername=f"postgresql+{async_driver}")
        # Clean query params for PostgreSQL
        cleaned_query = _clean_postgres_query_params(parsed)
        parsed = parsed.set(query=cleaned_query)
    return parsed.render_as_string(hide_password=False)
