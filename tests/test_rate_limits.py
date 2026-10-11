"""Tests for config/rate_limits.py."""

from config.rate_limits import _DEFAULT_LIMIT, _THROTTLE_EXEMPT, get_limit


class TestGetLimit:
    def test_returns_limit_for_known_router(self) -> None:
        limit = get_limit("start")
        assert limit is not None
        assert limit.max_requests == 5
        assert limit.window_seconds == 60

    def test_returns_default_for_unknown_router(self) -> None:
        limit = get_limit("unknown_router")
        assert limit is _DEFAULT_LIMIT

    def test_returns_none_for_exempt_router(self) -> None:
        limit = get_limit("channel_listener")
        assert limit is None

    def test_known_routers_have_limits(self) -> None:
        for name in [
            "help",
            "categories",
            "download",
            "book_action",
            "admin",
            "admin_queue",
            "admin_upload",
            "admin_users",
            "search",
            "chat",
        ]:
            limit = get_limit(name)
            assert limit is not None, f"{name} should have a limit"
            assert limit.max_requests > 0

    def test_exempt_set_contains_channel_listener(self) -> None:
        assert "channel_listener" in _THROTTLE_EXEMPT
