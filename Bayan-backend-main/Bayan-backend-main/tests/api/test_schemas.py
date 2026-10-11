"""Tests for presentation/api/schemas.py — Pydantic response models."""

from __future__ import annotations

from datetime import datetime

import pytest
from pydantic import ValidationError

from domain.entities.book import Book
from domain.entities.book_request import BookRequest, RequestStatus
from presentation.api.schemas import (
    AuditEventOut,
    BookOut,
    DownloadOut,
    RequestCreate,
    RequestOut,
    SearchOut,
    StatsOut,
)
from shared.ids import mk_book_id, mk_request_id, mk_user_id
from tests.conftest import DEFAULT_TEST_TENANT


class TestBookOut:
    """Tests for BookOut schema."""

    def test_from_entity(self) -> None:
        book = Book(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_book_id(1),
            title="Test Book",
            author="Test Author",
            description="A description",
            category_id=5,
            tags="tag1 tag2",
            pub_year=2024,
            file_url="https://example.com/book.pdf",
            file_size_mb=1.5,
            views=100,
            downloads=10,
            source_url="https://example.com/source",
            added_at=datetime(2024, 1, 1, 12, 0, 0),
        )
        out = BookOut.from_entity(book)
        assert out.id == 1
        assert out.title == "Test Book"
        assert out.author == "Test Author"
        assert out.category_id == 5
        assert out.file_url == "https://example.com/book.pdf"
        assert out.has_file is True
        assert out.file_size_mb == 1.5
        assert out.views == 100
        assert out.added_at == "2024-01-01T12:00:00"


class TestSearchOut:
    """Tests for SearchOut schema."""

    def test_creation(self) -> None:
        out = SearchOut(total=5, from_scraper=False)
        assert out.total == 5
        assert out.from_scraper is False
        assert out.results == []


class TestDownloadOut:
    """Tests for DownloadOut schema."""

    def test_creation(self) -> None:
        out = DownloadOut(
            book_id=1,
            title="Test",
            download_url="https://dl.example.com",
            token="signed-token-abc",
        )
        assert out.book_id == 1
        assert out.download_url == "https://dl.example.com"
        assert out.token == "signed-token-abc"
        assert out.expires_in == 300

    def test_requires_token(self) -> None:
        with pytest.raises(ValidationError):
            DownloadOut(book_id=1, title="Test", download_url="https://dl.example.com")


class TestRequestCreate:
    """Tests for RequestCreate schema."""

    def test_with_book_id(self) -> None:
        body = RequestCreate(book_id=42, title="Title", author="Author", notes="Notes")
        assert body.book_id == 42
        assert body.title == "Title"
        assert body.author == "Author"
        assert body.notes == "Notes"

    def test_free_form(self) -> None:
        body = RequestCreate(title="Free Book", author="Me", notes="Please find it")
        assert body.book_id is None
        assert body.title == "Free Book"

    def test_defaults(self) -> None:
        body = RequestCreate(book_id=1)
        assert body.title == ""
        assert body.author == ""
        assert body.notes == ""


class TestRequestOut:
    """Tests for RequestOut schema."""

    def test_from_entity_with_book(self) -> None:
        user_uuid = "550e8400e29b41d4a716446655440000"
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_request_id("550e8400-e29b-41d4-a716-446655440000"),
            user_id=mk_user_id("550e8400-e29b-41d4-a716-446655440000"),
            book_id=mk_book_id(456),
            status=RequestStatus.PENDING,
            requested_at=datetime(2024, 6, 1, 12, 0, 0),
        )
        out = RequestOut.from_entity(req, is_new=True)
        assert out.request_id == "550e8400e29b41d4a716446655440000"
        assert out.user_id == user_uuid
        assert out.book_id == 456
        assert out.title == ""
        assert out.status == "pending"
        assert out.is_new is True

    def test_from_entity_free_form(self) -> None:
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_request_id(),
            user_id=mk_user_id(),
            book_id=None,
            title="Free Book",
            author="Free Author",
            notes="Please find this",
            status=RequestStatus.PENDING,
            requested_at=datetime(2024, 6, 1, 12, 0, 0),
        )
        out = RequestOut.from_entity(req)
        assert out.book_id is None
        assert out.title == "Free Book"
        assert out.author == "Free Author"
        assert out.notes == "Please find this"

    def test_from_entity_no_requested_at(self) -> None:
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_request_id(),
            user_id=mk_user_id(),
            book_id=None,
            status=RequestStatus.FULFILLED,
            requested_at=None,
        )
        out = RequestOut.from_entity(req)
        assert out.requested_at is None


class _FakeEvent:
    def __init__(self) -> None:
        self.id = "evt_1"
        self.action = "book.created"
        self.actor_id: int | None = 42
        self.timestamp: datetime | None = datetime(2024, 1, 1, 12, 0, 0)
        self.metadata = {"key": "value"}


class TestAuditEventOut:
    """Tests for AuditEventOut schema."""

    def test_from_entity(self) -> None:
        ev = _FakeEvent()
        out = AuditEventOut.from_entity(ev)
        assert out.id == "evt_1"
        assert out.action == "book.created"
        assert out.actor_id == "42"
        assert out.timestamp == "2024-01-01T12:00:00"
        assert out.metadata == {"key": "value"}

    def test_from_entity_no_actor(self) -> None:
        ev = _FakeEvent()
        ev.actor_id = None
        out = AuditEventOut.from_entity(ev)
        assert out.actor_id is None

    def test_from_entity_no_timestamp(self) -> None:
        ev = _FakeEvent()
        ev.timestamp = None
        out = AuditEventOut.from_entity(ev)
        assert out.timestamp is None


class _FakeStatsDTO:
    def __init__(self) -> None:
        self.total_users = 100
        self.total_books = 500
        self.banned_users = 5
        self.active_requests = 10
        self.pending_requests = 3
        self.total_active_admins = 2
        self.active_user_count = 80
        self.is_partial = False
        self.snapshot_at = datetime(2024, 1, 1, 12, 0, 0)
        self.warnings = ["low disk space"]
        self.recent_audit_events: list = []


class TestStatsOut:
    """Tests for StatsOut schema."""

    def test_from_dto(self) -> None:
        dto = _FakeStatsDTO()
        out = StatsOut.from_dto(dto)
        assert out.total_users == 100
        assert out.total_books == 500
        assert out.banned_users == 5
        assert out.active_requests == 10
        assert out.snapshot_at == "2024-01-01T12:00:00"
        assert out.warnings == ["low disk space"]
        assert out.is_partial is False
