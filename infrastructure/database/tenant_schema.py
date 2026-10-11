"""Tenant schema provisioning utility.

SAAS TRANSFORMATION — Phase 1, S1
──────────────────────────────────

Manages Postgres schema-per-tenant isolation.  Each tenant gets a dedicated
schema named ``tenant_{slug}`` which houses all their data tables, keeping
tenants fully isolated at the database level.

Usage::

    from infrastructure.database.tenant_schema import provision_tenant_schema

    async def create_tenant(conn, slug: str) -> None:
        await provision_tenant_schema(conn, slug)
"""

from __future__ import annotations

import logging
import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

TENANT_SCHEMA_TEMPLATE = "tenant_{slug}"

# SECURITY: Pattern to validate tenant slugs and prevent SQL injection
# Only allows lowercase alphanumeric, hyphens, and underscores (1-64 chars)
TENANT_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

logger = logging.getLogger(__name__)


def validate_tenant_slug(slug: str) -> str:
    """Validate tenant slug to prevent SQL injection.

    Parameters
    ----------
    slug:
        The tenant slug to validate.

    Returns
    -------
    str
        The validated slug (unchanged).

    Raises
    ------
    ValueError
        If the slug contains invalid characters or is malformed.

    """
    if not TENANT_SLUG_PATTERN.match(slug):
        raise ValueError(
            f"Invalid tenant slug: {slug!r}. Must be 1-64 characters, lowercase alphanumeric, hyphens, or underscores."
        )
    return slug


async def provision_tenant_schema(conn: AsyncConnection, tenant_slug: str) -> None:
    """Create a Postgres schema for the given *tenant_slug*.

    The schema is named ``tenant_{slug}``.  If the schema already exists
    the operation is a no-op (``IF NOT EXISTS``).

    Parameters
    ----------
    conn:
        An active async SQLAlchemy connection.
    tenant_slug:
        URL-safe slug identifying the tenant (e.g. ``"acme-corp"``).

    Raises
    ------
    ValueError
        If the tenant slug is invalid (contains special characters).
    RuntimeError
        If schema creation fails for reasons other than pre-existence.

    """
    # SECURITY: Validate slug before using in SQL to prevent injection
    validate_tenant_slug(tenant_slug)

    schema_name = TENANT_SCHEMA_TEMPLATE.format(slug=tenant_slug)
    logger.info("[TenantSchema] Provisioning schema %r", schema_name)

    try:
        await conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))
        logger.info("[TenantSchema] Schema %r provisioned successfully", schema_name)
    except Exception as exc:
        logger.error(
            "[TenantSchema] Failed to provision schema %r: %s",
            schema_name,
            exc,
            exc_info=True,
        )
        raise RuntimeError(f"Failed to provision tenant schema: {exc}") from exc


async def drop_tenant_schema(conn: AsyncConnection, tenant_slug: str) -> None:
    """Drop a tenant schema (CASCADE).

    .. warning::
       This irreversibly deletes ALL data for the tenant.

    Parameters
    ----------
    conn:
        An active async SQLAlchemy connection.
    tenant_slug:
        URL-safe slug identifying the tenant.

    Raises
    ------
    ValueError
        If the tenant slug is invalid.
    RuntimeError
        If schema drop fails.

    """
    # SECURITY: Validate slug before using in SQL to prevent injection
    validate_tenant_slug(tenant_slug)

    schema_name = TENANT_SCHEMA_TEMPLATE.format(slug=tenant_slug)
    logger.warning("[TenantSchema] Dropping schema %r (CASCADE)", schema_name)

    try:
        await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        logger.info("[TenantSchema] Schema %r dropped", schema_name)
    except Exception as exc:
        logger.error(
            "[TenantSchema] Failed to drop schema %r: %s",
            schema_name,
            exc,
            exc_info=True,
        )
        raise RuntimeError(f"Failed to drop tenant schema: {exc}") from exc


def tenant_schema_name(tenant_slug: str) -> str:
    """Return the Postgres schema name for a given *tenant_slug*.

    Example::

        >>> tenant_schema_name("acme-corp")
        'tenant_acme-corp'
    """
    return TENANT_SCHEMA_TEMPLATE.format(slug=tenant_slug)


async def set_search_path(conn: AsyncConnection, schema_name: str | None) -> None:
    """Set the Postgres ``search_path`` on *conn*.

    When *schema_name* is provided the path becomes ``{schema_name}, public``;
    otherwise it resets to the default (``public``).

    Call this at the beginning of each request that has a tenant context so
    that all subsequent queries resolve against the tenant-scoped schema.

    Parameters
    ----------
    conn:
        An active async SQLAlchemy connection.
    schema_name:
        The schema name to set in the search path, or None for default.

    Raises
    ------
    ValueError
        If the schema name is invalid.

    """
    if schema_name is not None:
        # SECURITY: Validate schema name before using in SQL
        # Schema name should be in format "tenant_{slug}"
        if schema_name.startswith("tenant_"):
            tenant_slug = schema_name[7:]  # Remove "tenant_" prefix
            validate_tenant_slug(tenant_slug)
        else:
            # For non-tenant schemas, validate against SQL injection
            if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", schema_name):
                raise ValueError(f"Invalid schema name: {schema_name!r}")

    path = f'"{schema_name}", public' if schema_name else "public"
    await conn.execute(text(f"SET search_path TO {path}"))
