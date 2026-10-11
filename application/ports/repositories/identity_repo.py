"""IdentityRepo — outbound repository port for UserIdentity.

BAYAN AUTH MIGRATION — Phase 3
───────────────────────────────
Manages linked identities that connect a central UserId to
provider-specific identifiers (TelegramId, GoogleSub, etc.).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.user_identity import UserIdentity
from shared.errors import AppError
from shared.ids import IdentityId, UserId
from shared.result import Result

__all__ = ["IdentityRepo"]


@runtime_checkable
class IdentityRepo(Protocol):
    """Outbound port: persistence for ``UserIdentity`` records."""

    async def get_by_id(
        self,
        identity_id: IdentityId,
    ) -> Result[UserIdentity, AppError]:
        """Fetch a single identity by its primary key.

        Returns
        -------
        ``Ok(UserIdentity)``
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no identity with this ID.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_by_provider(
        self,
        provider: str,
        provider_identity: str,
    ) -> Result[UserIdentity, AppError]:
        """Look up an identity by its provider and provider-specific ID.

        This is the primary lookup for authentication flows — given a
        Telegram ID or Google sub, find the linked identity.

        Returns
        -------
        ``Ok(UserIdentity)``
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no identity for this provider pair.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_by_user_id(
        self,
        user_id: UserId,
    ) -> Result[list[UserIdentity], AppError]:
        """Return all identities linked to a given central user.

        Returns
        -------
        ``Ok(list[UserIdentity])``
            All linked identities.  Empty list when none are linked.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def save(
        self,
        identity: UserIdentity,
    ) -> Result[None, AppError]:
        """Persist a ``UserIdentity`` — insert if new, update if existing.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.CONFLICT``    — provider + provider_identity
              uniqueness violation.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def delete(
        self,
        identity_id: IdentityId,
    ) -> Result[None, AppError]:
        """Remove a ``UserIdentity`` by its primary key.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no identity with this ID.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_all_by_provider(
        self,
        provider: str,
    ) -> Result[list[UserIdentity], AppError]:
        """Return all identities for a given provider (e.g. all Telegram links).

        BAYAN AUTH MIGRATION — Phase 10
        ───────────────────────────────
        Used by ``RefreshProviderDataUseCase`` to batch-refresh provider
        data (usernames, avatars) for every linked identity.

        Returns
        -------
        ``Ok(list[UserIdentity])``
            All identities for the given provider.  Empty list when
            none exist.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...
