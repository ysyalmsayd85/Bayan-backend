"""RecoveryCodeRepo — outbound repository port for RecoveryCode.

Phase 3.3 — Two-Factor Authentication.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.recovery_code import RecoveryCode
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class RecoveryCodeRepo(Protocol):
    """Outbound port: persistence for RecoveryCode records."""

    async def create_many(
        self,
        codes: list[RecoveryCode],
    ) -> Result[None, AppError]:
        """Bulk-insert recovery codes."""
        ...

    async def get_unused_by_user_id(
        self,
        user_id: UserId,
    ) -> Result[list[RecoveryCode], AppError]:
        """Return all unused recovery codes for a user."""
        ...

    async def find_and_mark_used(
        self,
        user_id: UserId,
        code_hash: str,
    ) -> Result[RecoveryCode | None, AppError]:
        """Find an unused recovery code matching the hash and mark it used.

        Returns Ok(None) if no match found.
        """
        ...

    async def delete_all_for_user(
        self,
        user_id: UserId,
    ) -> Result[None, AppError]:
        """Remove all recovery codes for a user (used when disabling2FA)."""
        ...
