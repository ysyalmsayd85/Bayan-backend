"""IdentityResolver — Anti-Corruption Layer (ACL) port.

BAYAN AUTH MIGRATION — Phase 11, Batch 11.B
────────────────────────────────────────────
Translates between the legacy world (telegram_id, google_sub) and the
new central UserId world.  Legacy use-cases, repositories, and handlers
inject this port instead of directly querying the old ``users`` table
by provider ID.

The golden rule: this is the LAST point where provider-specific IDs
(TelegramId, GoogleSub) appear.  Every layer above this speaks UserId.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.ids import GoogleSub, TelegramId, UserId
from shared.result import Result

__all__ = ["IdentityResolver", "IdentityResolverPort"]


@runtime_checkable
class IdentityResolverPort(Protocol):
    """ACL bridge: resolves legacy provider identifiers to central UserId.

    Implementations query the new auth tables (``user_identities``) and
    MAY fall back to the legacy ``users`` table for pre-migration data.
    """

    async def resolve_telegram(self, telegram_id: TelegramId) -> Result[UserId, AppError]:
        """Resolve a Telegram ID to the central UserId.

        Returns ``Err(AppError.NOT_FOUND)`` when no user is linked to
        this Telegram ID.
        """
        ...

    async def resolve_google(self, google_sub: GoogleSub) -> Result[UserId, AppError]:
        """Resolve a Google sub to the central UserId.

        Returns ``Err(AppError.NOT_FOUND)`` when no user is linked to
        this Google sub.
        """
        ...

    async def user_exists(self, user_id: UserId) -> Result[bool, AppError]:
        """Check whether a central UserId exists in the system.

        Returns ``Ok(True)`` or ``Ok(False)`` on success.
        ``Err(AppError.UNAVAILABLE)`` on transient storage failure.
        """
        ...


# Type alias for convenience — both names refer to the same protocol
IdentityResolver = IdentityResolverPort
