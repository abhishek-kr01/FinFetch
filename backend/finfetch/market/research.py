from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Date, RowMapping, Select, Table, cast, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Job
from finfetch.market import financial_tables as tables
from finfetch.market.calculations import (
    Calculation,
    Formula,
    indicators,
    net_margin,
    price_math,
)
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_contracts import Adjustment
from finfetch.market.financial_fixtures import LAST_CLOSE, financial_dataset_id
from finfetch.market.financial_store import CAPABILITY
from finfetch.market.fixtures import dataset_id
from finfetch.market.models import Exchange, Instrument, Issuer
from finfetch.market.models import InstrumentSymbol as Symbol
from finfetch.market.research_contracts import (
    STATEMENT_CONCEPTS,
    CandleSeries,
    CandleView,
    ChartAction,
    ChartHistory,
    ChartPoint,
    FinancialFact,
    Financials,
    InstrumentPage,
    InstrumentView,
    IssuerMetrics,
    MetricValue,
    ObservationSource,
    Oscillator,
    PriceStudy,
    QuoteView,
    SecFundamentals,
    SeriesMetrics,
    StatementCadence,
    StatementKind,
    StatementVersion,
    StatementView,
)
from finfetch.market.sec_pilot import (
    FRESHNESS,
    KIND,
    PROVIDER,
    REVIEW_HOLD,
    SCOPE,
    IssuerCheck,
)
from finfetch.market.service import (
    SEC_CAPABILITY,
    SEC_FEED,
    CatalogUnavailable,
    require_catalog_right,
)
from finfetch.settings import Settings

MAX_DAYS = 366


@dataclass(frozen=True)
class RightsWindow:
    dataset_id: UUID
    version: int
    retained_since: datetime
    feed_scope: str = "synthetic"


class Research:
    """Read one local dataset per capability, using the same provenance and rights criteria."""

    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        market: MarketCode,
        now: datetime,
        *,
        ai: bool = False,
    ) -> None:
        self.db = db
        self.settings = settings
        self.market = market
        self.now = now
        self.ai = ai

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
        if self.ai:
            operations.append(Operation.AI_PROCESS)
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
            table.c.feed_scope == grant.feed_scope,
            func.coalesce(table.c.revalidated_at, table.c.retrieved_at)
            > grant.retained_since,
            func.coalesce(table.c.revalidated_at, table.c.retrieved_at) <= self.now,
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
        result.closed_dates = sorted(
            day for day, close in calendar.items() if close is None and day <= scope_end
        )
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
                        # The synthetic adjusted snapshot is only published once
                        # the final fixture split has taken effect. Older fixture
                        # revisions wrongly published it earlier.
                        or_(
                            c.adjustment != "split_adjusted",
                            c.published_at >= LAST_CLOSE[self.market],
                        ),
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

    async def chart_history(
        self,
        instrument_id: UUID,
        start: date,
        through: date,
        basis: Adjustment,
        as_of: datetime,
        study: PriceStudy,
        oscillator: Oscillator,
    ) -> ChartHistory:
        result = ChartHistory(
            instrument_id=instrument_id,
            market=self.market,
            adjustment=basis,
            as_of=as_of,
            start=start,
            through=through,
            study=study,
            oscillator=oscillator,
        )
        series = await self.candles(instrument_id, start, through, basis, as_of)
        if not series.bars:
            result.reason = series.reason
            return result
        display = await self.rights_window(financial=True)
        derived = await self.rights_window(financial=True, derive=True)
        if display is None:
            result.reason = "rights_unavailable"
            return result
        result.calculation_reason = (
            "rights_unavailable"
            if derived is None
            else "split_adjusted_required"
            if basis != "split_adjusted"
            else None
        )
        by_date = {bar.trading_date: bar for bar in series.bars}
        known_sessions = set(by_date) | set(series.missing_sessions)
        a = tables.actions.c
        # Choose the latest permitted revision before mapping to the calendar.
        latest = (
            self.observations(tables.actions, display, as_of)
            .where(
                a.instrument_id == instrument_id,
            )
            .ext(distinct_on(a.event_id))
            .order_by(a.event_id, a.published_at.desc(), a.revision.desc())
        )
        action_rows = (await self.db.execute(latest)).mappings().all()
        for row in action_rows:
            day = row["effective_date"] if row["kind"] == "split" else row["ex_date"]
            if day in known_sessions and (
                row["currency"] is None or row["currency"] == series.bars[0].currency
            ):
                result.actions.append(
                    ChartAction.model_validate(
                        {**row, "trading_date": day, "source": source(row)}
                    )
                )
        result.actions.sort(key=lambda event: (event.trading_date, event.event_id))
        formulas: set[Formula] = set()
        if study == "bollinger":
            formulas.update(("sma", "bollinger_lower", "bollinger_upper"))
        elif study != "none":
            formulas.add(study)
        if oscillator != "none":
            formulas.add(oscillator)
        closes: list[Decimal] = []
        for offset in range((through - start).days + 1):
            day = start + timedelta(days=offset)
            bar = by_date.get(day)
            if bar is None:
                status: Literal["closed", "missing", "unknown"] = (
                    "closed"
                    if day in series.closed_dates
                    else "missing"
                    if day in series.missing_sessions
                    else "unknown"
                )
                result.points.append(ChartPoint(trading_date=day, status=status))
                if status != "closed":
                    closes.clear()
                continue
            point = ChartPoint(
                trading_date=day,
                status="observed",
                observation=bar,
                volume_exact=str(bar.volume) if bar.volume is not None else None,
            )
            if result.calculation_reason is None:
                point.change = price_math(
                    "price_change", closes[-1] if closes else None, bar.close
                )
                closes.append(bar.close)
                if formulas:
                    point.studies = [
                        value
                        for value in indicators(closes)
                        if value.formula in formulas
                    ]
            result.points.append(point)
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
        if not failure and basis == "raw":
            # Absence of an eligible action is not evidence of complete split coverage.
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
        concepts: tuple[str, ...] = (),
    ) -> Financials:
        result = Financials(issuer_id=issuer_id, as_of=as_of)
        grant = await self.rights_window(financial=True, derive=derive)
        if grant is None or not await self.issuer_allowed(
            issuer_id, await self.trading_day(as_of)
        ):
            result.reason = "issuer_or_rights_unavailable"
            return result
        result.facts = await self.filing_facts(
            issuer_id, as_of, grant, limit, period, concepts
        )
        if not result.facts:
            result.reason = "no_permitted_facts"
        return result

    async def sec_fundamentals(
        self, issuer: IssuerCheck, as_of: datetime
    ) -> SecFundamentals:
        result = SecFundamentals(
            cik=issuer.cik,
            issuer=issuer.name,
            ticker=issuer.ticker,
            issuer_id=issuer.issuer_id,
            as_of=as_of,
        )
        try:
            display, store = [
                await require_catalog_right(
                    self.db,
                    self.settings,
                    SCOPE,
                    operation,
                    capability=SEC_CAPABILITY,
                    feed_scope=SEC_FEED,
                    lock=True,
                )
                for operation in (Operation.PRIVATE_DISPLAY, Operation.STORE)
            ]
            if (
                display.provider_key != PROVIDER
                or store.provider_key != PROVIDER
                or display.version != store.version
                or store.retention_seconds is None
            ):
                raise CatalogUnavailable
        except CatalogUnavailable:
            result.reason = "rights_unavailable"
            return result
        review = await self.db.scalar(
            select(Job.state)
            .where(
                Job.kind == KIND,
                Job.payload["cik"].as_integer() == issuer.cik,
                or_(Job.state == "succeeded", Job.failure_code.in_(REVIEW_HOLD)),
            )
            .order_by(Job.job_key.desc())
            .limit(1)
        )
        if review == "failed":
            result.reason = "review_required"
            return result
        grant = RightsWindow(
            SCOPE.dataset_id,
            display.version,
            self.now - timedelta(seconds=store.retention_seconds),
            SEC_FEED,
        )
        filing = (
            await self.db.execute(
                self.observations(tables.filings, grant, as_of).filter_by(
                    issuer_id=issuer.issuer_id,
                    accession=issuer.accession,
                    revision=1,
                )
            )
        ).one_or_none()
        if filing is None:
            result.reason = "no_permitted_facts"
            return result
        result.verified_at = filing.revalidated_at or filing.retrieved_at
        if result.verified_at <= self.now - FRESHNESS:
            result.reason = "verification_expired"
            return result
        source_tags = {field.concept: field.tag for field in issuer.fields}
        facts = await self.filing_facts(
            issuer.issuer_id,
            as_of,
            grant,
            len(source_tags) + 1,
            concepts=tuple(source_tags),
            accession=issuer.accession,
        )
        if (
            len(facts) != len(source_tags)
            or {fact.concept for fact in facts} != source_tags.keys()
        ):
            result.reason = "no_permitted_facts"
            return result
        result.facts = facts
        result.source_tags = source_tags
        result.attribution = display.attribution
        result.filing_date = filing.sec_filing_date
        result.accepted_at = filing.sec_accepted_at
        return result

    async def filing_facts(
        self,
        issuer_id: UUID,
        as_of: datetime,
        grant: RightsWindow,
        limit: int,
        period: str | None = None,
        concepts: tuple[str, ...] = (),
        *,
        accession: str | None = None,
    ) -> list[FinancialFact]:
        f, filing = tables.facts.c, tables.filings.c
        eligible_filings = (
            self.observations(tables.filings, grant, as_of)
            .where(filing.issuer_id == issuer_id)
            .cte()
        )
        previous = eligible_filings.alias()
        query = (
            self.observations(tables.facts, grant, as_of)
            .add_columns(
                eligible_filings.c.accession,
                eligible_filings.c.form.label("filing_form"),
                eligible_filings.c.period_end.label("filing_period_end"),
                eligible_filings.c.published_at.label("filing_published_at"),
                eligible_filings.c.retrieved_at.label("filing_retrieved_at"),
                eligible_filings.c.revision.label("filing_revision"),
                eligible_filings.c.source_ref.label("filing_source_ref"),
                previous.c.accession.label("amends_accession"),
                previous.c.revision.label("amends_revision"),
            )
            .join(eligible_filings, eligible_filings.c.id == f.filing_id)
            .outerjoin(previous, previous.c.id == eligible_filings.c.amended_filing_id)
            .where(f.issuer_id == issuer_id)
        )
        if period is not None:
            query = query.where(f.period == period)
        if accession is not None:
            query = query.where(eligible_filings.c.accession == accession)
        if concepts:
            query = query.where(
                f.concept.in_(concepts), f.dimensions == {}, f.unit == "currency"
            )
        rows = (
            await self.db.execute(
                query.order_by(
                    f.period_end.desc(),
                    f.published_at.desc(),
                    eligible_filings.c.accession,
                    f.filing_id,
                    f.revision.desc(),
                    f.id,
                ).limit(limit)
            )
        ).mappings()
        return [
            FinancialFact.model_validate(
                {
                    **row,
                    "source": source(row),
                    "filing": {
                        "accession": row["accession"],
                        "form": row["filing_form"],
                        "period_end": row["filing_period_end"],
                        "published_at": row["filing_published_at"],
                        "retrieved_at": row["filing_retrieved_at"],
                        "revision": row["filing_revision"],
                        "source_ref": row["filing_source_ref"],
                        "amends_accession": row["amends_accession"],
                        "amends_revision": row["amends_revision"],
                    },
                }
            )
            for row in rows
        ]

    async def statement(
        self,
        issuer_id: UUID,
        as_of: datetime,
        kind: StatementKind,
        cadence: StatementCadence,
        *,
        derive: bool = False,
        period_end: date | None = None,
    ) -> tuple[StatementView, dict[str, FinancialFact]]:
        result = StatementView(
            issuer_id=issuer_id,
            market=self.market,
            as_of=as_of,
            statement=kind,
            cadence=cadence,
        )
        if kind == "balance" and cadence == "quarter":
            result.reason = "no_permitted_facts"
            return result, {}
        concepts = STATEMENT_CONCEPTS[kind]
        response = await self.financials(
            issuer_id,
            as_of,
            "instant" if kind == "balance" else cadence,
            201,
            derive=derive,
            concepts=concepts,
        )
        if response.reason or len(response.facts) > 200:
            result.reason = response.reason or "statement_limit_exceeded"
            return result, {}
        facts = [
            fact
            for fact in response.facts
            if period_end is None or fact.period_end == period_end
        ]
        if not facts:
            result.reason = "no_permitted_facts"
            return result, {}
        # The newest eligible reporting period and filing publication win. A tie
        # across different filings, or incompatible facts within a filing, fails closed.
        priority = max((fact.period_end, fact.filing.published_at) for fact in facts)
        current = [
            fact
            for fact in facts
            if (fact.period_end, fact.filing.published_at) == priority
        ]
        if len({fact.accession for fact in current}) > 1:
            result.reason = "ambiguous_financial_inputs"
            return result, {}
        revision = max(fact.filing.revision for fact in current)
        latest = choose_statement(
            [fact for fact in current if fact.filing.revision == revision],
            concepts,
        )
        if latest is None:
            result.reason = "ambiguous_financial_inputs"
            return result, {}
        result.latest, selected = latest
        filing = result.latest.filing
        if filing.amends_accession and not derive:
            context = statement_context(next(iter(selected.values())))
            prior = [
                fact
                for fact in facts
                if fact.accession == filing.amends_accession
                and fact.filing.revision == filing.amends_revision
                and fact.filing.published_at < filing.published_at
                and statement_context(fact) == context
            ]
            if prior:
                original = choose_statement(prior, concepts)
                if original is not None:
                    result.original = original[0]
        return result, selected

    async def issuer_metrics(self, issuer_id: UUID, as_of: datetime) -> IssuerMetrics:
        statement, selected = await self.statement(
            issuer_id, as_of, "income", "annual", derive=True
        )
        revenue = selected.get("revenue")
        profit = selected.get("net_income")
        calculated = net_margin(
            profit.value if profit else None, revenue.value if revenue else None
        )
        return IssuerMetrics(
            issuer_id=issuer_id,
            market=self.market,
            as_of=as_of,
            period=statement.latest,
            values=[
                metric(
                    calculated,
                    [fact.source for fact in (profit, revenue) if fact is not None],
                    None,
                    statement.reason,
                )
            ],
        )


def statement_context(fact: FinancialFact) -> tuple[object, ...]:
    return (
        fact.period_start,
        fact.period_end,
        fact.fiscal_year,
        fact.fiscal_quarter,
        fact.basis,
        fact.currency,
    )


def choose_statement(
    facts: list[FinancialFact],
    concepts: tuple[str, ...],
) -> tuple[StatementVersion, dict[str, FinancialFact]] | None:
    first = facts[0]
    if first.currency is None or any(
        fact.filing_id != first.filing_id
        or statement_context(fact) != statement_context(first)
        for fact in facts
    ):
        return None
    selected: dict[str, FinancialFact] = {}
    for fact in facts:
        prior = selected.get(fact.concept)
        if prior is not None and fact.source.revision == prior.source.revision:
            return None
        if prior is None or fact.source.revision > prior.source.revision:
            selected[fact.concept] = fact
    return StatementVersion(
        filing=first.filing,
        period_start=first.period_start,
        period_end=first.period_end,
        fiscal_year=first.fiscal_year,
        fiscal_quarter=first.fiscal_quarter,
        basis=first.basis,
        currency=first.currency,
        rows={
            concept: selected[concept].value if concept in selected else None
            for concept in concepts
        },
    ), selected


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
