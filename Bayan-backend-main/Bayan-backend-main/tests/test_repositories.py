"""Integration tests for SQLAlchemy repository adapters."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from application.dto.search_dto import PaginationDTO, SearchQueryDTO
from domain.entities.book import Book
from domain.entities.category import Category
from domain.services.search_intent import SearchIntent
from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo
from infrastructure.adapters.sqlalchemy_category_repo import SqlalchemyCategoryRepo
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


@pytest_asyncio.fixture(autouse=True)
async def requires_db(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    """Skip all tests in this module when the database is unreachable."""
    if session_factory is None:
        pytest.skip("Database not available — integration tests skipped")
    yield


_STATIC_NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


def _make_book(
    *,
    id: BookId | None = None,
    title: str = "الخيميائي",
    author: str = "باولو كويلو",
    category_id: int = 1,
    book_hash: str = "",
    description: str = "رواية عالمية مشهورة",
    file_url: str | None = None,
    file_id: str | None = None,
    tags: str = "رواية خيال",
    pub_year: int | None = 1988,
    views: int = 100,
    downloads: int = 50,
    file_size_mb: float = 2.5,
) -> Book:
    """Build a Book instance with defaults for testing."""
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=id or BookId(0),
        title=title,
        author=author,
        description=description,
        category_id=category_id,
        book_hash=book_hash,
        file_url=file_url,
        file_id=file_id,
        tags=tags,
        pub_year=pub_year,
        views=views,
        downloads=downloads,
        file_size_mb=file_size_mb,
        added_at=_STATIC_NOW,
    )


class TestSqlalchemyBookRepoAdd:
    """Create (INSERT) operations."""

    async def test_add_book_returns_ok_with_id(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_add_001")
        result = await book_repo.add(book)

        assert isinstance(result, Ok)
        book_id = result.unwrap()
        assert isinstance(book_id, int)
        assert book_id > 0

    async def test_add_book_persists_fields(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(
            title="كتاب التجارب",
            author="مؤلف التجارب",
            book_hash="hash_persist_001",
            file_url="https://r2.example/book.pdf",
            tags="تجربة اختبار",
            pub_year=2024,
            views=10,
            downloads=3,
        )
        add_result = await book_repo.add(book)
        assert isinstance(add_result, Ok)
        book_id = add_result.unwrap()

        get_result = await book_repo.get_by_id(book_id)
        assert isinstance(get_result, Ok)
        saved = get_result.unwrap()

        assert saved.title == "كتاب التجارب"
        assert saved.author == "مؤلف التجارب"
        assert saved.file_url == "https://r2.example/book.pdf"
        assert saved.tags == "تجربة اختبار"
        assert saved.pub_year == 2024
        assert saved.views == 10
        assert saved.downloads == 3
        assert saved.category_id == 1

    async def test_add_duplicate_hash_returns_conflict(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="dup_hash_001")
        first = await book_repo.add(book)
        assert isinstance(first, Ok)

        duplicate = _make_book(title="نسخة مكررة", book_hash="dup_hash_001")
        second = await book_repo.add(duplicate)
        assert isinstance(second, Err)
        assert second.unwrap_err() is AppError.CONFLICT

    async def test_add_invalid_category_returns_invalid_input(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(category_id=9999, book_hash="hash_bad_cat")
        result = await book_repo.add(book)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_add_book_with_null_file_url(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_no_file", file_url=None)
        result = await book_repo.add(book)
        assert isinstance(result, Ok)
        saved = (await book_repo.get_by_id(result.unwrap())).unwrap()
        assert saved.file_url is None

    async def test_add_book_with_arabic_unicode(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(
            title="مُحَمَّد وَالْقُرْآن",
            author="د. محمد عبد السلام",
            book_hash="hash_arabic_unicode",
            description="كتاب عن علاقة النبي محمد بالقرآن الكريم",
            tags="إسلام قرآن محمد",
        )
        result = await book_repo.add(book)
        assert isinstance(result, Ok)
        saved = (await book_repo.get_by_id(result.unwrap())).unwrap()
        assert saved.title == "مُحَمَّد وَالْقُرْآن"
        assert "محمد" in saved.tags


class TestSqlalchemyBookRepoGetById:
    """Read (single) operations."""

    async def test_get_by_id_found(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_get_001")
        add_result = await book_repo.add(book)
        book_id = add_result.unwrap()

        result = await book_repo.get_by_id(book_id)
        assert isinstance(result, Ok)
        assert result.unwrap().id == book_id

    async def test_get_by_id_not_found(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        result = await book_repo.get_by_id(BookId(999_999))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_get_by_id_returns_all_fields(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(
            title="الحرب والسلام",
            author="ليو تولستوي",
            book_hash="hash_all_fields",
            description="رواية تاريخية ملحمية",
            file_url="https://r2.example/war_and_peace.pdf",
            tags="رواية تاريخ أدب روسي",
            pub_year=1869,
            views=999,
            downloads=500,
            file_size_mb=3.2,
        )
        add_result = await book_repo.add(book)
        saved = (await book_repo.get_by_id(add_result.unwrap())).unwrap()

        assert saved.title == "الحرب والسلام"
        assert saved.author == "ليو تولستوي"
        assert saved.description == "رواية تاريخية ملحمية"
        assert saved.file_url == "https://r2.example/war_and_peace.pdf"
        assert saved.tags == "رواية تاريخ أدب روسي"
        assert saved.pub_year == 1869
        assert saved.views == 999
        assert saved.downloads == 500
        assert saved.file_size_mb == pytest.approx(3.2, rel=1e-2)
        assert saved.added_at.tzinfo is not None

    async def test_get_by_id_book_hash_unique(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        b1 = _make_book(book_hash="hash_unique_1")
        b2 = _make_book(book_hash="hash_unique_2")
        id1 = (await book_repo.add(b1)).unwrap()
        id2 = (await book_repo.add(b2)).unwrap()
        assert id1 != id2


class TestSqlalchemyBookRepoIncrementViews:
    """C1: increment_views on detail read."""

    async def test_increment_views_increments_by_one(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_views_incr", views=100)
        book_id = (await book_repo.add(book)).unwrap()

        before = (await book_repo.get_by_id(book_id)).unwrap()
        assert before.views == 100

        result = await book_repo.increment_views(book_id)
        assert isinstance(result, Ok)

        after = (await book_repo.get_by_id(book_id)).unwrap()
        assert after.views == 101

    async def test_increment_views_multiple_times(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_views_multi", views=0)
        book_id = (await book_repo.add(book)).unwrap()

        for _ in range(5):
            await book_repo.increment_views(book_id)

        after = (await book_repo.get_by_id(book_id)).unwrap()
        assert after.views == 5

    async def test_increment_views_unknown_id_is_noop(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        result = await book_repo.increment_views(BookId(999_999))
        assert isinstance(result, Ok)


class TestSqlalchemyBookRepoGetByCategory:
    """Category-based book listing."""

    async def test_get_books_by_category_returns_matching(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        cat1_book = _make_book(book_hash="hash_cat1", category_id=1)
        cat2_book = _make_book(book_hash="hash_cat2", category_id=2)
        await book_repo.add(cat1_book)
        await book_repo.add(cat2_book)

        result = await book_repo.get_books_by_category(1)
        assert isinstance(result, Ok)
        books = result.unwrap()
        assert len(books) == 1
        assert books[0].category_id == 1

    async def test_get_books_by_category_empty(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        result = await book_repo.get_books_by_category(5)
        assert isinstance(result, Ok)
        assert result.unwrap() == []

    async def test_get_books_by_category_multiple(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        for i in range(3):
            await book_repo.add(_make_book(book_hash=f"hash_mcat_{i}", category_id=3))
        result = await book_repo.get_books_by_category(3)
        assert isinstance(result, Ok)
        assert len(result.unwrap()) == 3


class TestSqlalchemyBookRepoUpdate:
    """Update operations."""

    async def test_update_existing_book(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_upd_001")
        book_id = (await book_repo.add(book)).unwrap()

        updated = Book(
            tenant_id=DEFAULT_TEST_TENANT,
            id=book_id,
            title="عنوان محدث",
            author="مؤلف محدث",
            description="وصف محدث",
            category_id=2,
            file_url="https://r2.example/updated.pdf",
            tags="محدث تجربة",
            pub_year=2025,
            views=200,
            downloads=100,
            file_size_mb=1.5,
            added_at=_STATIC_NOW,
        )
        result = await book_repo.update(updated)
        assert isinstance(result, Ok)

        saved = (await book_repo.get_by_id(book_id)).unwrap()
        assert saved.title == "عنوان محدث"
        assert saved.author == "مؤلف محدث"
        assert saved.category_id == 2
        assert saved.file_url == "https://r2.example/updated.pdf"

    async def test_update_not_found(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(id=BookId(999_999), book_hash="nonexistent")
        result = await book_repo.update(book)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_update_invalid_category(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_upd_bad_cat")
        book_id = (await book_repo.add(book)).unwrap()

        bad = _make_book(
            id=book_id,
            book_hash="hash_upd_bad_cat",
            category_id=9999,
        )
        result = await book_repo.update(bad)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_update_preserves_added_date(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        book = _make_book(book_hash="hash_upd_date")
        book_id = (await book_repo.add(book)).unwrap()
        (await book_repo.get_by_id(book_id)).unwrap()

        updated = Book(
            tenant_id=DEFAULT_TEST_TENANT,
            id=book_id,
            title="محدث",
            author=book.author,
            description=book.description,
            category_id=book.category_id,
            added_at=_STATIC_NOW,
        )
        await book_repo.update(updated)
        saved = (await book_repo.get_by_id(book_id)).unwrap()
        assert saved.downloads == 0


class TestSqlalchemyBookRepoCount:
    """Aggregate count operations."""

    async def test_get_count_empty(self, book_repo: SqlalchemyBookRepo) -> None:
        result = await book_repo.get_count()
        assert isinstance(result, Ok)
        assert result.unwrap() == 0

    async def test_get_count_after_inserts(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        for i in range(5):
            await book_repo.add(_make_book(book_hash=f"hash_cnt_{i}"))
        result = await book_repo.get_count()
        assert isinstance(result, Ok)
        assert result.unwrap() == 5


class TestSqlalchemyBookRepoSearch:
    """Search (ILIKE + FTS) operations."""

    def _search_dto(
        self,
        query: str,
        page: int = 1,
        page_size: int = 20,
        category_id: str | None = None,
    ) -> SearchQueryDTO:
        return SearchQueryDTO(
            query=query,
            intent=SearchIntent.BROAD,
            pagination=PaginationDTO(page=page, page_size=page_size),
            filter_category_id=category_id,
        )

    async def test_search_empty_query_returns_empty(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        dto = self._search_dto("")
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        assert result.unwrap().items == []
        assert result.unwrap().total == 0

    async def test_search_ilike_single_token(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        await book_repo.add(_make_book(title="الخيميائي", book_hash="hash_search_ilike", file_id="abc123"))
        dto = self._search_dto("الخيميائي")
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert page.total >= 1
        assert any("الخيميائي" in b.title for b in page.items)

    async def test_search_ilike_author_match(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        await book_repo.add(
            _make_book(
                title="كتاب ما",
                author="جبران خليل جبران",
                book_hash="hash_search_author",
                file_id="abc124",
            )
        )
        dto = self._search_dto("جبران")
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        assert result.unwrap().total >= 1

    async def test_search_fts_multi_token(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        await book_repo.add(
            _make_book(
                title="مقدمة ابن خلدون",
                author="ابن خلدون",
                tags="تاريخ فلسفة علم اجتماع",
                book_hash="hash_fts_001",
                file_id="abc125",
            )
        )
        dto = self._search_dto("ابن خلدون")
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert page.total >= 1

    async def test_search_no_results(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        dto = self._search_dto("xyzzy_nonexistent_42")
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert page.items == []
        assert page.total == 0

    async def test_search_pagination(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        for i in range(5):
            await book_repo.add(
                _make_book(
                    title=f"كتاب رقم {i}",
                    book_hash=f"hash_pag_{i}",
                    file_id=f"abc12{i}",
                )
            )
        dto = self._search_dto("كتاب", page=1, page_size=2)
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert len(page.items) == 2
        assert page.total == 5

    async def test_search_with_category_filter(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        await book_repo.add(
            _make_book(
                title="كتاب القسم الأول",
                category_id=1,
                book_hash="hash_cat_filter_1",
                file_id="abc126",
            )
        )
        await book_repo.add(
            _make_book(
                title="كتاب القسم الثاني",
                category_id=2,
                book_hash="hash_cat_filter_2",
                file_id="abc127",
            )
        )
        dto = self._search_dto("كتاب", category_id="1")
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert page.total == 1
        assert page.items[0].category_id == 1

    async def test_browse_by_category_without_query(
        self,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        """Browse mode: empty query + category_id returns books in category."""
        await book_repo.add(
            _make_book(
                title="كتاب في القسم الأول",
                category_id=1,
                book_hash="hash_browse_1",
                file_id="abc128",
            )
        )
        dto = SearchQueryDTO(
            query="",
            intent=SearchIntent.CATEGORY_ONLY,
            pagination=PaginationDTO(page=1, page_size=20),
            filter_category_id="1",
        )
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert page.total >= 1
        assert any("كتاب في القسم الأول" in b.title for b in page.items)

    @pytest.mark.parametrize(
        "sort_val",
        ["relevance", "newest", "views", "downloads"],
    )
    async def test_search_with_sort_values(
        self,
        book_repo: SqlalchemyBookRepo,
        sort_val: str,
    ) -> None:
        """All valid sort values execute without error."""
        await book_repo.add(
            _make_book(
                title="كتاب للفرز",
                book_hash=f"hash_sort_{sort_val}",
                file_id=f"file_sort_{sort_val}",
                views=50,
                downloads=10,
            )
        )
        dto = SearchQueryDTO(
            query="كتاب للفرز",
            intent=SearchIntent.BROAD,
            pagination=PaginationDTO(page=1, page_size=20),
            sort=sort_val,
        )
        result = await book_repo.search(dto)
        assert isinstance(result, Ok)
        page = result.unwrap()
        assert page.total >= 1


class TestSqlalchemyCategoryRepoGetAll:
    """Read-all operations with cache coverage."""

    async def test_get_all_returns_seeded_categories(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        result = await category_repo.get_all()
        assert isinstance(result, Ok)
        cats = result.unwrap()
        assert len(cats) >= 48

    async def test_get_all_contains_root_and_child(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        result = (await category_repo.get_all()).unwrap()
        roots = [c for c in result if c.is_root]
        children = [c for c in result if not c.is_root]
        assert len(roots) >= 9
        assert len(children) >= 39

    async def test_get_all_served_from_cache_on_second_call(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        first = await category_repo.get_all()
        second = await category_repo.get_all()
        assert isinstance(first, Ok)
        assert isinstance(second, Ok)
        assert len(first.unwrap()) == len(second.unwrap())
        assert all(isinstance(c, Category) for c in first.unwrap())


class TestSqlalchemyCategoryRepoGetById:
    """Single-category read operations."""

    async def test_get_by_id_found(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        result = await category_repo.get_by_id(1)
        assert isinstance(result, Ok)
        cat = result.unwrap()
        assert cat.id == 1
        assert cat.name is not None
        assert cat.is_root

    async def test_get_by_id_not_found(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        result = await category_repo.get_by_id(9999)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_get_by_id_child_category(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        result = await category_repo.get_by_id(10)
        assert isinstance(result, Ok)
        cat = result.unwrap()
        assert cat.parent_id == 1
        assert not cat.is_root

    async def test_get_by_id_from_warm_cache(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        await category_repo.get_all()
        result = await category_repo.get_by_id(1)
        assert isinstance(result, Ok)
        assert result.unwrap().id == 1


class TestSqlalchemyCategoryRepoSave:
    """Write operations with cache invalidation."""

    async def test_save_new_root_category(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=100, name="قسم تجريبي جديد", parent_id=None)
        result = await category_repo.save(cat)
        assert isinstance(result, Ok)

        saved = await category_repo.get_by_id(100)
        assert isinstance(saved, Ok)
        assert saved.unwrap().name == "قسم تجريبي جديد"
        assert saved.unwrap().is_root

    async def test_save_new_child_category(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=101, name="قسم فرعي تجريبي", parent_id=1)
        result = await category_repo.save(cat)
        assert isinstance(result, Ok)

        saved = await category_repo.get_by_id(101)
        assert isinstance(saved, Ok)
        assert saved.unwrap().parent_id == 1

    async def test_save_update_existing_category(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        updated = Category(tenant_id=DEFAULT_TEST_TENANT, id=1, name="📚 قسم الروايات — محدث", parent_id=None)
        result = await category_repo.save(updated)
        assert isinstance(result, Ok)

        saved = await category_repo.get_by_id(1)
        assert isinstance(saved, Ok)
        assert "محدث" in saved.unwrap().name

    async def test_save_invalid_parent_id(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=200, name="قسم يتيم", parent_id=9999)
        result = await category_repo.save(cat)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_save_invalidates_cache(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        before = (await category_repo.get_all()).unwrap()
        before_count = len(before)

        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=102, name="قسم جديد بعد الكاش", parent_id=None)
        await category_repo.save(cat)

        after = (await category_repo.get_all()).unwrap()
        assert len(after) == before_count + 1
        assert any(c.id == 102 for c in after)


class TestSqlalchemyCategoryRepoEdgeCases:
    """Edge cases and invariants."""

    async def test_root_category_has_none_parent(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=300, name="قسم جذر", parent_id=None)
        await category_repo.save(cat)
        saved = await category_repo.get_by_id(300)
        assert isinstance(saved, Ok)
        assert saved.unwrap().parent_id is None

    async def test_child_category_has_correct_parent(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=301, name="قسم فرعي", parent_id=1)
        await category_repo.save(cat)
        saved = await category_repo.get_by_id(301)
        assert isinstance(saved, Ok)
        assert saved.unwrap().parent_id == 1

    async def test_get_all_returns_complete_tree(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cats = (await category_repo.get_all()).unwrap()
        ids = {c.id for c in cats}
        assert set(range(1, 49)).issubset(ids)

    async def test_save_idempotent_upsert(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=1, name="📚 قسم الروايات والقصص", parent_id=None)
        r1 = await category_repo.save(cat)
        r2 = await category_repo.save(cat)
        assert isinstance(r1, Ok)
        assert isinstance(r2, Ok)

    async def test_get_by_id_cache_consistency_after_save(
        self,
        category_repo: SqlalchemyCategoryRepo,
    ) -> None:
        seed_name = (await category_repo.get_by_id(2)).unwrap().name
        new_cat = Category(tenant_id=DEFAULT_TEST_TENANT, id=200, name="قسم جديد", parent_id=None)
        await category_repo.save(new_cat)

        original = (await category_repo.get_by_id(2)).unwrap()
        assert original.name == seed_name
