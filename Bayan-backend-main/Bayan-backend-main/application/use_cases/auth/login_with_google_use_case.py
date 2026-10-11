"""Use Case: Authenticate via Google OAuth 2.0.

BAYAN AUTH MIGRATION — Phase 6, Batch 6.B
──────────────────────────────────────────
Verifies a Google ID token, resolves the Google sub to a central
UserId, issues a session + JWT tokens, and logs the authentication
event.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from application.ports.external.oauth_port import GoogleOAuthPort
from application.ports.repositories.identity_repo import IdentityRepo
from application.ports.repositories.login_event_repo import LoginEventRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.login_event import LoginEvent
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError, TokenInvalidError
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
class LoginWithGoogleInput:
    """Parameters for Google OAuth login.

    id_token:
        The Google-signed ID token from the client.
    ip_address:
        Optional client IP address for audit logging.
    """

    id_token: str
    ip_address: str | None = None
    user_agent: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginWithGoogleOutput:
    """Successful Google login.

    user_id:
        The central UserId.
    access_token:
        Signed JWT access token.
    refresh_token:
        Raw refresh token.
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
    expires_in: int
    tenant_id: str | None = None
    is_new_user: bool


class LoginWithGoogleUseCase:
    """Authenticate a user via Google OAuth 2.0.

    Flow
    ----
    1. Verify the Google ID token via ``GoogleOAuthPort``.
    2. Resolve ``GoogleSub`` → central ``UserId`` (create account if new).
    3. Issue a session + JWT tokens via ``IssueSessionUseCase``.
    4. Persist a ``LoginEvent`` for audit.
    """

    def __init__(
        self,
        google_oauth: GoogleOAuthPort,
        resolve_identity_use_case: ResolveIdentityUseCase,
        issue_session_use_case: IssueSessionUseCase,
        user_repo: UserRepo,
        identity_repo: IdentityRepo,
        login_event_repo: LoginEventRepo,
        on_verified: Callable[[str, UserId], Awaitable[None]] | None = None,
    ) -> None:
        self._google_oauth = google_oauth
        self._resolve_identity = resolve_identity_use_case
        self._issue_session = issue_session_use_case
        self._user_repo = user_repo
        self._identity_repo = identity_repo
        self._login_event_repo = login_event_repo
        self._on_verified = on_verified

    async def __call__(
        self,
        input_dto: LoginWithGoogleInput,
    ) -> Result[LoginWithGoogleOutput, AppError]:
        try:
            google_data = await self._google_oauth.verify_id_token(
                input_dto.id_token,
            )
        except TokenInvalidError as exc:
            await self._log_failed_event(None, "google", str(exc), input_dto.ip_address)
            return Err(AppError.TOKEN_INVALID)
        except Exception as exc:
            logger.warning("Google OAuth verification failed unexpectedly: %s", exc)
            await self._log_failed_event(None, "google", str(exc), input_dto.ip_address)
            return Err(AppError.TOKEN_INVALID)

        display_name = google_data.name or ""
        email = google_data.email or None
        email_verified = google_data.email_verified

        resolve_result = await self._resolve_identity(
            ResolveIdentityInput(
                provider="google",
                provider_identity=google_data.google_sub,
                display_name=display_name,
                email=email,
                email_verified=email_verified,
            )
        )
        if resolve_result.is_err():
            err = resolve_result.unwrap_err()
            await self._log_failed_event(None, "google", str(err), input_dto.ip_address)
            return Err(err)

        resolved = resolve_result.unwrap()
        user_id = resolved.user_id
        is_new_user = resolved.is_new_user

        if email and email_verified and self._on_verified is not None:
            try:
                await self._on_verified(email, user_id)
            except Exception:
                logger.exception(
                    "[LoginWithGoogle] Post-login hook failed for email=%s — login itself succeeded.",
                    email,
                )

        session_result = await self._issue_session(
            IssueSessionInput(
                user_id=user_id,
                ip_address=input_dto.ip_address,
                user_agent=input_dto.user_agent,
            )
        )
        if session_result.is_err():
            err = session_result.unwrap_err()
            await self._log_failed_event(user_id, "google", str(err), input_dto.ip_address)
            return Err(err)

        session_output = session_result.unwrap()
        await self._log_success_event(user_id, "google", input_dto.ip_address)
        return Ok(
            LoginWithGoogleOutput(
                user_id=user_id,
                access_token=session_output.access_token,
                refresh_token=session_output.refresh_token,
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
        try:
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
        except Exception:
            logger.warning("Failed to persist login event (exception)", exc_info=True)

    async def _log_failed_event(
        self,
        user_id: UserId | None,
        provider: str,
        reason: str,
        ip_address: str | None,
    ) -> None:
        try:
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
        except Exception:
            logger.warning("Failed to persist login event (exception)", exc_info=True)
