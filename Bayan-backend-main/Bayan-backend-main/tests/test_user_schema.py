"""Tests for presentation/api/user_schema.py."""

from presentation.api.user_schema import UserOut, UserProfileOut, UserRoleOut


class TestUserOut:
    def test_minimal(self) -> None:
        u = UserOut(user_id="u1")
        assert u.user_id == "u1"
        assert u.display_name == ""

    def test_full(self) -> None:
        u = UserOut(
            user_id="u1",
            display_name="Ahmed",
            avatar_url="https://example.com/av.jpg",
            status="active",
            language="ar",
            created_at="2024-01-01",
            updated_at="2024-06-01",
        )
        assert u.avatar_url == "https://example.com/av.jpg"
        assert u.status == "active"


class TestUserRoleOut:
    def test_construction(self) -> None:
        r = UserRoleOut(role_id=1, name="Admin", slug="admin")
        assert r.role_id == 1
        assert r.name == "Admin"


class TestUserProfileOut:
    def test_construction(self) -> None:
        p = UserProfileOut()
        assert p is not None
