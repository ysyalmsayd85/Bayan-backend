from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.library_repo import LibraryRepo
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Ok, Result


@dataclass(frozen=True)
class StatEntry:
    key: str
    label: str
    value: int


@dataclass(frozen=True)
class GetUserStatsInput:
    user_id: UserId


@dataclass(frozen=True)
class GetUserStatsOutput:
    stats: list[StatEntry] = field(default_factory=list)


class GetUserStatsUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        book_request_repo: BookRequestRepo,
        library_repo: LibraryRepo,
    ) -> None:
        self._user_repo = user_repo
        self._book_request_repo = book_request_repo
        self._library_repo = library_repo

    async def __call__(self, input_dto: GetUserStatsInput) -> Result[GetUserStatsOutput, AppError]:
        stats: list[StatEntry] = []

        profile_result = await self._user_repo.get_user_preferences(input_dto.user_id)
        if profile_result.is_ok():
            profile = profile_result.unwrap()
            stats.append(StatEntry(key="downloads", label="Downloads", value=profile.total_downloads))
            stats.append(StatEntry(key="total_actions", label="Total Actions", value=profile.total_actions))
            stats.append(StatEntry(key="pending_requests", label="Pending Requests", value=profile.pending_requests))
        else:
            stats.append(StatEntry(key="downloads", label="Downloads", value=0))
            stats.append(StatEntry(key="total_actions", label="Total Actions", value=0))
            stats.append(StatEntry(key="pending_requests", label="Pending Requests", value=0))

        requests_result = await self._book_request_repo.count_by_user(input_dto.user_id)
        if requests_result.is_ok():
            stats.append(StatEntry(key="requests", label="Requests", value=requests_result.unwrap()))
        else:
            stats.append(StatEntry(key="requests", label="Requests", value=0))

        saved_result = await self._library_repo.count_saved_books(input_dto.user_id)
        saved_books = saved_result.unwrap() if saved_result.is_ok() else 0
        stats.append(StatEntry(key="saved_books", label="Saved Books", value=saved_books))

        return Ok(GetUserStatsOutput(stats=stats))
