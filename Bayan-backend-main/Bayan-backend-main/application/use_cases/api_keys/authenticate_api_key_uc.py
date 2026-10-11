"""Use Case: Authenticate a request via API key.

SAAS TRANSFORMATION — Phase 3, S14

Verifies the provided API key against the stored SHA-256 hash,
checks that the key is active, and updates `last_used_at`.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from application.ports.repositories.api_key_repo import ApiKeyRepo
from domain.entities.api_key import ApiKey
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthenticateApiKeyOutput:
    key: ApiKey
    tenant_id: str


class AuthenticateApiKeyUseCase:
    def __init__(self, api_key_repo: ApiKeyRepo) -> None:
        self._api_key_repo = api_key_repo

    async def __call__(self, raw_key: str) -> Result[AuthenticateApiKeyOutput, AppError]:
        if not raw_key.startswith("bayan_sk_"):
            return Err(AppError.INVALID_INPUT)

        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        key_res = await self._api_key_repo.get_by_hash(key_hash)
        if isinstance(key_res, Err):
            return Err(AppError.UNAUTHENTICATED)

        key = key_res.unwrap()
        if not key.is_active:
            return Err(AppError.UNAUTHENTICATED)

        if key.expires_at is not None and key.expires_at < datetime.now(tz=UTC):
            return Err(AppError.UNAUTHENTICATED)

        marked = key.mark_used()
        await self._api_key_repo.save(marked)

        return Ok(AuthenticateApiKeyOutput(key=key, tenant_id=str(key.tenant_id)))
