"""LoginEventRepo — outbound repository port for login audit events.

BAYAN AUTH MIGRATION — Phase 3
───────────────────────────────
Records login attempts (successful and failed) for audit and
security monitoring.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.login_event import LoginEvent
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

__all__ = ["LoginEventRepo"]


@runtime_checkable
class LoginEventRepo(Protocol):
    """Outbound port: persistence for ``LoginEvent`` audit records."""

    async def create(
        self,
        event: LoginEvent,
    ) -> Result[None, AppError]:
        """Record a login event.

        Parameters
        ----------
        event:
            The fully-formed login event to persist.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_by_user_id(
        self,
        user_id: UserId,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[LoginEvent], AppError]:
        """Return login events for a given user with pagination.

        Results are ordered by ``attempted_at DESC`` (most recent first).

        Returns
        -------
        ``Ok(list[LoginEvent])``
            Login events for this user.  Empty when none exist.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...
