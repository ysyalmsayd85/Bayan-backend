"""Use Case: Authenticate a user via provider identity.

BAYAN AUTH MIGRATION — Phase 4
───────────────────────────────
Resolves a provider identity (TelegramId, GoogleSub) to a central
UserId, validates account status, creates a session, and logs the
authentication event.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from application.ports.repositories.identity_repo import IdentityRepo
from application.ports.repositories.login_event_repo import LoginEventRepo
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.login_event import LoginEvent
from domain.entities.user_session import UserSession
from domain.value_objects.user_status import UserStatus
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_login_event_id, mk_session_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthenticateInput:
    """Parameters for authenticating a user.

    provider:
        Provider name e.g. ``"telegram"``, ``"google"``.
    provider_identity:
        The unique ID on the provider side.
    refresh_token_hash:
        SHA-256 hash of the refresh token to store in the session.
    session_duration_minutes:
        Session TTL in minutes (default 1440 = 24 hours).
    ip_address:
        Client IP address (optional, for audit).
    """

    provider: str
    provider_identity: str
    refresh_token_hash: str
    session_duration_minutes: int = 1440
    ip_address: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthenticateOutput:
    """Successful authentication result.

    user_id:
        The central UserId that was authenticated.
    session:
        The newly created UserSession entity.
    is_new_user:
        True when this was the user's first authentication
        (account was created on the fly).
    """

    user_id: UserId
    session: UserSession
    is_new_user: bool


class AuthenticateUseCase:
    """Authenticate a user from a provider identity.

    Flow:
      1. Resolve provider identity → UserId (or create new user).
      2. Check account status (banned / pending_deletion).
      3. Create an authenticated session.
      4. Log the authentication event.
    """

    def __init__(
        self,
        user_repo: UserRepo,
        identity_repo: IdentityRepo,
        session_repo: SessionRepo,
        login_event_repo: LoginEventRepo,
    ) -> None:
        self._user_repo = user_repo
        self._identity_repo = identity_repo
        self._session_repo = session_repo
        self._login_event_repo = login_event_repo

    async def __call__(
        self,
        input_dto: AuthenticateInput,
    ) -> Result[AuthenticateOutput, AppError]:
        provider = input_dto.provider
        provider_id = input_dto.provider_identity

        # 1. Resolve identity → UserId
        identity_result = await self._identity_repo.get_by_provider(
            provider,
            provider_id,
        )
        if identity_result.is_err():
            return Err(identity_result.unwrap_err())

        identity = identity_result.unwrap()
        user_id = identity.user_id
        is_new_user = False

        # 2. Load user and check account status
        user_result = await self._user_repo.get_by_id(user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())

        user = user_result.unwrap()
        if user.status is UserStatus.BANNED:
            await self._log_event(user_id, provider, False, "Account is banned", input_dto.ip_address)
            return Err(AppError.FORBIDDEN)
        if user.status is UserStatus.PENDING_DELETION:
            await self._log_event(user_id, provider, False, "Account is pending deletion", input_dto.ip_address)
            return Err(AppError.ACCOUNT_PENDING_DELETION)

        # 3. Create session
        now = utc_now()
        expires_at = now + timedelta(minutes=input_dto.session_duration_minutes)
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        session = UserSession(
            id=mk_session_id(),
            user_id=user_id,
            refresh_token_hash=input_dto.refresh_token_hash,
            issued_at=now,
            expires_at=expires_at,
            ip_address=input_dto.ip_address,
            tenant_id=tenant_id,
        )

        save_result = await self._session_repo.save(session)
        if save_result.is_err():
            return Err(save_result.error)

        # 4. Log successful authentication
        await self._log_event(user_id, provider, True, None, input_dto.ip_address)

        return Ok(
            AuthenticateOutput(
                user_id=user_id,
                session=session,
                is_new_user=is_new_user,
            )
        )

    async def _log_event(
        self,
        user_id: UserId,
        provider: str,
        success: bool,
        failure_reason: str | None,
        ip_address: str | None,
    ) -> None:
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        event = LoginEvent(
            id=mk_login_event_id(),
            user_id=user_id,
            provider=provider,
            success=success,
            failure_reason=failure_reason,
            ip_address=ip_address,
            tenant_id=tenant_id,
        )
        result = await self._login_event_repo.create(event)
        if result.is_err():
            logger.warning("Failed to persist login event: %s", result.error)
