"""Tests for domain/services/category_matcher.py — token-overlap matcher.

All tests are pure function/entity tests — no infrastructure dependencies.
Uses unittest.mock.patch to verify module-level constant behaviour.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

import domain.services.category_matcher as _cm
from domain.entities.category import Category
from domain.services.category_matcher import (
    CategoryMatchResult,
    find_best_category,
    find_best_subcategory,
    tokenize_for_matching,
)
from shared.ids import TenantId

_TENANT = TenantId("test-tenant-1")


# ── Helpers ───────────────────────────────────────────────────────────────────


def _cat(id_: int, name: str, parent_id: int | None = None) -> Category:
    return Category(tenant_id=_TENANT, id=id_, name=name, parent_id=parent_id)


# ── Shared category fixtures ──────────────────────────────────────────────────

ROOT_PROG = _cat(1, "Programming")
ROOT_SCI = _cat(2, "Science")
CHILD_PY = _cat(11, "Python", parent_id=1)
CHILD_JV = _cat(12, "Java", parent_id=1)
CHILD_PHY = _cat(21, "Physics", parent_id=2)
UNRELATED = _cat(99, "Unrelated", parent_id=None)

ALL_CATS: list[Category] = [
    ROOT_PROG,
    ROOT_SCI,
    CHILD_PY,
    CHILD_JV,
    CHILD_PHY,
    UNRELATED,
]


# ══════════════════════════════════════════════════════════════════════════════
# Tokenize
# ══════════════════════════════════════════════════════════════════════════════


class TestTokenizeForMatching:
    """Tests for tokenize_for_matching."""

    def test_empty_string(self) -> None:
        assert tokenize_for_matching("") == frozenset()

    def test_only_stop_words(self) -> None:
        result = tokenize_for_matching("في و من عن")
        assert result == frozenset()

    def test_arabic_text(self) -> None:
        result = tokenize_for_matching("أحكام الصيام في الفقه الإسلامي")
        assert result == frozenset({"احكام", "الصيام", "الفقه", "الاسلامي"})

    def test_english_text(self) -> None:
        result = tokenize_for_matching("Mastering Python Programming")
        assert result == frozenset({"mastering", "python", "programming"})

    def test_mixed_arabic_english(self) -> None:
        result = tokenize_for_matching("برمجة Python متقدمة")
        assert result == frozenset({"python", "برمجه", "متقدمه"})

    def test_short_words_filtered(self) -> None:
        result = tokenize_for_matching("a an to be")
        assert result == frozenset()

    def test_stop_words_filtered(self) -> None:
        result = tokenize_for_matching("the book of python")
        assert result == frozenset({"book", "python"})

    def test_diacritics_stripped(self) -> None:
        result = tokenize_for_matching("الْقُرْآن")
        assert result == frozenset({"القران"})

    def test_alef_variants_normalised(self) -> None:
        result = tokenize_for_matching("إسلام إيمان أمل آدم")
        assert result == frozenset({"اسلام", "ايمان", "امل", "ادم"})

    def test_ta_marbuta_normalised(self) -> None:
        result = tokenize_for_matching("مكتبة لغة")
        assert result == frozenset({"مكتبه", "لغه"})


# ══════════════════════════════════════════════════════════════════════════════
# find_best_category
# ══════════════════════════════════════════════════════════════════════════════


class TestFindBestCategory:
    """Tests for find_best_category (full-tree search)."""

    def test_direct_name_match(self) -> None:
        result = find_best_category("Programming", ALL_CATS)
        assert result.category_id == 1
        assert result.score == 1.0
        assert result.parent_id is None

    def test_no_match_returns_empty(self) -> None:
        result = find_best_category("xyzzy flobbot", ALL_CATS)
        assert result.category_id is None
        assert result.score == 0.0
        assert result.confident is False

    def test_empty_text(self) -> None:
        result = find_best_category("", ALL_CATS)
        assert result.category_id is None
        assert result.score == 0.0

    def test_subcategory_bonus_outranks_parent(self) -> None:
        result = find_best_category("Python Programming", ALL_CATS)
        assert result.category_id == 11
        assert result.score == 1.5
        assert result.parent_id == 1
        assert result.is_subcategory is True

    def test_tie_lower_id_wins(self) -> None:
        cats = [
            _cat(5, "Science"),
            _cat(3, "Science"),
        ]
        result = find_best_category("Science", cats)
        assert result.category_id == 3

    def test_min_score_excludes_weak_matches(self) -> None:
        result = find_best_category("Programming", ALL_CATS, min_score=2.0)
        assert result.category_id is None

    def test_confident_when_two_or_more_tokens_overlap(self) -> None:
        cats = [
            _cat(1, "Software Engineering"),
            _cat(2, "Data"),
        ]
        result = find_best_category("Software Engineering", cats)
        assert result.confident is True
        assert result.score == 2.0

    def test_not_confident_when_single_token_overlap(self) -> None:
        cats = [
            _cat(1, "Software Engineering"),
            _cat(2, "Data"),
        ]
        result = find_best_category("Software", cats)
        assert result.confident is False
        assert result.score == 1.0

    def test_ignores_stop_words_in_text(self) -> None:
        result = find_best_category("the in Programming of", ALL_CATS)
        assert result.category_id == 1

    def test_partial_match_via_single_token(self) -> None:
        result = find_best_category("Java 21 release", ALL_CATS)
        assert result.category_id == 12
        assert result.matched_tokens == ("java",)

    def test_is_subcategory_flag(self) -> None:
        result = find_best_category("Python", ALL_CATS)
        assert result.is_subcategory is True
        assert result.parent_id == 1

    def test_is_not_subcategory_for_root(self) -> None:
        result = find_best_category("Programming", ALL_CATS)
        assert result.is_subcategory is False
        assert result.parent_id is None


# ══════════════════════════════════════════════════════════════════════════════
# find_best_subcategory
# ══════════════════════════════════════════════════════════════════════════════


class TestFindBestSubcategory:
    """Tests for find_best_subcategory (parent-scoped search)."""

    def test_find_child_under_parent(self) -> None:
        result = find_best_subcategory("Python", ALL_CATS, parent_id=1)
        assert result.category_id == 11
        assert result.parent_id == 1
        assert result.is_subcategory is True

    def test_no_child_matches(self) -> None:
        result = find_best_subcategory("xyzzy", ALL_CATS, parent_id=1)
        assert result.category_id is None
        assert result.score == 0.0

    def test_parent_itself_excluded(self) -> None:
        result = find_best_subcategory("Programming", ALL_CATS, parent_id=1)
        assert result.category_id is None

    def test_other_parent_children_not_returned(self) -> None:
        result = find_best_subcategory("Physics", ALL_CATS, parent_id=1)
        assert result.category_id is None

    def test_restriction_to_specific_parent(self) -> None:
        py_under_1 = _cat(11, "Python", parent_id=1)
        py_under_2 = _cat(21, "Python", parent_id=2)
        cats = [ROOT_PROG, ROOT_SCI, py_under_1, py_under_2]

        r1 = find_best_subcategory("Python", cats, parent_id=1)
        assert r1.category_id == 11

        r2 = find_best_subcategory("Python", cats, parent_id=2)
        assert r2.category_id == 21

    def test_no_children_for_parent_id(self) -> None:
        result = find_best_subcategory("Python", ALL_CATS, parent_id=99)
        assert result.category_id is None

    def test_min_score_filters_subcategory(self) -> None:
        result = find_best_subcategory("Python", ALL_CATS, parent_id=1, min_score=2.0)
        assert result.category_id is None

    def test_subcategory_matched_tokens(self) -> None:
        result = find_best_subcategory("Java Programming", ALL_CATS, parent_id=1)
        assert result.category_id == 12
        assert "java" in result.matched_tokens

    def test_empty_text_returns_empty(self) -> None:
        result = find_best_subcategory("", ALL_CATS, parent_id=1)
        assert result.category_id is None


# ══════════════════════════════════════════════════════════════════════════════
# CategoryMatchResult
# ══════════════════════════════════════════════════════════════════════════════


class TestCategoryMatchResult:
    """Tests for CategoryMatchResult dataclass."""

    def test_direct_instantiation(self) -> None:
        r = CategoryMatchResult(
            category_id=1,
            confident=True,
            score=2.5,
            matched_tokens=("python", "programming"),
            parent_id=None,
            is_subcategory=False,
        )
        assert r.category_id == 1
        assert r.confident is True
        assert r.score == 2.5
        assert r.matched_tokens == ("python", "programming")
        assert r.parent_id is None
        assert r.is_subcategory is False

    def test_confident_at_threshold(self) -> None:
        r = CategoryMatchResult(
            category_id=1,
            confident=True,
            score=2.0,
            matched_tokens=("python", "programming"),
            parent_id=None,
            is_subcategory=False,
        )
        assert r.confident is True

    def test_not_confident_below_threshold(self) -> None:
        r = CategoryMatchResult(
            category_id=1,
            confident=False,
            score=1.5,
            matched_tokens=("python",),
            parent_id=None,
            is_subcategory=False,
        )
        assert r.confident is False

    def test_is_subcategory_true(self) -> None:
        r = CategoryMatchResult(
            category_id=11,
            confident=False,
            score=1.5,
            matched_tokens=("python",),
            parent_id=1,
            is_subcategory=True,
        )
        assert r.is_subcategory is True
        assert r.parent_id == 1

    def test_is_subcategory_false_for_root(self) -> None:
        r = CategoryMatchResult(
            category_id=1,
            confident=True,
            score=2.0,
            matched_tokens=("programming",),
            parent_id=None,
            is_subcategory=False,
        )
        assert r.is_subcategory is False
        assert r.parent_id is None

    def test_frozen_dataclass(self) -> None:
        r = CategoryMatchResult(
            category_id=None,
            confident=False,
            score=0.0,
            matched_tokens=(),
            parent_id=None,
            is_subcategory=False,
        )
        with pytest.raises(AttributeError):
            r.score = 5.0  # type: ignore[misc]


# ══════════════════════════════════════════════════════════════════════════════
# _CONFIDENT_THRESHOLD patching
# ══════════════════════════════════════════════════════════════════════════════


class TestConfidentThreshold:
    """Tests for _CONFIDENT_THRESHOLD behaviour via patching."""

    def test_lowered_threshold_makes_match_confident(self) -> None:
        with patch.object(_cm, "_CONFIDENT_THRESHOLD", 1.0):
            result = find_best_category("Programming", ALL_CATS)
            assert result.confident is True
            assert result.score == 1.0

    def test_raised_threshold_makes_match_not_confident(self) -> None:
        with patch.object(_cm, "_CONFIDENT_THRESHOLD", 2.0):
            cats = [_cat(1, "Software Engineering")]
            result = find_best_category("Software", cats)
            assert result.confident is False
            assert result.score == 1.0

    def test_threshold_reacts_to_bonus(self) -> None:
        with patch.object(_cm, "_CONFIDENT_THRESHOLD", 1.5):
            result = find_best_category("Python Programming", ALL_CATS)
            assert result.confident is True
            assert result.score == 1.5
