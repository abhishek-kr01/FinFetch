from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from finfetch.identity.service import (
    browser_session,
    config,
    database,
    fixture_peer,
    fixtures,
    protect,
    require_session,
)
from finfetch.market.contracts import MarketCode
from finfetch.market.ingestion import database_time
from finfetch.market.news import FeedView, NewsPage, page, save, unsave
from finfetch.market.research_routes import loopback_request

router = APIRouter(tags=["news"])


@router.get("/news")
async def get_news(
    request: Request,
    market: MarketCode,
    view: FeedView = "all",
    watchlist_id: UUID | None = None,
    instrument_id: UUID | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
    after: date | None = None,
    sector: Annotated[str | None, Query(max_length=40)] = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 15,
) -> NewsPage:
    settings = config(request)
    if not loopback_request(request, settings):
        return NewsPage(market=market, items=[], sources=[], coverage_unavailable=True)
    async with database(request).sessions.begin() as db:
        owner = None
        if view != "all":
            fixtures(request)
            account, _ = await require_session(request, db, lock=True)
            owner = account.id
        elif settings.auth_fixtures and fixture_peer(request):
            session = await browser_session(request, db, lock=True)
            if session and session[0].verified_at is not None:
                owner = session[0].id
        return await page(
            db,
            settings,
            market,
            await database_time(db),
            owner,
            view,
            watchlist_id,
            instrument_id,
            q.strip(),
            after,
            sector,
            cursor,
            limit,
        )


@router.put("/news/{news_id}/bookmark", status_code=204)
async def bookmark(request: Request, news_id: UUID) -> Response:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db, lock=True)
        await save(db, config(request), account.id, news_id, await database_time(db))
    return Response(status_code=204)


@router.delete("/news/{news_id}/bookmark", status_code=204)
async def remove_bookmark(request: Request, news_id: UUID) -> Response:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db, lock=True)
        await unsave(db, account.id, news_id)
    return Response(status_code=204)
