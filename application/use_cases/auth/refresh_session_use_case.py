"""Use Case: Refresh an authenticated session (token rotation).

BAYAN AUTH MIGRATION — Phase 6, Batch 6.C
──────────────────────────────────────────
Validates a refresh token, rotates it (issues a new access + new refresh),
detects token reuse (theft), and audits suspicious activity.

REUSE-DETECTION GRACE (Session Persistence)
────────────────────────────────────────────
The ``refresh_token_hash`` column stores ``current:previous`` separated
by ``:``.  On rotation the old hash is preserved so that a single stale
use of the immediately-preceding token (e.g. after a page-reload where
the frontend persisted an older token) does NOT trigger revocation.
Only when the presented token matches NEITHER the current NOR the
previous hash is the session considered compromised.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from application.ports.external.jwt_port import JwtPort
from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.session_repo import SessionRepo
from domain.entities.audit_event import AuditEvent
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import SessionId, UserId, mk_login_event_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshSessionInput:
    """Parameters for refreshing a session.

    refresh_token:
        The raw JWT refresh token carrying ``sid`` claim.
    """

    refresh_token: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshSessionOutput:
    """Successful session refresh with token rotation.

    user_id:
        The central UserId.
    access_token:
        Newly signed JWT access token.
    refresh_token:
        Newly rotated JWT refresh token.
    expires_in:
        Access token TTL in seconds.
    tenant_id:
        The tenant ID for the user.
    """

    user_id: UserId
    access_token: str
    refresh_token: str
    expires_in: int
    tenant_id: str


class RefreshSessionUseCase:
    """Refresh an access token using a valid refresh token.

    Flow
    ----
    1. Decode & verify the refresh token JWT via ``jwt_port``.
    2. Extract ``sid`` (session id) from the token claims.
    3. Load the session by ``sid``.
    4. Verify the raw refresh token matches the stored hash.
       The stored hash may be ``current:previous`` (two-part format).
       - Matches current hash → normal rotation.
       - Matches previous hash → stale-but-legitimate (page-reload
         scenario); rotate normally, log a warning.
       - Matches neither → reuse (theft).  Revoke and audit.
    5. Check the session is not revoked or expired.
    6. Rotate tokens:
       a. Sign a new access token.
       b. Sign a new refresh token.
       c. Hash the new refresh token.
       d. Update the session entity with the new hash + new expiry.
       e. Persist the updated session.
    7. Return the new access + new refresh + TTL.
    """

    def __init__(
        self,
        session_repo: SessionRepo,
        jwt_port: JwtPort,
        hasher: PasswordHasherPort,
        audit_repo: AuditRepo | None = None,
        session_duration_minutes: int = 1440,
    ) -> None:
        self._session_repo = session_repo
        self._jwt_port = jwt_port
        self._hasher = hasher
        self._audit_repo = audit_repo
        self._session_duration_minutes = session_duration_minutes

    def _parse_stored_hash(self, stored: str) -> tuple[str, str | None]:
        """Split a stored hash value into (current, previous_or_None).

        Handles both formats:
        - Legacy single hash: ``"argon2..."`` → ("argon2...", None)
        - Two-part hash: ``"argon2_new:argon2_old"`` → ("argon2_new", "argon2_old")
        """
        if ":" in stored:
            parts = stored.split(":", 1)
            return parts[0], parts[1]
        return stored, None

    async def __call__(
        self,
        input_dto: RefreshSessionInput,
    ) -> Result[RefreshSessionOutput, AppError]:
        # 1. Decode refresh token
        try:
            claims = await self._jwt_port.verify_refresh_token(input_dto.refresh_token)
        except Exception:
            logger.info(
                "[RefreshSession] Token decode failed — returning TOKEN_INVALID.",
            )
            return Err(AppError.TOKEN_INVALID)

        sid = SessionId(claims.sid)

        # 2. Load session
        session_result = await self._session_repo.get_by_id(sid)
        if session_result.is_err():
            logger.info(
                "[RefreshSession] Session sid=%s not found — returning %s.",
                sid,
                session_result.unwrap_err(),
            )
            return Err(session_result.unwrap_err())
        session = session_result.unwrap()
        user_id = session.user_id

        # The persistence layer compares against what we actually stored.  The
        # F-001 rehash (below) rewrites the stored value, so we track it and
        # hand the latest value to the atomic rotate (H-001 race fix).
        current_stored_hash = session.refresh_token_hash

        # 3. Verify hash (current + previous for grace window)
        current_hash, previous_hash = self._parse_stored_hash(
            session.refresh_token_hash,
        )

        current_match = await asyncio.to_thread(self._hasher.verify, current_hash, input_dto.refresh_token)
        previous_match = previous_hash is not None and await asyncio.to_thread(
            self._hasher.verify,
            previous_hash,
            input_dto.refresh_token,
        )

        if current_match:
            # Normal case — token matches the current hash
            logger.debug(
                "[RefreshSession] Hash match (current) for session sid=%s user=%s.",
                sid,
                user_id,
            )
            # F-001 (5.6.5): refresh outdated Argon2 parameters opportunistically.
            if await asyncio.to_thread(self._hasher.needs_rehash, current_hash):
                logger.info(
                    "[RefreshSession] Rehashing stored token for session sid=%s (outdated params).",
                    sid,
                )
                refreshed_hash = await asyncio.to_thread(self._hasher.hash, input_dto.refresh_token)
                rehash_result = await self._session_repo.save(session.with_rehashed_hash(refreshed_hash))
                if rehash_result.is_err():
                    logger.warning(
                        "[RefreshSession] Failed to persist rehashed token: %s",
                        rehash_result.error,
                    )
                else:
                    current_stored_hash = refreshed_hash
        elif previous_match:
            # Grace window — token is the immediately-preceding one (stale
            # after page-reload).  Rotate normally, no revocation.
            logger.warning(
                "[RefreshSession] STALE TOKEN USED — session sid=%s user=%s "
                "presented the previous (now-rotated) refresh token. "
                "This is expected after a page reload where the client "
                "persisted an older token.  Rotating normally (no revocation).",
                sid,
                user_id,
            )
        else:
            # Reuse detection: valid JWT but hash mismatch → theft
            logger.warning(
                "[RefreshSession] REUSE DETECTED — session sid=%s user=%s: "
                "presented token matches NEITHER current nor previous hash. "
                "Revoking session and auditing.",
                sid,
                user_id,
            )
            revoked = session.revoke()
            await self._session_repo.save(revoked)
            await self._audit_reuse(user_id, sid)
            return Err(AppError.TOKEN_INVALID)

        # 5. Check session state
        if session.is_revoked:
            logger.info(
                "[RefreshSession] Session sid=%s is revoked — returning TOKEN_INVALID.",
                sid,
            )
            return Err(AppError.TOKEN_INVALID)
        if session.is_expired:
            logger.info(
                "[RefreshSession] Session sid=%s is expired — returning TOKEN_EXPIRED.",
                sid,
            )
            return Err(AppError.TOKEN_EXPIRED)

        # 6. Rotate tokens
        now = utc_now()
        new_expires_at = now + timedelta(minutes=self._session_duration_minutes)

        new_refresh_token = await self._jwt_port.sign_refresh_token(str(sid))
        new_refresh_token_hash = await asyncio.to_thread(self._hasher.hash, new_refresh_token)

        # H-001 (race fix): the hash-and-swap is atomic — only one concurrent
        # refresher with the same token wins; the loser gets CONFLICT and is
        # treated as an invalid/reused token (forces the client to re-auth).
        rotate_result = await self._session_repo.rotate_session_token(
            session_id=sid,
            expected_refresh_token_hash=current_stored_hash,
            new_refresh_token_hash=new_refresh_token_hash,
            new_expires_at=new_expires_at,
        )
        if rotate_result.is_err():
            rotate_error = rotate_result.error
            if rotate_error == AppError.CONFLICT:
                logger.info(
                    "[RefreshSession] Session sid=%s user=%s lost the rotation race — "
                    "another concurrent refresh with the same token already rotated it. "
                    "Returning TOKEN_INVALID.",
                    sid,
                    user_id,
                )
                return Err(AppError.TOKEN_INVALID)
            return Err(rotate_error)

        new_access_token = await self._jwt_port.sign_access_token(
            user_id,
            sid,
            tenant_id=str(session.tenant_id),
        )

        return Ok(
            RefreshSessionOutput(
                user_id=user_id,
                access_token=new_access_token,
                refresh_token=new_refresh_token,
                expires_in=self._jwt_port.access_token_ttl_seconds,
                tenant_id=str(session.tenant_id),
            )
        )

    async def _audit_reuse(self, user_id: UserId, session_id: SessionId) -> None:
        if self._audit_repo is None:
            return
        try:
            event = AuditEvent(
                tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
                id=mk_login_event_id(),
                actor_id=user_id,
                action="TOKEN_REUSE_DETECTED",
                metadata={"session_id": str(session_id)},
            )
            await self._audit_repo.log_event(event)
        except Exception:
            logger.warning("Failed to audit token reuse event", exc_info=True)
