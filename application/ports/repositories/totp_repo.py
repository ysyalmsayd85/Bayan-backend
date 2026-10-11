"""TotpRepo — outbound repository port for UserTotp.

Phase 3.3 — Two-Factor Authentication.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.user_totp import UserTotp
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class TotpRepo(Protocol):
    """Outbound port: persistence for UserTotp records."""

    async def get_by_user_id(
        self,
        user_id: UserId,
    ) -> Result[UserTotp | None, AppError]:
        """Return the TOTP record for a user, or None if not set up."""
        ...

    async def save(
        self,
        totp: UserTotp,
    ) -> Result[None, AppError]:
        """Persist a UserTotp — create or update."""
        ...

    async def delete(
        self,
        user_id: UserId,
    ) -> Result[None, AppError]:
        """Remove the TOTP record for a user."""
        ...
