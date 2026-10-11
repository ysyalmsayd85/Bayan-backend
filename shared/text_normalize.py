"""Single source of truth for all text normalization."""

from __future__ import annotations

import re
import unicodedata

__all__ = [
    "SEARCH_KEYWORDS",
    "clean_search_query",
    "fold_arabic",
    "normalize_for_hash",
    "sanitize_callback_query",
]

# ── Stop words (format/medium noise only) ───────────────────

SEARCH_KEYWORDS: tuple[str, ...] = (
    "pdf",
    "epub",
    "ebook",
    "mobi",
    "djvu",
    "doc",
    "docx",
    "كتاب",
    "تحميل",
    "تنزيل",
    "تحميل كتاب",
    "قراءة",
    "مجاني",
    "مجانا",
    "مجاناً",
    "اقرأ",
    "حمل",
    "نسخة",
    "book",
    "download",
    "free",
    "read",
    "edition",
    "version",
)

_STOP_SET: frozenset[str] = frozenset(SEARCH_KEYWORDS)

# ── Compiled patterns ────────────────────────────────────────

_PUNCT_RE = re.compile(r'[_\-\.\(\)\[\]{}<>|/\\،؛:؟!?@#$%^&*+=~`\'"«»]')
_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0640]")
_STRAY_RE = re.compile(r"[^\w\s\u0600-\u06FF]", re.UNICODE)
_SPACES_RE = re.compile(r"\s+")


# ── Core: Arabic folding ─────────────────────────────────────


def fold_arabic(text: str) -> str:
    """Normalise Arabic orthographic variants (hamza, diacritics, ta-marbuta)."""
    text = unicodedata.normalize("NFC", text)
    text = _DIACRITICS_RE.sub("", text)
    text = re.sub(r"[أإآٱ]", "ا", text)
    text = text.replace("ة", "ه")
    text = text.replace("ى", "ي")
    return text


# ── For hashing / deduplication ──────────────────────────────


def normalize_for_hash(text: str) -> str:
    """Aggressive normalisation for SHA-256 hashing (strip, lower, fold, remove stop words)."""
    text = text.strip().lower()
    text = _PUNCT_RE.sub(" ", text)
    text = fold_arabic(text)
    tokens = [t for t in text.split() if t not in _STOP_SET]
    text = " ".join(tokens)
    return _SPACES_RE.sub(" ", text).strip()


# ── For search engine queries ────────────────────────────────


def clean_search_query(text: str) -> str:
    """Clean user query before sending to search (preserves Latin case, removes stop words)."""
    text = text.strip()
    text = _PUNCT_RE.sub(" ", text)
    text = _STRAY_RE.sub(" ", text)
    text = fold_arabic(text)
    text = text.lower()
    tokens = [t for t in text.split() if t not in _STOP_SET and len(t) >= 2]
    return _SPACES_RE.sub(" ", " ".join(tokens)).strip()


# ── For Telegram callback_data (sanitise only, no folding) ───


def sanitize_callback_query(text: str) -> str:
    r"""Remove forbidden characters for aiogram callback_data.

    Keeps the original text structure (no folding, no stop-word removal).
    Forbidden: : ; , . ! ? @ # $ % ^ & * ( ) [ ] { } \\ / | = + < > ` ~.
    """
    forbidden = r"[:;,.!?@#$%^&*()\[\]{}\\/|=+<>`~]"
    cleaned = re.sub(forbidden, " ", text)
    return " ".join(cleaned.split())
