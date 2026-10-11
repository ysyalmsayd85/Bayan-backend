"""Tests for application/dto/user_dto.py."""

from __future__ import annotations

from datetime import UTC, datetime, timezone

from application.dto.user_dto import (
    AdminActionDTO,
    AdminActionType,
    UserDTO,
    UserStatsDTO,
    UserSummaryDTO,
)

_UTC = UTC


class TestUserDTO:
    def test_minimal(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", role="user", created_at=now, updated_at=now)
        assert u.id == "u1"
        assert u.role == "user"
        assert u.is_banned is False

    def test_display_name_full_name(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", full_name="Ahmed", role="user", created_at=now, updated_at=now)
        assert u.display_name == "Ahmed"

    def test_display_name_username(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", username="ahmed123", role="user", created_at=now, updated_at=now)
        assert u.display_name == "ahmed123"

    def test_display_name_telegram_id(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", telegram_id=12345, role="user", created_at=now, updated_at=now)
        assert u.display_name == "12345"

    def test_display_name_fallback_to_id(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", role="user", created_at=now, updated_at=now)
        assert u.display_name == "u1"

    def test_is_admin_true(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", role="admin", created_at=now, updated_at=now)
        assert u.is_admin is True

    def test_is_admin_false(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", role="user", created_at=now, updated_at=now)
        assert u.is_admin is False


class TestUserSummaryDTO:
    def test_from_user_dto(self) -> None:
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        u = UserDTO(id="u1", full_name="Ahmed", role="admin", created_at=now, updated_at=now)
        s = UserSummaryDTO.from_user_dto(u)
        assert s.id == "u1"
        assert s.display_name == "Ahmed"
        assert s.role == "admin"

    def test_direct_construction(self) -> None:
        s = UserSummaryDTO(id="u2", display_name="User2", role="user")
        assert s.id == "u2"


class TestUserStatsDTO:
    def test_has_pending_work_true(self) -> None:
        s = UserStatsDTO(
            total_users=100,
            total_books=200,
            total_categories=10,
            pending_requests=5,
            daily_active_users=30,
        )
        assert s.has_pending_work is True

    def test_has_pending_work_false(self) -> None:
        s = UserStatsDTO(
            total_users=100,
            total_books=200,
            total_categories=10,
            pending_requests=0,
            daily_active_users=30,
        )
        assert s.has_pending_work is False


class TestAdminActionDTO:
    def test_parsed_action_type_valid(self) -> None:
        dto = AdminActionDTO(target_user_id="u1", admin_user_id="admin1", action_type="ban")
        assert dto.parsed_action_type() == AdminActionType.BAN

    def test_parsed_action_type_invalid(self) -> None:
        dto = AdminActionDTO(target_user_id="u1", admin_user_id="admin1", action_type="unknown")
        assert dto.parsed_action_type() is None

    def test_is_valid_action_true(self) -> None:
        dto = AdminActionDTO(target_user_id="u1", admin_user_id="admin1", action_type="promote")
        assert dto.is_valid_action() is True

    def test_is_valid_action_false(self) -> None:
        dto = AdminActionDTO(target_user_id="u1", admin_user_id="admin1", action_type="invalid")
        assert dto.is_valid_action() is False

    def test_is_self_action_true(self) -> None:
        dto = AdminActionDTO(target_user_id="admin1", admin_user_id="admin1", action_type="ban")
        assert dto.is_self_action() is True

    def test_is_self_action_false(self) -> None:
        dto = AdminActionDTO(target_user_id="u1", admin_user_id="admin1", action_type="ban")
        assert dto.is_self_action() is False
