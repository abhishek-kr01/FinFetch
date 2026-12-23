from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request

from finfetch.identity.service import config, database, fixtures, require_session
from finfetch.market.contracts import MarketCode
from finfetch.market.disclosures import DisclosurePage, page
from finfetch.market.ingestion import database_time
from finfetch.market.research_routes import loopback_request

router = APIRouter(tags=["reports and events"])


@router.get("/reports")
@router.get("/events")
async def get_disclosures(
    request: Request,
    market: MarketCode,
    watchlist_id: UUID | None = None,
    instrument_id: UUID | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
    kind: Annotated[str | None, Query(max_length=32)] = None,
    after: date | None = None,
    through: date | None = None,
    days: Literal["14", "30", "90"] = "30",
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 15,
) -> DisclosurePage:
    capability = request.url.path.rsplit("/", 1)[-1]
    settings = config(request)
    if not loopback_request(request, settings):
        return DisclosurePage(market=market, coverage_unavailable=True)
    async with database(request).sessions.begin() as db:
        owner = None
        if watchlist_id is not None:
            fixtures(request)
            account, _ = await require_session(request, db, lock=True)
            owner = account.id
        return await page(
            db,
            settings,
            market,
            capability,
            await database_time(db),
            owner,
            watchlist_id,
            instrument_id,
            q.strip(),
            kind,
            after,
            through,
            int(days),
            cursor,
            limit,
        )
