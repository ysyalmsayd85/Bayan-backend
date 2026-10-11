from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.collection import Collection
from domain.entities.recently_viewed import RecentlyViewed
from domain.entities.saved_book import SavedBook
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class LibraryRepo(Protocol):
    """Outbound port: personal library persistence.

    Covers saved books, collections, collection_books, and recently_viewed.
    """

    # ── Saved books ────────────────────────────────────────────

    async def get_saved_books(self, user_id: UserId) -> Result[list[SavedBook], AppError]: ...

    async def save_book(self, user_id: UserId, book_id: int) -> Result[None, AppError]: ...

    async def unsave_book(self, user_id: UserId, book_id: int) -> Result[None, AppError]: ...

    async def is_book_saved(self, user_id: UserId, book_id: int) -> Result[bool, AppError]: ...

    async def count_saved_books(self, user_id: UserId) -> Result[int, AppError]: ...

    # ── Collections ────────────────────────────────────────────

    async def get_collections(self, user_id: UserId) -> Result[list[Collection], AppError]: ...

    async def get_collection(self, collection_id: str) -> Result[Collection, AppError]: ...

    async def create_collection(self, collection: Collection) -> Result[Collection, AppError]: ...

    async def update_collection(
        self,
        collection_id: str,
        name: str | None,
        description: str | None,
    ) -> Result[None, AppError]: ...

    async def delete_collection(self, collection_id: str) -> Result[None, AppError]: ...

    async def add_book_to_collection(
        self,
        collection_id: str,
        book_id: int,
    ) -> Result[None, AppError]: ...

    async def remove_book_from_collection(
        self,
        collection_id: str,
        book_id: int,
    ) -> Result[None, AppError]: ...

    async def get_collection_book_count(self, collection_id: str) -> Result[int, AppError]: ...

    async def get_collections_by_book(
        self,
        user_id: UserId,
        book_id: int,
    ) -> Result[list[str], AppError]: ...

    # ── Recently viewed ────────────────────────────────────────

    async def get_recently_viewed(
        self,
        user_id: UserId,
        limit: int = 50,
    ) -> Result[list[RecentlyViewed], AppError]: ...

    async def record_recently_viewed(
        self,
        user_id: UserId,
        book_id: int,
    ) -> Result[None, AppError]: ...

    async def cleanup_old_recently_viewed(
        self,
        user_id: UserId,
        max_entries: int = 50,
    ) -> Result[None, AppError]: ...
