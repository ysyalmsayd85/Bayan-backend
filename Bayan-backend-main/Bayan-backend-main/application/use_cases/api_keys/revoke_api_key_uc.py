"""Use Case: Revoke an API key.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.api_key_repo import ApiKeyRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeApiKeyInput:
    key_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeApiKeyOutput:
    key_id: str
    was_revoked: bool


class RevokeApiKeyUseCase:
    def __init__(self, api_key_repo: ApiKeyRepo) -> None:
        self._api_key_repo = api_key_repo

    async def __call__(self, input_dto: RevokeApiKeyInput) -> Result[RevokeApiKeyOutput, AppError]:
        tenant_id = TenantContext.get()
        if tenant_id is None:
            return Err(AppError.INVALID_INPUT)

        key_res = await self._api_key_repo.get_by_id(input_dto.key_id)
        if isinstance(key_res, Err):
            return key_res

        key = key_res.unwrap()
        if key.tenant_id != tenant_id:
            return Err(AppError.FORBIDDEN)

        if not key.is_active:
            return Ok(RevokeApiKeyOutput(key_id=input_dto.key_id, was_revoked=False))

        revoked = key.revoke()
        save_res = await self._api_key_repo.save(revoked)
        if isinstance(save_res, Err):
            return save_res

        return Ok(RevokeApiKeyOutput(key_id=input_dto.key_id, was_revoked=True))
