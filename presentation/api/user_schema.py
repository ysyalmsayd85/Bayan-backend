"""Pydantic v2 schemas for user profile & admin actions.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.A
──────────────────────────────────────────
"""

from __future__ import annotations

from pydantic import BaseModel


class UserOut(BaseModel):
    """Public representation of a central user account."""

    user_id: str
    display_name: str = ""
    avatar_url: str | None = None
    status: str = "active"
    language: str = "ar"
    created_at: str = ""
    updated_at: str = ""


class UserRoleOut(BaseModel):
    """A role assigned to a user."""

    role_id: int
    name: str
    slug: str


class UserProfileOut(BaseModel):
    """User profile / preferences."""
