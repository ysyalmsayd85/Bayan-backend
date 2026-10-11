"""Use Case: Change the current user's password.

Phase 3.1 — PUT /users/me/password
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangePasswordInput:
    user_id: UserId
    current_password: str
    new_password: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangePasswordOutput:
    message: str


class ChangePasswordUseCase:
    """Change the current user's password, revoking all other sessions."""

    def __init__(
        self,
        user_repo: UserRepo,
        session_repo: SessionRepo,
        hasher: PasswordHasherPort,
    ) -> None:
        self._user_repo = user_repo
        self._session_repo = session_repo
        self._hasher = hasher

    async def __call__(
        self,
        input_dto: ChangePasswordInput,
    ) -> Result[ChangePasswordOutput, AppError]:
        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())
        user = user_result.unwrap()

        if not user.password_hash:
            return Err(AppError.FORBIDDEN)

        if not await asyncio.to_thread(self._hasher.verify, user.password_hash, input_dto.current_password):
            return Err(AppError.FORBIDDEN)

        # F-001 (5.6.5): refresh outdated Argon2 parameters on the verified hash.
        if await asyncio.to_thread(self._hasher.needs_rehash, user.password_hash):
            logger.info(
                "[ChangePassword] Rehashing password for user=%s (outdated params).",
                input_dto.user_id,
            )
            current_hash = await asyncio.to_thread(self._hasher.hash, input_dto.current_password)
            await self._user_repo.save(user.with_password_hash(current_hash))

        if len(input_dto.new_password) < 8:
            return Err(AppError.INVALID_INPUT)

        if await asyncio.to_thread(self._hasher.verify, user.password_hash, input_dto.new_password):
            return Err(AppError.INVALID_INPUT)

        new_hash = await asyncio.to_thread(self._hasher.hash, input_dto.new_password)
        updated = user.with_password_hash(new_hash)
        save_result = await self._user_repo.save(updated)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        revoke_result = await self._session_repo.revoke_all_for_user(input_dto.user_id)
        if revoke_result.is_err():
            logger.warning("Failed to revoke sessions after password change: %s", revoke_result.unwrap_err())

        return Ok(ChangePasswordOutput(message="Password changed successfully"))
