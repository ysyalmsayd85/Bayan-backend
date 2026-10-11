"""Tests for domain entities."""

from __future__ import annotations

import pytest

from domain.entities.admin import Admin
from domain.entities.audit_event import AuditEvent
from domain.entities.book import Book
from domain.entities.book_request import BookRequest, RequestStatus
from domain.entities.category import Category
from domain.entities.daily_queue_item import DailyQueueItem, QueueSource
from domain.entities.role import Role
from domain.entities.user import User
from domain.entities.user_identity import UserIdentity
from domain.entities.user_session import UserSession
from domain.value_objects.permissions import Permission
from domain.value_objects.user_status import UserStatus
from shared.ids import BookId, IdentityId, QueueId, RequestId, SessionId, UserId, mk_role_id
from shared.time_utils import utc_now
from tests.conftest import DEFAULT_TEST_TENANT

# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/book.py
# ═════════════════════════════════════════════════════════════════════════════


class TestBook:
    """Tests for the Book entity."""

    def test_create_minimal_book(self) -> None:
        """Test creating a book with only required fields."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="الخيميائي", author="باولو كويلو")
        assert book.id == 1
        assert book.title == "الخيميائي"
        assert book.author == "باولو كويلو"
        assert book.description == ""
        assert book.tags == ""

    def test_has_file_with_file_url(self) -> None:
        """Test has_file returns True when file_url is set."""
        book = Book(
            tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a", file_url="https://r2.example/b.epub"
        )
        assert book.has_file is True

    def test_has_file_with_telegram_ids(self) -> None:
        """Test has_file returns True when both telegram file IDs are set."""
        book = Book(
            tenant_id=DEFAULT_TEST_TENANT,
            id=BookId(1),
            title="t",
            author="a",
            file_id="abc123",
            file_unique_id="xyz789",
        )
        assert book.has_file is True

    def test_has_file_with_neither(self) -> None:
        """Test has_file returns False when no file info is provided."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a")
        assert book.has_file is False

    def test_has_file_with_only_one_telegram_id(self) -> None:
        """Test has_file returns False when only one telegram ID is set."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a", file_id="abc123")
        assert book.has_file is False

    def test_tag_list_empty(self) -> None:
        """Test tag_list returns empty list when no tags are set."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a")
        assert book.tag_list == []

    def test_tag_list_with_tags(self) -> None:
        """Test tag_list splits the tags string correctly."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a", tags="روايات خيال علمي")
        assert book.tag_list == ["روايات", "خيال", "علمي"]

    def test_immutable_fields(self) -> None:
        """Test that Book fields cannot be mutated."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a")
        with pytest.raises(AttributeError):
            book.title = "new title"  # type: ignore[misc]

    def test_frozen_dataclass(self) -> None:
        """Test that added_at has a timezone."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(1), title="t", author="a")
        assert book.added_at.tzinfo is not None

    def test_full_book_creation(self) -> None:
        """Test creating a book with all fields populated."""
        book = Book(
            tenant_id=DEFAULT_TEST_TENANT,
            id=BookId(42),
            title="الحرب والسلام",
            author="تولستوي",
            description="رواية تاريخية ضخمة",
            tags="أدب روسي كلاسيكي",
            pub_year=1869,
            category_id=1,
            file_url="https://r2.example/war.epub",
            file_id="tg123",
            file_unique_id="tg456",
            file_size_mb=2.5,
            book_hash="abc123def456",
            work_key="OL123W",
            source_url="https://example.com/book",
            views=100,
            downloads=25,
        )
        assert book.id == 42
        assert book.title == "الحرب والسلام"
        assert book.has_file is True
        pub_year = book.pub_year
        assert pub_year == 1869


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/category.py
# ═════════════════════════════════════════════════════════════════════════════


class TestCategory:
    """Tests for the Category entity."""

    def test_root_category(self) -> None:
        """Test a root category (parent_id=None) has is_root=True."""
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=1, name="أدب وروايات", parent_id=None)
        assert cat.is_root is True
        assert cat.parent_id is None

    def test_child_category(self) -> None:
        """Test a child category is correctly identified as a child."""
        parent = Category(tenant_id=DEFAULT_TEST_TENANT, id=1, name="أدب", parent_id=None)
        child = Category(tenant_id=DEFAULT_TEST_TENANT, id=10, name="شعر", parent_id=1)
        assert child.is_root is False
        assert child.is_child_of(parent) is True

    def test_not_child_of_different_parent(self) -> None:
        """Test is_child_of returns False for unrelated categories."""
        child = Category(tenant_id=DEFAULT_TEST_TENANT, id=10, name="شعر", parent_id=1)
        other = Category(tenant_id=DEFAULT_TEST_TENANT, id=2, name="علوم", parent_id=None)
        assert child.is_child_of(other) is False

    def test_create_root_factory(self) -> None:
        """Test the create_root factory method."""
        cat = Category.create_root(tenant_id=DEFAULT_TEST_TENANT, cat_id=5, name="تاريخ")
        assert cat.id == 5
        assert cat.name == "تاريخ"
        assert cat.is_root is True

    def test_create_child_factory(self) -> None:
        """Test the create_child factory method."""
        cat = Category.create_child(tenant_id=DEFAULT_TEST_TENANT, cat_id=20, name="تاريخ إسلامي", parent_id=5)
        assert cat.id == 20
        assert cat.parent_id == 5
        assert cat.is_root is False

    def test_immutable(self) -> None:
        """Test that Category fields cannot be mutated."""
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=1, name="test", parent_id=None)
        with pytest.raises(AttributeError):
            cat.name = "new name"  # type: ignore[misc]


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/user.py
# ═════════════════════════════════════════════════════════════════════════════


class TestUser:
    """Tests for the central User account entity."""

    def test_create_via_new_factory(self) -> None:
        """Test User.new() creates a user with ACTIVE status.

        H-007: User.new() sets email_verified=False (no auto-verify).
        """
        uid = UserId("550e8400-e29b-41d4-a716-446655440000")
        user = User.new(uid, tenant_id=DEFAULT_TEST_TENANT)
        assert user.id == uid
        assert user.status is UserStatus.ACTIVE
        assert user.email_verified is False
        assert user.is_banned is False
        assert user.is_pending_deletion is False
        assert user.deleted_at is None

    def test_new_sets_display_name(self) -> None:
        """Test User.new() sets the display_name argument."""
        user = User.new(UserId("a" * 32), tenant_id=DEFAULT_TEST_TENANT, display_name="أحمد علي")
        assert user.display_name == "أحمد علي"

    def test_new_default_language(self) -> None:
        """Test User.new() defaults to Arabic."""
        user = User.new(UserId("b" * 32), tenant_id=DEFAULT_TEST_TENANT)
        assert user.language == "ar"

    def test_ban_returns_banned_user(self) -> None:
        """Test ban() returns a new user with BANNED status."""
        user = User.new(UserId("c" * 32), tenant_id=DEFAULT_TEST_TENANT)
        banned = user.ban()
        assert banned.status is UserStatus.BANNED
        assert banned.is_banned is True
        assert user.is_banned is False
        assert banned.id == user.id

    def test_unban_returns_active_user(self) -> None:
        """Test unban() returns a new user with ACTIVE status."""
        user = User.new(UserId("d" * 32), tenant_id=DEFAULT_TEST_TENANT)
        banned = user.ban()
        unbanned = banned.unban()
        assert unbanned.status is UserStatus.ACTIVE
        assert unbanned.is_banned is False

    def test_request_deletion(self) -> None:
        """Test request_deletion() transitions to PENDING_DELETION."""
        user = User.new(UserId("e" * 32), tenant_id=DEFAULT_TEST_TENANT)
        pending = user.request_deletion()
        assert pending.status is UserStatus.PENDING_DELETION
        assert pending.is_pending_deletion is True
        assert pending.deleted_at is not None

    def test_restore_cancels_deletion(self) -> None:
        """Test restore() from PENDING_DELETION returns ACTIVE.

        H-007: After restore, email_verified may still be False.
        """
        user = User.new(UserId("f" * 32), tenant_id=DEFAULT_TEST_TENANT)
        pending = user.request_deletion()
        restored = pending.restore()
        assert restored.status is UserStatus.ACTIVE
        assert restored.email_verified is False
        assert restored.deleted_at is None

    def test_restore_noop_when_active(self) -> None:
        """Test restore() on an active user returns self."""
        user = User.new(UserId("g" * 32), tenant_id=DEFAULT_TEST_TENANT)
        assert user.restore() is user

    def test_immutable(self) -> None:
        """Test that User fields cannot be mutated."""
        user = User.new(UserId("h" * 32), tenant_id=DEFAULT_TEST_TENANT)
        with pytest.raises(AttributeError):
            user.status = UserStatus.BANNED  # type: ignore[misc]


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/admin.py
# ═════════════════════════════════════════════════════════════════════════════


class TestAdmin:
    """Tests for the Admin entity (RBAC)."""

    def test_create_with_role_id(self) -> None:
        """Test creating an Admin with a role_id."""
        rid = mk_role_id(1)
        admin = Admin(tenant_id=DEFAULT_TEST_TENANT, user_id=UserId("a" * 32), role_id=rid)
        assert admin.role_id == rid
        assert admin.is_active is True
        assert admin.super_admin is False

    def test_super_admin_bypass(self) -> None:
        """Test is_super_admin returns True when flag is set."""
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("b" * 32),
            role_id=mk_role_id(2),
            super_admin=True,
        )
        assert admin.is_super_admin is True

    def test_super_admin_has_all_permissions(self) -> None:
        """Test that super_admin bypasses permission checks."""
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("c" * 32),
            role_id=mk_role_id(3),
            super_admin=True,
        )
        assert admin.has_permission(Permission.CAN_UPLOAD) is True
        assert admin.has_permission(Permission.CAN_MANAGE_BOOKS) is True
        assert admin.has_permission(Permission.CAN_MANAGE_ROLES) is True

    def test_non_super_admin_permission_check(self) -> None:
        """Test that non-super-admin only has explicitly granted permissions."""
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("d" * 32),
            role_id=mk_role_id(4),
            permissions=frozenset({Permission.CAN_UPLOAD}),
        )
        assert admin.has_permission(Permission.CAN_UPLOAD) is True
        assert admin.has_permission(Permission.CAN_MANAGE_BOOKS) is False

    def test_grant_permission(self) -> None:
        """Test grant() returns a new admin with the added permission."""
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("e" * 32),
            role_id=mk_role_id(5),
        )
        granted = admin.grant(Permission.CAN_UPLOAD)
        assert granted.has_permission(Permission.CAN_UPLOAD) is True
        assert admin.has_permission(Permission.CAN_UPLOAD) is False

    def test_revoke_permission(self) -> None:
        """Test revoke() returns a new admin without the specified permission."""
        perms = frozenset({Permission.CAN_UPLOAD, Permission.CAN_VIEW_STATS})
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("f" * 32),
            role_id=mk_role_id(6),
            permissions=perms,
        )
        revoked = admin.revoke(Permission.CAN_UPLOAD)
        assert revoked.has_permission(Permission.CAN_UPLOAD) is False
        assert revoked.has_permission(Permission.CAN_VIEW_STATS) is True

    def test_deactivate(self) -> None:
        """Test deactivate() returns a new admin with is_active=False."""
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("g" * 32),
            role_id=mk_role_id(7),
        )
        deactivated = admin.deactivate()
        assert deactivated.is_active is False
        assert admin.is_active is True

    def test_immutable(self) -> None:
        """Test that Admin fields cannot be mutated."""
        admin = Admin(
            tenant_id=DEFAULT_TEST_TENANT,
            user_id=UserId("h" * 32),
            role_id=mk_role_id(8),
        )
        with pytest.raises(AttributeError):
            admin.super_admin = True  # type: ignore[misc]


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/role.py
# ═════════════════════════════════════════════════════════════════════════════


class TestRole:
    """Tests for the Role entity."""

    def test_create_role(self) -> None:
        """Test creating a Role with required fields."""
        role = Role(tenant_id=DEFAULT_TEST_TENANT, id=mk_role_id(1), name="Sub Admin", slug="sub_admin")
        assert role.id == mk_role_id(1)
        assert role.name == "Sub Admin"
        assert role.slug == "sub_admin"
        assert role.permissions == frozenset()
        assert role.is_system_role is False

    def test_system_role_flag(self) -> None:
        """Test is_system_role flag."""
        role = Role(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_role_id(2),
            name="Super Admin",
            slug="super_admin",
            is_system_role=True,
        )
        assert role.is_system_role is True

    def test_has_permission(self) -> None:
        """Test has_permission checks the permission set."""
        role = Role(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_role_id(3),
            name="Moderator",
            slug="moderator",
            permissions=frozenset({Permission.CAN_UPLOAD}),
        )
        assert role.has_permission(Permission.CAN_UPLOAD) is True
        assert role.has_permission(Permission.CAN_MANAGE_BOOKS) is False

    def test_grant_adds_permission(self) -> None:
        """Test grant() returns a new Role with the permission added."""
        role = Role(tenant_id=DEFAULT_TEST_TENANT, id=mk_role_id(4), name="Moderator", slug="moderator")
        granted = role.grant(Permission.CAN_UPLOAD)
        assert granted.has_permission(Permission.CAN_UPLOAD) is True
        assert role.has_permission(Permission.CAN_UPLOAD) is False

    def test_revoke_removes_permission(self) -> None:
        """Test revoke() returns a new Role without the permission."""
        perms = frozenset({Permission.CAN_UPLOAD, Permission.CAN_VIEW_STATS})
        role = Role(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_role_id(5),
            name="Moderator",
            slug="moderator",
            permissions=perms,
        )
        revoked = role.revoke(Permission.CAN_UPLOAD)
        assert revoked.has_permission(Permission.CAN_UPLOAD) is False
        assert revoked.has_permission(Permission.CAN_VIEW_STATS) is True

    def test_immutable(self) -> None:
        """Test that Role fields cannot be mutated."""
        role = Role(tenant_id=DEFAULT_TEST_TENANT, id=mk_role_id(6), name="Test", slug="test")
        with pytest.raises(AttributeError):
            role.name = "Mutated"  # type: ignore[misc]


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/audit_event.py
# ═════════════════════════════════════════════════════════════════════════════


class TestAuditEvent:
    """Tests for the AuditEvent entity."""

    def test_create_audit_event(self) -> None:
        """Test creating an audit event with all fields."""
        event = AuditEvent(
            tenant_id=DEFAULT_TEST_TENANT,
            id="evt123",
            actor_id=UserId("1"),
            action="USER_BANNED",
            metadata={"user_id": 42, "reason": "spam"},
        )
        assert event.id == "evt123"
        assert str(event.actor_id) == "1"
        assert event.action == "USER_BANNED"
        assert event.metadata["user_id"] == 42

    def test_default_metadata(self) -> None:
        """Test that metadata defaults to empty dict."""
        event = AuditEvent(tenant_id=DEFAULT_TEST_TENANT, id="evt1", actor_id=UserId("1"), action="TEST")
        assert event.metadata == {}

    def test_timestamp_is_utc(self) -> None:
        """Test that timestamp has a timezone (UTC)."""
        event = AuditEvent(tenant_id=DEFAULT_TEST_TENANT, id="evt1", actor_id=UserId("1"), action="TEST")
        assert event.timestamp.tzinfo is not None


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/book_request.py
# ═════════════════════════════════════════════════════════════════════════════


class TestRequestStatus:
    """Tests for the RequestStatus enum."""

    def test_is_terminal(self) -> None:
        """Test is_terminal property for all statuses."""
        assert RequestStatus.FULFILLED.is_terminal is True
        assert RequestStatus.FAILED.is_terminal is True
        assert RequestStatus.REJECTED.is_terminal is True
        assert RequestStatus.PENDING.is_terminal is False
        assert RequestStatus.QUEUED.is_terminal is False
        assert RequestStatus.PROCESSING.is_terminal is False

    def test_is_active(self) -> None:
        """Test is_active property for relevant statuses."""
        assert RequestStatus.QUEUED.is_active is True
        assert RequestStatus.PROCESSING.is_active is True
        assert RequestStatus.PENDING.is_active is False
        assert RequestStatus.FULFILLED.is_active is False

    def test_can_transition_to_full(self) -> None:
        """Test can_transition_to returns the correct set for PENDING."""
        assert RequestStatus.PENDING.can_transition_to == frozenset(
            {
                RequestStatus.QUEUED,
                RequestStatus.FAILED,
            }
        )

    def test_legal_transition(self) -> None:
        """Test is_legal_transition validates transitions correctly."""
        assert RequestStatus.PENDING.is_legal_transition(RequestStatus.QUEUED) is True
        assert RequestStatus.PENDING.is_legal_transition(RequestStatus.FULFILLED) is False

    def test_terminal_has_no_transitions(self) -> None:
        """Test that terminal statuses have no legal transitions."""
        assert RequestStatus.FULFILLED.can_transition_to == frozenset()
        assert RequestStatus.REJECTED.can_transition_to == frozenset()


class TestBookRequest:
    """Tests for the BookRequest entity."""

    def test_create_request(self) -> None:
        """Test creating a book request defaults to PENDING status."""
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=RequestId("req123"),
            user_id=UserId("1"),
            book_id=BookId(101),
        )
        assert req.status is RequestStatus.PENDING
        assert req.is_terminal is False
        assert req.is_active is False

    def test_with_status_valid_transition(self) -> None:
        """Test with_status returns a new request with the updated status."""
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=RequestId("req123"),
            user_id=UserId("1"),
            book_id=BookId(101),
            status=RequestStatus.PENDING,
        )
        updated = req.with_status(RequestStatus.QUEUED)
        assert updated.status is RequestStatus.QUEUED
        assert req.status is RequestStatus.PENDING

    def test_with_status_invalid_raises(self) -> None:
        """Test that with_status raises ValueError for illegal transitions."""
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=RequestId("req123"),
            user_id=UserId("1"),
            book_id=BookId(101),
            status=RequestStatus.FULFILLED,
        )
        with pytest.raises(ValueError):
            req.with_status(RequestStatus.QUEUED)

    def test_can_transition_to_delegates(self) -> None:
        """Test can_transition_to delegates to RequestStatus."""
        req = BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=RequestId("req123"),
            user_id=UserId("1"),
            book_id=BookId(101),
            status=RequestStatus.PENDING,
        )
        assert req.can_transition_to(RequestStatus.QUEUED) is True
        assert req.can_transition_to(RequestStatus.FULFILLED) is False


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/daily_queue_item.py
# ═════════════════════════════════════════════════════════════════════════════


class TestDailyQueueItem:
    """Tests for the DailyQueueItem entity."""

    def test_create_minimal_item(self) -> None:
        """Test creating a daily queue item with only required fields."""
        item = DailyQueueItem(
            tenant_id=DEFAULT_TEST_TENANT,
            id=QueueId("q123"),
            book_id=BookId(101),
            source=QueueSource.USER_REQUEST.value,
            status=RequestStatus.QUEUED,
        )
        assert item.id == "q123"
        assert item.source == "user_request"
        assert item.title == ""

    def test_create_with_title_author(self) -> None:
        """Test creating a daily queue item with title and author."""
        item = DailyQueueItem(
            tenant_id=DEFAULT_TEST_TENANT,
            id=QueueId("q456"),
            book_id=BookId(101),
            source=QueueSource.TELEGRAM_REQUEST.value,
            status=RequestStatus.QUEUED,
            title="الخيميائي",
            author="باولو كويلو",
        )
        assert item.title == "الخيميائي"
        assert item.author == "باولو كويلو"

    def test_all_queue_sources(self) -> None:
        """Test all QueueSource enum values."""
        assert QueueSource.USER_REQUEST.value == "user_request"
        assert QueueSource.DAILY_DISCOVERY.value == "daily_discovery"
        assert QueueSource.MANUAL.value == "manual"
        assert QueueSource.MASS_IMPORT.value == "mass_import"
        assert QueueSource.TELEGRAM_REQUEST.value == "telegram_request"


# ═════════════════════════════════════════════════════════════════════════════
# domain/value_objects/permissions.py
# ═════════════════════════════════════════════════════════════════════════════


class TestPermission:
    """Tests for the Permission enum and from_dict utility."""

    def test_from_dict_empty(self) -> None:
        """Test from_dict returns empty frozenset for empty dict."""
        result = Permission.from_dict({})
        assert result == frozenset()

    def test_from_dict_single(self) -> None:
        """Test from_dict returns a frozenset with a single permission."""
        result = Permission.from_dict({"can_upload": True})
        assert result == frozenset({Permission.CAN_UPLOAD})

    def test_from_dict_falsy_values_skipped(self) -> None:
        """Test from_dict skips falsy values."""
        result = Permission.from_dict(
            {
                "can_upload": True,
                "can_broadcast": False,
                "can_manage_users": 0,
            }
        )
        assert result == frozenset({Permission.CAN_UPLOAD})

    def test_from_dict_unknown_key_warned(self) -> None:
        """Test from_dict ignores unknown keys."""
        result = Permission.from_dict(
            {
                "can_upload": True,
                "obsolete_perm": True,
            }
        )
        assert Permission.CAN_UPLOAD in result
        assert len(result) == 1

    def test_from_dict_non_dict_raises(self) -> None:
        """Test from_dict raises TypeError for non-dict input."""
        with pytest.raises(TypeError):
            Permission.from_dict("not a dict")  # type: ignore[arg-type]

    def test_all_permissions_have_values(self) -> None:
        """Test all Permission enum members have valid values."""
        for perm in Permission:
            assert isinstance(perm.value, str)
            assert len(perm.value) > 0


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/user_identity.py
# ═════════════════════════════════════════════════════════════════════════════


class TestUserIdentity:
    """Tests for the UserIdentity entity."""

    def test_create_identity(self) -> None:
        """Test creating a UserIdentity with required fields."""
        uid = UserId("550e8400-e29b-41d4-a716-446655440000")
        iid = IdentityId("660e8400-e29b-41d4-a716-446655440001")
        identity = UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=iid,
            user_id=uid,
            provider="telegram",
            provider_identity="123456789",
        )
        assert identity.id == iid
        assert identity.user_id == uid
        assert identity.provider == "telegram"
        assert identity.provider_identity == "123456789"

    def test_timestamps_default_to_now(self) -> None:
        """Test that created_at and updated_at are set automatically."""
        identity = UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=IdentityId("770e8400-e29b-41d4-a716-446655440002"),
            user_id=UserId("880e8400-e29b-41d4-a716-446655440003"),
            provider="google",
            provider_identity="google-sub-abc-123",
        )
        assert identity.created_at.tzinfo is not None
        assert identity.updated_at.tzinfo is not None

    def test_immutable(self) -> None:
        """Test that UserIdentity fields cannot be mutated."""
        identity = UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=IdentityId("990e8400-e29b-41d4-a716-446655440004"),
            user_id=UserId("aa0e8400-e29b-41d4-a716-446655440005"),
            provider="telegram",
            provider_identity="987654321",
        )
        with pytest.raises(AttributeError):
            identity.provider = "google"  # type: ignore[misc]


# ═════════════════════════════════════════════════════════════════════════════
# domain/entities/user_session.py
# ═════════════════════════════════════════════════════════════════════════════


class TestUserSession:
    """Tests for the UserSession entity."""

    def test_create_session(self) -> None:
        """Test creating a UserSession with required fields."""
        sid = SessionId("bb0e8400-e29b-41d4-a716-446655440006")
        uid = UserId("cc0e8400-e29b-41d4-a716-446655440007")
        session = UserSession(
            tenant_id=DEFAULT_TEST_TENANT,
            id=sid,
            user_id=uid,
            refresh_token_hash="abc123def456",
            expires_at=utc_now(),
        )
        assert session.id == sid
        assert session.user_id == uid
        assert session.refresh_token_hash == "abc123def456"
        assert session.revoked_at is None

    def test_is_active_when_not_revoked_and_not_expired(self) -> None:
        """Test is_active returns True for a session that hasn't expired yet."""
        from datetime import timedelta

        future = utc_now() + timedelta(hours=1)
        session = UserSession(
            tenant_id=DEFAULT_TEST_TENANT,
            id=SessionId("dd0e8400-e29b-41d4-a716-446655440008"),
            user_id=UserId("ee0e8400-e29b-41d4-a716-446655440009"),
            refresh_token_hash="hash",
            expires_at=future,
        )
        assert session.is_active is True
        assert session.is_expired is False
        assert session.is_revoked is False

    def test_revoke_marks_revoked(self) -> None:
        """Test revoke() sets revoked_at."""
        from datetime import timedelta

        future = utc_now() + timedelta(hours=1)
        session = UserSession(
            tenant_id=DEFAULT_TEST_TENANT,
            id=SessionId("ff0e8400-e29b-41d4-a716-44665544000a"),
            user_id=UserId("aa0e8400-e29b-41d4-a716-44665544000b"),
            refresh_token_hash="hash",
            expires_at=future,
        )
        revoked = session.revoke()
        assert revoked.is_revoked is True
        assert revoked.is_active is False
        assert session.is_revoked is False

    def test_revoke_twice_is_noop(self) -> None:
        """Test revoke() on an already-revoked session returns self."""
        from datetime import timedelta

        future = utc_now() + timedelta(hours=1)
        session = UserSession(
            tenant_id=DEFAULT_TEST_TENANT,
            id=SessionId("bb0e8400-e29b-41d4-a716-44665544000c"),
            user_id=UserId("cc0e8400-e29b-41d4-a716-44665544000d"),
            refresh_token_hash="hash",
            expires_at=future,
        )
        revoked = session.revoke()
        assert revoked.revoke() is revoked

    def test_immutable(self) -> None:
        """Test that UserSession fields cannot be mutated."""
        from datetime import timedelta

        session = UserSession(
            tenant_id=DEFAULT_TEST_TENANT,
            id=SessionId("dd0e8400-e29b-41d4-a716-44665544000e"),
            user_id=UserId("ee0e8400-e29b-41d4-a716-44665544000f"),
            refresh_token_hash="hash",
            expires_at=utc_now() + timedelta(hours=1),
        )
        with pytest.raises(AttributeError):
            session.revoked_at = utc_now()  # type: ignore[misc]
