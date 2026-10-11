"""Use Case: Verify the merge code and complete identity merging.

BAYAN AUTH MIGRATION — Phase 7, Batch 7.C
──────────────────────────────────────────
Validates the verification code from a pending merge request and
links the target identity to the source user.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.identity_repo import IdentityRepo
from domain.entities.user_identity import UserIdentity
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_identity_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class VerifyAndMergeInput:
    """Parameters for completing an identity merge.

    source_user_id:
        The authenticated user who initiated the merge.
    target_provider:
        Provider of the identity to merge.
    target_provider_identity:
        The provider-specific ID to claim.
    code:
        The verification code sent to the target email.
    """

    source_user_id: UserId
    target_provider: str
    target_provider_identity: str
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class VerifyAndMergeOutput:
    """Successful merge.

    identity:
        The newly created UserIdentity entity.
    """

    identity: UserIdentity


class VerifyAndMergeUseCase:
    """Complete the identity merge after code verification.

    Flow
    ----
    1. Look up the pending merge request in Redis.
    2. Verify the code matches.
    3. Check the target identity is still available.
    4. Create the identity link.
    5. Delete the consumed merge request.
    """

    def __init__(
        self,
        token_store: TokenStorePort,
        identity_repo: IdentityRepo,
    ) -> None:
        self._token_store = token_store
        self._identity_repo = identity_repo

    async def __call__(
        self,
        input_dto: VerifyAndMergeInput,
    ) -> Result[VerifyAndMergeOutput, AppError]:
        key = f"merge:{input_dto.source_user_id}:{input_dto.target_provider}:{input_dto.target_provider_identity}"

        raw = await self._token_store.get(key)
        if raw is None:
            return Err(AppError.TOKEN_EXPIRED)

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return Err(AppError.TOKEN_INVALID)

        stored_code = payload.get("code", "")
        if stored_code != input_dto.code:
            logger.warning(
                "[IdentityMerge] Code mismatch for user %s",
                input_dto.source_user_id,
            )
            return Err(AppError.TOKEN_INVALID)

        existing = await self._identity_repo.get_by_provider(
            input_dto.target_provider,
            input_dto.target_provider_identity,
        )
        match existing:
            case Ok(identity):
                if identity.user_id == input_dto.source_user_id:
                    await self._token_store.delete(key)
                    return Ok(VerifyAndMergeOutput(identity=identity))
                return Err(AppError.IDENTITY_CONFLICT)
            case Err(err) if err is AppError.NOT_FOUND:
                pass
            case Err(err):
                return Err(err)

        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        identity = UserIdentity(
            id=mk_identity_id(),
            user_id=input_dto.source_user_id,
            provider=input_dto.target_provider,
            provider_identity=input_dto.target_provider_identity,
            tenant_id=tenant_id,
        )

        save_result = await self._identity_repo.save(identity)
        if save_result.is_err():
            return Err(save_result.error)

        await self._token_store.delete(key)

        return Ok(VerifyAndMergeOutput(identity=identity))
