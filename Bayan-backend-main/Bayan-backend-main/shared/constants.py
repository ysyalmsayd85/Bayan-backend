"""Shared constants used across the Bayan backend."""

from __future__ import annotations

from shared.ids import TenantId, mk_tenant_id

# Default tenant ID (all-zeros UUID) — used for anonymous/unauthenticated
# requests and as the system-level tenant for seed/bootstrap operations.
DEFAULT_TENANT_ID: TenantId = mk_tenant_id(
    "00000000000000000000000000000000",
)
