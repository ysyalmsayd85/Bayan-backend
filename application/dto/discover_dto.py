from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import BookId


@dataclass(frozen=True, slots=True, kw_only=True)
class CoverColor:
    from_: str
    to: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoverBookItem:
    id: BookId
    title: str
    author: str
    category: str
    views: int
    cover_color: CoverColor


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoverGenreItem:
    id: int
    name: str
    count: int
    cover_color: CoverColor


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoverAuthorItem:
    name: str
    book_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoverSeasonalItem:
    id: int
    title: str
    books: list[DiscoverBookItem] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoverFeed:
    trending: list[DiscoverBookItem] = field(default_factory=list)
    new_arrivals: list[DiscoverBookItem] = field(default_factory=list)
    personalized: list[DiscoverBookItem] = field(default_factory=list)
    genres: list[DiscoverGenreItem] = field(default_factory=list)
    authors: list[DiscoverAuthorItem] = field(default_factory=list)
    seasonal: list[DiscoverSeasonalItem] = field(default_factory=list)
