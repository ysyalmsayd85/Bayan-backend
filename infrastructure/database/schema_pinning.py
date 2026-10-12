"""Schema-pinning helpers shared by migrations and the DB engine.

Managed Postgres behind a transaction-mode pooler (e.g. Neon's pooled
endpoint, which fronts PgBouncer) does not guarantee that the session
``search_path`` from the startup packet persists across transactions.  When it
is lost, an unqualified statement is created in no schema and Postgres raises::

    asyncpg.exceptions.InvalidSchemaNameError:
        no schema has been selected to create in

The helpers here resolve the intended schema and build a safe ``SET
search_path`` statement so callers can re-assert it on the connection just
before the statements that depend on it.
"""

from __future__ import annotations

import os
import re

# Plain, quote-free identifiers only: the value is interpolated into a raw
# ``SET search_path`` statement (double-quoted), so this rejects anything that
# could break out of the quoting.  Hyphens allow tenant-style names such as
# ``tenant_acme-corp``.
SCHEMA_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,62}$")

DEFAULT_SCHEMA = "public"


def resolve_default_schema() -> str:
    """Return the schema to use when no tenant is explicitly scoped.

    Reads ``TENANT_DEFAULT_SCHEMA`` (the same setting the application uses),
    falling back to ``public`` — the legacy schema where the physical tables
    live.
    """
    return os.environ.get("TENANT_DEFAULT_SCHEMA") or DEFAULT_SCHEMA


def resolve_migration_schema() -> str:
    """Return the schema migrations create objects in.

    Precedence: ``BAYAN_MIGRATION_SCHEMA`` → ``TENANT_DEFAULT_SCHEMA`` →
    ``public``.
    """
    return os.environ.get("BAYAN_MIGRATION_SCHEMA") or resolve_default_schema()


def quote_schema_identifier(schema: str) -> str:
    """Return *schema* as a validated, double-quoted SQL identifier.

    Raises
    ------
    ValueError
        If *schema* is not a plain identifier that is safe to interpolate.
    """
    if not SCHEMA_IDENTIFIER_RE.match(schema):
        raise ValueError(f"Invalid schema {schema!r}; expected an identifier matching [A-Za-z_][A-Za-z0-9_-]{{0,62}}.")
    return f'"{schema}"'


def set_search_path_sql(schema: str) -> str:
    """Return the ``SET search_path`` statement that pins *schema*."""
    return f"SET search_path TO {quote_schema_identifier(schema)}"
