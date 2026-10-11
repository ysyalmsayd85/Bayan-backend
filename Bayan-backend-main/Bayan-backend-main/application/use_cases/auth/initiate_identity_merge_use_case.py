"""Use Case: Initiate an identity merge.

BAYAN AUTH MIGRATION — Phase 7, Batch 7.C
──────────────────────────────────────────
Starts the process of merging two identities by generating a
verification code and storing a pending merge request.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from application.ports.external.email_port import EmailPort
from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.identity_repo import IdentityRepo
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_MERGE_CODE_TTL_SECONDS: int = 600  # 10 minutes


@dataclass(frozen=True, slots=True, kw_only=True)
class InitiateIdentityMergeInput:
    """Parameters for initiating an identity merge.

    source_user_id:
        The currently authenticated user who wants to claim
        the target identity.
    target_provider:
        Provider of the identity to merge, e.g. ``"google"``.
    target_provider_identity:
        The provider-specific ID to claim.
    target_email:
        Email address to send the verification code to
        (required for email-based verification).
    """

    source_user_id: UserId
    target_provider: str
    target_provider_identity: str
    target_email: str


@dataclass(frozen=True, slots=True, kw_only=True)
class InitiateIdentityMergeOutput:
    """Successful merge initiation.

    message:
        A human-readable confirmation that the code was sent.
    """

    message: str


class InitiateIdentityMergeUseCase:
    """Start the identity merge process.

    Flow
    ----
    1. Check the target identity is not already linked to another user.
    2. Generate a verification code.
    3. Store the pending merge request in Redis.
    4. Send the verification code to the target email.
    """

    def __init__(
        self,
        token_store: TokenStorePort,
        identity_repo: IdentityRepo,
        user_repo: UserRepo,
        hasher: PasswordHasherPort,
        email_adapter: EmailPort,
    ) -> None:
        self._token_store = token_store
        self._identity_repo = identity_repo
        self._user_repo = user_repo
        self._hasher = hasher
        self._email_adapter = email_adapter

    async def __call__(
        self,
        input_dto: InitiateIdentityMergeInput,
    ) -> Result[InitiateIdentityMergeOutput, AppError]:
        existing = await self._identity_repo.get_by_provider(
            input_dto.target_provider,
            input_dto.target_provider_identity,
        )
        match existing:
            case Ok(identity):
                if identity.user_id == input_dto.source_user_id:
                    return Ok(
                        InitiateIdentityMergeOutput(
                            message="This identity is already linked to your account.",
                        )
                    )
                return Err(AppError.IDENTITY_CONFLICT)
            case Err(err) if err is AppError.NOT_FOUND:
                pass
            case Err(err):
                return Err(err)

        code = self._hasher.generate_token(length=4)

        key = f"merge:{input_dto.source_user_id}:{input_dto.target_provider}:{input_dto.target_provider_identity}"
        payload = json.dumps(
            {
                "source_user_id": input_dto.source_user_id,
                "target_provider": input_dto.target_provider,
                "target_provider_identity": input_dto.target_provider_identity,
                "code": code,
            }
        )

        try:
            await self._token_store.setex(key, payload, _MERGE_CODE_TTL_SECONDS)
        except Exception:
            logger.exception("Failed to store merge request")
            return Err(AppError.UNAVAILABLE)

        try:
            await self._email_adapter.send_verification_code(
                to_email=input_dto.target_email,
                code=code,
                ttl_minutes=_MERGE_CODE_TTL_SECONDS // 60,
            )
        except Exception:
            logger.exception("Failed to send verification email")
            await self._token_store.delete(key)
            return Err(AppError.UNAVAILABLE)

        return Ok(
            InitiateIdentityMergeOutput(
                message=f"Verification code sent to {input_dto.target_email}.",
            )
        )
