"""Use Case: Log out (revoke a session).

BAYAN AUTH MIGRATION — Phase 6, Batch 6.C
──────────────────────────────────────────
Revokes a single session identified by its refresh token JWT so the
associated access token can no longer be refreshed.  When no refresh token
is available (e.g. cookie-mode logout where the refresh cookie could not be
delivered), falls back to revoking every session of the authenticated user
(R6).

H-001: Also blacklists the access token's ``jti`` so it is immediately
invalidated even before its natural expiry — regardless of whether a
refresh token was present.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.external.jwt_port import JwtPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.session_repo import SessionRepo
from shared.errors import AppError
from shared.ids import SessionId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class LogoutInput:
    """Parameters for logging out.

    refresh_token:
        R6: Optional raw JWT refresh token carrying the ``sid`` claim.
        May be absent — e.g. cookie-mode logout where the httpOnly refresh
        cookie did not reach ``/auth/logout`` (path-scoping mismatch). When
        absent, ``user_id`` must be provided to revoke all of the user's
        sessions as a fallback.
    access_token:
        H-001: Optional raw JWT access token to blacklist immediately.
    user_id:
        R6: Fallback scope. When ``refresh_token`` is absent, every active
        session of this user is revoked instead of just one.
    """

    refresh_token: str | None = None
    access_token: str | None = None
    user_id: UserId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LogoutOutput:
    """Successful logout.

    was_revoked:
        True if a session was revoked; False if it was already
        revoked or not found.
    """

    was_revoked: bool


class LogoutUseCase:
    """Revoke an authenticated session.

    Flow
    ----
    1. Best-effort H-001 blacklist of the access token's ``jti`` (when a
       token is supplied) — independent of session lookup so an expired-cookie
       logout still invalidates the access JWT.
    2. If a refresh token is present, decode it and revoke that one session.
    3. Otherwise (refresh token absent) fall back to revoking *all* active
       sessions for ``user_id`` if one was supplied (R6).
    4. Return whether any revocation occurred.
    """

    def __init__(
        self,
        session_repo: SessionRepo,
        jwt_port: JwtPort,
        token_blacklist: TokenStorePort | None = None,
    ) -> None:
        self._session_repo = session_repo
        self._jwt_port = jwt_port
        self._token_blacklist = token_blacklist

    async def _blacklist_access_token(self, access_token: str | None) -> None:
        """H-001: Blacklist the access JWT's ``jti`` (best-effort)."""
        if not access_token or self._token_blacklist is None:
            return
        try:
            access_claims = await self._jwt_port.verify_access_token(access_token)
            if access_claims.jti:
                remaining_ttl = max(access_claims.exp - int(__import__("time").time()), 60)
                await self._token_blacklist.setex(
                    f"blacklist:{access_claims.jti}",
                    "1",
                    remaining_ttl,
                )
        except Exception:
            logger.warning("Failed to blacklist access token on logout")

    async def __call__(
        self,
        input_dto: LogoutInput,
    ) -> Result[LogoutOutput, AppError]:
        # H-001: always attempt the access-token blacklist first so it happens
        # even when no revocable refresh token (session) can be resolved.
        await self._blacklist_access_token(input_dto.access_token)

        # R6: fallback when no refresh token is available — revoke every
        # active session of the authenticated user.
        if not input_dto.refresh_token:
            if input_dto.user_id is None:
                return Ok(LogoutOutput(was_revoked=False))
            result = await self._session_repo.revoke_all_for_user(input_dto.user_id)
            match result:
                case Ok(count):
                    return Ok(LogoutOutput(was_revoked=count > 0))
                case Err(err):
                    return Err(err)

        # Preferred path: revoke the single session identified by the refresh
        # token's ``sid`` claim.
        refresh_token = input_dto.refresh_token
        if refresh_token is None:
            return Err(AppError.INTERNAL)
        try:
            claims = await self._jwt_port.verify_refresh_token(refresh_token)
        except Exception:
            return Ok(LogoutOutput(was_revoked=False))

        sid = SessionId(claims.sid)

        session_result = await self._session_repo.get_by_id(sid)
        match session_result:
            case Ok(session):
                if session.is_revoked:
                    return Ok(LogoutOutput(was_revoked=False))
                revoked = session.revoke()
                save_result = await self._session_repo.save(revoked)
                if save_result.is_err():
                    return Err(save_result.error)
                return Ok(LogoutOutput(was_revoked=True))
            case Err(err) if err is AppError.NOT_FOUND:
                return Ok(LogoutOutput(was_revoked=False))
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)
