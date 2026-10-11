"""Tests for application/dto/search_dto.py."""

from __future__ import annotations

import pytest

from application.dto.search_dto import (
    PaginationDTO,
    SearchQueryDTO,
    SearchResultDTO,
    SearchResultsPageDTO,
)
from domain.services.search_intent import SearchIntent


class TestPaginationDTO:
    def test_default_page(self) -> None:
        p = PaginationDTO()
        assert p.page == 1
        assert p.page_size == 20

    def test_custom_page(self) -> None:
        p = PaginationDTO(page=3, page_size=10)
        assert p.page == 3
        assert p.page_size == 10

    def test_offset(self) -> None:
        p = PaginationDTO(page=3, page_size=10)
        assert p.offset == (3 - 1) * 10

    def test_limit_alias(self) -> None:
        p = PaginationDTO(page_size=15)
        assert p.limit == 15

    def test_next_page(self) -> None:
        p = PaginationDTO(page=2, page_size=10)
        n = p.next_page()
        assert n.page == 3
        assert n.page_size == 10
        assert n is not p

    def test_prev_page_from_page_2(self) -> None:
        p = PaginationDTO(page=2, page_size=10)
        prev = p.prev_page()
        assert prev is not None
        assert prev.page == 1
        assert prev.page_size == 10

    def test_prev_page_from_page_1_is_none(self) -> None:
        p = PaginationDTO(page=1, page_size=10)
        assert p.prev_page() is None

    def test_prev_page_never_negative(self) -> None:
        p = PaginationDTO(page=0, page_size=10)
        assert p.prev_page() is None

    def test_clamp_page_size_upper(self) -> None:
        p = PaginationDTO(page=1, page_size=200)
        clamped = p.clamp_page_size()
        assert clamped.page_size == 100
        assert clamped is not p

    def test_clamp_page_size_lower(self) -> None:
        p = PaginationDTO(page=1, page_size=0)
        clamped = p.clamp_page_size()
        assert clamped.page_size == 1
        assert clamped is not p

    def test_clamp_page_size_noop(self) -> None:
        p = PaginationDTO(page=1, page_size=50)
        clamped = p.clamp_page_size()
        assert clamped is p

    def test_immutable(self) -> None:
        p = PaginationDTO(page=1, page_size=20)
        with pytest.raises(AttributeError):
            p.page = 2  # type: ignore[misc]


class TestSearchQueryDTO:
    def test_simple_factory_defaults(self) -> None:
        dto = SearchQueryDTO.simple(query="test")
        assert dto.query == "test"
        assert dto.intent is SearchIntent.BROAD
        assert dto.pagination.page == 1
        assert dto.pagination.page_size == 20
        assert dto.filter_category_id is None

    def test_simple_factory_custom(self) -> None:
        dto = SearchQueryDTO.simple(
            query="test",
            intent=SearchIntent.TITLE_ONLY,
            page=2,
            page_size=15,
            filter_category_id="cat1",
        )
        assert dto.query == "test"
        assert dto.intent is SearchIntent.TITLE_ONLY
        assert dto.pagination.page == 2
        assert dto.pagination.page_size == 15
        assert dto.filter_category_id == "cat1"

    def test_browse_factory(self) -> None:
        dto = SearchQueryDTO.browse(category_id="cat42", page=1, page_size=10)
        assert dto.query == ""
        assert dto.filter_category_id == "cat42"
        assert dto.pagination.page == 1
        assert dto.pagination.page_size == 10

    def test_with_page(self) -> None:
        dto = SearchQueryDTO.simple(query="hello")
        updated = dto.with_page(5)
        assert updated.pagination.page == 5
        assert updated.query == "hello"
        assert updated is not dto

    def test_with_intent(self) -> None:
        dto = SearchQueryDTO.simple(query="hello")
        updated = dto.with_intent(SearchIntent.TITLE_AND_AUTHOR)
        assert updated.intent is SearchIntent.TITLE_AND_AUTHOR
        assert updated.query == "hello"
        assert updated is not dto

    def test_is_filtered_true(self) -> None:
        dto = SearchQueryDTO.simple(query="hello", filter_category_id="cat1")
        assert dto.is_filtered() is True

    def test_is_filtered_false(self) -> None:
        dto = SearchQueryDTO.simple(query="hello")
        assert dto.is_filtered() is False

    def test_is_empty_query_true(self) -> None:
        dto = SearchQueryDTO(query="", intent=SearchIntent.BROAD)
        assert dto.is_empty_query() is True

    def test_is_empty_query_whitespace(self) -> None:
        dto = SearchQueryDTO(query="   ", intent=SearchIntent.BROAD)
        assert dto.is_empty_query() is True

    def test_is_empty_query_false(self) -> None:
        dto = SearchQueryDTO(query="hello", intent=SearchIntent.BROAD)
        assert dto.is_empty_query() is False

    def test_repr(self) -> None:
        dto = SearchQueryDTO(query="test", intent=SearchIntent.BROAD)
        r = repr(dto)
        assert "SearchQueryDTO" in r
        assert "test" in r
        assert "BROAD" in r

    def test_default_sort(self) -> None:
        dto = SearchQueryDTO.simple(query="test")
        assert dto.sort == "relevance"

    def test_custom_sort(self) -> None:
        dto = SearchQueryDTO.simple(query="test", sort="newest")
        assert dto.sort == "newest"

    def test_sort_preserved_on_with_page(self) -> None:
        dto = SearchQueryDTO.simple(query="test", sort="downloads")
        assert dto.with_page(2).sort == "downloads"

    def test_browse_accepts_sort(self) -> None:
        dto = SearchQueryDTO.browse(category_id="5", sort="views")
        assert dto.sort == "views"
        assert dto.filter_category_id == "5"
        assert dto.is_empty_query()


class TestSearchResultDTO:
    def test_minimal(self) -> None:
        r = SearchResultDTO(book_id="1", title="Test Book")
        assert r.book_id == "1"
        assert r.title == "Test Book"
        assert r.author is None
        assert r.score is None
        assert r.highlight is None
        assert r.extra is None

    def test_full(self) -> None:
        r = SearchResultDTO(
            book_id="42",
            title="The Title",
            author="Author",
            category_id="cat1",
            score=0.95,
            highlight="<b>matched</b> text",
            extra={"source": "test"},
        )
        assert r.author == "Author"
        assert r.score == 0.95
        assert r.highlight == "<b>matched</b> text"
        assert r.extra == {"source": "test"}


class TestSearchResultsPageDTO:
    def test_total_pages_with_results(self) -> None:
        pagination = PaginationDTO(page=1, page_size=10)
        dto = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="A")],
            total_count=25,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.total_pages == 3

    def test_total_pages_zero_count(self) -> None:
        pagination = PaginationDTO(page=1, page_size=10)
        dto = SearchResultsPageDTO(
            items=[],
            total_count=0,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.total_pages == 1

    def test_total_pages_zero_page_size(self) -> None:
        pagination = PaginationDTO(page=1, page_size=0)
        dto = SearchResultsPageDTO(
            items=[],
            total_count=10,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.total_pages == 0

    def test_has_next_page_true(self) -> None:
        pagination = PaginationDTO(page=1, page_size=10)
        dto = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="A")],
            total_count=25,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.has_next_page is True

    def test_has_next_page_false(self) -> None:
        pagination = PaginationDTO(page=3, page_size=10)
        dto = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="A")],
            total_count=25,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.has_next_page is False

    def test_has_prev_page_true(self) -> None:
        pagination = PaginationDTO(page=2, page_size=10)
        dto = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="A")],
            total_count=25,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.has_prev_page is True

    def test_has_prev_page_false(self) -> None:
        pagination = PaginationDTO(page=1, page_size=10)
        dto = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="A")],
            total_count=25,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.has_prev_page is False

    def test_is_empty_true(self) -> None:
        pagination = PaginationDTO(page=1, page_size=10)
        dto = SearchResultsPageDTO(
            items=[],
            total_count=0,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.is_empty is True

    def test_is_empty_false(self) -> None:
        pagination = PaginationDTO(page=1, page_size=10)
        dto = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="A")],
            total_count=1,
            pagination=pagination,
            query_dto=SearchQueryDTO.simple(query="test"),
        )
        assert dto.is_empty is False

    def test_empty_factory(self) -> None:
        query_dto = SearchQueryDTO.simple(query="nothing")
        dto = SearchResultsPageDTO.empty(query_dto)
        assert dto.items == []
        assert dto.total_count == 0
        assert dto.is_empty
        assert dto.pagination is query_dto.pagination
