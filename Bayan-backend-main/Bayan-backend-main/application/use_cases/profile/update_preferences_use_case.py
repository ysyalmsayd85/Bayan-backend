"""Use Case: Update user preferences.

Phase 3.6 — PUT /users/me/preferences
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.user_repo import UserRepo
from domain.entities.user_profile import UserProfile
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdatePreferencesInput:
    user_id: UserId
    prefs: dict


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdatePreferencesOutput:
    prefs: dict


class UpdatePreferencesUseCase:
    """Update the user's preferences in user_profiles.preferences JSONB."""

    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(
        self,
        input_dto: UpdatePreferencesInput,
    ) -> Result[UpdatePreferencesOutput, AppError]:
        result = await self._user_repo.get_user_preferences(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())

        existing = result.unwrap()

        merged_prefs = {
            **(existing.preferences or {}),
            **(input_dto.prefs),
        }

        updated_profile = UserProfile(
            tenant_id=existing.tenant_id,
            user_id=existing.user_id,
            bio=existing.bio,
            preferred_style=merged_prefs.get("preferred_style", existing.preferred_style),
            favorite_genre=merged_prefs.get("favorite_genre", existing.favorite_genre),
            preferences=merged_prefs,
            created_at=existing.created_at,
            username=existing.username,
            full_name=existing.full_name,
            first_seen=existing.first_seen,
            last_seen=existing.last_seen,
            total_actions=existing.total_actions,
            total_downloads=existing.total_downloads,
            pending_requests=existing.pending_requests,
        )

        save_result = await self._user_repo.save_user_preferences(
            input_dto.user_id,
            updated_profile,
        )
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        return Ok(UpdatePreferencesOutput(prefs=merged_prefs))
