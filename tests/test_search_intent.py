"""Tests for domain/services/search_intent.py — pure function classification.

Zero external dependencies, no mocks needed.
"""

from __future__ import annotations

import pytest

from domain.services.search_intent import (
    SearchIntent,
    SearchIntentResult,
    classify_message,
    is_book_search,
    parse_search_intent,
)


class TestParseSearchIntent:
    """Tests for parse_search_intent."""

    def test_empty_query(self) -> None:
        assert parse_search_intent("") is SearchIntent.BROAD

    def test_blank_query(self) -> None:
        assert parse_search_intent("   ") is SearchIntent.BROAD

    def test_author_signal_للكاتب(self) -> None:
        assert parse_search_intent("كتب للكاتب نجيب محفوظ") is SearchIntent.AUTHOR_ONLY

    def test_author_signal_تأليف(self) -> None:
        assert parse_search_intent("تأليف فلان") is SearchIntent.AUTHOR_ONLY

    def test_author_signal_written_by(self) -> None:
        assert parse_search_intent("written by author") is SearchIntent.AUTHOR_ONLY

    def test_title_signal_كتاب_بعنوان(self) -> None:
        assert parse_search_intent("كتاب بعنوان البؤساء") is SearchIntent.TITLE_ONLY

    def test_title_signal_أريد_كتاب_explicit(self) -> None:
        assert parse_search_intent("أريد كتاب البؤساء") is SearchIntent.TITLE_ONLY

    def test_title_signal_ابحث_عن_كتاب_explicit(self) -> None:
        assert parse_search_intent("ابحث عن كتاب") is SearchIntent.TITLE_ONLY

    def test_title_and_author(self) -> None:
        assert parse_search_intent("كتب للكاتب نجيب محفوظ بعنوان البؤساء") is SearchIntent.TITLE_AND_AUTHOR

    def test_category_signal_قسم(self) -> None:
        assert parse_search_intent("قسم العلوم") is SearchIntent.CATEGORY_ONLY

    def test_category_signal_تصنيف(self) -> None:
        assert parse_search_intent("تصنيف الفقه") is SearchIntent.CATEGORY_ONLY

    def test_recommendation_signal_اقترح(self) -> None:
        assert parse_search_intent("اقترح كتب عن العادات") is SearchIntent.RECOMMENDATION

    def test_recommendation_signal_أفضل_كتب(self) -> None:
        assert parse_search_intent("أفضل كتب البرمجة") is SearchIntent.RECOMMENDATION

    def test_recommendation_signal_english(self) -> None:
        assert parse_search_intent("recommend books") is SearchIntent.RECOMMENDATION

    def test_broad_arabic_fiction(self) -> None:
        assert parse_search_intent("رواية خيال علمي") is SearchIntent.BROAD

    def test_broad_history(self) -> None:
        assert parse_search_intent("تاريخ مصر") is SearchIntent.BROAD

    def test_author_trumps_recommendation(self) -> None:
        assert parse_search_intent("اقترح كتب للكاتب نجيب محفوظ") is SearchIntent.AUTHOR_ONLY

    def test_title_trumps_category(self) -> None:
        assert parse_search_intent("كتاب بعنوان X في قسم العلوم") is SearchIntent.TITLE_ONLY

    def test_author_trumps_category(self) -> None:
        assert parse_search_intent("تأليف فلان في قسم العلوم") is SearchIntent.AUTHOR_ONLY

    def test_title_trumps_broad_fallback(self) -> None:
        assert parse_search_intent("كتاب بعنوان رواية خيال") is SearchIntent.TITLE_ONLY

    def test_author_english_colon(self) -> None:
        assert parse_search_intent("author: نجيب محفوظ") is SearchIntent.AUTHOR_ONLY

    def test_title_english_titled(self) -> None:
        assert parse_search_intent("book titled The Alchemist") is SearchIntent.TITLE_ONLY

    def test_explicit_english_find_book(self) -> None:
        assert parse_search_intent("find book Python") is SearchIntent.TITLE_ONLY


class TestClassifyMessage:
    """Tests for classify_message."""

    def test_empty_message(self) -> None:
        r = classify_message("")
        assert r.intent is SearchIntent.BROAD
        assert r.is_book_search is False
        assert r.is_conversational is False

    def test_blank_message(self) -> None:
        r = classify_message("   ")
        assert r.intent is SearchIntent.BROAD
        assert r.is_book_search is False
        assert r.is_conversational is False

    def test_conversational_مرحبا(self) -> None:
        r = classify_message("مرحبا")
        assert r.is_conversational is True
        assert r.is_book_search is False

    def test_conversational_كيف_حالك(self) -> None:
        r = classify_message("كيف حالك")
        assert r.is_conversational is True
        assert r.is_book_search is False

    def test_conversational_شكرا(self) -> None:
        r = classify_message("شكرا")
        assert r.is_conversational is True
        assert r.is_book_search is False

    def test_conversational_hello(self) -> None:
        r = classify_message("hello")
        assert r.is_conversational is True
        assert r.is_book_search is False

    def test_conversational_hi(self) -> None:
        r = classify_message("hi")
        assert r.is_conversational is True

    def test_conversational_how_are_you(self) -> None:
        r = classify_message("how are you")
        assert r.is_conversational is True

    def test_conversational_thanks(self) -> None:
        r = classify_message("thanks")
        assert r.is_conversational is True

    def test_conversational_ما_اسمك(self) -> None:
        r = classify_message("ما اسمك")
        assert r.is_conversational is True

    def test_book_search_author(self) -> None:
        r = classify_message("كتب للكاتب نجيب محفوظ")
        assert r.is_book_search is True
        assert r.is_conversational is False
        assert r.intent is SearchIntent.AUTHOR_ONLY

    def test_book_search_title(self) -> None:
        r = classify_message("كتاب بعنوان البؤساء")
        assert r.is_book_search is True
        assert r.is_conversational is False
        assert r.intent is SearchIntent.TITLE_ONLY

    def test_recommendation(self) -> None:
        r = classify_message("اقترح كتب")
        assert r.is_book_search is False
        assert r.is_conversational is False
        assert r.intent is SearchIntent.RECOMMENDATION

    def test_broad_route_to_book_search(self) -> None:
        r = classify_message("رواية خيال علمي")
        assert r.is_book_search is True
        assert r.is_conversational is False
        assert r.intent is SearchIntent.BROAD

    def test_conversational_does_not_enter_search_path(self) -> None:
        r = classify_message("مرحبا كيف حالك")
        assert r.is_conversational is True
        assert r.is_book_search is False


class TestIsBookSearch:
    """Tests for is_book_search."""

    def test_author_search(self) -> None:
        assert is_book_search("كتب للكاتب نجيب محفوظ") is True

    def test_title_search(self) -> None:
        assert is_book_search("كتاب بعنوان البؤساء") is True

    def test_recommendation(self) -> None:
        assert is_book_search("اقترح كتب") is False

    def test_conversational(self) -> None:
        assert is_book_search("مرحبا") is False

    def test_empty_string(self) -> None:
        assert is_book_search("") is False

    def test_broad_query(self) -> None:
        assert is_book_search("رواية خيال علمي") is True


class TestSearchIntentResult:
    """Tests for SearchIntentResult dataclass."""

    def test_direct_instantiation(self) -> None:
        r = SearchIntentResult(
            intent=SearchIntent.RECOMMENDATION,
            is_book_search=False,
            is_conversational=True,
        )
        assert r.intent is SearchIntent.RECOMMENDATION
        assert r.is_book_search is False
        assert r.is_conversational is True

    def test_all_fields_typed(self) -> None:
        r = SearchIntentResult(
            intent=SearchIntent.BROAD,
            is_book_search=True,
            is_conversational=False,
        )
        assert isinstance(r.intent, SearchIntent)
        assert isinstance(r.is_book_search, bool)
        assert isinstance(r.is_conversational, bool)

    def test_frozen_dataclass(self) -> None:
        r = SearchIntentResult(
            intent=SearchIntent.BROAD,
            is_book_search=False,
            is_conversational=False,
        )
        with pytest.raises(AttributeError):
            r.intent = SearchIntent.TITLE_ONLY  # type: ignore[misc]
