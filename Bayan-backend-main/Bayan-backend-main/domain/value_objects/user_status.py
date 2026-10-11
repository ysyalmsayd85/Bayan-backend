"""user_status.py — User account status value object.

BAYAN AUTH MIGRATION
────────────────────
Represents the lifecycle status of a central user account.
"""

from __future__ import annotations

from enum import Enum, auto

__all__ = ["UserStatus"]


class UserStatus(Enum):
    """Account lifecycle status.

    UNVERIFIED
        Email not yet verified — registration incomplete.
    ACTIVE
        Normal operating state — the account is fully functional.
    BANNED
        Account has been suspended by an admin — no access permitted.
    PENDING_DELETION
        User requested deletion; 30-day grace period is active.
        The account can be restored by logging in during this window.
    """

    UNVERIFIED = auto()
    ACTIVE = auto()
    BANNED = auto()
    PENDING_DELETION = auto()
