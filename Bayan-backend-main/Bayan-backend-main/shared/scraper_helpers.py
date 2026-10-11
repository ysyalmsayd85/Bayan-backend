"""Pure, dependency-free helpers for HTTP scraping safety.

Extracted from ``services/scraper.py``.  Lives in ``shared/`` because
multiple infrastructure adapters import these constants; they must not
live inside any single adapter module.

Rules:
  - Zero external dependencies — stdlib only.
  - No async, no I/O, no state.
  - Constants are module-level singletons — define once, import everywhere.
"""

from __future__ import annotations

import re

__all__ = [
    "ALLOWED_CONTENT_TYPES",
    "MAX_FILE_SIZE_BYTES",
    "clean",
    "is_cloudflare_challenge",
    "parse_size",
]

# ── Content-type allow-list ───────────────────────────────────
#
# Only these MIME types are accepted when downloading a book file.
# Any other Content-Type causes the downloader to abort immediately
# rather than writing garbage to disk.
#
# Sourced from legacy services/scraper.py — now the single definition.

ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "application/octet-stream",
        # Some servers serve PDFs under these types:
        "binary/octet-stream",
        "application/x-pdf",
        "application/force-download",
        "application/download",
    }
)

# ── File-size guard ───────────────────────────────────────────
#
# Abort streaming downloads that exceed this byte threshold.
# 50 MB matches the legacy hard-coded value in scraper.py and
# Telegram's own bot-API document upload limit.

MAX_FILE_SIZE_BYTES: int = 50_000_000  # 50 MB


# ── Shared Scraping Helpers (DRY Fix) ─────────────────────────
#
# Extracted from libgen_adapter and annas_archive_adapter to
# resolve Phase 11 DRY violations and reduce C-level hotspots.


def parse_size(size_str: str) -> int:
    """Convert a human-readable size string to bytes.

    Returns 0 on failure.
    """
    if not size_str:
        return 0

    size_str = size_str.upper().strip()
    match = re.search(r"([\d\.]+)\s*([KMG]?B)", size_str)
    if not match:
        return 0

    try:
        val = float(match.group(1))
    except ValueError:
        return 0

    unit = match.group(2)
    if unit == "KB":
        return int(val * 1024)
    if unit == "MB":
        return int(val * 1024**2)
    if unit == "GB":
        return int(val * 1024**3)

    return int(val)


def clean(tag: object) -> str:
    """Return stripped text from a BeautifulSoup tag, or empty string.

    Takes ``object`` to strictly avoid external ``bs4`` dependency.
    """
    if tag and hasattr(tag, "get_text"):
        return str(tag.get_text(strip=True))
    return ""


# ── Cloudflare challenge detector ────────────────────────────
#
# Cloudflare serves an interstitial HTML page when it suspects a
# bot.  Detecting it early avoids wasting retry budget on requests
# that will never return actual content.
#
# Detection strategy: look for a combination of well-known
# Cloudflare fingerprints in the raw HTML body.  We use multiple
# independent signals so that a single coincidental match in a
# legitimate page does not trigger a false positive.

# Signal 1 — meta generator tag Cloudflare adds to its pages
_CF_META_RE = re.compile(
    r'<meta[^>]+name=["\']?cf-[a-z\-]+["\']?',
    re.IGNORECASE,
)

# Signal 2 — Cloudflare's challenge script markers
_CF_SCRIPT_MARKERS: tuple[str, ...] = (
    "challenges.cloudflare.com",
    "/cdn-cgi/challenge-platform/",
    "cf_clearance",
    "__cf_bm",
    "cloudflare-static",
)

# Signal 3 — page title / heading text used in challenge pages
_CF_TITLE_RE = re.compile(
    r"<title>[^<]*(?:just a moment|attention required|checking your browser)[^<]*</title>",
    re.IGNORECASE,
)

# Signal 4 — the JS challenge form Cloudflare injects
_CF_FORM_RE = re.compile(
    r'<form[^>]+action=["\'][^"\']*cdn-cgi/l/chk_',
    re.IGNORECASE,
)


def is_cloudflare_challenge(html: str) -> bool:
    """Return ``True`` if *html* looks like a Cloudflare bot-protection page.

    Detection requires **at least two independent signals** to fire
    before returning ``True``, reducing false positives on pages that
    happen to reference Cloudflare scripts for legitimate reasons
    (e.g. analytics snippets).

    Parameters
    ----------
    html:
        The raw HTML body of an HTTP response as a ``str``.  An empty
        string always returns ``False``.

    Returns
    -------
    bool
        ``True`` if the page is a Cloudflare challenge; ``False``
        otherwise.

    Examples
    --------
    >>> is_cloudflare_challenge("")
    False
    >>> is_cloudflare_challenge("<title>Just a moment...</title>")
    False  # only one signal — not enough
    >>> snippet = (
    ...     "<title>Just a moment...</title>"
    ...     "<script src='https://challenges.cloudflare.com/turnstile/v0/api.js'>"
    ... )
    >>> is_cloudflare_challenge(snippet)
    True

    """
    if not html:
        return False

    hits = 0

    # Signal 1 — CF meta tag
    if _CF_META_RE.search(html):
        hits += 1

    # Signal 2 — script / cookie markers (any single occurrence counts)
    if any(marker in html for marker in _CF_SCRIPT_MARKERS):
        hits += 1

    # Signal 3 — challenge title
    if _CF_TITLE_RE.search(html):
        hits += 1

    # Signal 4 — challenge form
    if _CF_FORM_RE.search(html):
        hits += 1

    # Require at least 2 independent signals to avoid false positives
    return hits >= 2
