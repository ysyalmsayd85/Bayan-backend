from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from application.ports.external.jwt_port import JwtPort
from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.repositories.login_event_repo import LoginEventRepo
from application.ports.repositories.totp_repo import TotpRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.login_event import LoginEvent
from domain.entities.user_session import UserSession
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_login_event_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

from .issue_session_use_case import IssueSessionInput, IssueSessionUseCase

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginWithPasswordInput:
    email: str
    password: str
    ip_address: str | None = None
    user_agent: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginWithPasswordOutput:
    user_id: UserId
    access_token: str
    refresh_token: str
    session: UserSession
    expires_in: int
    tenant_id: str | None = None
    is_new_user: bool = False
    requires_2fa: bool = False
    challenge_token: str = ""


class LoginWithPasswordUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        hasher: PasswordHasherPort,
        issue_session_use_case: IssueSessionUseCase,
        login_event_repo: LoginEventRepo,
        totp_repo: TotpRepo | None = None,
        jwt_port: JwtPort | None = None,
    ) -> None:
        self._user_repo = user_repo
        self._hasher = hasher
        self._issue_session = issue_session_use_case
        self._login_event_repo = login_event_repo
        self._totp_repo = totp_repo
        self._jwt_port = jwt_port

    async def __call__(
        self,
        input_dto: LoginWithPasswordInput,
    ) -> Result[LoginWithPasswordOutput, AppError]:
        email = input_dto.email.strip().lower()
        user_result = await self._user_repo.get_by_email(email)

        if user_result.is_err():
            await self._log_failed_event(None, "email", "Invalid credentials", input_dto.ip_address)
            return Err(AppError.UNAUTHENTICATED)

        user = user_result.unwrap()

        if not user.email_verified:
            await self._log_failed_event(user.id, "email", "Email not verified", input_dto.ip_address)
            return Err(AppError.VERIFICATION_REQUIRED)

        if not user.password_hash:
            await self._log_failed_event(user.id, "email", "Invalid credentials", input_dto.ip_address)
            return Err(AppError.UNAUTHENTICATED)

        password_valid = await asyncio.to_thread(self._hasher.verify, user.password_hash, input_dto.password)
        if not password_valid:
            await self._log_failed_event(user.id, "email", "Invalid credentials", input_dto.ip_address)
            return Err(AppError.UNAUTHENTICATED)

        # C-001: Check if 2FA is enabled — return challenge token instead of session
        if self._totp_repo and self._jwt_port:
            totp_result = await self._totp_repo.get_by_user_id(user.id)
            if totp_result.is_ok():
                totp = totp_result.unwrap()
                if totp is not None and totp.enabled:
                    # F-001 (5.6.3): bind the challenge to the login client so
                    # it cannot be replayed from another device.
                    challenge_token = await self._jwt_port.sign_challenge_token(
                        user.id,
                        device=input_dto.user_agent,
                    )
                    await self._log_success_event(user.id, "email", input_dto.ip_address)
                    return Ok(
                        LoginWithPasswordOutput(
                            user_id=user.id,
                            access_token="",
                            refresh_token="",
                            session=None,  # type: ignore[arg-type]
                            expires_in=0,
                            tenant_id=None,
                            requires_2fa=True,
                            challenge_token=challenge_token,
                        )
                    )

        session_result = await self._issue_session(
            IssueSessionInput(
                user_id=user.id,
                ip_address=input_dto.ip_address,
                user_agent=input_dto.user_agent,
            )
        )
        if session_result.is_err():
            err = session_result.unwrap_err()
            await self._log_failed_event(user.id, "email", str(err), input_dto.ip_address)
            return Err(err)

        session_output = session_result.unwrap()
        await self._log_success_event(user.id, "email", input_dto.ip_address)
        return Ok(
            LoginWithPasswordOutput(
                user_id=user.id,
                access_token=session_output.access_token,
                refresh_token=session_output.refresh_token,
                session=session_output.session,
                expires_in=session_output.expires_in,
                tenant_id=str(session_output.session.tenant_id),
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
