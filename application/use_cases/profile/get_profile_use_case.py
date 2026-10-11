from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from application.ports.repositories.user_repo import UserRepo
from application.use_cases.billing.get_current_plan_uc import GetCurrentPlanUseCase
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ProfileMembershipOut:
    tenant_id: str
    tier: str
    limits: dict[str, Any]

    @classmethod
    def from_plan(cls, tenant_id: str, tier: TenantTier) -> ProfileMembershipOut:
        return cls(
            tenant_id=tenant_id,
            tier=tier.name.lower(),
            limits={
                "tier": tier.name.lower(),
                "max_books": tier.max_books,
                "max_users": tier.max_users,
                "api_rate_per_minute": tier.api_rate_per_minute,
                "harvester_priority": tier.harvester_priority,
            },
        )


@dataclass(frozen=True)
class GetProfileInput:
    user_id: UserId


@dataclass(frozen=True)
class GetProfileOutput:
    name: str
    email: str | None
    email_verified: bool
    avatar_url: str | None
    bio: str | None
    join_date: str
    membership: ProfileMembershipOut | None = None


class GetProfileUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        current_plan_uc: GetCurrentPlanUseCase,
    ) -> None:
        self._user_repo = user_repo
        self._current_plan_uc = current_plan_uc

    async def __call__(self, input_dto: GetProfileInput) -> Result[GetProfileOutput, AppError]:
        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())

        user = user_result.unwrap()

        profile_result = await self._user_repo.get_user_preferences(input_dto.user_id)
        bio: str | None = None
        if profile_result.is_ok():
            profile = profile_result.unwrap()
            bio = profile.bio

        membership: ProfileMembershipOut | None = None
        if user.tenant_id:
            plan_result = await self._current_plan_uc(user.tenant_id)
            if plan_result.is_ok():
                plan = plan_result.unwrap()
                membership = ProfileMembershipOut.from_plan(
                    tenant_id=str(plan.tenant_id),
                    tier=plan.tier,
                )

        return Ok(
            GetProfileOutput(
                name=user.display_name or "",
                email=user.email,
                email_verified=user.email_verified,
                avatar_url=user.avatar_url,
                bio=bio,
                join_date=user.created_at.isoformat() if user.created_at else "",
                membership=membership,
            )
        )
