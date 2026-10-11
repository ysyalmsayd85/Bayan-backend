"""Shared visual helpers for discover-style card rendering.

application/services/discover_visuals.py
─────────────────────────────────────────

Extracted from ``get_discover_feed_uc`` so that the Recommendation feed (F5)
and the Discover feed reuse one source of truth for category card gradients.
"""

from __future__ import annotations

from application.dto.discover_dto import CoverColor

__all__ = ["COVER_COLOR_PALETTE", "DEFAULT_COLOR", "cover_color_for"]


COVER_COLOR_PALETTE: dict[str, tuple[str, str]] = {
    "علوم الحاسوب": ("#667eea", "#764ba2"),
    "برمجة": ("#f093fb", "#f5576c"),
    "هندسة": ("#4facfe", "#00f2fe"),
    "طب": ("#43e97b", "#38f9d7"),
    "رياضيات": ("#fa709a", "#fee140"),
    "فيزياء": ("#a18cd1", "#fbc2eb"),
    "كيمياء": ("#fccb90", "#d57eeb"),
    "أحياء": ("#e0c3fc", "#8ec5fc"),
    "تاريخ": ("#f5576c", "#ff6f00"),
    "جغرافيا": ("#4facfe", "#00f2fe"),
    "فلسفة": ("#43e97b", "#38f9d7"),
    "علم نفس": ("#fa709a", "#fee140"),
    "دين": ("#a18cd1", "#fbc2eb"),
    "لغة عربية": ("#fccb90", "#d57eeb"),
    "لغة إنجليزية": ("#667eea", "#764ba2"),
    "لغة فرنسية": ("#e0c3fc", "#8ec5fc"),
    "أدب": ("#f5576c", "#ff6f00"),
    "شعر": ("#4facfe", "#00f2fe"),
    "رواية": ("#43e97b", "#38f9d7"),
    "قصة": ("#fa709a", "#fee140"),
    "أطفال": ("#a18cd1", "#fbc2eb"),
    "تعليم": ("#fccb90", "#d57eeb"),
    "اقتصاد": ("#667eea", "#764ba2"),
    "إدارة": ("#e0c3fc", "#8ec5fc"),
    "قانون": ("#f5576c", "#ff6f00"),
    "إعلام": ("#4facfe", "#00f2fe"),
    "فنون": ("#43e97b", "#38f9d7"),
    "موسيقى": ("#fa709a", "#fee140"),
    "رياضة": ("#a18cd1", "#fbc2eb"),
    "سياسة": ("#fccb90", "#d57eeb"),
    "اجتماع": ("#667eea", "#764ba2"),
    "ثقافة": ("#e0c3fc", "#8ec5fc"),
    "سفر": ("#f5576c", "#ff6f00"),
    "طبخ": ("#4facfe", "#00f2fe"),
    "تكنولوجيا": ("#43e97b", "#38f9d7"),
}

DEFAULT_COLOR = ("#667eea", "#764ba2")


def cover_color_for(category_name: str) -> CoverColor:
    """Return the gradient for a category *name* (palette fallback)."""
    from_c, to_c = COVER_COLOR_PALETTE.get(category_name, DEFAULT_COLOR)
    return CoverColor(from_=from_c, to=to_c)
