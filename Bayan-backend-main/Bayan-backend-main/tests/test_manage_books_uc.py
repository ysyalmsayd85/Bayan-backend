"""Tests for application/admin/manage_books_use_case.py (B-10)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.admin.manage_books_use_case import ManageBooksUseCase
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok


def _make_book(**overrides: object) -> Book:
    base: dict[str, object] = {
        "tenant_id": "t1",
        "id": 1,
        "title": "Original Title",
        "author": "Original Author",
        "description": "desc",
        "tags": "",
        "pub_year": 2000,
        "category_id": 1,
    }
    base.update(overrides)
    return Book(**base)


@pytest.fixture
def book_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def audit_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def use_case(book_repo: AsyncMock, audit_repo: AsyncMock) -> ManageBooksUseCase:
    return ManageBooksUseCase(book_repo, audit_repo)


ACTOR = UserId("admin-1")


class TestUpdateBook:
    async def test_updates_title(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        book_repo.update.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.update_book(actor_id=ACTOR, book_id=1, title="New Title")
        assert result.is_ok()
        updated = result.unwrap().book
        assert updated.title == "New Title"
        assert "title" in result.unwrap().changes

    async def test_absent_field_unchanged(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        book_repo.update.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.update_book(actor_id=ACTOR, book_id=1, pub_year=None)
        assert result.is_ok()
        updated = result.unwrap().book
        assert updated.pub_year is None
        assert updated.title == "Original Title"
        assert "pub_year" in result.unwrap().changes

    async def test_unset_sentinel_unchanged(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        # Calling update_book with NO kwargs is a no-op → INVALID_INPUT.
        book_repo.get_by_id.return_value = Ok(_make_book())
        result = await use_case.update_book(actor_id=ACTOR, book_id=1)
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"

    async def test_rejects_blank_title(self, use_case: ManageBooksUseCase, book_repo: AsyncMock) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        result = await use_case.update_book(actor_id=ACTOR, book_id=1, title="   ")
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"

    async def test_returns_not_found(self, use_case: ManageBooksUseCase, book_repo: AsyncMock) -> None:
        book_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await use_case.update_book(actor_id=ACTOR, book_id=999, title="X")
        assert result.is_err()
        assert result.unwrap_err().name == "NOT_FOUND"

    async def test_propagates_repo_update_error(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        book_repo.update.return_value = Err(...)
        result = await use_case.update_book(actor_id=ACTOR, book_id=1, title="New")
        assert result.is_err()

    async def test_propagates_audit_error(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        book_repo.update.return_value = Ok(None)
        audit_repo.log_event.return_value = Err(...)
        result = await use_case.update_book(actor_id=ACTOR, book_id=1, title="New")
        assert result.is_err()


class TestDeleteBook:
    async def test_deletes_book(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        book_repo.delete.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.delete_book(actor_id=ACTOR, book_id=1)
        assert result.is_ok()
        assert result.unwrap() == 1
        book_repo.delete.assert_awaited_once_with(1)

    async def test_returns_not_found(self, use_case: ManageBooksUseCase, book_repo: AsyncMock) -> None:
        book_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await use_case.delete_book(actor_id=ACTOR, book_id=999)
        assert result.is_err()
        assert result.unwrap_err().name == "NOT_FOUND"

    async def test_propagates_repo_delete_error(
        self, use_case: ManageBooksUseCase, book_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        book_repo.get_by_id.return_value = Ok(_make_book())
        book_repo.delete.return_value = Err(...)
        result = await use_case.delete_book(actor_id=ACTOR, book_id=1)
        assert result.is_err()
