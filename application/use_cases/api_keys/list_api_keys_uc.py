"""Use Case: List API keys for the current tenant.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.api_key_repo import ApiKeyRepo
from domain.entities.api_key import ApiKey
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ListApiKeysOutput:
    keys: list[ApiKey]


class ListApiKeysUseCase:
    def __init__(self, api_key_repo: ApiKeyRepo) -> None:
        self._api_key_repo = api_key_repo

    async def __call__(self) -> Result[ListApiKeysOutput, AppError]:
        tenant_id = TenantContext.get()
        if tenant_id is None:
            return Err(AppError.INVALID_INPUT)

        keys_res = await self._api_key_repo.list_by_tenant(tenant_id)
        if isinstance(keys_res, Err):
            return keys_res

        return Ok(ListApiKeysOutput(keys=keys_res.unwrap()))
