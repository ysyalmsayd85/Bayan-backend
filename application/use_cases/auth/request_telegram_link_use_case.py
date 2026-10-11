"""Use Case: Request a Telegram deep-link token.

BAYAN AUTH MIGRATION — Phase 7, Batch 7.A
──────────────────────────────────────────
Generates a time-limited token that allows an authenticated Bayan user
to link their Telegram account via the bot's ``/start`` deep link.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.token_store_port import TokenStorePort
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_LINK_TOKEN_TTL_SECONDS: int = 300  # 5 minutes
_BOT_USERNAME: str = "ZamzamBot"


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestTelegramLinkInput:
    """Parameters for requesting a Telegram link token.

    user_id:
        The authenticated user requesting the link.
    """

    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestTelegramLinkOutput:
    """Successful link-token generation.

    deep_link:
        The deep link URL the user opens in Telegram,
        e.g. ``t.me/ZamzamBot?start=abc123...``.
    token:
        The raw token (for debugging; the caller should
        use the deep link).
    """

    deep_link: str
    token: str


class RequestTelegramLinkUseCase:
    """Generate a deep-link token for Telegram account linking.

    Flow
    ----
    1. Generate a cryptographically random token.
    2. Store ``{user_id}`` in Redis under ``link:<token>`` with a
       5-minute TTL.
    3. Return the deep link ``t.me/ZamzamBot?start=<token>``.
    """

    def __init__(
        self,
        token_store: TokenStorePort,
        hasher: PasswordHasherPort,
    ) -> None:
        self._token_store = token_store
        self._hasher = hasher

    async def __call__(
        self,
        input_dto: RequestTelegramLinkInput,
    ) -> Result[RequestTelegramLinkOutput, AppError]:
        token = self._hasher.generate_token(length=32)
        key = f"link:{token}"
        payload = json.dumps({"user_id": input_dto.user_id})

        try:
            await self._token_store.setex(key, payload, _LINK_TOKEN_TTL_SECONDS)
        except Exception:
            logger.exception("Failed to store link token in Redis")
            return Err(AppError.UNAVAILABLE)

        deep_link = f"https://t.me/{_BOT_USERNAME}?start={token}"

        return Ok(
            RequestTelegramLinkOutput(
                deep_link=deep_link,
                token=token,
            )
        )
