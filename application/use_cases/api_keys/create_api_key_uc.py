"""Use Case: Create a new API key.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from application.ports.repositories.api_key_repo import ApiKeyRepo
from application.ports.repositories.tenant_repo import TenantRepo
from domain.entities.api_key import ApiKey
from domain.value_objects.api_key_scope import ApiKeyScope
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

_API_KEY_PREFIX = "bayan_sk"
_KEY_BYTE_LENGTH = 32


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateApiKeyInput:
    name: str
    scopes: list[ApiKeyScope]
    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateApiKeyOutput:
    key_id: str
    plaintext_key: str
    key_prefix: str
    name: str
    scopes: frozenset[ApiKeyScope]


class CreateApiKeyUseCase:
    def __init__(self, api_key_repo: ApiKeyRepo, tenant_repo: TenantRepo) -> None:
        self._api_key_repo = api_key_repo
        self._tenant_repo = tenant_repo

    async def __call__(self, input_dto: CreateApiKeyInput) -> Result[CreateApiKeyOutput, AppError]:
        tenant_id = TenantContext.get()
        if tenant_id is None:
            return Err(AppError.INVALID_INPUT)

        tenant_res = await self._tenant_repo.get_by_id(tenant_id)
        if isinstance(tenant_res, Err):
            return tenant_res

        key_id = uuid.uuid4().hex
        raw_key = f"{_API_KEY_PREFIX}_{secrets.token_urlsafe(_KEY_BYTE_LENGTH)}"
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        key_prefix = raw_key[:16] + "..."

        api_key = ApiKey(
            id=key_id,
            tenant_id=tenant_id,
            created_by=input_dto.user_id,
            name=input_dto.name,
            key_hash=key_hash,
            key_prefix=key_prefix,
            scopes=frozenset(input_dto.scopes),
            is_active=True,
            created_at=datetime.now(UTC),
            last_used_at=None,
            expires_at=None,
        )

        save_res = await self._api_key_repo.save(api_key)
        if isinstance(save_res, Err):
            return save_res

        output = CreateApiKeyOutput(
            key_id=key_id,
            plaintext_key=raw_key,
            key_prefix=key_prefix,
            name=input_dto.name,
            scopes=api_key.scopes,
        )
        return Ok(output)
