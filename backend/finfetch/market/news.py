"""Operation-specific news reads and private bookmark references."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, delete, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Job
from finfetch.identity.service import IdentityError
from finfetch.market.contracts import MarketCode, Operation
from finfetch.market.financial_fixtures import LAST_CLOSE
from finfetch.market.models import (
    NewsBookmark,
    NewsInstrument,
    NewsItem,
    NewsSourceState,
    WatchlistItem,
)
from finfetch.market.news_sources import LIVE, SECTORS, NewsSource, fixture_source
from finfetch.market.news_worker import enabled, grants
from finfetch.market.research import Research
from finfetch.market.research_contracts import InstrumentView
from finfetch.market.service import CatalogUnavailable
from finfetch.market.watchlists import owned
from finfetch.settings import Settings

type FeedView = Literal["all", "watchlist", "saved"]


class SourceStatus(BaseModel):
    publisher: str
    mode: Literal["real", "synthetic"]
    status: Literal["fresh", "stale", "unavailable", "failed"]
    last_success_at: datetime | None = None
    invalid_items: int = 0


class NewsView(BaseModel):
    id: UUID
    headline: str
    publisher: str
    market: MarketCode
    mode: Literal["real", "synthetic"]
    original_url: str | None
    category: str
    sector: str | None
    published_date: date
    published_at: datetime | None
    retrieved_at: datetime
    source_status: Literal["fresh", "stale", "unavailable", "failed"]
    companies: list[InstrumentView]
    bookmarked: bool


class NewsPage(BaseModel):
    market: MarketCode
    items: list[NewsView]
    sources: list[SourceStatus]
    next_cursor: UUID | None = None
    sectors: list[str] = []
    coverage_unavailable: bool = False


def sources_for(settings: Settings, market: MarketCode) -> list[NewsSource]:
    return [
        source
        for source in (*LIVE, fixture_source(market))
        if source.market == market and enabled(settings, source)
    ]


async def eligibility(
    db: AsyncSession,
    settings: Settings,
    source: NewsSource,
    now: datetime,
    private: bool,
    *,
    ai: bool = False,
) -> tuple[int, datetime] | None:
    display = (
        Operation.PRIVATE_DISPLAY
        if private or source.synthetic
        else Operation.PUBLIC_DISPLAY
    )
    try:
        operations: tuple[Operation, ...] = (Operation.STORE, Operation.CACHE, display)
        if ai:
            if not source.synthetic:
                return None
            operations += (Operation.AI_PROCESS,)
        storage, cache, view, *_ = await grants(
            db, settings, source, operations, lock=True
        )
    except CatalogUnavailable:
        return None
    if storage.retention_seconds is None or cache.retention_seconds is None:
        return None
    return view.version, now - timedelta(
        seconds=min(storage.retention_seconds, cache.retention_seconds)
    )


async def source_status(
    db: AsyncSession,
    source: NewsSource,
    now: datetime,
    allowed: bool,
    *,
    retained_since: datetime | None = None,
) -> SourceStatus:
    status = SourceStatus(
        publisher=source.publisher,
        mode="synthetic" if source.synthetic else "real",
        status="unavailable",
    )
    if not allowed:
        return status
    state = await db.get(NewsSourceState, source.scope.dataset_id)
    if (
        state
        and state.last_success_at <= now
        and (retained_since is None or state.last_success_at > retained_since)
    ):
        status.last_success_at = state.last_success_at
        status.invalid_items = state.invalid_items
        status.status = (
            "fresh"
            if now - state.last_success_at <= timedelta(hours=source.freshness_hours)
            else "stale"
        )
    if not source.synthetic:
        # A newly queued retry must not mask the last known fetch failure.
        # Budget deferrals spend no request and do not alone imply an outage.
        failed_lease = and_(
            Job.state == "running",
            or_(Job.lease_until.is_(None), Job.lease_until <= now),
        )
        job = await db.scalar(
            select(Job)
            .where(
                Job.kind == source.job_kind,
                Job.payload["dataset_id"].as_string() == str(source.scope.dataset_id),
                or_(
                    Job.state.in_(("succeeded", "failed")),
                    and_(
                        Job.failure_code.is_not(None),
                        Job.failure_code != "provider_budget",
                    ),
                    failed_lease,
                ),
            )
            .order_by(Job.job_key.desc())
            .limit(1)
        )
        if job and job.state != "succeeded":
            status.status = "failed"
    return status


async def page(
    db: AsyncSession,
    settings: Settings,
    market: MarketCode,
    now: datetime,
    owner: UUID | None,
    view: FeedView,
    watchlist_id: UUID | None,
    instrument_id: UUID | None,
    query: str,
    after: date | None,
    sector: str | None,
    cursor: UUID | None,
    limit: int,
    *,
    ai: bool = False,
    selected_id: UUID | None = None,
) -> NewsPage:
    selected = sources_for(settings, market)
    result = NewsPage(market=market, items=[], sources=[])
    if view != "all" and owner is None:
        raise IdentityError(401, "sign_in_required", "Sign in to continue.")
    if view == "watchlist":
        if watchlist_id is None or owner is None:
            raise IdentityError(422, "watchlist_required", "Choose a watchlist.")
        await owned(db, owner, watchlist_id)
    if sector is not None and sector not in SECTORS:
        raise IdentityError(422, "unsupported_sector", "This sector is unavailable.")
    conditions = []
    status_by = {}
    source_by = {}
    for source in selected:
        if ai and not source.synthetic:
            continue
        allowed = await eligibility(db, settings, source, now, view != "all", ai=ai)
        status = await source_status(
            db,
            source,
            now,
            allowed is not None,
            retained_since=allowed[1] if allowed else None,
        )
        if allowed is not None and status.last_success_at is not None:
            version, retained = allowed
            conditions.append(
                and_(
                    NewsItem.dataset_id == source.scope.dataset_id,
                    NewsItem.rights_version == version,
                    NewsItem.retrieved_at > retained,
                    NewsItem.retrieved_at <= now,
                )
            )
        result.sources.append(status)
        status_by[source.scope.dataset_id] = status
        source_by[source.scope.dataset_id] = source
    research = Research(db, settings, market, now, ai=ai)
    catalog = (
        await research.rights_window(financial=False)
        if settings.research_fixtures
        else None
    )
    listings = (
        research.listing_query(
            catalog, await research.trading_day(LAST_CLOSE[market])
        ).subquery()
        if catalog is not None
        else None
    )
    if not conditions or (
        (instrument_id is not None or view == "watchlist") and listings is None
    ):
        result.coverage_unavailable = True
        return result
    base = select(NewsItem).where(or_(*conditions))
    if selected_id is not None:
        base = base.where(NewsItem.id == selected_id)
    result.sectors = list(
        await db.scalars(
            base.with_only_columns(NewsItem.sector)
            .where(NewsItem.sector.is_not(None))
            .distinct()
            .order_by(NewsItem.sector)
        )
    )
    if listings is not None:
        association = select(NewsInstrument.news_id).join(
            listings, listings.c.instrument_id == NewsInstrument.instrument_id
        )
        if instrument_id is not None:
            if not await db.scalar(
                select(listings.c.instrument_id).where(
                    listings.c.instrument_id == instrument_id
                )
            ):
                result.coverage_unavailable = True
                return result
            base = base.where(
                NewsItem.id.in_(
                    association.where(NewsInstrument.instrument_id == instrument_id)
                )
            )
        if view == "watchlist":
            base = base.where(
                NewsItem.id.in_(
                    association.join(
                        WatchlistItem,
                        WatchlistItem.instrument_id == NewsInstrument.instrument_id,
                    ).where(WatchlistItem.watchlist_id == watchlist_id)
                )
            )
    if view == "saved":
        base = base.where(
            select(NewsBookmark.news_id)
            .where(NewsBookmark.owner_id == owner, NewsBookmark.news_id == NewsItem.id)
            .exists()
        )
    if sector is not None:
        base = base.where(NewsItem.sector == sector)
    if after is not None:
        base = base.where(NewsItem.published_date >= after)
    if query:
        matches = [NewsItem.headline.icontains(query, autoescape=True)]
        if listings is not None:
            matches.append(
                NewsItem.id.in_(
                    select(NewsInstrument.news_id)
                    .join(
                        listings,
                        listings.c.instrument_id == NewsInstrument.instrument_id,
                    )
                    .where(
                        or_(
                            listings.c.issuer_name.icontains(query, autoescape=True),
                            listings.c.symbol.icontains(query, autoescape=True),
                        )
                    )
                )
            )
        base = base.where(or_(*matches))
    order_time = func.coalesce(NewsItem.published_at, datetime(1900, 1, 1, tzinfo=UTC))
    if cursor is not None:
        anchor = await db.scalar(base.where(NewsItem.id == cursor))
        if anchor is None:
            raise IdentityError(
                422, "invalid_news_cursor", "Refresh the feed to continue."
            )
        base = base.where(
            tuple_(NewsItem.published_date, order_time, NewsItem.id)
            < (
                anchor.published_date,
                anchor.published_at or datetime(1900, 1, 1, tzinfo=UTC),
                anchor.id,
            )
        )
    rows = list(
        await db.scalars(
            base.order_by(
                NewsItem.published_date.desc(), order_time.desc(), NewsItem.id.desc()
            ).limit(limit + 1)
        )
    )
    if len(rows) > limit:
        rows = rows[:limit]
        result.next_cursor = rows[-1].id
    ids = [row.id for row in rows]
    saved = (
        set(
            await db.scalars(
                select(NewsBookmark.news_id).where(
                    NewsBookmark.owner_id == owner, NewsBookmark.news_id.in_(ids)
                )
            )
        )
        if owner
        else set()
    )
    tags: dict[UUID, list[InstrumentView]] = {}
    if listings is not None:
        linked = await db.execute(
            select(NewsInstrument.news_id, *listings.c)
            .join(listings, listings.c.instrument_id == NewsInstrument.instrument_id)
            .where(NewsInstrument.news_id.in_(ids))
            .order_by(listings.c.issuer_name, listings.c.instrument_id)
        )
        for entry in linked.mappings():
            tags.setdefault(entry["news_id"], []).append(
                InstrumentView.model_validate(dict(entry))
            )
    for row in rows:
        source = source_by[row.dataset_id]
        result.items.append(
            NewsView(
                id=row.id,
                headline=row.headline,
                publisher=row.publisher,
                market=market,
                mode="synthetic" if source.synthetic else "real",
                original_url=None if source.synthetic else row.canonical_url,
                category=row.category,
                sector=row.sector,
                published_date=row.published_date,
                published_at=row.published_at,
                retrieved_at=row.retrieved_at,
                source_status=(
                    "stale"
                    if status_by[row.dataset_id].status == "fresh"
                    and now - row.retrieved_at > timedelta(hours=source.freshness_hours)
                    else status_by[row.dataset_id].status
                ),
                companies=tags.get(row.id, []),
                bookmarked=row.id in saved,
            )
        )
    return result


async def save(
    db: AsyncSession, settings: Settings, owner: UUID, news_id: UUID, now: datetime
) -> None:
    item = await db.get(NewsItem, news_id)
    if item is not None:
        dataset = next(
            (
                source
                for market in ("US", "IN")
                for source in sources_for(settings, market)
                if source.scope.dataset_id == item.dataset_id
            ),
            None,
        )
        if dataset is not None:
            allowed = await eligibility(db, settings, dataset, now, True)
            if (
                allowed is not None
                and item.rights_version == allowed[0]
                and allowed[1] < item.retrieved_at <= now
            ):
                existing = await db.get(NewsBookmark, (owner, news_id))
                if existing is not None:
                    return
                count = await db.scalar(
                    select(func.count())
                    .select_from(NewsBookmark)
                    .where(NewsBookmark.owner_id == owner)
                )
                if count is not None and count >= 500:
                    raise IdentityError(
                        409,
                        "bookmark_limit",
                        "Remove a bookmark before saving another.",
                    )
                await db.execute(
                    insert(NewsBookmark)
                    .values(owner_id=owner, news_id=news_id)
                    .on_conflict_do_nothing()
                )
                return
    raise IdentityError(404, "news_unavailable", "This headline is unavailable.")


async def unsave(db: AsyncSession, owner: UUID, news_id: UUID) -> None:
    await db.execute(
        delete(NewsBookmark).where(
            NewsBookmark.owner_id == owner, NewsBookmark.news_id == news_id
        )
    )
