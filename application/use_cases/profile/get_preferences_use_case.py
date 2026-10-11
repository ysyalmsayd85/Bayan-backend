"""Use Case: Get user preferences.

Phase 3.6 — GET /users/me/preferences
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class GetPreferencesInput:
    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class GetPreferencesOutput:
    prefs: dict = field(default_factory=dict)


DEFAULT_PREFS: dict = {
    "preferred_style": "عادي",
    "favorite_genre": None,
    "reading_history": True,
    "usage_data": True,
    "personalized_ads": False,
    "share_reading": True,
    "save_history": True,
    "use_recommendations": True,
    "show_activity": False,
}


class GetPreferencesUseCase:
    """Return the user's preferences from user_profiles.preferences JSONB."""

    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(
        self,
        input_dto: GetPreferencesInput,
    ) -> Result[GetPreferencesOutput, AppError]:
        result = await self._user_repo.get_user_preferences(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        profile = result.unwrap()
        prefs = {**DEFAULT_PREFS, **profile.preferences}
        prefs["preferred_style"] = profile.preferred_style
        prefs["favorite_genre"] = profile.favorite_genre
        return Ok(GetPreferencesOutput(prefs=prefs))
