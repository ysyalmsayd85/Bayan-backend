from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import asdict, dataclass

from application.dto.discover_dto import (
    CoverColor,
    DiscoverAuthorItem,
    DiscoverBookItem,
    DiscoverFeed,
    DiscoverGenreItem,
    DiscoverSeasonalItem,
)
from application.ports.external.cache_port import CachePort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.category_repo import CategoryRepo
from application.ports.repositories.library_repo import LibraryRepo
from application.services.discover_visuals import cover_color_for
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Ok, Result

logger = logging.getLogger(__name__)

_DISCOVER_CACHE_TTL = 600


def _cover_color_for(category_name: str) -> CoverColor:
    return cover_color_for(category_name)


def _book_to_discover_item(
    book: Book,
    category_name_map: dict[int, str],
) -> DiscoverBookItem:
    cat_name = category_name_map.get(book.category_id, "") if book.category_id is not None else ""
    return DiscoverBookItem(
        id=book.id,
        title=book.title,
        author=book.author,
        category=cat_name,
        views=book.views,
        cover_color=cover_color_for(cat_name),
    )


def _serialize_feed(feed: DiscoverFeed) -> str:
    return json.dumps(asdict(feed), ensure_ascii=False, default=str)


def _deserialize_feed(data: str) -> DiscoverFeed | None:
    try:
        raw = json.loads(data)
    except Exception:
        logger.exception("Failed to parse discover feed cache JSON")
        return None
    try:
        return DiscoverFeed(
            trending=[_book_from_dict(b) for b in raw.get("trending", [])],
            new_arrivals=[_book_from_dict(b) for b in raw.get("new_arrivals", [])],
            personalized=[_book_from_dict(b) for b in raw.get("personalized", [])],
            genres=[_genre_from_dict(g) for g in raw.get("genres", [])],
            authors=[_author_from_dict(a) for a in raw.get("authors", [])],
            seasonal=[_seasonal_from_dict(s) for s in raw.get("seasonal", [])],
        )
    except Exception:
        logger.exception("Failed to reconstruct DiscoverFeed from cache")
        return None


def _book_from_dict(d: dict) -> DiscoverBookItem:
    return DiscoverBookItem(
        id=BookId(d["id"]),
        title=d["title"],
        author=d["author"],
        category=d["category"],
        views=d["views"],
        cover_color=CoverColor(from_=d["cover_color"]["from_"], to=d["cover_color"]["to"]),
    )


def _genre_from_dict(d: dict) -> DiscoverGenreItem:
    return DiscoverGenreItem(
        id=d["id"],
        name=d["name"],
        count=d["count"],
        cover_color=CoverColor(from_=d["cover_color"]["from_"], to=d["cover_color"]["to"]),
    )


def _author_from_dict(d: dict) -> DiscoverAuthorItem:
    return DiscoverAuthorItem(name=d["name"], book_count=d["book_count"])


def _seasonal_from_dict(d: dict) -> DiscoverSeasonalItem:
    return DiscoverSeasonalItem(
        id=d["id"],
        title=d["title"],
        books=[_book_from_dict(b) for b in d.get("books", [])],
    )


@dataclass(frozen=True)
class DiscoverFeedInput:
    user_id: UserId | None = None


@dataclass(frozen=True)
class DiscoverFeedOutput:
    feed: DiscoverFeed


class GetDiscoverFeedUseCase:
    def __init__(
        self,
        book_repo: BookRepo,
        category_repo: CategoryRepo,
        library_repo: LibraryRepo,
        cache: CachePort,
    ) -> None:
        self._book_repo = book_repo
        self._category_repo = category_repo
        self._library_repo = library_repo
        self._cache = cache

    async def __call__(
        self,
        input_dto: DiscoverFeedInput,
    ) -> Result[DiscoverFeedOutput, AppError]:
        cache_key = f"discover_feed:{input_dto.user_id or 'anon'}"
        cached = await self._cache.get(cache_key)
        if cached.is_ok() and (raw := cached.unwrap()) is not None:
            feed = _deserialize_feed(raw)
            if feed is not None:
                return Ok(DiscoverFeedOutput(feed=feed))

        categories_result = await self._category_repo.get_all()
        categories = categories_result.unwrap_or([]) if categories_result.is_ok() else []
        category_name_map: dict[int, str] = {c.id: c.name for c in categories}

        trending_result = await self._book_repo.get_trending_books(limit=10)
        trending_books = trending_result.unwrap_or([]) if trending_result.is_ok() else []

        new_arrivals_result = await self._book_repo.get_new_arrivals(limit=10)
        new_arrivals_books = new_arrivals_result.unwrap_or([]) if new_arrivals_result.is_ok() else []

        category_counts_result = await self._book_repo.get_category_counts()
        category_counts = category_counts_result.unwrap_or({}) if category_counts_result.is_ok() else {}

        top_authors_result = await self._book_repo.get_top_authors(limit=10)
        top_authors = top_authors_result.unwrap_or([]) if top_authors_result.is_ok() else []

        seasonal_result = await self._book_repo.get_discover_seasonal()
        seasonal_sections = seasonal_result.unwrap_or([]) if seasonal_result.is_ok() else []

        trending = [_book_to_discover_item(b, category_name_map) for b in trending_books]

        new_arrivals = [_book_to_discover_item(b, category_name_map) for b in new_arrivals_books]

        genres = []
        for cat_id, count in sorted(category_counts.items(), key=lambda x: x[1], reverse=True):
            cat_name = category_name_map.get(cat_id, "")
            if cat_name:
                genres.append(
                    DiscoverGenreItem(
                        id=cat_id,
                        name=cat_name,
                        count=count,
                        cover_color=_cover_color_for(cat_name),
                    )
                )

        authors = [DiscoverAuthorItem(name=name, book_count=count) for name, count in top_authors]

        seasonal: list[DiscoverSeasonalItem] = []
        for section in seasonal_sections:
            book_ids = [BookId(bid) for bid in section.get("book_ids", []) if isinstance(bid, int)]
            section_books: list[DiscoverBookItem] = []
            if book_ids:
                books_result = await self._book_repo.get_by_ids(book_ids)
                if books_result.is_ok():
                    book_map = books_result.unwrap()
                    for bid in book_ids:
                        book = book_map.get(str(bid))
                        if book:
                            section_books.append(
                                _book_to_discover_item(book, category_name_map),
                            )
            seasonal.append(
                DiscoverSeasonalItem(
                    id=section["id"],
                    title=section["title"],
                    books=section_books,
                )
            )

        personalized = await self._build_personalized(
            input_dto.user_id,
            trending,
            category_name_map,
        )

        feed = DiscoverFeed(
            trending=trending,
            new_arrivals=new_arrivals,
            personalized=personalized,
            genres=genres[:48],
            authors=authors,
            seasonal=seasonal,
        )

        serialized = _serialize_feed(feed)
        await self._cache.set(cache_key, serialized, _DISCOVER_CACHE_TTL)

        return Ok(DiscoverFeedOutput(feed=feed))

    async def _build_personalized(
        self,
        user_id: UserId | None,
        trending: list[DiscoverBookItem],
        category_name_map: dict[int, str],
    ) -> list[DiscoverBookItem]:
        if user_id is None:
            return trending[:3]

        rv_result = await self._library_repo.get_recently_viewed(user_id, limit=20)
        if rv_result.is_err():
            logger.warning("get_recently_viewed failed, personalization fallback to trending")
            return trending[:3]

        rv_entries = rv_result.unwrap()
        if not rv_entries:
            return trending[:3]

        book_ids = [BookId(e.book_id) for e in rv_entries]
        if not book_ids:
            return trending[:3]

        books_result = await self._book_repo.get_by_ids(book_ids)
        if books_result.is_err():
            return trending[:3]

        books = books_result.unwrap()
        if not books:
            return trending[:3]

        category_ids = [b.category_id for b in books.values() if b.category_id is not None]
        if not category_ids:
            return trending[:3]

        top_category = Counter(category_ids).most_common(1)[0][0]
        cat_books_result = await self._book_repo.get_books_by_category(top_category, limit=10)
        if cat_books_result.is_err():
            return trending[:3]

        cat_books = cat_books_result.unwrap()
        return [_book_to_discover_item(b, category_name_map) for b in cat_books[:10]]
