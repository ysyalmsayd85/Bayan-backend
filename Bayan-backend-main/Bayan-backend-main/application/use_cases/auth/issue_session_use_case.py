"""Use Case: Issue an authenticated session.

BAYAN AUTH MIGRATION — Phase 6, Batch 6.A
──────────────────────────────────────────
Creates a persistent UserSession record, signs a JWT access token + a JWT
refresh token (carrying ``sid`` / ``typ: refresh``), hashes the refresh
token for reuse detection, and persists the hash.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from application.ports.external.jwt_port import JwtPort
from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.user_session import UserSession
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import UserId, mk_session_id
from shared.result import Err, Ok, Result
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)

_DEFAULT_SESSION_DURATION_MINUTES: int = 1440  # 24 hours


@dataclass(frozen=True, slots=True, kw_only=True)
class IssueSessionInput:
    """Parameters for issuing a new session.

    user_id:
        The central UserId to create a session for.
    ip_address:
        Client IP address at session creation (optional, for audit).
    user_agent:
        Client user-agent string (optional).
    session_duration_minutes:
        Session TTL in minutes. ``None`` uses the use-case default.
    """

    user_id: UserId
    ip_address: str | None = None
    user_agent: str | None = None
    session_duration_minutes: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class IssueSessionOutput:
    """Successful session issuance.

    session:
        The newly created UserSession entity.
    access_token:
        Signed JWT access token bound to this session.
    refresh_token:
        Raw JWT refresh token (carries ``sid`` + ``typ: refresh``).
    expires_in:
        Access token TTL in seconds.
    """

    session: UserSession
    access_token: str
    refresh_token: str
    expires_in: int


class IssueSessionUseCase:
    """Issue an authenticated session for a verified user.

    Flow
    ----
    1. Check the user account is active (not banned / pending deletion).
    2. Sign a JWT refresh token carrying ``sid`` + ``typ: refresh``.
    3. Argon2-hash the raw refresh token for reuse detection.
    4. Create a UserSession entity with the hash.
    5. Persist the session via ``SessionRepo``.
    6. Sign a JWT access token bound to the session.
    7. Return the session + access token + raw refresh token + TTL.
    """

    def __init__(
        self,
        session_repo: SessionRepo,
        jwt_port: JwtPort,
        user_repo: UserRepo,
        hasher: PasswordHasherPort,
        session_duration_minutes: int = _DEFAULT_SESSION_DURATION_MINUTES,
    ) -> None:
        self._session_repo = session_repo
        self._jwt_port = jwt_port
        self._user_repo = user_repo
        self._hasher = hasher
        self._session_duration_minutes = session_duration_minutes

    async def __call__(
        self,
        input_dto: IssueSessionInput,
    ) -> Result[IssueSessionOutput, AppError]:
        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if isinstance(user_result, Err):
            return user_result
        user = user_result.unwrap()
        if user.status is UserStatus.BANNED:
            return Err(AppError.FORBIDDEN)
        if user.status is UserStatus.PENDING_DELETION:
            return Err(AppError.ACCOUNT_PENDING_DELETION)
        if user.status is UserStatus.UNVERIFIED:
            return Err(AppError.VERIFICATION_REQUIRED)

        now = utc_now()
        duration = input_dto.session_duration_minutes or self._session_duration_minutes
        expires_at = now + timedelta(minutes=duration)

        session_id = mk_session_id()
        tenant_id = user.tenant_id

        refresh_token = await self._jwt_port.sign_refresh_token(str(session_id))
        refresh_token_hash = await asyncio.to_thread(self._hasher.hash, refresh_token)

        session = UserSession(
            id=session_id,
            user_id=input_dto.user_id,
            refresh_token_hash=refresh_token_hash,
            issued_at=now,
            expires_at=expires_at,
            ip_address=input_dto.ip_address,
            user_agent=input_dto.user_agent,
            tenant_id=tenant_id,
        )

        save_result = await self._session_repo.save(session)
        if save_result.is_err():
            return Err(save_result.error)

        access_token = await self._jwt_port.sign_access_token(
            input_dto.user_id,
            session_id,
            tenant_id=str(tenant_id),
        )

        return Ok(
            IssueSessionOutput(
                session=session,
                access_token=access_token,
                refresh_token=refresh_token,
                expires_in=self._jwt_port.access_token_ttl_seconds,
            )
        )
