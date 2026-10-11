"""Outbound Port — ApiKey Repository.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.api_key import ApiKey
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result


@runtime_checkable
class ApiKeyRepo(Protocol):
    async def get_by_id(self, key_id: str) -> Result[ApiKey, AppError]: ...

    async def get_by_hash(self, key_hash: str) -> Result[ApiKey, AppError]: ...

    async def list_by_tenant(self, tenant_id: TenantId) -> Result[list[ApiKey], AppError]: ...

    async def save(self, key: ApiKey) -> Result[None, AppError]: ...

    async def delete(self, key_id: str) -> Result[None, AppError]: ...
