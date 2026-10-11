"""HTTP router for session management endpoints.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.C + Phase 1.5.2
GET    /sessions              — list active sessions for the current user
DELETE /sessions/{session_id} — revoke a specific session (ownership check)
DELETE /sessions              — revoke all sessions for the current user
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from application.ports.repositories.session_repo import SessionRepo
from application.use_cases.auth.list_sessions_use_case import (
    ListSessionsInput,
    ListSessionsUseCase,
)
from domain.entities.user_session import UserSession
from presentation.api.auth_deps import require_active_session
from presentation.api.dependencies import get_list_sessions_use_case, http_error
from presentation.api.deps_auth import get_session_repo
from presentation.api.session_schema import SessionListOut, SessionOut, SessionRevokeAllOut
from shared.ids import SessionId, UserId

logger = logging.getLogger("bayan.api.sessions")

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _parse_device_name(user_agent: str | None) -> str:
    """Extract a human-readable device name from a User-Agent string."""
    if not user_agent:
        return "Unknown Device"
    ua = user_agent.lower()
    if "mobile" in ua or "android" in ua:
        if "iphone" in ua:
            return "iPhone"
        if "android" in ua:
            return "Android Device"
        return "Mobile Device"
    if "mac" in ua:
        return "Mac"
    if "windows" in ua:
        return "Windows PC"
    if "linux" in ua:
        return "Linux"
    if "bot" in ua or "crawler" in ua:
        return "Bot/Crawler"
    return user_agent[:50]


@router.get("", response_model=SessionListOut)
async def list_sessions(
    current_user: UserId = Depends(require_active_session),
    list_uc: ListSessionsUseCase = Depends(get_list_sessions_use_case),
) -> SessionListOut:
    """List all active sessions for the authenticated user."""
    result = await list_uc(ListSessionsInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return SessionListOut(
        sessions=[
            SessionOut(
                id=s.session_id,
                session_id=s.session_id,
                device_name=_parse_device_name(s.user_agent),
                issued_at=s.issued_at.isoformat(),
                expires_at=s.expires_at.isoformat(),
                ip_address=s.ip_address,
                user_agent=s.user_agent,
                is_active=not s.is_expired if hasattr(s, "is_expired") else True,
            )
            for s in output.sessions
        ]
    )


@router.delete("/{session_id}", status_code=200)
async def revoke_session(
    session_id: str,
    current_user: UserId = Depends(require_active_session),
    session_repo: SessionRepo = Depends(get_session_repo),
) -> dict[str, bool]:
    """Revoke a single session (ownership verified)."""
    result = await session_repo.get_by_id(SessionId(session_id))
    if result.is_err():
        raise http_error(result.unwrap_err(), detail=f"Session {session_id} not found.")

    session: UserSession = result.unwrap()
    if str(session.user_id) != str(current_user):
        raise HTTPException(
            status_code=403, detail={"detail": "You do not own this session.", "code": "SESSION_NOT_OWNER"}
        )

    revoked = session.revoke()
    save_result = await session_repo.save(revoked)
    if save_result.is_err():
        raise http_error(save_result.unwrap_err())

    return {"was_revoked": True}


@router.delete("", status_code=200, response_model=SessionRevokeAllOut)
async def revoke_all_sessions(
    current_user: UserId = Depends(require_active_session),
    session_repo: SessionRepo = Depends(get_session_repo),
) -> SessionRevokeAllOut:
    """Revoke all sessions for the current user."""
    result = await session_repo.revoke_all_for_user(current_user)
    if result.is_err():
        raise http_error(result.unwrap_err())

    count = result.unwrap()
    return SessionRevokeAllOut(revoked_count=count)
