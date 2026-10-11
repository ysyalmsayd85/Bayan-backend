"""Use Case: Authenticate via Telegram Login Widget.

BAYAN AUTH MIGRATION — Phase 6, Batch 6.B
──────────────────────────────────────────
Verifies the Telegram login widget signature, resolves the provider
identity to a central UserId, issues a session + JWT tokens, and
logs the authentication event.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.telegram_signature_port import TelegramSignaturePort
from application.ports.repositories.identity_repo import IdentityRepo
from application.ports.repositories.login_event_repo import LoginEventRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.login_event import LoginEvent
from domain.entities.user_session import UserSession
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_login_event_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

from .issue_session_use_case import IssueSessionInput, IssueSessionUseCase
from .resolve_identity_use_case import (
    ResolveIdentityInput,
    ResolveIdentityUseCase,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginWithTelegramInput:
    """Parameters for Telegram login.

    auth_data:
        The callback data dict from Telegram (id, first_name, etc.
        plus the ``hash`` field for signature verification).
    ip_address:
        Optional client IP address for audit logging.
    """

    auth_data: dict[str, str]
    ip_address: str | None = None
    user_agent: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginWithTelegramOutput:
    """Successful Telegram login.

    user_id:
        The central UserId.
    access_token:
        Signed JWT access token.
    refresh_token:
        Raw refresh token (the caller must return this to the client;
        only the hash is stored in the database).
    session:
        The newly created UserSession entity.
    expires_in:
        Access token TTL in seconds.
    tenant_id:
        The tenant ID for the user.
    is_new_user:
        True when a new central account was created.
    """

    user_id: UserId
    access_token: str
    refresh_token: str
    session: UserSession
    expires_in: int
    tenant_id: str | None = None
    is_new_user: bool


class LoginWithTelegramUseCase:
    """Authenticate a user via the Telegram Login Widget.

    Flow
    ----
    1. Verify the Telegram signature via ``TelegramSignatureAdapter``.
    2. Resolve ``TelegramId`` → central ``UserId`` (create account if new).
    3. Generate a cryptographically secure refresh token and hash it.
    4. Issue a session + JWT access token.
    5. Persist a ``LoginEvent`` for audit.
    6. Return the raw refresh token + access token to the caller.
    """

    def __init__(
        self,
        telegram_adapter: TelegramSignaturePort | None,
        hasher: PasswordHasherPort,
        resolve_identity_use_case: ResolveIdentityUseCase,
        issue_session_use_case: IssueSessionUseCase,
        user_repo: UserRepo,
        identity_repo: IdentityRepo,
        login_event_repo: LoginEventRepo,
    ) -> None:
        self._telegram_adapter = telegram_adapter
        self._hasher = hasher
        self._resolve_identity = resolve_identity_use_case
        self._issue_session = issue_session_use_case
        self._user_repo = user_repo
        self._identity_repo = identity_repo
        self._login_event_repo = login_event_repo

    async def __call__(
        self,
        input_dto: LoginWithTelegramInput,
    ) -> Result[LoginWithTelegramOutput, AppError]:
        auth_data = input_dto.auth_data

        # F-17: Telegram login is unavailable when no BOT_TOKEN is configured.
        if self._telegram_adapter is None:
            await self._log_failed_event(None, "telegram", "Telegram login not configured", input_dto.ip_address)
            return Err(AppError.TOKEN_INVALID)

        verified = self._telegram_adapter.verify(auth_data)
        if verified is None:
            await self._log_failed_event(None, "telegram", "Signature verification failed", input_dto.ip_address)
            return Err(AppError.TOKEN_INVALID)

        telegram_id_str = str(verified.telegram_id)
        display_name = verified.first_name or ""

        resolve_result = await self._resolve_identity(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity=telegram_id_str,
                display_name=display_name,
            )
        )
        if resolve_result.is_err():
            err = resolve_result.unwrap_err()
            await self._log_failed_event(None, "telegram", str(err), input_dto.ip_address)
            return Err(err)

        resolved = resolve_result.unwrap()
        user_id = resolved.user_id
        is_new_user = resolved.is_new_user

        session_result = await self._issue_session(
            IssueSessionInput(
                user_id=user_id,
                ip_address=input_dto.ip_address,
                user_agent=input_dto.user_agent,
            )
        )
        if session_result.is_err():
            err = session_result.unwrap_err()
            await self._log_failed_event(user_id, "telegram", str(err), input_dto.ip_address)
            return Err(err)

        session_output = session_result.unwrap()
        await self._log_success_event(user_id, "telegram", input_dto.ip_address)
        return Ok(
            LoginWithTelegramOutput(
                user_id=user_id,
                access_token=session_output.access_token,
                refresh_token=session_output.refresh_token,
                session=session_output.session,
                expires_in=session_output.expires_in,
                tenant_id=str(session_output.session.tenant_id),
                is_new_user=is_new_user,
            )
        )

    async def _log_success_event(
        self,
        user_id: UserId,
        provider: str,
        ip_address: str | None,
    ) -> None:
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        event = LoginEvent(
            id=mk_login_event_id(),
            user_id=user_id,
            provider=provider,
            success=True,
            ip_address=ip_address,
            tenant_id=tenant_id,
        )
        result = await self._login_event_repo.create(event)
        if result.is_err():
            logger.warning("Failed to persist login event: %s", result.error)

    async def _log_failed_event(
        self,
        user_id: UserId | None,
        provider: str,
        reason: str,
        ip_address: str | None,
    ) -> None:
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        event = LoginEvent(
            id=mk_login_event_id(),
            user_id=user_id,
            provider=provider,
            success=False,
            failure_reason=reason,
            ip_address=ip_address,
            tenant_id=tenant_id,
        )
        result = await self._login_event_repo.create(event)
        if result.is_err():
            logger.warning("Failed to persist login event: %s", result.error)
