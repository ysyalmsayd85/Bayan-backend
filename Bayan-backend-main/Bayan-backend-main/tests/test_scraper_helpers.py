"""Tests for shared/scraper_helpers.py — pure functions only, zero deps."""

from __future__ import annotations

from shared.scraper_helpers import (
    ALLOWED_CONTENT_TYPES,
    MAX_FILE_SIZE_BYTES,
    clean,
    is_cloudflare_challenge,
    parse_size,
)


class TestParseSize:
    """Tests for parse_size: human-readable → bytes conversion."""

    def test_empty_string_returns_zero(self) -> None:
        assert parse_size("") == 0

    def test_none_string_returns_zero(self) -> None:
        assert parse_size(None) == 0  # type: ignore[arg-type]

    def test_no_match_returns_zero(self) -> None:
        assert parse_size("abc") == 0

    def test_bytes(self) -> None:
        assert parse_size("100B") == 100

    def test_kilobytes(self) -> None:
        assert parse_size("1 KB") == 1024

    def test_megabytes(self) -> None:
        assert parse_size("2 MB") == 2 * 1024**2

    def test_gigabytes(self) -> None:
        assert parse_size("1.5 GB") == int(1.5 * 1024**3)

    def test_case_insensitive(self) -> None:
        assert parse_size("10 mb") == 10 * 1024**2

    def test_no_space(self) -> None:
        assert parse_size("5MB") == 5 * 1024**2


class TestClean:
    """Tests for clean: BeautifulSoup tag -> stripped text."""

    def test_none_returns_empty(self) -> None:
        assert clean(None) == ""

    def test_string_no_get_text_returns_empty(self) -> None:
        assert clean("hello") == ""

    def test_tag_with_get_text(self) -> None:
        tag = _FakeTag("  hello world  ")
        assert clean(tag) == "hello world"


class _FakeTag:
    """Minimal fake that mimics a BeautifulSoup Tag's .get_text()."""

    def __init__(self, text: str) -> None:
        self._text = text

    def get_text(self, strip: bool = False) -> str:
        return self._text.strip() if strip else self._text


class TestIsCloudflareChallenge:
    """Tests for is_cloudflare_challenge: Cloudflare page detection."""

    def test_empty_returns_false(self) -> None:
        assert is_cloudflare_challenge("") is False

    def test_normal_page_returns_false(self) -> None:
        assert is_cloudflare_challenge("<html><body>hello</body></html>") is False

    def test_single_signal_not_enough(self) -> None:
        assert is_cloudflare_challenge("<title>Just a moment...</title>") is False

    def test_title_plus_script_detected(self) -> None:
        html = "<title>Just a moment...</title><script src='https://challenges.cloudflare.com/turnstile/v0/api.js'>"
        assert is_cloudflare_challenge(html) is True

    def test_meta_tag_plus_cf_marker(self) -> None:
        html = '<meta name="cf-challenge" content="abc"><p>__cf_bm cookie detected</p>'
        assert is_cloudflare_challenge(html) is True

    def test_form_signal_plus_title(self) -> None:
        html = "<title>Attention Required</title><form action='/cdn-cgi/l/chk_captcha'>"
        assert is_cloudflare_challenge(html) is True

    def test_all_four_signals(self) -> None:
        html = (
            '<meta name="cf-2fa-verify" content="abc">'
            "<script>challenges.cloudflare.com</script>"
            "<title>Checking your browser</title>"
            "<form action='/cdn-cgi/l/chk_captcha'>"
        )
        assert is_cloudflare_challenge(html) is True


class TestConstants:
    """Tests for module-level constants."""

    def test_allowed_content_types_is_frozenset(self) -> None:
        assert isinstance(ALLOWED_CONTENT_TYPES, frozenset)
        assert "application/pdf" in ALLOWED_CONTENT_TYPES
        assert "text/html" not in ALLOWED_CONTENT_TYPES

    def test_max_file_size(self) -> None:
        assert MAX_FILE_SIZE_BYTES == 50_000_000
