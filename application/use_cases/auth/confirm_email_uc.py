from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmEmailInput:
    email: str
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmEmailOutput:
    verified: bool
    user_id: UserId


class ConfirmEmailUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        token_store: TokenStorePort,
        on_verified: Callable[[str, UserId], Awaitable[None]] | None = None,
    ) -> None:
        self._user_repo = user_repo
        self._token_store = token_store
        self._on_verified = on_verified

    async def __call__(
        self,
        input_dto: ConfirmEmailInput,
    ) -> Result[ConfirmEmailOutput, AppError]:
        email = input_dto.email.strip().lower()
        key = f"verify:{email}:{input_dto.code.strip()}"

        stored_user_id = await self._token_store.get(key)
        if stored_user_id is None:
            return Err(AppError.VERIFICATION_CODE_INVALID)

        user_result = await self._user_repo.get_by_id(UserId(stored_user_id))
        if isinstance(user_result, Err):
            return user_result

        user = user_result.unwrap()
        if user.email_verified:
            return Ok(ConfirmEmailOutput(verified=True, user_id=user.id))

        verified = user.verify_email()
        save_result = await self._user_repo.save(verified)
        if isinstance(save_result, Err):
            return save_result

        await self._token_store.delete(key)

        if self._on_verified is not None:
            try:
                await self._on_verified(email, user.id)
            except Exception:
                logger.exception(
                    "[ConfirmEmail] Post-verification hook failed for email=%s — verification itself succeeded.",
                    email,
                )

        return Ok(ConfirmEmailOutput(verified=True, user_id=user.id))
