"""Domain Entity — Chat Conversation.

domain/entities/conversation.py
──────────────────────────────────────────────────────────────────────────────
Immutable conversation entity.  A conversation groups messages for a single user.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from shared.ids import ConversationId, UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class Conversation:
    id: ConversationId
    user_id: UserId
    title: str = "New conversation"
    is_pinned: bool = False
    is_archived: bool = False
    created_at: datetime
    updated_at: datetime

    @classmethod
    def new(cls, user_id: UserId, title: str = "New conversation") -> Conversation:
        from shared.ids import mk_conversation_id
        from shared.time_utils import utc_now

        now = utc_now()
        return cls(
            id=mk_conversation_id(),
            user_id=user_id,
            title=title,
            created_at=now,
            updated_at=now,
        )

    def with_title(self, title: str) -> Conversation:
        from dataclasses import replace

        from shared.time_utils import utc_now

        return replace(self, title=title, updated_at=utc_now())

    def with_pinned(self, is_pinned: bool) -> Conversation:
        from dataclasses import replace

        from shared.time_utils import utc_now

        return replace(self, is_pinned=is_pinned, updated_at=utc_now())

    def with_archived(self, is_archived: bool) -> Conversation:
        from dataclasses import replace

        from shared.time_utils import utc_now

        return replace(self, is_archived=is_archived, updated_at=utc_now())
