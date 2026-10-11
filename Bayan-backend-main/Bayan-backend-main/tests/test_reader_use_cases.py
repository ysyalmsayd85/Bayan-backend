from __future__ import annotations

import uuid
from datetime import UTC, datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from application.use_cases.reader.add_bookmark_use_case import (
    AddBookmarkInput,
    AddBookmarkOutput,
    AddBookmarkUseCase,
)
from application.use_cases.reader.add_note_use_case import (
    AddNoteInput,
    AddNoteOutput,
    AddNoteUseCase,
)
from application.use_cases.reader.delete_bookmark_use_case import (
    DeleteBookmarkInput,
    DeleteBookmarkUseCase,
)
from application.use_cases.reader.delete_note_anchor_use_case import (
    DeleteNoteAnchorInput,
    DeleteNoteAnchorUseCase,
)
from application.use_cases.reader.delete_note_use_case import (
    DeleteNoteInput,
    DeleteNoteUseCase,
)
from application.use_cases.reader.get_book_content_use_case import (
    ChapterOut,
    GetBookContentInput,
    GetBookContentOutput,
    GetBookContentUseCase,
    ParagraphOut,
)
from application.use_cases.reader.get_bookmarks_use_case import (
    BookmarkEntry,
    GetBookmarksInput,
    GetBookmarksOutput,
    GetBookmarksUseCase,
)
from application.use_cases.reader.get_note_anchor_use_case import (
    GetNoteAnchorInput,
    GetNoteAnchorUseCase,
)
from application.use_cases.reader.get_notes_use_case import (
    GetNotesInput,
    GetNotesOutput,
    GetNotesUseCase,
    NoteEntry,
)
from application.use_cases.reader.update_note_use_case import (
    UpdateNoteInput,
    UpdateNoteOutput,
    UpdateNoteUseCase,
)
from application.use_cases.reader.upsert_note_anchor_use_case import (
    UpsertNoteAnchorInput,
    UpsertNoteAnchorUseCase,
)
from domain.entities.book_content import BookContent, Chapter, Paragraph
from domain.entities.bookmark import Bookmark
from domain.entities.reader_note import ReaderNote
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok

pytestmark = pytest.mark.asyncio


# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def reader_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def book_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def add_bookmark_uc(reader_repo: AsyncMock) -> AddBookmarkUseCase:
    return AddBookmarkUseCase(reader_repo)


@pytest.fixture
def add_note_uc(reader_repo: AsyncMock) -> AddNoteUseCase:
    return AddNoteUseCase(reader_repo)


@pytest.fixture
def delete_bookmark_uc(reader_repo: AsyncMock) -> DeleteBookmarkUseCase:
    return DeleteBookmarkUseCase(reader_repo)


@pytest.fixture
def delete_note_uc(reader_repo: AsyncMock) -> DeleteNoteUseCase:
    return DeleteNoteUseCase(reader_repo)


@pytest.fixture
def update_note_uc(reader_repo: AsyncMock) -> UpdateNoteUseCase:
    return UpdateNoteUseCase(reader_repo)


@pytest.fixture
def get_note_anchor_uc(reader_repo: AsyncMock) -> GetNoteAnchorUseCase:
    return GetNoteAnchorUseCase(reader_repo)


@pytest.fixture
def upsert_note_anchor_uc(reader_repo: AsyncMock) -> UpsertNoteAnchorUseCase:
    return UpsertNoteAnchorUseCase(reader_repo)


@pytest.fixture
def delete_note_anchor_uc(reader_repo: AsyncMock) -> DeleteNoteAnchorUseCase:
    return DeleteNoteAnchorUseCase(reader_repo)


@pytest.fixture
def get_book_content_uc(reader_repo: AsyncMock, book_repo: AsyncMock) -> GetBookContentUseCase:
    return GetBookContentUseCase(reader_repo, book_repo)


@pytest.fixture
def get_bookmarks_uc(reader_repo: AsyncMock) -> GetBookmarksUseCase:
    return GetBookmarksUseCase(reader_repo)


@pytest.fixture
def get_notes_uc(reader_repo: AsyncMock) -> GetNotesUseCase:
    return GetNotesUseCase(reader_repo)


# ── Helpers ────────────────────────────────────────────────────────────────


_USER_ID = UserId("u1")
_BOOK_ID = 1
_PAGE = 7
_FAKE_UUID = uuid.UUID("00000000-0000-0000-0000-000000000001")
_FAKE_UUID_HEX = _FAKE_UUID.hex


# ═══════════════════════════════════════════════════════════════════════════
# 1. AddBookmarkUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestAddBookmarkUseCase:
    async def test_success(self, add_bookmark_uc: AddBookmarkUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.add_bookmark.return_value = Ok(object())

        with patch.object(uuid, "uuid4", return_value=_FAKE_UUID):
            result = await add_bookmark_uc(
                AddBookmarkInput(user_id=_USER_ID, book_id=_BOOK_ID, page=_PAGE, label="my label")
            )

        assert isinstance(result, Ok)
        output: AddBookmarkOutput = result.unwrap()
        assert output.id == _FAKE_UUID_HEX
        assert output.page == _PAGE
        assert output.label == "my label"
        assert isinstance(output.created_at, str) and len(output.created_at) > 0

        reader_repo.add_bookmark.assert_awaited_once()
        bookmark: Bookmark = reader_repo.add_bookmark.await_args.args[0]
        assert isinstance(bookmark, Bookmark)
        assert bookmark.id == _FAKE_UUID_HEX
        assert bookmark.user_id == _USER_ID
        assert bookmark.book_id == _BOOK_ID
        assert bookmark.page == _PAGE
        assert bookmark.label == "my label"

    async def test_repo_error(self, add_bookmark_uc: AddBookmarkUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.add_bookmark.return_value = Err(AppError.UNAVAILABLE)

        with patch.object(uuid, "uuid4", return_value=_FAKE_UUID):
            result = await add_bookmark_uc(AddBookmarkInput(user_id=_USER_ID, book_id=_BOOK_ID, page=_PAGE))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════════
# 2. AddNoteUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestAddNoteUseCase:
    async def test_success(self, add_note_uc: AddNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.add_note.return_value = Ok(object())

        with patch.object(uuid, "uuid4", return_value=_FAKE_UUID):
            result = await add_note_uc(
                AddNoteInput(
                    user_id=_USER_ID,
                    book_id=_BOOK_ID,
                    page=_PAGE,
                    quote="a quote",
                    note="a note",
                    color="green",
                )
            )

        assert isinstance(result, Ok)
        output: AddNoteOutput = result.unwrap()
        assert output.id == _FAKE_UUID_HEX
        assert output.page == _PAGE
        assert output.quote == "a quote"
        assert output.note == "a note"
        assert output.color == "green"
        assert isinstance(output.created_at, str) and len(output.created_at) > 0

        reader_repo.add_note.assert_awaited_once()
        note: ReaderNote = reader_repo.add_note.await_args.args[0]
        assert isinstance(note, ReaderNote)
        assert note.id == _FAKE_UUID_HEX
        assert note.user_id == _USER_ID
        assert note.book_id == _BOOK_ID
        assert note.page == _PAGE
        assert note.quote == "a quote"
        assert note.note == "a note"
        assert note.color == "green"

    async def test_default_color(self, add_note_uc: AddNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.add_note.return_value = Ok(object())

        with patch.object(uuid, "uuid4", return_value=_FAKE_UUID):
            result = await add_note_uc(AddNoteInput(user_id=_USER_ID, book_id=_BOOK_ID, page=_PAGE))

        assert isinstance(result, Ok)
        output: AddNoteOutput = result.unwrap()
        assert output.color == "yellow"
        assert output.quote == ""

        note: ReaderNote = reader_repo.add_note.await_args.args[0]
        assert note.color == "yellow"

    async def test_repo_error(self, add_note_uc: AddNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.add_note.return_value = Err(AppError.UNAVAILABLE)

        with patch.object(uuid, "uuid4", return_value=_FAKE_UUID):
            result = await add_note_uc(AddNoteInput(user_id=_USER_ID, book_id=_BOOK_ID, page=_PAGE))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════════
# 3. DeleteBookmarkUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestDeleteBookmarkUseCase:
    async def test_success(self, delete_bookmark_uc: DeleteBookmarkUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.delete_bookmark.return_value = Ok(None)
        bookmark_id = "bm-1"

        result = await delete_bookmark_uc(DeleteBookmarkInput(bookmark_id=bookmark_id, user_id=_USER_ID))

        assert isinstance(result, Ok)
        assert result.unwrap() is None
        reader_repo.delete_bookmark.assert_awaited_once_with(bookmark_id, _USER_ID)

    async def test_repo_error(self, delete_bookmark_uc: DeleteBookmarkUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.delete_bookmark.return_value = Err(AppError.UNAVAILABLE)

        result = await delete_bookmark_uc(DeleteBookmarkInput(bookmark_id="bm-1", user_id=_USER_ID))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════════
# 4. DeleteNoteUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestDeleteNoteUseCase:
    async def test_success(self, delete_note_uc: DeleteNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.delete_note.return_value = Ok(None)
        note_id = "n-1"

        result = await delete_note_uc(DeleteNoteInput(note_id=note_id, user_id=_USER_ID))

        assert isinstance(result, Ok)
        assert result.unwrap() is None
        reader_repo.delete_note.assert_awaited_once_with(note_id, _USER_ID)

    async def test_repo_error(self, delete_note_uc: DeleteNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.delete_note.return_value = Err(AppError.UNAVAILABLE)

        result = await delete_note_uc(DeleteNoteInput(note_id="n-1", user_id=_USER_ID))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════════
# 4b. UpdateNoteUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestUpdateNoteUseCase:
    async def test_success_updates_color(self, update_note_uc: UpdateNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.update_note.return_value = Ok(
            ReaderNote(
                id="n-1",
                user_id=_USER_ID,
                book_id=_BOOK_ID,
                page=_PAGE,
                quote="q",
                note="n",
                color="green",
                created_at=datetime.now(UTC),
            )
        )

        result = await update_note_uc(UpdateNoteInput(user_id=_USER_ID, book_id=_BOOK_ID, note_id="n-1", color="green"))

        assert isinstance(result, Ok)
        output: UpdateNoteOutput = result.unwrap()
        assert output.id == "n-1"
        assert output.color == "green"
        reader_repo.update_note.assert_awaited_once()
        kwargs = reader_repo.update_note.await_args.kwargs
        assert kwargs["color"] == "green"
        assert kwargs["note_id"] == "n-1"

    async def test_repo_error(self, update_note_uc: UpdateNoteUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.update_note.return_value = Err(AppError.NOT_FOUND)

        result = await update_note_uc(
            UpdateNoteInput(user_id=_USER_ID, book_id=_BOOK_ID, note_id="missing", color="red")
        )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND


# ═══════════════════════════════════════════════════════════════════════════
# 4c. Note anchor use cases
# ═══════════════════════════════════════════════════════════════════════════


class TestGetNoteAnchorUseCase:
    async def test_with_anchor(self, get_note_anchor_uc: GetNoteAnchorUseCase, reader_repo: AsyncMock) -> None:
        from domain.entities.reader_note import NoteAnchor

        reader_repo.get_note_anchor.return_value = Ok(NoteAnchor(paragraph_index=3, start_offset=1, end_offset=5))

        result = await get_note_anchor_uc(GetNoteAnchorInput(note_id="n-1", user_id=_USER_ID))

        assert isinstance(result, Ok)
        anchor = result.unwrap()
        assert anchor is not None
        assert anchor.paragraph_index == 3
        assert anchor.start_offset == 1
        assert anchor.end_offset == 5
        reader_repo.get_note_anchor.assert_awaited_once_with("n-1", _USER_ID)

    async def test_without_anchor(self, get_note_anchor_uc: GetNoteAnchorUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.get_note_anchor.return_value = Ok(None)

        result = await get_note_anchor_uc(GetNoteAnchorInput(note_id="n-1", user_id=_USER_ID))

        assert isinstance(result, Ok)
        assert result.unwrap() is None


class TestUpsertNoteAnchorUseCase:
    async def test_success(self, upsert_note_anchor_uc: UpsertNoteAnchorUseCase, reader_repo: AsyncMock) -> None:
        from domain.entities.reader_note import NoteAnchor

        reader_repo.upsert_note_anchor.return_value = Ok(NoteAnchor(paragraph_index=2, start_offset=0, end_offset=4))

        result = await upsert_note_anchor_uc(
            UpsertNoteAnchorInput(
                note_id="n-1",
                user_id=_USER_ID,
                paragraph_index=2,
                start_offset=0,
                end_offset=4,
            )
        )

        assert isinstance(result, Ok)
        anchor = result.unwrap()
        assert anchor.end_offset == 4
        reader_repo.upsert_note_anchor.assert_awaited_once()
        stored = reader_repo.upsert_note_anchor.await_args.args[2]
        assert stored.paragraph_index == 2

    async def test_repo_error(self, upsert_note_anchor_uc: UpsertNoteAnchorUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.upsert_note_anchor.return_value = Err(AppError.NOT_FOUND)

        result = await upsert_note_anchor_uc(
            UpsertNoteAnchorInput(
                note_id="missing",
                user_id=_USER_ID,
                paragraph_index=0,
                start_offset=0,
                end_offset=1,
            )
        )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND


class TestDeleteNoteAnchorUseCase:
    async def test_success(self, delete_note_anchor_uc: DeleteNoteAnchorUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.delete_note_anchor.return_value = Ok(None)

        result = await delete_note_anchor_uc(DeleteNoteAnchorInput(note_id="n-1", user_id=_USER_ID))

        assert isinstance(result, Ok)
        assert result.unwrap() is None
        reader_repo.delete_note_anchor.assert_awaited_once_with("n-1", _USER_ID)

    async def test_repo_error(self, delete_note_anchor_uc: DeleteNoteAnchorUseCase, reader_repo: AsyncMock) -> None:
        reader_repo.delete_note_anchor.return_value = Err(AppError.NOT_FOUND)

        result = await delete_note_anchor_uc(DeleteNoteAnchorInput(note_id="missing", user_id=_USER_ID))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND


# ═══════════════════════════════════════════════════════════════════════════
# 5. GetBookContentUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestGetBookContentUseCase:
    async def test_success_with_content(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        content = BookContent(
            book_id="b1",
            paragraphs=[Paragraph(index=0, text="hello", page=1)],
            total_paragraphs=1,
            chapters=[Chapter(title="Ch1", start_index=0)],
        )
        reader_repo.get_book_content.return_value = Ok(content)

        result = await get_book_content_uc(GetBookContentInput(book_id=42))

        assert isinstance(result, Ok)
        output: GetBookContentOutput = result.unwrap()
        assert len(output.paragraphs) == 1
        assert output.paragraphs[0] == ParagraphOut(index=0, text="hello", page=1)
        assert output.total_paragraphs == 1
        assert output.chapters == [ChapterOut(title="Ch1", start_index=0)]
        book_repo.get_by_id.assert_awaited_once_with(BookId(42))

    async def test_book_not_found_is_err(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        result = await get_book_content_uc(GetBookContentInput(book_id="42"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
        reader_repo.get_book_content.assert_not_called()

    async def test_book_not_found_none(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(None)

        result = await get_book_content_uc(GetBookContentInput(book_id="42"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
        reader_repo.get_book_content.assert_not_called()

    async def test_no_content_returns_ok_none(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        reader_repo.get_book_content.return_value = Ok(None)

        result = await get_book_content_uc(GetBookContentInput(book_id="42"))

        assert isinstance(result, Ok)
        assert result.unwrap() is None

    async def test_repo_error_on_book_check(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Err(AppError.UNAVAILABLE)

        result = await get_book_content_uc(GetBookContentInput(book_id="42"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
        reader_repo.get_book_content.assert_not_called()

    async def test_repo_error_on_content_fetch(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        reader_repo.get_book_content.return_value = Err(AppError.INTERNAL)

        result = await get_book_content_uc(GetBookContentInput(book_id="42"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_range_slice_returns_window(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        content = BookContent(
            book_id="b1",
            paragraphs=[Paragraph(index=i, text=f"p{i}", page=i + 1) for i in range(5)],
            total_paragraphs=5,
            chapters=[
                Chapter(title="Ch0", start_index=0),
                Chapter(title="Ch2", start_index=2),
                Chapter(title="Ch4", start_index=4),
            ],
        )
        reader_repo.get_book_content.return_value = Ok(content)

        result = await get_book_content_uc(GetBookContentInput(book_id=42, from_index=2, to_index=4))

        assert isinstance(result, Ok)
        output: GetBookContentOutput = result.unwrap()
        assert [p.index for p in output.paragraphs] == [2, 3, 4]
        assert [c.title for c in output.chapters] == ["Ch2", "Ch4"]
        assert output.total_paragraphs == 5

    async def test_range_to_beyond_total_clamps(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        content = BookContent(
            book_id="b1",
            paragraphs=[Paragraph(index=i, text=f"p{i}", page=i + 1) for i in range(3)],
            total_paragraphs=3,
            chapters=[Chapter(title="Ch0", start_index=0)],
        )
        reader_repo.get_book_content.return_value = Ok(content)

        result = await get_book_content_uc(GetBookContentInput(book_id=42, from_index=1, to_index=999))

        assert isinstance(result, Ok)
        output: GetBookContentOutput = result.unwrap()
        assert [p.index for p in output.paragraphs] == [1, 2]
        assert output.total_paragraphs == 3

    async def test_range_from_beyond_total_is_empty(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        content = BookContent(
            book_id="b1",
            paragraphs=[Paragraph(index=i, text=f"p{i}", page=i + 1) for i in range(3)],
            total_paragraphs=3,
            chapters=[Chapter(title="Ch0", start_index=0)],
        )
        reader_repo.get_book_content.return_value = Ok(content)

        result = await get_book_content_uc(GetBookContentInput(book_id=42, from_index=10))

        assert isinstance(result, Ok)
        output: GetBookContentOutput = result.unwrap()
        assert output.paragraphs == []
        assert output.chapters == []

    async def test_range_from_gt_to_is_invalid(
        self,
        get_book_content_uc: GetBookContentUseCase,
        reader_repo: AsyncMock,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id.return_value = Ok(object())
        reader_repo.get_book_content.return_value = Ok(None)

        result = await get_book_content_uc(GetBookContentInput(book_id=42, from_index=5, to_index=2))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_ARGUMENT
        reader_repo.get_book_content.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════════
# 6. GetBookmarksUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestGetBookmarksUseCase:
    async def test_success_with_bookmarks(
        self,
        get_bookmarks_uc: GetBookmarksUseCase,
        reader_repo: AsyncMock,
    ) -> None:
        now = datetime.now(UTC)
        bookmark = Bookmark(
            id="bm-1",
            user_id=_USER_ID,
            book_id=_BOOK_ID,
            page=1,
            label="a",
            created_at=now,
        )
        reader_repo.get_bookmarks.return_value = Ok([bookmark])

        result = await get_bookmarks_uc(GetBookmarksInput(user_id=_USER_ID, book_id=_BOOK_ID))

        assert isinstance(result, Ok)
        output: GetBookmarksOutput = result.unwrap()
        assert output.total == 1
        assert output.bookmarks == [BookmarkEntry(id="bm-1", page=1, label="a", created_at=now.isoformat())]
        reader_repo.get_bookmarks.assert_awaited_once_with(_USER_ID, _BOOK_ID)

    async def test_empty_results(
        self,
        get_bookmarks_uc: GetBookmarksUseCase,
        reader_repo: AsyncMock,
    ) -> None:
        reader_repo.get_bookmarks.return_value = Ok([])

        result = await get_bookmarks_uc(GetBookmarksInput(user_id=_USER_ID, book_id=_BOOK_ID))

        assert isinstance(result, Ok)
        output: GetBookmarksOutput = result.unwrap()
        assert output.total == 0
        assert output.bookmarks == []

    async def test_repo_error(
        self,
        get_bookmarks_uc: GetBookmarksUseCase,
        reader_repo: AsyncMock,
    ) -> None:
        reader_repo.get_bookmarks.return_value = Err(AppError.UNAVAILABLE)

        result = await get_bookmarks_uc(GetBookmarksInput(user_id=_USER_ID, book_id=_BOOK_ID))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════════
# 7. GetNotesUseCase
# ═══════════════════════════════════════════════════════════════════════════


class TestGetNotesUseCase:
    async def test_success_with_notes(
        self,
        get_notes_uc: GetNotesUseCase,
        reader_repo: AsyncMock,
    ) -> None:
        now = datetime.now(UTC)
        note = ReaderNote(
            id="n-1",
            user_id=_USER_ID,
            book_id=_BOOK_ID,
            page=1,
            quote="q",
            note="n",
            color="pink",
            created_at=now,
        )
        reader_repo.get_notes.return_value = Ok([note])

        result = await get_notes_uc(GetNotesInput(user_id=_USER_ID, book_id=_BOOK_ID))

        assert isinstance(result, Ok)
        output: GetNotesOutput = result.unwrap()
        assert output.total == 1
        assert output.notes == [
            NoteEntry(id="n-1", page=1, quote="q", note="n", color="pink", created_at=now.isoformat())
        ]
        reader_repo.get_notes.assert_awaited_once_with(_USER_ID, _BOOK_ID)

    async def test_empty_results(
        self,
        get_notes_uc: GetNotesUseCase,
        reader_repo: AsyncMock,
    ) -> None:
        reader_repo.get_notes.return_value = Ok([])

        result = await get_notes_uc(GetNotesInput(user_id=_USER_ID, book_id=_BOOK_ID))

        assert isinstance(result, Ok)
        output: GetNotesOutput = result.unwrap()
        assert output.total == 0
        assert output.notes == []

    async def test_repo_error(
        self,
        get_notes_uc: GetNotesUseCase,
        reader_repo: AsyncMock,
    ) -> None:
        reader_repo.get_notes.return_value = Err(AppError.UNAVAILABLE)

        result = await get_notes_uc(GetNotesInput(user_id=_USER_ID, book_id=_BOOK_ID))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE
