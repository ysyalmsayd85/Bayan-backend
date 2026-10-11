"""Extended tests for application/dto/search_dto.py to increase coverage."""

from __future__ import annotations

from application.dto.search_dto import (
    PaginationDTO,
    SearchIntent,
    SearchQueryDTO,
    SearchResultDTO,
    SearchResultsPageDTO,
)


class TestPaginationDTO:
    def test_defaults(self) -> None:
        p = PaginationDTO()
        assert p.page == 1
        assert p.page_size == 20

    def test_offset_computed(self) -> None:
        p = PaginationDTO(page=3, page_size=10)
        assert p.offset == 20

    def test_limit_alias(self) -> None:
        p = PaginationDTO(page_size=15)
        assert p.limit == 15

    def test_next_page(self) -> None:
        p = PaginationDTO(page=2, page_size=10)
        nxt = p.next_page()
        assert nxt.page == 3
        assert nxt.page_size == 10

    def test_prev_page_returns_none_on_page_one(self) -> None:
        p = PaginationDTO(page=1)
        assert p.prev_page() is None

    def test_prev_page_returns_previous(self) -> None:
        p = PaginationDTO(page=3)
        prev = p.prev_page()
        assert prev is not None
        assert prev.page == 2

    def test_clamp_page_size_noop(self) -> None:
        p = PaginationDTO(page_size=50)
        clamped = p.clamp_page_size()
        assert clamped is p

    def test_clamp_page_size_max(self) -> None:
        p = PaginationDTO(page_size=500)
        clamped = p.clamp_page_size()
        assert clamped.page_size == 100

    def test_clamp_page_size_min(self) -> None:
        p = PaginationDTO(page_size=0)
        clamped = p.clamp_page_size()
        assert clamped.page_size == 1


class TestSearchQueryDTO:
    def test_simple_factory(self) -> None:
        q = SearchQueryDTO.simple(query="test", page=2, page_size=5, filter_category_id="cat1")
        assert q.query == "test"
        assert q.pagination.page == 2
        assert q.pagination.page_size == 5
        assert q.filter_category_id == "cat1"

    def test_browse_factory(self) -> None:
        q = SearchQueryDTO.browse(category_id="cat1")
        assert q.query == ""
        assert q.filter_category_id == "cat1"
        assert q.intent == SearchIntent.BROAD

    def test_with_page(self) -> None:
        q = SearchQueryDTO.simple(query="test")
        q2 = q.with_page(5)
        assert q2.pagination.page == 5
        assert q2.query == "test"

    def test_with_intent(self) -> None:
        q = SearchQueryDTO.simple(query="test")
        q2 = q.with_intent(SearchIntent.TITLE_ONLY)
        assert q2.intent == SearchIntent.TITLE_ONLY

    def test_is_filtered_none(self) -> None:
        q = SearchQueryDTO.simple(query="test")
        assert q.is_filtered() is False

    def test_is_filtered_category(self) -> None:
        q = SearchQueryDTO.simple(query="test", filter_category_id="cat1")
        assert q.is_filtered() is True

    def test_is_filtered_language(self) -> None:
        q = SearchQueryDTO.simple(query="test", filter_language="ar")
        assert q.is_filtered() is True

    def test_is_filtered_year_from(self) -> None:
        q = SearchQueryDTO.simple(query="test", filter_year_from=2020)
        assert q.is_filtered() is True

    def test_is_filtered_year_to(self) -> None:
        q = SearchQueryDTO.simple(query="test", filter_year_to=2024)
        assert q.is_filtered() is True

    def test_is_empty_query_true(self) -> None:
        q = SearchQueryDTO.simple(query="")
        assert q.is_empty_query() is True

    def test_is_empty_query_false(self) -> None:
        q = SearchQueryDTO.simple(query="test")
        assert q.is_empty_query() is False

    def test_is_empty_query_whitespace(self) -> None:
        q = SearchQueryDTO.simple(query="   ")
        assert q.is_empty_query() is True


class TestSearchResultDTO:
    def test_minimal(self) -> None:
        r = SearchResultDTO(book_id="1", title="Test")
        assert r.book_id == "1"
        assert r.title == "Test"
        assert r.author is None

    def test_full(self) -> None:
        r = SearchResultDTO(
            book_id="1",
            title="Test",
            author="Auth",
            category_id="cat1",
            score=0.95,
            highlight="<b>Test</b>",
            extra={"source": "pg"},
        )
        assert r.score == 0.95
        assert r.highlight == "<b>Test</b>"


class TestSearchResultsPageDTO:
    def test_total_pages_ceiling(self) -> None:
        page = PaginationDTO(page=1, page_size=10)
        result = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="T")],
            total_count=25,
            pagination=page,
            query_dto=SearchQueryDTO(query="test", intent=SearchIntent.BROAD),
        )
        assert result.total_pages == 3

    def test_total_pages_zero_count(self) -> None:
        page = PaginationDTO(page=1, page_size=10)
        result = SearchResultsPageDTO(
            items=[],
            total_count=0,
            pagination=page,
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.total_pages == 1

    def test_has_next_page_true(self) -> None:
        page = PaginationDTO(page=1, page_size=10)
        result = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="T")],
            total_count=25,
            pagination=page,
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.has_next_page is True

    def test_has_next_page_false(self) -> None:
        page = PaginationDTO(page=3, page_size=10)
        result = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="T")],
            total_count=25,
            pagination=page,
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.has_next_page is False

    def test_has_prev_page_true(self) -> None:
        page = PaginationDTO(page=2, page_size=10)
        result = SearchResultsPageDTO(
            items=[],
            total_count=25,
            pagination=page,
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.has_prev_page is True

    def test_has_prev_page_false(self) -> None:
        page = PaginationDTO(page=1, page_size=10)
        result = SearchResultsPageDTO(
            items=[],
            total_count=25,
            pagination=page,
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.has_prev_page is False

    def test_is_empty_true(self) -> None:
        page = PaginationDTO(page=1, page_size=10)
        result = SearchResultsPageDTO(
            items=[],
            total_count=0,
            pagination=page,
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.is_empty is True

    def test_is_empty_false(self) -> None:
        result = SearchResultsPageDTO(
            items=[SearchResultDTO(book_id="1", title="T")],
            total_count=1,
            pagination=PaginationDTO(),
            query_dto=SearchQueryDTO(query="t", intent=SearchIntent.BROAD),
        )
        assert result.is_empty is False

    def test_empty_factory(self) -> None:
        q = SearchQueryDTO.simple(query="t")
        result = SearchResultsPageDTO.empty(q)
        assert result.items == []
        assert result.total_count == 0
        assert result.is_empty is True
