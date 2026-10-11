"""Use Case: Reset password using a token.

Phase 3.1 — POST /auth/reset-password
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import mk_user_id
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ResetPasswordInput:
    token: str
    new_password: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ResetPasswordOutput:
    message: str


class ResetPasswordUseCase:
    """Reset a user's password using a valid reset token.

    Validates the token, sets the new hash, revokes all sessions, and consumes the token.
    """

    def __init__(
        self,
        user_repo: UserRepo,
        session_repo: SessionRepo,
        token_store: TokenStorePort,
        hasher: PasswordHasherPort,
    ) -> None:
        self._user_repo = user_repo
        self._session_repo = session_repo
        self._token_store = token_store
        self._hasher = hasher

    async def __call__(
        self,
        input_dto: ResetPasswordInput,
    ) -> Result[ResetPasswordOutput, AppError]:
        # H-004: Atomically consume the token to prevent race conditions
        user_id_str = await self._token_store.consume(f"reset:{input_dto.token}")
        if user_id_str is None:
            return Err(AppError.TOKEN_EXPIRED)

        user_id = mk_user_id(user_id_str)
        user_result = await self._user_repo.get_by_id(user_id)
        if user_result.is_err():
            return Err(AppError.TOKEN_EXPIRED)

        user = user_result.unwrap()

        if len(input_dto.new_password) < 8:
            return Err(AppError.INVALID_INPUT)

        new_hash = await asyncio.to_thread(self._hasher.hash, input_dto.new_password)
        updated = user.with_password_hash(new_hash)
        save_result = await self._user_repo.save(updated)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        revoke_result = await self._session_repo.revoke_all_for_user(user_id)
        if revoke_result.is_err():
            logger.warning("Failed to revoke sessions after password reset: %s", revoke_result.unwrap_err())

        return Ok(ResetPasswordOutput(message="Password reset successfully"))
