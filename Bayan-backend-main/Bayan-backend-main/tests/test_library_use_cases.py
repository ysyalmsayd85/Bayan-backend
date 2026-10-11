# mypy: ignore-errors
"""Tests for all 7 library use cases.

tests/test_library_use_cases.py
─────────────────────────────────
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.use_cases.library.add_book_to_collection_use_case import (
    AddBookToCollectionInput,
    AddBookToCollectionOutput,
    AddBookToCollectionUseCase,
)
from application.use_cases.library.delete_collection_use_case import (
    DeleteCollectionInput,
    DeleteCollectionOutput,
    DeleteCollectionUseCase,
)
from application.use_cases.library.record_recently_viewed_use_case import (
    RecordRecentlyViewedInput,
    RecordRecentlyViewedOutput,
    RecordRecentlyViewedUseCase,
)
from application.use_cases.library.remove_book_from_collection_use_case import (
    RemoveBookFromCollectionInput,
    RemoveBookFromCollectionOutput,
    RemoveBookFromCollectionUseCase,
)
from application.use_cases.library.save_book_use_case import (
    SaveBookInput,
    SaveBookOutput,
    SaveBookUseCase,
)
from application.use_cases.library.unsave_book_use_case import (
    UnsaveBookInput,
    UnsaveBookOutput,
    UnsaveBookUseCase,
)
from application.use_cases.library.update_collection_use_case import (
    UpdateCollectionInput,
    UpdateCollectionOutput,
    UpdateCollectionUseCase,
)
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok

pytestmark = pytest.mark.asyncio

USER_ID = UserId("user-1")
COLLECTION_ID = "col-1"
BOOK_ID = "book-42"


# ── Helpers ───────────────────────────────────────────────────────────────────


def _collection(*, user_id: UserId = USER_ID) -> SimpleNamespace:
    return SimpleNamespace(user_id=user_id)


# ══════════════════════════════════════════════════════════════════════════════
# AddBookToCollectionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestAddBookToCollectionUseCase:
    async def test_success(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.add_book_to_collection.return_value = Ok(None)
        use_case = AddBookToCollectionUseCase(library_repo)

        result = await use_case(
            AddBookToCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Ok)
        assert isinstance(result.value, AddBookToCollectionOutput)
        assert result.value.added is True
        library_repo.get_collection.assert_awaited_once_with(COLLECTION_ID)
        library_repo.add_book_to_collection.assert_awaited_once_with(COLLECTION_ID, BOOK_ID)

    async def test_get_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Err(AppError.INTERNAL)
        use_case = AddBookToCollectionUseCase(library_repo)

        result = await use_case(
            AddBookToCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL

    async def test_forbidden_wrong_owner(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection(user_id=UserId("other-user")))
        use_case = AddBookToCollectionUseCase(library_repo)

        result = await use_case(
            AddBookToCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.FORBIDDEN
        library_repo.add_book_to_collection.assert_not_called()

    async def test_add_book_to_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.add_book_to_collection.return_value = Err(AppError.INTERNAL)
        use_case = AddBookToCollectionUseCase(library_repo)

        result = await use_case(
            AddBookToCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL


# ══════════════════════════════════════════════════════════════════════════════
# DeleteCollectionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestDeleteCollectionUseCase:
    async def test_success(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.delete_collection.return_value = Ok(None)
        use_case = DeleteCollectionUseCase(library_repo)

        result = await use_case(
            DeleteCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Ok)
        assert isinstance(result.value, DeleteCollectionOutput)
        assert result.value.deleted is True
        library_repo.get_collection.assert_awaited_once_with(COLLECTION_ID)
        library_repo.delete_collection.assert_awaited_once_with(COLLECTION_ID)

    async def test_get_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Err(AppError.INTERNAL)
        use_case = DeleteCollectionUseCase(library_repo)

        result = await use_case(
            DeleteCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL

    async def test_forbidden_wrong_owner(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection(user_id=UserId("other-user")))
        use_case = DeleteCollectionUseCase(library_repo)

        result = await use_case(
            DeleteCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.FORBIDDEN
        library_repo.delete_collection.assert_not_called()

    async def test_delete_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.delete_collection.return_value = Err(AppError.INTERNAL)
        use_case = DeleteCollectionUseCase(library_repo)

        result = await use_case(
            DeleteCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL


# ══════════════════════════════════════════════════════════════════════════════
# RecordRecentlyViewedUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestRecordRecentlyViewedUseCase:
    async def test_success(self) -> None:
        book_repo = AsyncMock()
        book_repo.get_by_id.return_value = Ok(SimpleNamespace(id=BookId(42)))
        library_repo = AsyncMock()
        library_repo.record_recently_viewed.return_value = Ok(None)
        library_repo.cleanup_old_recently_viewed.return_value = Ok(None)
        use_case = RecordRecentlyViewedUseCase(library_repo, book_repo)

        result = await use_case(RecordRecentlyViewedInput(user_id=USER_ID, book_id=42))

        assert isinstance(result, Ok)
        assert isinstance(result.value, RecordRecentlyViewedOutput)
        assert result.value.recorded is True
        book_repo.get_by_id.assert_awaited_once_with(BookId(42))
        library_repo.record_recently_viewed.assert_awaited_once_with(USER_ID, 42)
        library_repo.cleanup_old_recently_viewed.assert_awaited_once_with(USER_ID, max_entries=50)

    async def test_book_not_found(self) -> None:
        book_repo = AsyncMock()
        book_repo.get_by_id.return_value = Ok(None)
        library_repo = AsyncMock()
        use_case = RecordRecentlyViewedUseCase(library_repo, book_repo)

        result = await use_case(RecordRecentlyViewedInput(user_id=USER_ID, book_id=42))

        assert isinstance(result, Err)
        assert result.error == AppError.NOT_FOUND

    async def test_book_repo_error(self) -> None:
        book_repo = AsyncMock()
        book_repo.get_by_id.return_value = Err(AppError.INTERNAL)
        library_repo = AsyncMock()
        use_case = RecordRecentlyViewedUseCase(library_repo, book_repo)

        result = await use_case(RecordRecentlyViewedInput(user_id=USER_ID, book_id=42))

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL

    async def test_library_repo_error(self) -> None:
        book_repo = AsyncMock()
        book_repo.get_by_id.return_value = Ok(SimpleNamespace(id=BookId(42)))
        library_repo = AsyncMock()
        library_repo.record_recently_viewed.return_value = Err(AppError.UNAVAILABLE)
        use_case = RecordRecentlyViewedUseCase(library_repo, book_repo)

        result = await use_case(RecordRecentlyViewedInput(user_id=USER_ID, book_id=42))

        assert isinstance(result, Err)
        assert result.error == AppError.UNAVAILABLE
        library_repo.cleanup_old_recently_viewed.assert_not_called()

    async def test_cleanup_error(self) -> None:
        book_repo = AsyncMock()
        book_repo.get_by_id.return_value = Ok(SimpleNamespace(id=BookId(42)))
        library_repo = AsyncMock()
        library_repo.record_recently_viewed.return_value = Ok(None)
        library_repo.cleanup_old_recently_viewed.return_value = Err(AppError.INTERNAL)
        use_case = RecordRecentlyViewedUseCase(library_repo, book_repo)

        result = await use_case(RecordRecentlyViewedInput(user_id=USER_ID, book_id=42))

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL
        library_repo.record_recently_viewed.assert_awaited_once()
        library_repo.cleanup_old_recently_viewed.assert_awaited_once()


# ══════════════════════════════════════════════════════════════════════════════
# RemoveBookFromCollectionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestRemoveBookFromCollectionUseCase:
    async def test_success(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.remove_book_from_collection.return_value = Ok(None)
        use_case = RemoveBookFromCollectionUseCase(library_repo)

        result = await use_case(
            RemoveBookFromCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Ok)
        assert isinstance(result.value, RemoveBookFromCollectionOutput)
        assert result.value.removed is True
        library_repo.get_collection.assert_awaited_once_with(COLLECTION_ID)
        library_repo.remove_book_from_collection.assert_awaited_once_with(COLLECTION_ID, BOOK_ID)

    async def test_get_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Err(AppError.INTERNAL)
        use_case = RemoveBookFromCollectionUseCase(library_repo)

        result = await use_case(
            RemoveBookFromCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL

    async def test_forbidden_wrong_owner(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection(user_id=UserId("other-user")))
        use_case = RemoveBookFromCollectionUseCase(library_repo)

        result = await use_case(
            RemoveBookFromCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.FORBIDDEN
        library_repo.remove_book_from_collection.assert_not_called()

    async def test_remove_book_from_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.remove_book_from_collection.return_value = Err(AppError.INTERNAL)
        use_case = RemoveBookFromCollectionUseCase(library_repo)

        result = await use_case(
            RemoveBookFromCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                book_id=BOOK_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL


# ══════════════════════════════════════════════════════════════════════════════
# SaveBookUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestSaveBookUseCase:
    async def test_saves_when_not_already_saved(self) -> None:
        library_repo = AsyncMock()
        library_repo.is_book_saved.return_value = Ok(False)
        library_repo.save_book.return_value = Ok(None)
        use_case = SaveBookUseCase(library_repo)

        result = await use_case(SaveBookInput(user_id=USER_ID, book_id=BOOK_ID))

        assert isinstance(result, Ok)
        assert isinstance(result.value, SaveBookOutput)
        assert result.value.saved is True
        library_repo.is_book_saved.assert_awaited_once_with(USER_ID, BOOK_ID)
        library_repo.save_book.assert_awaited_once_with(USER_ID, BOOK_ID)

    async def test_idempotency_when_already_saved(self) -> None:
        library_repo = AsyncMock()
        library_repo.is_book_saved.return_value = Ok(True)
        use_case = SaveBookUseCase(library_repo)

        result = await use_case(SaveBookInput(user_id=USER_ID, book_id=BOOK_ID))

        assert isinstance(result, Ok)
        assert isinstance(result.value, SaveBookOutput)
        assert result.value.saved is True
        library_repo.is_book_saved.assert_awaited_once_with(USER_ID, BOOK_ID)
        library_repo.save_book.assert_not_called()

    async def test_is_book_saved_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.is_book_saved.return_value = Err(AppError.INTERNAL)
        use_case = SaveBookUseCase(library_repo)

        result = await use_case(SaveBookInput(user_id=USER_ID, book_id=BOOK_ID))

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL
        library_repo.save_book.assert_not_called()

    async def test_save_book_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.is_book_saved.return_value = Ok(False)
        library_repo.save_book.return_value = Err(AppError.UNAVAILABLE)
        use_case = SaveBookUseCase(library_repo)

        result = await use_case(SaveBookInput(user_id=USER_ID, book_id=BOOK_ID))

        assert isinstance(result, Err)
        assert result.error == AppError.UNAVAILABLE
        library_repo.is_book_saved.assert_awaited_once()
        library_repo.save_book.assert_awaited_once()


# ══════════════════════════════════════════════════════════════════════════════
# UnsaveBookUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestUnsaveBookUseCase:
    async def test_success(self) -> None:
        library_repo = AsyncMock()
        library_repo.unsave_book.return_value = Ok(None)
        use_case = UnsaveBookUseCase(library_repo)

        result = await use_case(UnsaveBookInput(user_id=USER_ID, book_id=BOOK_ID))

        assert isinstance(result, Ok)
        assert isinstance(result.value, UnsaveBookOutput)
        assert result.value.unsaved is True
        library_repo.unsave_book.assert_awaited_once_with(USER_ID, BOOK_ID)

    async def test_repo_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.unsave_book.return_value = Err(AppError.INTERNAL)
        use_case = UnsaveBookUseCase(library_repo)

        result = await use_case(UnsaveBookInput(user_id=USER_ID, book_id=BOOK_ID))

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL
        library_repo.unsave_book.assert_awaited_once_with(USER_ID, BOOK_ID)


# ══════════════════════════════════════════════════════════════════════════════
# UpdateCollectionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestUpdateCollectionUseCase:
    async def test_success(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.update_collection.return_value = Ok(None)
        use_case = UpdateCollectionUseCase(library_repo)

        result = await use_case(
            UpdateCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                name="New name",
                description="New description",
            )
        )

        assert isinstance(result, Ok)
        assert isinstance(result.value, UpdateCollectionOutput)
        assert result.value.updated is True
        library_repo.get_collection.assert_awaited_once_with(COLLECTION_ID)
        library_repo.update_collection.assert_awaited_once_with(
            COLLECTION_ID,
            "New name",
            "New description",
        )

    async def test_success_partial_update(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.update_collection.return_value = Ok(None)
        use_case = UpdateCollectionUseCase(library_repo)

        result = await use_case(
            UpdateCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
                name="Only name",
            )
        )

        assert isinstance(result, Ok)
        assert result.value.updated is True
        library_repo.update_collection.assert_awaited_once_with(
            COLLECTION_ID,
            "Only name",
            None,
        )

    async def test_get_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Err(AppError.INTERNAL)
        use_case = UpdateCollectionUseCase(library_repo)

        result = await use_case(
            UpdateCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.INTERNAL

    async def test_forbidden_wrong_owner(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection(user_id=UserId("other-user")))
        use_case = UpdateCollectionUseCase(library_repo)

        result = await use_case(
            UpdateCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.FORBIDDEN
        library_repo.update_collection.assert_not_called()

    async def test_update_collection_error(self) -> None:
        library_repo = AsyncMock()
        library_repo.get_collection.return_value = Ok(_collection())
        library_repo.update_collection.return_value = Err(AppError.UNAVAILABLE)
        use_case = UpdateCollectionUseCase(library_repo)

        result = await use_case(
            UpdateCollectionInput(
                user_id=USER_ID,
                collection_id=COLLECTION_ID,
            )
        )

        assert isinstance(result, Err)
        assert result.error == AppError.UNAVAILABLE
