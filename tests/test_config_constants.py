"""Tests for config module constants."""

from config.branding import APP_NAME, APP_SLUG, CACHE_KEY_PREFIX, USER_AGENT
from config.branding import VERSION as APP_VERSION
from config.constants import (
    BACK_BTN,
    BOOKS_PER_PAGE,
    CANCEL_BTN,
    CB_BOOK,
    CB_CATUP,
    CB_PAGE,
    CB_REQ,
    CB_SEND,
    LIBRARY_BTN,
    SEARCH_BTN,
)
from config.conv_states import (
    ADMIN_BAN_USER,
    ADMIN_MAIN,
    ADMIN_UNBAN_USER,
    SEARCH_AUTHOR,
    SEARCH_QUERY,
    UPLOAD_AUTHOR,
    UPLOAD_CATEGORY,
    UPLOAD_TITLE,
)


class TestBranding:
    def test_app_name(self) -> None:
        assert isinstance(APP_NAME, str)
        assert len(APP_NAME) > 0

    def test_app_slug(self) -> None:
        assert isinstance(APP_SLUG, str)
        assert APP_SLUG.islower()

    def test_app_version(self) -> None:
        assert isinstance(APP_VERSION, str)

    def test_cache_key_prefix(self) -> None:
        assert isinstance(CACHE_KEY_PREFIX, str)

    def test_user_agent(self) -> None:
        assert APP_SLUG in USER_AGENT


class TestConstants:
    def test_books_per_page(self) -> None:
        assert isinstance(BOOKS_PER_PAGE, int)
        assert BOOKS_PER_PAGE > 0

    def test_callback_prefixes(self) -> None:
        assert isinstance(CB_BOOK, str)
        assert isinstance(CB_SEND, str)

    def test_button_labels(self) -> None:
        assert isinstance(BACK_BTN, str)
        assert isinstance(SEARCH_BTN, str)
        assert isinstance(CANCEL_BTN, str)
        assert isinstance(LIBRARY_BTN, str)


class TestConvStates:
    def test_all_states_are_ints(self) -> None:
        for state in [
            ADMIN_MAIN,
            ADMIN_BAN_USER,
            ADMIN_UNBAN_USER,
            SEARCH_QUERY,
            SEARCH_AUTHOR,
            UPLOAD_TITLE,
            UPLOAD_AUTHOR,
            UPLOAD_CATEGORY,
        ]:
            assert isinstance(state, int), f"{state} is not an int"
