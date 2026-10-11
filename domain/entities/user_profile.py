"""UserProfile — preferences and usage statistics for a User.

BAYAN AUTH MIGRATION
────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class UserProfile:
    """Preferences and derived usage statistics for a User."""

    # ── Tenant ────────────────────────────────────────────────
    tenant_id: TenantId

    # ── Link to central User ──────────────────────────────────
    user_id: UserId

    # ── Persistent preferences (users_profiles) ───────────────
    bio: str | None = None
    preferred_style: str = "عادي"
    favorite_genre: str | None = None
    preferences: dict = field(default_factory=dict)
    created_at: UtcDatetime = field(default_factory=utc_now)

    # ── Telegram identity (from users_logs aggregation) ───────
    username: str | None = None
    full_name: str | None = None

    # ── Activity stats ────────────────────────────────────────
    first_seen: UtcDatetime | None = None
    last_seen: UtcDatetime | None = None
    total_actions: int = 0
    total_downloads: int = 0
    pending_requests: int = 0
