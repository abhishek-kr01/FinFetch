"""Read only retained, permissioned report and event metadata."""

from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from finfetch.identity.service import IdentityError
from finfetch.market.contracts import MarketCode
from finfetch.market.disclosure_sources import EVENTS, REPORTS, fixture_source
from finfetch.market.financial_fixtures import LAST_CLOSE
from finfetch.market.models import Issuer, ReportMetadata, ScheduledEvent, WatchlistItem
from finfetch.market.news import SourceStatus, eligibility, source_status
from finfetch.market.news_worker import enabled
from finfetch.market.research import Research
from finfetch.market.research_contracts import InstrumentView
from finfetch.market.watchlists import owned
from finfetch.settings import Settings


class DisclosureView(BaseModel):
    id: UUID
    title: str
    kind: str
    mode: Literal["real", "synthetic"]
    publisher: str
    market: MarketCode
    original_url: str | None
    source_status: Literal["fresh", "stale", "unavailable", "failed"]
    revalidated_at: datetime
    company: str | None = None
    listings: list[InstrumentView] = []


class ReportView(DisclosureView):
    form: str
    period_end: date | None
    filing_date: date
    accepted_at: datetime | None
    amended: bool


class EventView(DisclosureView):
    status: str
    starts_on: date
    ends_on: date
    starts_at: datetime | None
    zone: str
    publication_date: date | None
    revision: int


class DisclosurePage(BaseModel):
    market: MarketCode
    items: list[ReportView | EventView] = []
    sources: list[SourceStatus] = []
    next_cursor: UUID | None = None
    coverage_unavailable: bool = False
    today: date | None = None


async def page(
    db: AsyncSession,
    settings: Settings,
    market: MarketCode,
    capability: str,
    now: datetime,
    owner: UUID | None,
    watchlist_id: UUID | None,
    instrument_id: UUID | None,
    query: str,
    kind: str | None,
    after: date | None,
    through: date | None,
    days: int,
    cursor: UUID | None,
    limit: int,
    *,
    ai: bool = False,
    selected_id: UUID | None = None,
    report_ids: set[UUID] | None = None,
    private: bool = False,
) -> DisclosurePage:
    result = DisclosurePage(market=market)
    if watchlist_id is not None:
        if owner is None:
            raise IdentityError(401, "sign_in_required", "Sign in to continue.")
        await owned(db, owner, watchlist_id)
    research = Research(db, settings, market, now, ai=ai)
    result.today = await research.trading_day(now)
    if capability == "events" and selected_id is None:
        after = after or result.today
        if through is None:
            through = date.fromordinal(
                min(after.toordinal() + days - 1, date.max.toordinal())
            )
    if after is not None and through is not None and after > through:
        raise IdentityError(422, "invalid_date_range", "Choose a valid date range.")
    grant = (
        await research.rights_window(financial=False)
        if settings.research_fixtures
        else None
    )
    catalog: list[InstrumentView] = []
    if grant:
        entries = await db.execute(
            research.listing_query(
                grant, await research.trading_day(LAST_CLOSE[market])
            )
        )
        catalog = [
            InstrumentView.model_validate(dict(entry)) for entry in entries.mappings()
        ]
    watch_ids = (
        set(
            await db.scalars(
                select(WatchlistItem.instrument_id).where(
                    WatchlistItem.watchlist_id == watchlist_id
                )
            )
        )
        if watchlist_id
        else None
    )
    selected_ids = {
        item.instrument_id
        for item in catalog
        if (instrument_id is None or item.instrument_id == instrument_id)
        and (watch_ids is None or item.instrument_id in watch_ids)
    }
    filtered_company = instrument_id is not None or watchlist_id is not None
    if filtered_company and not selected_ids:
        result.coverage_unavailable = True
        return result
    candidates = (
        list(REPORTS.values())
        if capability == "reports" and market == "US"
        else [EVENTS[market]]
        if capability == "events"
        else []
    )
    candidates.append(fixture_source(market, capability))
    any_allowed = False
    for source in candidates:
        if not enabled(settings, source) or (ai and not source.synthetic):
            continue
        allowed = await eligibility(
            db, settings, source, now, private or watchlist_id is not None, ai=ai
        )
        state = await source_status(
            db,
            source,
            now,
            allowed is not None,
            retained_since=allowed[1] if allowed else None,
        )
        result.sources.append(state)
        if allowed is None or state.last_success_at is None:
            continue
        # A failed schedule revalidation may mean its dates changed. Withhold
        # the real schedule until the original source can be checked again.
        if capability == "events" and not source.synthetic and state.status != "fresh":
            continue
        version, retained = allowed
        dataset_id = source.scope.dataset_id
        if capability == "reports":
            statement = select(ReportMetadata).where(
                ReportMetadata.dataset_id == dataset_id,
                ReportMetadata.rights_version == version,
                ReportMetadata.revalidated_at > retained,
                ReportMetadata.revalidated_at <= now,
            )
            if selected_id is not None:
                statement = statement.where(ReportMetadata.id == selected_id)
            if report_ids is not None:
                statement = statement.where(ReportMetadata.id.in_(report_ids))
            reports = await db.scalars(statement)
            observations: list[ReportMetadata | ScheduledEvent] = list(reports)
        else:
            newer = aliased(ScheduledEvent)
            events = await db.scalars(
                select(ScheduledEvent).where(
                    ScheduledEvent.dataset_id == dataset_id,
                    ScheduledEvent.rights_version == version,
                    ScheduledEvent.revalidated_at > retained,
                    ScheduledEvent.revalidated_at <= now,
                    ~select(newer.id)
                    .where(
                        newer.dataset_id == dataset_id,
                        newer.source_id == ScheduledEvent.source_id,
                        newer.revision > ScheduledEvent.revision,
                    )
                    .exists(),
                )
            )
            observations = list(events)
        if not observations:
            state.status = "unavailable"
            continue
        if (
            capability == "events"
            and not source.synthetic
            and any(
                now - row.revalidated_at > timedelta(hours=source.freshness_hours)
                for row in observations
            )
        ):
            state.status = "stale"
            continue
        any_allowed = True
        for row in observations:
            if selected_id is not None and row.id != selected_id:
                continue
            listings = [
                item
                for item in catalog
                if item.issuer_id == row.issuer_id
                and (
                    not isinstance(row, ScheduledEvent)
                    or row.instrument_id is None
                    or row.instrument_id == item.instrument_id
                )
            ]
            if source.synthetic and row.issuer_id is not None and not listings:
                continue
            if filtered_company and not any(
                item.instrument_id in selected_ids for item in listings
            ):
                continue
            if kind and kind != row.kind:
                continue
            issuer = await db.get(Issuer, row.issuer_id) if row.issuer_id else None
            company = issuer.name if issuer else None
            searchable = " ".join(
                [row.title, company or "", *(item.symbol for item in listings)]
            )
            if query and query.casefold() not in searchable.casefold():
                continue
            common = dict(
                id=row.id,
                title=row.title,
                kind=row.kind,
                publisher=source.publisher,
                mode="synthetic" if source.synthetic else "real",
                market=market,
                original_url=None if source.synthetic else row.original_url,
                source_status=(
                    "stale"
                    if state.status == "fresh"
                    and now - row.revalidated_at
                    > timedelta(hours=source.freshness_hours)
                    else state.status
                ),
                revalidated_at=row.revalidated_at,
                company=company,
                listings=listings,
            )
            if isinstance(row, ReportMetadata):
                if (after and row.filing_date < after) or (
                    through and row.filing_date > through
                ):
                    continue
                result.items.append(
                    ReportView.model_validate(
                        common
                        | dict(
                            form=row.form,
                            period_end=row.period_end,
                            filing_date=row.filing_date,
                            accepted_at=row.accepted_at,
                            amended=row.amended,
                        )
                    )
                )
            else:
                if (after and row.ends_on < after) or (
                    through and row.starts_on > through
                ):
                    continue
                result.items.append(
                    EventView.model_validate(
                        common
                        | dict(
                            status=row.status,
                            starts_on=row.starts_on,
                            ends_on=row.ends_on,
                            starts_at=row.starts_at,
                            zone=row.zone,
                            publication_date=row.publication_date,
                            revision=row.revision,
                        )
                    )
                )
    result.coverage_unavailable = not any_allowed
    result.items.sort(
        key=lambda item: (
            item.filing_date if isinstance(item, ReportView) else item.starts_on,
            item.id,
        ),
        reverse=capability == "reports",
    )
    if cursor:
        index = next(
            (i for i, item in enumerate(result.items) if item.id == cursor), None
        )
        if index is None:
            raise IdentityError(
                422, "invalid_disclosure_cursor", "Refresh the results to continue."
            )
        result.items = result.items[index + 1 :]
    if len(result.items) > limit:
        result.items = result.items[:limit]
        result.next_cursor = result.items[-1].id
    return result
