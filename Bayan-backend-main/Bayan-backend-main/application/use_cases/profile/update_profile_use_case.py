from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.user_repo import UserRepo
from domain.entities.user import User
from domain.entities.user_profile import UserProfile
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class UpdateProfileInput:
    user_id: UserId
    name: str | None = None
    avatar_url: str | None = None
    bio: str | None = None


@dataclass(frozen=True)
class UpdateProfileOutput:
    name: str
    avatar_url: str | None
    bio: str | None


class UpdateProfileUseCase:
    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(self, input_dto: UpdateProfileInput) -> Result[UpdateProfileOutput, AppError]:
        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())

        user = user_result.unwrap()
        name = input_dto.name if input_dto.name is not None else user.display_name
        avatar_url = input_dto.avatar_url if input_dto.avatar_url is not None else user.avatar_url

        profile = user.profile
        if input_dto.bio is not None:
            profile_result = await self._user_repo.get_user_preferences(input_dto.user_id)
            if profile_result.is_ok():
                existing = profile_result.unwrap()
                profile = UserProfile(
                    tenant_id=existing.tenant_id,
                    user_id=existing.user_id,
                    bio=input_dto.bio,
                    preferred_style=existing.preferred_style,
                    favorite_genre=existing.favorite_genre,
                    created_at=existing.created_at,
                    username=existing.username,
                    full_name=existing.full_name,
                    first_seen=existing.first_seen,
                    last_seen=existing.last_seen,
                    total_actions=existing.total_actions,
                    total_downloads=existing.total_downloads,
                    pending_requests=existing.pending_requests,
                )

        updated_user = User(
            tenant_id=user.tenant_id,
            id=user.id,
            display_name=name,
            avatar_url=avatar_url,
            email=user.email,
            email_verified=user.email_verified,
            password_hash=user.password_hash,
            status=user.status,
            language=user.language,
            created_at=user.created_at,
            updated_at=user.updated_at,
            deleted_at=user.deleted_at,
            profile=profile,
        )

        save_result = await self._user_repo.save(updated_user)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        return Ok(
            UpdateProfileOutput(
                name=name,
                avatar_url=avatar_url,
                bio=input_dto.bio,
            )
        )
