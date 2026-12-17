from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any
from uuid import UUID

from sqlalchemy import Date, RowMapping, Select, Table, cast, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.market import financial_tables as tables
from finfetch.market.calculations import Calculation, indicators, net_margin, price_math
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_contracts import Adjustment
from finfetch.market.financial_fixtures import financial_dataset_id
from finfetch.market.financial_store import CAPABILITY
from finfetch.market.fixtures import dataset_id
from finfetch.market.models import Exchange, Instrument, Issuer
from finfetch.market.models import InstrumentSymbol as Symbol
from finfetch.market.research_contracts import (
    CandleSeries,
    CandleView,
    FinancialFact,
    Financials,
    InstrumentPage,
    InstrumentView,
    IssuerMetrics,
    MetricValue,
    ObservationSource,
    QuoteView,
    SeriesMetrics,
)
from finfetch.market.service import CatalogUnavailable, require_catalog_right
from finfetch.settings import Settings

MAX_DAYS = 366


@dataclass(frozen=True)
class RightsWindow:
    dataset_id: UUID
    version: int
    retained_since: datetime


class Research:
    """Read one local dataset per capability, using the same provenance and rights criteria."""

    def __init__(
        self, db: AsyncSession, settings: Settings, market: MarketCode, now: datetime
    ) -> None:
        self.db = db
        self.settings = settings
        self.market = market
        self.now = now

    async def rights_window(
        self, *, financial: bool, derive: bool = False
    ) -> RightsWindow | None:
        selected = (
            financial_dataset_id(self.market) if financial else dataset_id(self.market)
        )
        scope = CatalogScope(selected, self.market)
        capability = CAPABILITY if financial else "instruments"
        operations = [Operation.PRIVATE_DISPLAY, Operation.STORE]
        if derive:
            operations.append(Operation.DERIVE)
        try:
            grants = [
                await require_catalog_right(
                    self.db,
                    self.settings,
                    scope,
                    operation,
                    capability=capability,
                    lock=True,
                )
                for operation in operations
            ]
        except CatalogUnavailable:
            return None
        retention = grants[1].retention_seconds
        if len({right.version for right in grants}) != 1 or retention is None:
            return None
        return RightsWindow(
            selected, grants[0].version, self.now - timedelta(seconds=retention)
        )

    def observations(
        self, table: Table, grant: RightsWindow, as_of: datetime
    ) -> Select[Any]:
        return select(table).where(
            table.c.dataset_id == grant.dataset_id,
            table.c.rights_version == grant.version,
            table.c.feed_scope == "synthetic",
            table.c.retrieved_at > grant.retained_since,
            table.c.retrieved_at <= self.now,
            table.c.published_at <= as_of,
        )

    def listing_query(self, grant: RightsWindow, on: date) -> Select[*tuple[Any, ...]]:
        return (
            select(
                Instrument.id.label("instrument_id"),
                Issuer.id.label("issuer_id"),
                Issuer.name.label("issuer_name"),
                Exchange.market_code.label("market"),
                Exchange.mic.label("exchange_mic"),
                Symbol.symbol,
                Instrument.currency,
                Instrument.kind,
                Exchange.timezone,
                Symbol.dataset_id,
                Symbol.rights_version,
                Symbol.source_ref,
            )
            .select_from(Symbol)
            .join(Instrument, Instrument.id == Symbol.instrument_id)
            .join(Issuer, Issuer.id == Instrument.issuer_id)
            .join(Exchange, Exchange.mic == Symbol.exchange_mic)
            .where(
                Symbol.mode == "synthetic",
                Symbol.dataset_id == grant.dataset_id,
                Symbol.rights_version == grant.version,
                Symbol.recorded_at > grant.retained_since,
                Symbol.recorded_at <= self.now,
                Exchange.market_code == self.market,
                Symbol.valid_from <= on,
                or_(Symbol.valid_to.is_(None), Symbol.valid_to > on),
            )
        )

    async def search(
        self, on: date, query: str, exchange: str | None, after: UUID | None, limit: int
    ) -> InstrumentPage:
        grant = await self.rights_window(financial=False)
        if grant is None:
            return InstrumentPage(items=[], reason="rights_unavailable")
        statement = self.listing_query(grant, on)
        if query.strip():
            term = query.strip()
            statement = statement.where(
                or_(
                    Symbol.symbol.icontains(term, autoescape=True),
                    Issuer.name.icontains(term, autoescape=True),
                )
            )
        if exchange is not None:
            statement = statement.where(Exchange.mic == exchange)
        if after is not None:
            statement = statement.where(Instrument.id > after)
        rows = (
            (await self.db.execute(statement.order_by(Instrument.id).limit(limit + 1)))
            .mappings()
            .all()
        )
        items = [InstrumentView.model_validate(dict(row)) for row in rows[:limit]]
        return InstrumentPage(
            items=items,
            next_cursor=items[-1].instrument_id if len(rows) > limit else None,
        )

    async def listing(self, instrument_id: UUID, on: date) -> InstrumentView | None:
        grant = await self.rights_window(financial=False)
        if grant is None:
            return None
        row = (
            (
                await self.db.execute(
                    self.listing_query(grant, on).where(Instrument.id == instrument_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        return InstrumentView.model_validate(dict(row)) if row is not None else None

    async def issuer_allowed(self, issuer_id: UUID, on: date) -> bool:
        grant = await self.rights_window(financial=False)
        if grant is None:
            return False
        return (
            await self.db.execute(
                self.listing_query(grant, on).where(Issuer.id == issuer_id).limit(1)
            )
        ).first() is not None

    async def trading_day(self, as_of: datetime) -> date:
        zone = "America/New_York" if self.market == "US" else "Asia/Kolkata"
        return (
            await self.db.execute(select(cast(func.timezone(zone, as_of), Date)))
        ).scalar_one()

    async def quote(self, instrument_id: UUID, as_of: datetime) -> QuoteView:
        unavailable = QuoteView(instrument_id=instrument_id)
        day = await self.trading_day(as_of)
        listing = await self.listing(instrument_id, day)
        grant = await self.rights_window(financial=True)
        if listing is None or grant is None:
            unavailable.reason = "instrument_or_rights_unavailable"
            return unavailable
        unavailable.currency = listing.currency
        sessions = tables.sessions.c
        expected = await self.db.scalar(
            select(func.max(sessions.trading_date)).where(
                sessions.exchange_mic == listing.exchange_mic,
                sessions.closes_at <= as_of,
            )
        )
        if expected is None:
            unavailable.reason = "no_completed_session"
            return unavailable
        covered = await self.db.scalar(
            select(func.count())
            .select_from(tables.sessions)
            .where(
                sessions.exchange_mic == listing.exchange_mic,
                sessions.trading_date.between(expected, day),
            )
        )
        if covered != (day - expected).days + 1:
            unavailable.reason = "calendar_unknown"
            return unavailable
        q = tables.quotes.c
        row = (
            (
                await self.db.execute(
                    self.observations(tables.quotes, grant, as_of)
                    .join(
                        tables.sessions,
                        (sessions.exchange_mic == listing.exchange_mic)
                        & (sessions.trading_date == q.trading_date)
                        & (sessions.closes_at == q.as_of),
                    )
                    .where(
                        q.instrument_id == instrument_id,
                        q.currency == listing.currency,
                        q.trading_date <= expected,
                        q.as_of <= as_of,
                    )
                    .order_by(
                        q.trading_date.desc(), q.published_at.desc(), q.revision.desc()
                    )
                    .limit(1)
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            unavailable.reason = "no_permitted_observation"
            return unavailable
        stale = row["trading_date"] < expected
        return QuoteView(
            instrument_id=instrument_id,
            price=row["price"],
            currency=listing.currency,
            availability="available",
            freshness="stale" if stale else "eod",
            previous_freshness="eod" if stale else None,
            reason="missing_latest_session" if stale else None,
            trading_date=row["trading_date"],
            as_of=row["as_of"],
            source=source(row),
        )

    async def candles(
        self,
        instrument_id: UUID,
        start: date,
        through: date,
        basis: Adjustment,
        as_of: datetime,
        *,
        derive: bool = False,
    ) -> CandleSeries:
        result = CandleSeries(instrument_id=instrument_id, adjustment=basis)
        listing = await self.listing(
            instrument_id, min(through, await self.trading_day(as_of))
        )
        grant = await self.rights_window(financial=True, derive=derive)
        if listing is None or grant is None:
            result.reason = "instrument_or_rights_unavailable"
            return result
        sessions = tables.sessions.c
        observed = await self.db.execute(
            select(sessions.trading_date, sessions.closes_at).where(
                sessions.exchange_mic == listing.exchange_mic,
                sessions.trading_date.between(start, through),
            )
        )
        calendar = dict((day, close) for day, close in observed)
        expected = {
            day
            for day, close in calendar.items()
            if close is not None and close <= as_of
        }
        scope_end = min(through, await self.trading_day(as_of))
        result.unknown_dates = [
            day
            for offset in range((scope_end - start).days + 1)
            if (day := start + timedelta(days=offset)) not in calendar
        ]
        c = tables.candles.c
        rows = (
            (
                await self.db.execute(
                    self.observations(tables.candles, grant, as_of)
                    .where(
                        c.instrument_id == instrument_id,
                        c.currency == listing.currency,
                        c.adjustment == basis,
                        c.trading_date.in_(expected),
                        c.ends_at <= as_of,
                    )
                    .ext(distinct_on(c.trading_date))
                    .order_by(c.trading_date, c.published_at.desc(), c.revision.desc())
                )
            )
            .mappings()
            .all()
        )
        result.bars = [
            CandleView.model_validate({**row, "source": source(row)}) for row in rows
        ]
        result.missing_sessions = sorted(
            expected - {bar.trading_date for bar in result.bars}
        )
        if result.bars:
            result.status = (
                "partial"
                if result.unknown_dates or result.missing_sessions
                else "complete"
            )
        else:
            result.reason = (
                "no_permitted_observations"
                if expected
                else "no_known_completed_session"
            )
        return result

    async def series_metrics(
        self,
        instrument_id: UUID,
        start: date,
        through: date,
        basis: Adjustment,
        as_of: datetime,
    ) -> SeriesMetrics:
        series = await self.candles(
            instrument_id, start, through, basis, as_of, derive=True
        )
        bars = series.bars
        values: list[MetricValue] = []
        failure = series.reason
        if series.missing_sessions or series.unknown_dates:
            failure = "incomplete_series"
        if not failure and basis == "raw" and len(bars) >= 2:
            grant = await self.rights_window(financial=True, derive=True)
            a = tables.actions.c
            if grant is None:
                failure = "rights_unavailable"
            elif (
                await self.db.scalar(
                    self.observations(tables.actions, grant, as_of)
                    .with_only_columns(a.id)
                    .where(
                        a.instrument_id == instrument_id,
                        a.kind == "split",
                        a.effective_date > bars[0].trading_date,
                        a.effective_date <= bars[-1].trading_date,
                    )
                    .limit(1)
                )
                is not None
            ):
                failure = "split_requires_adjusted_series"
        endpoints = [bars[0].source, bars[-1].source] if len(bars) >= 2 else []
        years = None
        if endpoints:
            with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
                years = Decimal(
                    (bars[-1].trading_date - bars[0].trading_date).days
                ) / Decimal(365)
        for name in ("price_change", "return", "cagr"):
            outcome = price_math(
                name,
                bars[0].close if endpoints else None,
                bars[-1].close if endpoints else None,
                years,
            )
            values.append(
                metric(
                    outcome,
                    endpoints if not failure else [],
                    bars[0].currency if bars else None,
                    failure,
                )
            )
        for outcome in indicators([bar.close for bar in bars] if not failure else []):
            values.append(
                metric(
                    outcome,
                    [bar.source for bar in bars] if outcome.value is not None else [],
                    bars[0].currency if bars else None,
                    failure,
                )
            )
        return SeriesMetrics(
            instrument_id=instrument_id, adjustment=basis, as_of=as_of, values=values
        )

    async def financials(
        self,
        issuer_id: UUID,
        as_of: datetime,
        period: str,
        limit: int,
        *,
        derive: bool = False,
    ) -> Financials:
        result = Financials(issuer_id=issuer_id, as_of=as_of)
        grant = await self.rights_window(financial=True, derive=derive)
        if grant is None or not await self.issuer_allowed(
            issuer_id, await self.trading_day(as_of)
        ):
            result.reason = "issuer_or_rights_unavailable"
            return result
        f, filing = tables.facts.c, tables.filings.c
        eligible_filings = (
            self.observations(tables.filings, grant, as_of)
            .with_only_columns(
                filing.id, filing.accession, filing.period_end, filing.published_at
            )
            .where(filing.issuer_id == issuer_id)
            .subquery()
        )
        rows = (
            await self.db.execute(
                self.observations(tables.facts, grant, as_of)
                .add_columns(eligible_filings.c.accession)
                .join(eligible_filings, eligible_filings.c.id == f.filing_id)
                .where(f.issuer_id == issuer_id, f.period == period)
                .order_by(
                    f.period_end.desc(),
                    f.published_at.desc(),
                    eligible_filings.c.accession,
                    f.filing_id,
                    f.revision.desc(),
                    f.id,
                )
                .limit(limit)
            )
        ).mappings()
        result.facts = [
            FinancialFact.model_validate({**row, "source": source(row)}) for row in rows
        ]
        if not result.facts:
            result.reason = "no_permitted_facts"
        return result

    async def issuer_metrics(self, issuer_id: UUID, as_of: datetime) -> IssuerMetrics:
        facts = await self.financials(issuer_id, as_of, "annual", 200, derive=True)
        # Missing constituents in the newest reporting period stay missing. Never mix filings or periods.
        recent = [
            fact
            for fact in facts.facts
            if not fact.dimensions
            and fact.concept in ("revenue", "net_income")
            and fact.unit == "currency"
        ]
        latest = (
            []
            if not recent
            else [
                fact
                for fact in recent
                if (
                    fact.period_end == recent[0].period_end
                    and fact.source.published_at == recent[0].source.published_at
                )
            ]
        )
        failure = facts.reason
        if (
            len(
                {
                    (fact.filing_id, fact.period_start, fact.basis, fact.currency)
                    for fact in latest
                }
            )
            > 1
        ):
            failure = "ambiguous_financial_inputs"
        revenue = next((fact for fact in latest if fact.concept == "revenue"), None)
        profit = next((fact for fact in latest if fact.concept == "net_income"), None)
        calculated = net_margin(
            profit.value if profit else None, revenue.value if revenue else None
        )
        return IssuerMetrics(
            issuer_id=issuer_id,
            as_of=as_of,
            values=[
                metric(
                    calculated,
                    [
                        fact.source
                        for fact in (profit, revenue)
                        if fact is not None and not failure
                    ],
                    None,
                    failure,
                )
            ],
        )


def metric(
    calc: Calculation,
    inputs: list[ObservationSource],
    currency: str | None,
    failure: str | None = None,
) -> MetricValue:
    return MetricValue(
        formula=calc.formula,
        unit=calc.unit,
        value=None if failure else calc.value,
        reason=failure or calc.reason,
        currency=currency if calc.unit == "currency" else None,
        inputs=inputs,
    )


def source(row: RowMapping) -> ObservationSource:
    return ObservationSource.model_validate(dict(row))
