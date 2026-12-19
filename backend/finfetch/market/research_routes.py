from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Annotated, Literal, cast
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AwareDatetime
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from finfetch.api.contracts import Problem
from finfetch.db import Database
from finfetch.identity.service import IdentityError, fixtures, protect, require_session
from finfetch.market.comparison import compare
from finfetch.market.comparison_contracts import (
    ComparisonRequest,
    ComparisonResults,
    ComparisonSpec,
    SaveComparison,
    SavedComparison,
)
from finfetch.market.contracts import MarketCode
from finfetch.market.financial_contracts import Adjustment
from finfetch.market.financial_fixtures import HISTORY_START, LAST_CLOSE, LAST_SESSION
from finfetch.market.fixtures import LISTINGS
from finfetch.market.ingestion import database_time
from finfetch.market.models import SavedComparisonRecord, SavedScreenRecord
from finfetch.market.research import MAX_DAYS, Research
from finfetch.market.research_contracts import (
    CandleSeries,
    ChartHistory,
    Financials,
    FormulaDefinition,
    HomeMarket,
    HomeSample,
    InstrumentPage,
    InstrumentView,
    IssuerMetrics,
    Oscillator,
    PriceStudy,
    QuoteView,
    ResearchCapabilities,
    SecFundamentals,
    SeriesMetrics,
    StatementCadence,
    StatementKind,
    StatementView,
)
from finfetch.market.screen import InvalidScreenCursor, run_screen
from finfetch.market.screen_contracts import (
    SavedScreen,
    SaveScreen,
    ScreenRequest,
    ScreenResults,
    ScreenSpec,
)
from finfetch.market.sec_pilot import ISSUERS
from finfetch.market.service import local_catalog_enabled, local_sec_enabled
from finfetch.settings import Settings

router = APIRouter(
    tags=["research fixtures"],
    responses={status: {"model": Problem} for status in (404, 422)},
)
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def loopback_request(request: Request, settings: Settings) -> bool:
    origin = request.headers.get("origin")
    return (
        request.client is not None
        and request.client.host in LOOPBACK
        and urlsplit(str(request.url)).hostname in LOOPBACK
        and (origin is None or origin == settings.app_origin.rstrip("/"))
    )


def fixture_settings(request: Request) -> Settings:
    settings = cast(Settings, request.app.state.config)
    if (
        not settings.research_fixtures
        or not local_catalog_enabled(settings)
        or not loopback_request(request, settings)
    ):
        raise HTTPException(404)
    return settings


async def connect(
    request: Request,
    market: MarketCode,
    settings: Annotated[Settings, Depends(fixture_settings)],
) -> AsyncIterator[Research]:
    database = cast(Database, request.app.state.database)
    async with database.sessions.begin() as db:
        yield Research(db, settings, market, await database_time(db))


Lookup = Annotated[Research, Depends(connect)]
PublicationCutoff = Annotated[
    AwareDatetime | None, Query(description="Latest permitted publication time")
]


@router.get("/research/sec/issuers/{cik}/fundamentals", tags=["SEC pilot"])
async def sec_fundamentals(
    request: Request, response: Response, cik: int, as_of: PublicationCutoff = None
) -> SecFundamentals:
    settings = cast(Settings, request.app.state.config)
    issuer = ISSUERS.get(cik)
    if (
        issuer is None
        or not local_sec_enabled(settings)
        or not loopback_request(request, settings)
        or any(
            header == "forwarded" or header.startswith("x-forwarded-")
            for header in request.headers
        )
    ):
        raise HTTPException(404)
    response.headers["Cache-Control"] = "no-store"
    database = cast(Database, request.app.state.database)
    async with database.sessions.begin() as db:
        research = Research(db, settings, "US", await database_time(db))
        return await research.sec_fundamentals(issuer, cutoff(research, as_of))


def cutoff(research: Research, as_of: datetime | None) -> datetime:
    if as_of is not None and as_of > research.now:
        raise HTTPException(422)
    return as_of.astimezone(UTC) if as_of is not None else research.now


def check_window(start: date, through: date) -> None:
    if not 0 <= (through - start).days < MAX_DAYS:
        raise HTTPException(422)


@router.post("/research/screen")
async def screen(request: Request, query: ScreenRequest) -> ScreenResults:
    settings = fixture_settings(request)
    database = cast(Database, request.app.state.database)
    try:
        async with database.sessions.begin() as db:
            await db.execute(text("SET LOCAL statement_timeout = '1500ms'"))
            research = Research(db, settings, query.market, await database_time(db))
            as_of = cutoff(research, query.as_of or LAST_CLOSE[query.market])
            return await run_screen(
                research, query, as_of, cast(bytes, request.app.state.rate_key)
            )
    except InvalidScreenCursor:
        raise HTTPException(422) from None
    except DBAPIError as failure:
        if getattr(failure.orig, "sqlstate", None) == "57014":
            raise HTTPException(503) from None
        raise


@router.post("/research/compare")
async def compare_listings(
    request: Request, body: ComparisonRequest
) -> ComparisonResults:
    settings = fixture_settings(request)
    database = cast(Database, request.app.state.database)
    try:
        async with database.sessions.begin() as db:
            await db.execute(text("SET LOCAL statement_timeout = '1500ms'"))
            now = await database_time(db)
            as_of = cutoff(
                Research(db, settings, "US", now),
                body.as_of or max(LAST_CLOSE.values()),
            )
            return await compare(db, settings, body, now, as_of)
    except DBAPIError as failure:
        if getattr(failure.orig, "sqlstate", None) == "57014":
            raise HTTPException(503) from None
        raise


@router.get("/research/saved-comparisons")
async def saved_comparisons(request: Request) -> list[SavedComparison]:
    fixture_settings(request)
    fixtures(request)
    database = cast(Database, request.app.state.database)
    async with database.sessions.begin() as db:
        owner, _ = await require_session(request, db)
        records = await db.scalars(
            select(SavedComparisonRecord)
            .where(
                SavedComparisonRecord.owner_id == owner.id,
                SavedComparisonRecord.version == 1,
            )
            .order_by(SavedComparisonRecord.created_at.desc(), SavedComparisonRecord.id)
            .limit(50)
        )
        return [
            SavedComparison(
                id=row.id, title=row.title, spec=ComparisonSpec.model_validate(row.spec)
            )
            for row in records
        ]


@router.post("/research/saved-comparisons", status_code=201)
async def save_comparison(request: Request, body: SaveComparison) -> SavedComparison:
    settings = fixture_settings(request)
    fixtures(request)
    protect(request)
    database = cast(Database, request.app.state.database)
    async with database.sessions.begin() as db:
        owner, _ = await require_session(request, db, lock=True)
        now = await database_time(db)
        for selected in body.spec.listings:
            research = Research(db, settings, selected.market, now)
            if (
                await research.listing(
                    selected.instrument_id,
                    await research.trading_day(max(LAST_CLOSE.values())),
                )
                is None
            ):
                raise IdentityError(
                    422, "listing_unavailable", "A selected listing is unavailable."
                )
        own = SavedComparisonRecord.owner_id == owner.id
        if (
            await db.scalar(
                select(SavedComparisonRecord.id).where(
                    own, SavedComparisonRecord.title == body.title
                )
            )
            is not None
        ):
            raise IdentityError(
                409,
                "duplicate_comparison_title",
                "A comparison with that name already exists.",
            )
        count = await db.scalar(
            select(func.count()).select_from(SavedComparisonRecord).where(own)
        )
        if count is not None and count >= 50:
            raise IdentityError(
                409, "comparison_limit", "You can save up to 50 comparisons."
            )
        row = SavedComparisonRecord(
            owner_id=owner.id, title=body.title, spec=body.spec.model_dump(mode="json")
        )
        db.add(row)
        await db.flush()
        return SavedComparison(id=row.id, title=body.title, spec=body.spec)


@router.get("/research/saved-screens")
async def saved_screens(request: Request) -> list[SavedScreen]:
    fixture_settings(request)
    fixtures(request)
    database = cast(Database, request.app.state.database)
    async with database.sessions.begin() as db:
        owner, _ = await require_session(request, db)
        records = await db.scalars(
            select(SavedScreenRecord)
            .where(
                SavedScreenRecord.owner_id == owner.id,
                SavedScreenRecord.version == 1,
            )
            .order_by(SavedScreenRecord.created_at.desc(), SavedScreenRecord.id)
            .limit(50)
        )
        return [
            SavedScreen(
                id=row.id, title=row.title, spec=ScreenSpec.model_validate(row.spec)
            )
            for row in records
        ]


@router.post("/research/saved-screens", status_code=201)
async def save_screen(request: Request, body: SaveScreen) -> SavedScreen:
    fixture_settings(request)
    fixtures(request)
    protect(request)
    database = cast(Database, request.app.state.database)
    async with database.sessions.begin() as db:
        owner, _ = await require_session(request, db, lock=True)
        own = SavedScreenRecord.owner_id == owner.id
        if (
            await db.scalar(
                select(SavedScreenRecord.id).where(
                    own, SavedScreenRecord.title == body.title
                )
            )
            is not None
        ):
            raise IdentityError(
                409, "duplicate_screen_title", "A screen with that name already exists."
            )
        count = await db.scalar(
            select(func.count()).select_from(SavedScreenRecord).where(own)
        )
        if count is not None and count >= 50:
            raise IdentityError(409, "screen_limit", "You can save up to 50 screens.")
        row = SavedScreenRecord(
            owner_id=owner.id, title=body.title, spec=body.spec.model_dump(mode="json")
        )
        db.add(row)
        await db.flush()
        return SavedScreen(id=row.id, title=body.title, spec=body.spec)


@router.get("/research/capabilities")
async def capabilities(research: Lookup) -> ResearchCapabilities:
    catalog = await research.rights_window(financial=False)
    observations = await research.rights_window(financial=True) if catalog else None
    derive = (
        await research.rights_window(financial=True, derive=True)
        if observations
        else None
    )
    return ResearchCapabilities(
        market=research.market,
        instrument_reads=catalog is not None,
        observation_reads=observations is not None,
        calculations=derive is not None,
    )


@router.get("/research/home")
async def home_market(research: Lookup) -> HomeMarket:
    # Evaluate the historical demo at a fixed cutoff within its fixture calendar.
    # Current session status cannot be inferred from that calendar.
    snapshot = LAST_CLOSE[research.market]
    sample = None
    if snapshot <= research.now:
        reference = LISTINGS[research.market][0]
        quote = await research.quote(reference.instrument_id, snapshot)
        if quote.availability == "available":
            listing = await research.listing(reference.instrument_id, LAST_SESSION)
            if listing is not None:
                sample = HomeSample(listing=listing, quote=quote)
    return HomeMarket(market=research.market, sample=sample)


@router.get("/metrics/definitions")
async def definitions(
    _: Annotated[Settings, Depends(fixture_settings)],
) -> list[FormulaDefinition]:
    return [
        FormulaDefinition(
            code="price_change",
            definition="Percent change from first to last comparable daily close.",
        ),
        FormulaDefinition(
            code="return",
            definition="Last close divided by first close minus one. Adjustment basis is supplied with the series.",
        ),
        FormulaDefinition(
            code="cagr",
            definition="Compound annual return using elapsed calendar days divided by 365.",
        ),
        FormulaDefinition(
            code="net_margin",
            definition="Net income divided by positive revenue from the same consolidated annual filing.",
        ),
        FormulaDefinition(
            code="sma", definition="Simple moving average over 20 closes."
        ),
        FormulaDefinition(
            code="ema",
            definition="Exponential moving average over 20 closes, seeded with their simple average.",
        ),
        FormulaDefinition(
            code="rsi",
            definition="14-period Wilder relative strength index. An unchanged series returns 50.",
        ),
        FormulaDefinition(code="macd", definition="12-period EMA minus 26-period EMA."),
        FormulaDefinition(
            code="bollinger_lower",
            definition="20-close mean minus two population standard deviations.",
        ),
        FormulaDefinition(
            code="bollinger_upper",
            definition="20-close mean plus two population standard deviations.",
        ),
    ]


@router.get("/instruments")
async def instruments(
    research: Lookup,
    q: Annotated[str, Query(max_length=100)] = "",
    exchange: Annotated[str | None, Query(pattern=r"^[A-Z0-9]{4}$")] = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    on: date | None = None,
) -> InstrumentPage:
    today = await research.trading_day(research.now)
    if on is not None and on > today:
        raise HTTPException(422)
    return await research.search(on or today, q, exchange, cursor, limit)


@router.get("/instruments/{instrument_id}")
async def instrument(
    instrument_id: UUID, research: Lookup, on: date | None = None
) -> InstrumentView:
    today = await research.trading_day(research.now)
    if on is not None and on > today:
        raise HTTPException(422)
    result = await research.listing(instrument_id, on or today)
    if result is None:
        raise HTTPException(404)
    return result


@router.get("/instruments/{instrument_id}/quote")
async def quote(
    instrument_id: UUID,
    research: Lookup,
    as_of: PublicationCutoff = None,
    historical_demo: bool = False,
) -> QuoteView:
    if historical_demo:
        snapshot = LAST_CLOSE[research.market]
        if as_of is not None or snapshot > research.now:
            raise HTTPException(422)
        return await research.quote(instrument_id, snapshot)
    return await research.quote(instrument_id, cutoff(research, as_of))


@router.get("/instruments/{instrument_id}/candles")
async def candles(
    instrument_id: UUID,
    research: Lookup,
    start: date,
    through: date,
    interval: Literal["1d"] = "1d",
    adjustment: Adjustment = "raw",
    as_of: PublicationCutoff = None,
) -> CandleSeries:
    check_window(start, through)
    return await research.candles(
        instrument_id, start, through, adjustment, cutoff(research, as_of)
    )


@router.get("/instruments/{instrument_id}/metrics")
async def series_metrics(
    instrument_id: UUID,
    research: Lookup,
    start: date,
    through: date,
    adjustment: Adjustment = "split_adjusted",
    as_of: PublicationCutoff = None,
) -> SeriesMetrics:
    check_window(start, through)
    return await research.series_metrics(
        instrument_id, start, through, adjustment, cutoff(research, as_of)
    )


@router.get("/instruments/{instrument_id}/chart")
async def chart_history(
    instrument_id: UUID,
    research: Lookup,
    adjustment: Literal["raw", "split_adjusted"] = "split_adjusted",
    study: PriceStudy = "none",
    oscillator: Oscillator = "none",
) -> ChartHistory:
    # The fixed synthetic window is independent of client zoom and warm-up selection.
    snapshot = LAST_CLOSE[research.market]
    if snapshot > research.now:
        raise HTTPException(422)
    return await research.chart_history(
        instrument_id,
        HISTORY_START,
        LAST_SESSION,
        adjustment,
        snapshot,
        study,
        oscillator,
    )


@router.get("/companies/{issuer_id}/financials")
async def financials(
    issuer_id: UUID,
    research: Lookup,
    period: Literal["instant", "quarter", "year_to_date", "annual", "ttm"] = "annual",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    as_of: PublicationCutoff = None,
) -> Financials:
    return await research.financials(issuer_id, cutoff(research, as_of), period, limit)


@router.get("/companies/{issuer_id}/statements/{statement}")
async def statement(
    issuer_id: UUID,
    statement: StatementKind,
    research: Lookup,
    cadence: StatementCadence = "annual",
    as_of: PublicationCutoff = None,
) -> StatementView:
    result, _ = await research.statement(
        issuer_id, cutoff(research, as_of), statement, cadence
    )
    return result


@router.get("/companies/{issuer_id}/metrics")
async def issuer_metrics(
    issuer_id: UUID, research: Lookup, as_of: PublicationCutoff = None
) -> IssuerMetrics:
    return await research.issuer_metrics(issuer_id, cutoff(research, as_of))
