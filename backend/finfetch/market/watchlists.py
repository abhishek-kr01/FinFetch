"""Owner-scoped watchlist persistence and rights-checked research displays."""

from datetime import datetime, timedelta
from typing import cast
from unicodedata import normalize
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.identity.service import IdentityError
from finfetch.market.calculations import price_math
from finfetch.market.comparison import PERFORMANCE_END, PERFORMANCE_START
from finfetch.market.contracts import MarketCode
from finfetch.market.financial_fixtures import LAST_CLOSE
from finfetch.market.models import Exchange, Instrument, Watchlist, WatchlistItem
from finfetch.market.research import Research, metric
from finfetch.market.research_contracts import InstrumentView, MetricValue, QuoteView
from finfetch.market.watchlist_contracts import (
    MAX_LISTS,
    MAX_MEMBERS,
    AddMember,
    MemberReference,
    MemberResearch,
    MemberUpdate,
    MemberView,
    WatchlistSummary,
    WatchlistView,
)
from finfetch.settings import Settings


async def owned(db: AsyncSession, owner: UUID, list_id: UUID) -> Watchlist:
    row = await db.scalar(
        select(Watchlist).where(Watchlist.id == list_id, Watchlist.owner_id == owner)
    )
    if row is None:
        raise IdentityError(404, "watchlist_not_found", "Watchlist unavailable.")
    return row


async def members(db: AsyncSession, list_id: UUID) -> list[WatchlistItem]:
    return list(
        await db.scalars(
            select(WatchlistItem)
            .where(WatchlistItem.watchlist_id == list_id)
            .order_by(WatchlistItem.sort_order, WatchlistItem.instrument_id)
        )
    )


def reference(item: WatchlistItem) -> MemberReference:
    return MemberReference(
        instrument_id=item.instrument_id, sort_order=item.sort_order, note=item.note
    )


async def summaries(db: AsyncSession, owner: UUID) -> list[WatchlistSummary]:
    rows = (
        await db.execute(
            select(
                Watchlist.id, Watchlist.name, func.count(WatchlistItem.instrument_id)
            )
            .outerjoin(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id)
            .where(Watchlist.owner_id == owner)
            .group_by(Watchlist.id)
            .order_by(Watchlist.created_at, Watchlist.id)
            .limit(MAX_LISTS)
        )
    ).all()
    return [WatchlistSummary(id=row[0], name=row[1], count=row[2]) for row in rows]


async def save_name(
    db: AsyncSession, owner: UUID, name: str, row: Watchlist | None = None
) -> WatchlistSummary:
    normalized = normalize("NFKC", name).casefold()
    existing = await db.scalar(
        select(Watchlist.id).where(
            Watchlist.owner_id == owner, Watchlist.normalized_name == normalized
        )
    )
    if existing is not None and (row is None or existing != row.id):
        raise IdentityError(
            409,
            "duplicate_watchlist_name",
            "A watchlist with this name already exists.",
        )
    if row is None:
        count = await db.scalar(
            select(func.count())
            .select_from(Watchlist)
            .where(Watchlist.owner_id == owner)
        )
        if count is not None and count >= MAX_LISTS:
            raise IdentityError(
                409, "watchlist_limit", f"You can create up to {MAX_LISTS} watchlists."
            )
        row = Watchlist(owner_id=owner, name=name, normalized_name=normalized)
        db.add(row)
    else:
        row.name = name
        row.normalized_name = normalized
    await db.flush()
    membership = await members(db, row.id)
    return WatchlistSummary(id=row.id, name=row.name, count=len(membership))


async def permitted_listing(
    research: Research, instrument_id: UUID
) -> InstrumentView | None:
    if not research.settings.research_fixtures:
        return None
    return await research.listing(
        instrument_id, await research.trading_day(LAST_CLOSE[research.market])
    )


async def add_member(
    db: AsyncSession, settings: Settings, row: Watchlist, body: AddMember, now: datetime
) -> MemberReference:
    # The account lock serializes membership changes and quota checks for this owner.
    current = await members(db, row.id)
    research = Research(db, settings, body.market, now)
    listing = await permitted_listing(research, body.instrument_id)
    if listing is None:
        raise IdentityError(
            422, "listing_unavailable", "The selected listing is unavailable."
        )
    existing = next(
        (item for item in current if item.instrument_id == body.instrument_id), None
    )
    if existing is not None:
        return reference(existing)
    if len(current) >= MAX_MEMBERS:
        raise IdentityError(
            409,
            "watchlist_member_limit",
            f"A watchlist can contain up to {MAX_MEMBERS} companies.",
        )
    item = WatchlistItem(
        watchlist_id=row.id,
        instrument_id=body.instrument_id,
        sort_order=len(current),
        note="",
    )
    db.add(item)
    await db.flush()
    return reference(item)


async def update_member(
    db: AsyncSession, row: Watchlist, instrument_id: UUID, body: MemberUpdate
) -> MemberReference:
    current = await members(db, row.id)
    item = next((item for item in current if item.instrument_id == instrument_id), None)
    if item is None:
        raise IdentityError(
            404, "member_not_found", "Company unavailable in this watchlist."
        )
    if body.position is not None:
        if body.position >= len(current):
            raise IdentityError(
                422, "invalid_position", "This position is unavailable."
            )
        current.remove(item)
        current.insert(body.position, item)
        for index, member in enumerate(current):
            member.sort_order = index
    if body.note is not None:
        item.note = body.note
    await db.flush()
    return reference(item)


async def remove_member(db: AsyncSession, row: Watchlist, instrument_id: UUID) -> None:
    current = await members(db, row.id)
    remaining = []
    for item in current:
        if item.instrument_id == instrument_id:
            await db.delete(item)
        else:
            remaining.append(item)
    for index, member in enumerate(remaining):
        member.sort_order = index


async def member_market(db: AsyncSession, listing_id: UUID) -> MarketCode | None:
    value = await db.scalar(
        select(Exchange.market_code)
        .join(Instrument, Instrument.exchange_mic == Exchange.mic)
        .where(Instrument.id == listing_id)
    )
    return cast(MarketCode, value) if value in ("US", "IN") else None


async def quote_change(research: Research, quote: QuoteView) -> MetricValue | None:
    day = quote.trading_date
    if quote.availability != "available" or day is None:
        return None
    series = await research.candles(
        quote.instrument_id,
        day - timedelta(days=14),
        day,
        "split_adjusted",
        LAST_CLOSE[research.market],
        derive=True,
    )
    if len(series.bars) < 2 or series.bars[-1].trading_date != day:
        return None
    previous, latest = series.bars[-2:]
    if any(
        previous.trading_date < missing <= day
        for missing in (*series.missing_sessions, *series.unknown_dates)
    ):
        return None
    return metric(
        price_math("price_change", previous.close, latest.close),
        [previous.source, latest.source],
        None,
    )


async def view(
    db: AsyncSession, settings: Settings, row: Watchlist, now: datetime
) -> WatchlistView:
    current = await members(db, row.id)
    result = WatchlistView(
        id=row.id,
        name=row.name,
        count=len(current),
        items=[],
        as_of=max(LAST_CLOSE.values()),
    )
    for item in current:
        member = MemberView(**reference(item).model_dump())
        market = await member_market(db, item.instrument_id)
        if market is not None:
            research = Research(db, settings, market, now)
            member.listing = await permitted_listing(research, item.instrument_id)
            if member.listing is not None:
                member.quote = await research.quote(
                    item.instrument_id, LAST_CLOSE[market]
                )
                member.change = await quote_change(research, member.quote)
        result.items.append(member)
    return result


async def details(
    db: AsyncSession,
    settings: Settings,
    row: Watchlist,
    instrument_id: UUID,
    now: datetime,
) -> MemberResearch:
    if await db.get(WatchlistItem, (row.id, instrument_id)) is None:
        raise IdentityError(
            404, "member_not_found", "Company unavailable in this watchlist."
        )
    market = await member_market(db, instrument_id)
    if market is None:
        raise IdentityError(
            404, "listing_unavailable", "Company information unavailable."
        )
    research = Research(db, settings, market, now)
    listing = await permitted_listing(research, instrument_id)
    if listing is None:
        raise IdentityError(
            404, "listing_unavailable", "Company information unavailable."
        )
    result = MemberResearch(listing=listing)
    statement, _ = await research.statement(
        listing.issuer_id, LAST_CLOSE[market], "income", "annual"
    )
    if statement.latest:
        period = statement.latest
        result.revenue = period.rows.get("revenue")
        result.period_end, result.reporting_currency, result.basis = (
            str(period.period_end),
            period.currency,
            period.basis,
        )
        result.filing_source = period.filing.source_ref
        margins = await research.issuer_metrics(listing.issuer_id, LAST_CLOSE[market])
        if margins.period == period:
            result.margin = margins.values[0]
    series = await research.candles(
        instrument_id,
        PERFORMANCE_START,
        PERFORMANCE_END,
        "split_adjusted",
        LAST_CLOSE[market],
        derive=True,
    )
    if series.status == "complete" and len(series.bars) >= 2:
        first, last = series.bars[0], series.bars[-1]
        result.performance = metric(
            price_math("return", first.close, last.close),
            [first.source, last.source],
            None,
        )
        result.return_start, result.return_end = (
            str(first.trading_date),
            str(last.trading_date),
        )
    return result
