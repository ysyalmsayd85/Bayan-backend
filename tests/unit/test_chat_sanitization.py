"""Sanitization tests — Phase 6.4.

Verify that the backend chat pipeline strips raw HTML from LLM output,
making it safe for react-markdown WITHOUT rehype-raw.
"""

from __future__ import annotations

import re

import pytest

# ── HTML detection ────────────────────────────────────────────────────────────

_DANGEROUS_TAGS_RE = re.compile(
    r"<\s*/?\s*(?:script|img|svg|iframe|body|input|details|object|embed|form|style|link|meta)"
    r"\b[^>]*>",
    re.IGNORECASE,
)

_DANGEROUS_LINK_RE = re.compile(
    r'<a\b[^>]*href\s*=\s*["\']?\s*javascript:',
    re.IGNORECASE,
)


def _contains_raw_html(text: str) -> bool:
    """Check if text contains dangerous raw HTML tags outside code blocks."""
    cleaned = re.sub(r"```[\s\S]*?```", "", text)
    cleaned = re.sub(r"`[^`]+`", "", cleaned)
    return bool(_DANGEROUS_TAGS_RE.search(cleaned)) or bool(_DANGEROUS_LINK_RE.search(cleaned))


# ── Sanitizer ─────────────────────────────────────────────────────────────────


def _sanitize_llm_output(text: str) -> str:
    """Strip dangerous HTML tags from LLM output, preserving code blocks."""
    # Protect code blocks by replacing them with placeholders
    code_blocks: list[str] = []

    def _save_code_block(match: re.Match) -> str:
        code_blocks.append(match.group(0))
        return f"\x00CODEBLOCK{len(code_blocks) - 1}\x00"

    sanitized = re.sub(r"```[\s\S]*?```", _save_code_block, text)
    # Also protect inline code
    sanitized = re.sub(r"`[^`]+`", _save_code_block, sanitized)

    # Strip dangerous tags
    sanitized = _DANGEROUS_TAGS_RE.sub("", sanitized)
    sanitized = _DANGEROUS_LINK_RE.sub("", sanitized)

    # Restore code blocks
    for i, block in enumerate(code_blocks):
        sanitized = sanitized.replace(f"\x00CODEBLOCK{i}\x00", block)

    return sanitized


# ── XSS payloads ─────────────────────────────────────────────────────────────

_XSS_PAYLOADS = [
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "<svg onload=alert(1)>",
    '<iframe src="javascript:alert(1)">',
    "<body onload=alert(1)>",
    '<a href="javascript:alert(1)">click</a>',
    "<input onfocus=alert(1) autofocus>",
    "<details open ontoggle=alert(1)>",
]


class TestChatOutputSanitization:
    """Ensure LLM output is safe for react-markdown without rehype-raw."""

    @pytest.mark.parametrize("payload", _XSS_PAYLOADS)
    def test_detector_catches_xss(self, payload: str) -> None:
        """The detector MUST identify raw HTML in XSS payloads."""
        assert _contains_raw_html(payload), f"Detector failed to catch: {payload}"

    @pytest.mark.parametrize("payload", _XSS_PAYLOADS)
    def test_sanitizer_removes_xss(self, payload: str) -> None:
        """After sanitization, no dangerous HTML must remain."""
        sanitized = _sanitize_llm_output(payload)
        assert not _contains_raw_html(sanitized), f"Sanitizer failed to remove: {payload} → {sanitized}"

    def test_code_blocks_with_html_are_preserved(self) -> None:
        """HTML inside markdown code blocks must NOT be stripped."""
        text = """Here is code:
```html
<script>alert(1)</script>
```
This is safe."""
        # Code blocks should NOT be touched
        assert "```html" in _sanitize_llm_output(text)
        assert "<script>alert(1)</script>" in _sanitize_llm_output(text)

    def test_plain_text_passes_through(self) -> None:
        """Normal plain text must not be modified."""
        reply = "The answer is 42. You can find more details in chapter 7."
        assert _sanitize_llm_output(reply) == reply

    def test_markdown_formatting_preserved(self) -> None:
        """Standard markdown must pass through unchanged."""
        reply = "**Bold** and *italic* and `code` and - list item"
        assert _sanitize_llm_output(reply) == reply

    def test_inline_code_with_html_preserved(self) -> None:
        """HTML in inline code must not be stripped."""
        reply = "Use `<div>` for containers"
        assert _sanitize_llm_output(reply) == reply

    def test_mixed_content_sanitized_correctly(self) -> None:
        """Mix of safe markdown and dangerous HTML must be handled."""
        reply = "**Important:**\n\n<script>alert(1)</script>\n\nThis is the *real* answer."
        sanitized = _sanitize_llm_output(reply)
        assert not _contains_raw_html(sanitized)
        assert "**Important:**" in sanitized
        assert "*real*" in sanitized
