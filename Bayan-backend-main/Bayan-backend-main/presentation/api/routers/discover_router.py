from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.discover.get_discover_feed_uc import (
    DiscoverFeedInput,
    GetDiscoverFeedUseCase,
)
from presentation.api.auth_deps import get_optional_user
from presentation.api.dependencies import (
    get_discover_feed_uc,
    http_error,
)
from presentation.api.schemas.discover_schema import (
    CoverColorOut,
    DiscoverAuthorItemOut,
    DiscoverBookItemOut,
    DiscoverFeedOut,
    DiscoverGenreItemOut,
    DiscoverSeasonalItemOut,
)
from presentation.api.tenant_deps import get_current_tenant
from shared.ids import TenantId, UserId

logger = logging.getLogger("bayan.api.discover")

router = APIRouter(prefix="/discover", tags=["discover"])


@router.get("", response_model=DiscoverFeedOut)
async def discover(
    current_user: UserId | None = Depends(get_optional_user),
    _tenant: TenantId = Depends(get_current_tenant),
    uc: GetDiscoverFeedUseCase = Depends(get_discover_feed_uc),
) -> DiscoverFeedOut:
    result = await uc(
        DiscoverFeedInput(
            user_id=current_user if current_user is not None else None,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    feed = result.unwrap().feed

    return DiscoverFeedOut(
        trending=[
            DiscoverBookItemOut(
                id=int(b.id),
                title=b.title,
                author=b.author,
                category=b.category,
                views=b.views,
                cover_color=CoverColorOut(from_=b.cover_color.from_, to=b.cover_color.to),
            )
            for b in feed.trending
        ],
        new_arrivals=[
            DiscoverBookItemOut(
                id=int(b.id),
                title=b.title,
                author=b.author,
                category=b.category,
                views=b.views,
                cover_color=CoverColorOut(from_=b.cover_color.from_, to=b.cover_color.to),
            )
            for b in feed.new_arrivals
        ],
        personalized=[
            DiscoverBookItemOut(
                id=int(b.id),
                title=b.title,
                author=b.author,
                category=b.category,
                views=b.views,
                cover_color=CoverColorOut(from_=b.cover_color.from_, to=b.cover_color.to),
            )
            for b in feed.personalized
        ],
        genres=[
            DiscoverGenreItemOut(
                id=g.id,
                name=g.name,
                count=g.count,
                cover_color=CoverColorOut(from_=g.cover_color.from_, to=g.cover_color.to),
            )
            for g in feed.genres
        ],
        authors=[DiscoverAuthorItemOut(name=a.name, book_count=a.book_count) for a in feed.authors],
        seasonal=[
            DiscoverSeasonalItemOut(
                id=s.id,
                title=s.title,
                books=[
                    DiscoverBookItemOut(
                        id=int(b.id),
                        title=b.title,
                        author=b.author,
                        category=b.category,
                        views=b.views,
                        cover_color=CoverColorOut(from_=b.cover_color.from_, to=b.cover_color.to),
                    )
                    for b in s.books
                ],
            )
            for s in feed.seasonal
        ],
    )
