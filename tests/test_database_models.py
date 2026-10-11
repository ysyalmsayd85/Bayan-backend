"""Tests for infrastructure/database/models.py — SQLAlchemy ORM models.

NOTE: Legacy model tests (CategoryModel, BookModel, BookRequestModel,
AuditLogModel) have been migrated to use the book_models/orm_models
definitions since the duplicates were removed from models.py.
"""

from __future__ import annotations

from infrastructure.database.book_models import BookModel, BookRequestModel, CategoryModel
from infrastructure.database.models import UserModel
from infrastructure.database.orm_models import AdminAuditLogModel


class TestUserModel:
    """Tests for UserModel."""

    def test_creation(self) -> None:
        user = UserModel(
            id="usr_1",
            telegram_id=12345,
            username="test_user",
            full_name="Test User",
            role="admin",
        )
        assert user.id == "usr_1"
        assert user.telegram_id == 12345
        assert user.username == "test_user"
        assert user.role == "admin"

    def test_repr(self) -> None:
        user = UserModel(id="usr_1", telegram_id=12345, role="user")
        rep = repr(user)
        assert "UserModel" in rep
        assert "usr_1" in rep


class TestCategoryModel:
    """Tests for CategoryModel (from book_models.py)."""

    def test_creation(self) -> None:
        cat = CategoryModel(id=1, name="Science")
        assert cat.id == 1
        assert cat.name == "Science"

    def test_repr(self) -> None:
        cat = CategoryModel(id=1, name="Science")
        rep = repr(cat)
        assert "Science" in rep


class TestBookModel:
    """Tests for BookModel (from book_models.py)."""

    def test_creation(self) -> None:
        book = BookModel(
            id=1,
            title="Test Book",
            author="Author",
            book_hash="abc123",
        )
        assert book.id == 1
        assert book.title == "Test Book"
        assert book.book_hash == "abc123"

    def test_repr(self) -> None:
        book = BookModel(id=1, title="My Book", book_hash="hash123")
        rep = repr(book)
        assert "My Book" in rep
        assert "hash123" in rep


class TestBookRequestModel:
    """Tests for BookRequestModel (from book_models.py)."""

    def test_creation(self) -> None:
        req = BookRequestModel(
            id="req_1",
            user_id="usr_1",
            book_id=1,
            status="pending",
        )
        assert req.id == "req_1"
        assert req.user_id == "usr_1"
        assert req.status == "pending"

    def test_repr(self) -> None:
        req = BookRequestModel(id="req_1", user_id="usr_1", book_id=1, status="pending")
        rep = repr(req)
        assert "BookRequestModel" in rep
        assert "req_1" in rep


class TestAdminAuditLogModel:
    """Tests for AdminAuditLogModel (from orm_models.py)."""

    def test_creation(self) -> None:
        log = AdminAuditLogModel(
            event_id="evt_1",
            actor_id=1,
            action="book.created",
        )
        assert log.event_id == "evt_1"
        assert log.action == "book.created"

    def test_repr(self) -> None:
        log = AdminAuditLogModel(event_id="evt_1", actor_id=1, action="test.event")
        rep = repr(log)
        assert "AdminAuditLogModel" in rep
