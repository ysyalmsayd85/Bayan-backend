"""Pydantic v2 schemas for session management.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.A
──────────────────────────────────────────
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SessionOut(BaseModel):
    """Public representation of a single session."""

    id: str = ""
    session_id: str
    device_name: str = ""
    issued_at: str
    expires_at: str
    ip_address: str | None = None
    user_agent: str | None = None
    is_active: bool = True


class SessionListOut(BaseModel):
    """List of active sessions for a user."""

    sessions: list[SessionOut] = Field(default_factory=list)


class SessionRevokeAllOut(BaseModel):
    """Response for revoking all sessions."""

    revoked_count: int
