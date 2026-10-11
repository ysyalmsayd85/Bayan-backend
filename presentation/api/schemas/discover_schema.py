from __future__ import annotations

from pydantic import BaseModel


class CoverColorOut(BaseModel):
    from_: str
    to: str


class DiscoverBookItemOut(BaseModel):
    id: int
    title: str
    author: str
    category: str
    views: int
    cover_color: CoverColorOut


class DiscoverGenreItemOut(BaseModel):
    id: int
    name: str
    count: int
    cover_color: CoverColorOut


class DiscoverAuthorItemOut(BaseModel):
    name: str
    book_count: int


class DiscoverSeasonalBookItemOut(BaseModel):
    id: int
    title: str
    author: str
    category: str
    views: int
    cover_color: CoverColorOut


class DiscoverSeasonalItemOut(BaseModel):
    id: int
    title: str
    books: list[DiscoverSeasonalBookItemOut] = []


class DiscoverFeedOut(BaseModel):
    trending: list[DiscoverBookItemOut] = []
    new_arrivals: list[DiscoverBookItemOut] = []
    personalized: list[DiscoverBookItemOut] = []
    genres: list[DiscoverGenreItemOut] = []
    authors: list[DiscoverAuthorItemOut] = []
    seasonal: list[DiscoverSeasonalItemOut] = []
