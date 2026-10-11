"""Tests for presentation/api/security.py."""

from presentation.api.security import (
    __all__,
    get_current_user,
    get_current_user_jwt,
    per_user_request_limiter,
    require_admin,
    require_permission,
)


class TestReExports:
    def test_all_exports_accessible(self) -> None:
        assert get_current_user is not None
        assert get_current_user_jwt is not None
        assert per_user_request_limiter is not None
        assert require_admin is not None
        assert require_permission is not None

    def test_all_listed(self) -> None:
        assert "get_current_user" in __all__
        assert "require_admin" in __all__
        assert "require_permission" in __all__
