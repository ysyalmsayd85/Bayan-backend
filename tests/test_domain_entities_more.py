"""Tests for domain entities that currently have 0% coverage."""

from __future__ import annotations

from datetime import UTC, datetime, timezone

from domain.entities.book_content import BookContent, Chapter, Paragraph
from domain.entities.bookmark import Bookmark
from domain.entities.collection import Collection
from domain.entities.content_report import ContentReport
from domain.entities.conversation import Conversation
from domain.entities.gamification import UserGamification
from domain.entities.login_event import LoginEvent
from domain.entities.reader_note import ReaderNote
from domain.entities.recently_viewed import RecentlyViewed
from domain.entities.review import Review
from domain.entities.saved_book import SavedBook
from domain.entities.self_pub_submission import SelfPubSubmission
from domain.entities.user_profile import UserProfile
from shared.ids import TenantId, UserId


class TestBookContent:
    def test_paragraph(self) -> None:
        p = Paragraph(index=1, text="Hello")
        assert p.index == 1
        assert p.text == "Hello"
        assert p.page == 1

    def test_chapter(self) -> None:
        c = Chapter(title="Intro", start_index=0)
        assert c.title == "Intro"

    def test_book_content_defaults(self) -> None:
        bc = BookContent(book_id="b1")
        assert bc.book_id == "b1"
        assert bc.paragraphs == []
        assert bc.total_paragraphs == 0


class TestBookmark:
    def test_creation(self) -> None:
        bm = Bookmark(id="bm1", user_id=UserId("u1"), book_id=1, page=42)
        assert bm.page == 42
        assert bm.label == ""


class TestCollection:
    def test_minimal(self) -> None:
        c = Collection(id="c1", user_id=UserId("u1"), name="Favorites")
        assert c.name == "Favorites"

    def test_with_all_fields(self) -> None:
        c = Collection(id="c1", user_id=UserId("u1"), name="Favorites", description="My fav books", book_count=2)
        assert c.description == "My fav books"
        assert c.book_count == 2


class TestContentReport:
    def test_defaults(self) -> None:
        r = ContentReport(id="r1")
        assert r.status == "open"
        assert r.reason == ""

    def test_resolve(self) -> None:
        r = ContentReport(id="r1", reason="spam")
        resolved = r.resolve(resolved_by="admin1", note="Handled")
        assert resolved.status == "resolved"
        assert resolved.resolved_by == "admin1"
        assert resolved.resolution_note == "Handled"


class TestConversation:
    def test_minimal(self) -> None:
        now = datetime.now(UTC)
        c = Conversation(id="cv1", user_id=UserId("u1"), title="Chat", created_at=now, updated_at=now)
        assert c.title == "Chat"

    def test_messages_default(self) -> None:
        now = datetime.now(UTC)
        c = Conversation(id="cv1", user_id=UserId("u1"), title="Chat", created_at=now, updated_at=now)
        assert c.is_pinned is False
        assert c.is_archived is False


class TestUserGamification:
    def test_defaults(self) -> None:
        from domain.entities.gamification import DailyCheckin

        g = UserGamification(user_id=UserId("u1"))
        assert g.total_points == 0


class TestLoginEvent:
    def test_minimal(self) -> None:
        e = LoginEvent(tenant_id=TenantId("t1"), id="le1", provider="local", success=True, ip_address="127.0.0.1")
        assert e.ip_address == "127.0.0.1"
        assert e.success is True


class TestReaderNote:
    def test_creation(self) -> None:
        n = ReaderNote(id="n1", user_id=UserId("u1"), book_id=1, page=10, note="Important!")
        assert n.note == "Important!"
        assert n.page == 10


class TestRecentlyViewed:
    def test_creation(self) -> None:
        rv = RecentlyViewed(user_id=UserId("u1"), book_id=1)
        assert rv.book_id == 1


class TestReview:
    def test_minimal(self) -> None:
        r = Review(id="r1", book_id=1, user_id=UserId("u1"), rating=5)
        assert r.rating == 5
        assert r.text == ""


class TestSavedBook:
    def test_creation(self) -> None:
        sb = SavedBook(user_id=UserId("u1"), book_id=1)
        assert sb.book_id == 1


class TestSelfPubSubmission:
    def test_minimal(self) -> None:
        s = SelfPubSubmission(id="s1", user_id=UserId("u1"), title="My Book", author="Author")
        assert s.status == "pending"


class TestUserProfile:
    def test_defaults(self) -> None:
        p = UserProfile(tenant_id=TenantId("t1"), user_id=UserId("u1"))
        assert p is not None
