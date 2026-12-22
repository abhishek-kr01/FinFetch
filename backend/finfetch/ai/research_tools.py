"""Project authorized synthetic results from the existing research services."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch import calculators
from finfetch.ai.presentation import Citation, Figure, Presentation
from finfetch.ai.research_context import (
    CalculatorContext,
    CompareContext,
    ContextLabel,
    ListingChoice,
    ListingContext,
    MarketContext,
    MetadataContext,
    ResearchContext,
    ScreenContext,
    SearchContext,
    WatchlistContext,
)
from finfetch.identity.service import IdentityError
from finfetch.market import disclosures, news, watchlists
from finfetch.market.comparison import compare
from finfetch.market.comparison_contracts import ComparisonRequest
from finfetch.market.contracts import MarketCode
from finfetch.market.financial_fixtures import LAST_CLOSE
from finfetch.market.models import Instrument
from finfetch.market.research import Research
from finfetch.market.research_contracts import InstrumentView, ObservationSource
from finfetch.market.screen import run_screen
from finfetch.market.screen_contracts import ScreenRequest
from finfetch.settings import Settings


class ToolUnavailable(Exception):
    """The request has no permitted, usable data."""


class Source(BaseModel):
    observation_id: UUID
    dataset_id: UUID
    rights_version: int
    revision: int
    source_ref: str
    published_at: datetime


@dataclass(frozen=True)
class Result:
    context: ContextLabel
    lines: tuple[str, ...]
    sources: tuple[Source, ...] = ()
    status: str = "available"
    choices: tuple[ListingChoice, ...] = ()
    presentation: Presentation | None = None
    period_end: date | None = None


def figure(
    label: str,
    value: Decimal,
    unit: str,
    scope: str,
    sources: list[ObservationSource],
    multiplier: int = 1,
) -> Figure:
    return Figure(
        label=label,
        value=exact(value, multiplier),
        unit=unit,
        scope=scope,
        refs=list(dict.fromkeys(str(source.id) for source in sources)),
    )


def present(
    title: str, rows: list[Figure], inputs: list[ObservationSource], kind: str = "table"
) -> Presentation | None:
    if not rows or len(rows) > 60:
        return None
    unique = {item.id: item for item in inputs}
    if len(unique) > 60:
        return None
    return Presentation.model_validate(
        {
            "kind": kind,
            "title": title,
            "rows": rows,
            "citations": [
                Citation(
                    id=str(item.id),
                    label=item.source_ref,
                    details=f"Synthetic observation · Published {item.published_at.isoformat()} · Retrieved {item.retrieved_at.isoformat()} · Revision {item.revision} · Dataset {item.dataset_id} · Rights version {item.rights_version}",
                )
                for item in unique.values()
            ],
        }
    )


def evidence(items: list[ObservationSource]) -> tuple[Source, ...]:
    unique = {item.id: item for item in items}
    return tuple(
        Source(
            observation_id=item.id,
            dataset_id=item.dataset_id,
            rights_version=item.rights_version,
            revision=item.revision,
            source_ref=item.source_ref,
            published_at=item.published_at,
        )
        for item in unique.values()
    )


def exact(value: Decimal, multiplier: int = 1) -> str:
    # The services already quantize their Decimal outputs. Shift the decimal
    # exactly for percent display without binary floating-point conversion.
    if multiplier == 100:
        value = value.scaleb(2)
    formatted = format(value, "f")
    return (formatted.rstrip("0").rstrip(".") if "." in formatted else formatted) or "0"


def identity(row: InstrumentView) -> str:
    return f"{row.issuer_name} · {row.symbol} · {row.exchange_mic} · {row.currency}"


def calculate(ctx: CalculatorContext) -> calculators.CalculatorResult:
    inputs = ctx.inputs
    if isinstance(inputs, calculators.CompoundInput):
        return calculators.compound_interest(inputs)
    if isinstance(inputs, calculators.CagrInput):
        return calculators.cagr(inputs)
    if isinstance(inputs, calculators.SipInput):
        return calculators.sip(inputs)
    return calculators.investment_return(inputs)


def hypotheticals(ctx: CalculatorContext) -> Result:
    try:
        data = calculate(ctx)
    except calculators.CalculationRangeError:
        raise ToolUnavailable from None
    name = {
        "compound": "Compound interest",
        "cagr": "CAGR",
        "sip": "SIP",
        "return": "Investment return",
    }[ctx.kind]
    lines = tuple(
        f"{figure.label}: {exact(figure.value)}%"
        if figure.unit == "percent"
        else f"{figure.label}: {data.currency} {exact(figure.value)}"
        for figure in [data.primary, *data.breakdown]
    )
    return Result(
        ContextLabel(
            label=name,
            mode="hypothetical",
            details=[data.currency, f"Calculator formula {data.formula_version}"],
        ),
        (f"{name} · hypothetical estimate", *lines, data.assumptions),
        presentation=Presentation(
            kind="table",
            title=name,
            rows=[
                Figure(
                    label=item.label,
                    value=exact(item.value),
                    unit="%" if item.unit == "percent" else data.currency,
                    scope="Hypothetical estimate",
                    refs=["calculation"],
                )
                for item in [data.primary, *data.breakdown]
            ],
            citations=[
                Citation(
                    id="calculation",
                    label=f"FinFetch calculator · {data.formula_version}",
                    details=f"{data.assumptions} · Inputs: {ctx.inputs.model_dump_json()}",
                )
            ],
        ),
    )


async def resolve(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    context: ResearchContext,
    now: datetime,
) -> ContextLabel:
    """Resolve display identity under current rights without executing a proposed screen."""
    if not settings.ai_fixtures:
        raise ToolUnavailable
    if isinstance(context, CalculatorContext):
        return hypotheticals(context).context
    if (
        not settings.research_fixtures
        or not settings.auth_fixtures
        or settings.database.query
    ):
        raise ToolUnavailable
    if isinstance(context, CompareContext):
        names = []
        for item in context.spec.listings:
            research = Research(db, settings, item.market, now, ai=True)
            names.append(identity(await listing(research, item.instrument_id)))
        return ContextLabel(label="Company comparison", details=["Annual", *names])
    if isinstance(context, WatchlistContext):
        owned_list = await watchlists.owned(db, owner, context.id)
        return ContextLabel(label="Selected watchlist", details=[owned_list.name])
    market = (
        context.spec.market if isinstance(context, ScreenContext) else context.market
    )
    research = Research(db, settings, market, now, ai=True)
    label = "US market" if market == "US" else "Indian market"
    if isinstance(context, ScreenContext):
        if not await research.rights_window(
            financial=False
        ) or not await research.rights_window(financial=True):
            raise ToolUnavailable
        return ContextLabel(
            label=f"{label} · Applied screener",
            details=[
                f"{f.field.replace('_', ' ')} {'at least' if f.op == 'gte' else 'at most'} "
                f"{exact(Decimal(f.value), 100)}%"
                if f.field == "net_margin"
                else f"{f.field.replace('_', ' ')} {'at least' if f.op == 'gte' else 'at most'} {f.value} "
                f"{'USD' if market == 'US' else 'INR'}"
                for f in context.spec.filters
            ],
        )
    if isinstance(context, ListingContext):
        row = await listing(research, context.instrument_id)
        details: list[str] = []
        if context.kind == "chart" or context.start is not None:
            details = [
                f"{context.start} to {context.through}",
                "Split adjusted"
                if context.adjustment == "split_adjusted"
                else "Raw prices",
                "Historical daily sample",
            ]
        elif context.kind in ("financials", "metric"):
            if not await research.rights_window(
                financial=True, derive=context.kind == "metric"
            ):
                raise ToolUnavailable
            statement, _ = await research.statement(
                row.issuer_id,
                LAST_CLOSE[market],
                context.statement,
                context.cadence,
                period_end=context.period_end,
            )
            version = (
                statement.original
                if context.revision == "original"
                else statement.latest
            )
            if version is None or (
                context.period_end is not None
                and version.period_end != context.period_end
            ):
                if context.kind == "financials" and context.period_end is not None:
                    return ContextLabel(
                        label=identity(row),
                        details=[
                            f"Requested {context.cadence} period · {context.period_end} · Unavailable"
                        ],
                    )
                raise ToolUnavailable
            details = [
                f"{context.cadence.title()} · {version.period_end}",
                f"{version.basis} · {context.revision.title()} filing",
            ]
        return ContextLabel(label=identity(row), details=details)
    if isinstance(context, MetadataContext):
        return (await metadata(db, settings, market, now, context)).context
    if isinstance(context, SearchContext):
        return ContextLabel(label=f"{label} · Company search")
    return ContextLabel(label=label, details=["Historical synthetic data only"])


async def listing(research: Research, instrument_id: UUID) -> InstrumentView:
    if LAST_CLOSE[research.market] > research.now:
        raise ToolUnavailable
    item = await research.listing(
        instrument_id, await research.trading_day(LAST_CLOSE[research.market])
    )
    if item is None:
        raise ToolUnavailable
    return item


async def metadata(
    db: AsyncSession,
    settings: Settings,
    market: MarketCode,
    now: datetime,
    ctx: MetadataContext,
) -> Result:
    if ctx.kind == "news":
        feed = await news.page(
            db,
            settings,
            market,
            now,
            None,
            "all",
            None,
            None,
            "",
            None,
            None,
            None,
            5,
            ai=True,
            selected_id=ctx.id,
        )
        if not feed.items:
            raise ToolUnavailable
        lines = tuple(
            f"{row.headline} · {row.publisher} · Published {row.published_at or row.published_date} · {row.source_status}"
            for row in feed.items
        )
        label = feed.items[0].headline if ctx.id else "News metadata"
        citations = [
            Citation(
                id=str(item.id),
                label=item.headline[:200],
                details=f"{item.publisher} · Published {item.published_at or item.published_date} · {item.source_status} · Synthetic metadata",
            )
            for item in feed.items
        ]
    else:
        feed_disclosures = await disclosures.page(
            db,
            settings,
            market,
            ctx.kind,
            now,
            None,
            None,
            None,
            "",
            None,
            None,
            None,
            90,
            None,
            5,
            ai=True,
            selected_id=ctx.id,
        )
        if not feed_disclosures.items:
            raise ToolUnavailable
        lines = tuple(
            f"{row.title} · {row.publisher} · "
            + (
                f"Period {row.period_end or 'unavailable'} · Filed {row.filing_date}"
                + (" · Amended" if row.amended else "")
                if isinstance(row, disclosures.ReportView)
                else f"{row.starts_on} to {row.ends_on} · {row.zone} · {row.status} · Revision {row.revision}"
            )
            + f" · {row.source_status}"
            for row in feed_disclosures.items
        )
        label = (
            feed_disclosures.items[0].title
            if ctx.id
            else f"{ctx.kind.title()} metadata"
        )
        citations = [
            Citation(
                id=str(item.id),
                label=item.title[:200],
                details=f"{item.publisher} · {item.source_status} · Revalidated {item.revalidated_at.isoformat()} · Synthetic metadata",
            )
            for item in feed_disclosures.items
        ]
    return Result(
        ContextLabel(label=label),
        ("Synthetic metadata only.", *lines),
        presentation=Presentation(
            kind="sources", title="Source metadata", citations=citations
        ),
    )


async def execute(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    ctx: ResearchContext,
    now: datetime,
) -> Result:
    await db.execute(text("SET LOCAL statement_timeout = '1500ms'"))
    try:
        label = await resolve(db, settings, owner, ctx, now)
    except IdentityError:
        # No resource-existence signal goes back to the model.
        raise ToolUnavailable from None
    if isinstance(ctx, CalculatorContext):
        return hypotheticals(ctx)
    if isinstance(ctx, CompareContext):
        data = await compare(
            db,
            settings,
            ComparisonRequest(**ctx.spec.model_dump()),
            now,
            max(LAST_CLOSE.values()),
            ai=True,
        )
        if any(column.listing is None for column in data.columns):
            raise ToolUnavailable
        inputs: list[ObservationSource] = []
        figures: list[Figure] = []
        lines = [
            "Synthetic annual comparison. Figures retain their reported currencies and periods."
        ]
        warnings = {
            "currency": "Currencies differ. No conversion applied.",
            "basis": "Accounting bases differ.",
            "period": "Reporting periods differ.",
            "partial": "Some figures are unavailable.",
            "shared_issuer": "Some listings share an issuer.",
            "price_currency": "Listing currencies differ.",
        }
        lines.extend(warnings[warning] for warning in data.warnings)
        for column in data.columns:
            assert column.listing is not None
            lines.append(identity(column.listing))
            for code, cell in column.cells.items():
                if cell.value is None:
                    lines.append(f"{code.replace('_', ' ')}: unavailable")
                    continue
                value = (
                    f"{exact(cell.value, 100)}%"
                    if cell.unit == "ratio"
                    else f"{cell.currency} {exact(cell.value)}"
                )
                lines.append(
                    f"{code.replace('_', ' ')}: {value} · {cell.period_end} · {cell.basis}"
                )
                inputs.extend(cell.sources)
                if cell.sources:
                    figures.append(
                        figure(
                            f"{column.listing.symbol} ({column.listing.exchange_mic}) · {code.replace('_', ' ')}",
                            cell.value,
                            "%" if cell.unit == "ratio" else cell.currency or "unknown",
                            f"{cell.period_end} · {cell.basis}",
                            cell.sources,
                            100 if cell.unit == "ratio" else 1,
                        )
                    )
        return Result(
            label,
            tuple(lines),
            evidence(inputs),
            presentation=present("Reported annual comparison", figures, inputs),
        )
    if isinstance(ctx, WatchlistContext):
        member_rows = await watchlists.members(db, ctx.id)
        markets: tuple[MarketCode, ...] = (ctx.market,) if ctx.market else ("US", "IN")
        permitted: dict[UUID, str] = {}
        for market_code in markets:
            lookup = Research(db, settings, market_code, now, ai=True)
            fixture_day = await lookup.trading_day(LAST_CLOSE[market_code])
            catalog = await lookup.rights_window(financial=False)
            if catalog and member_rows:
                rows = await db.execute(
                    lookup.listing_query(catalog, fixture_day).where(
                        Instrument.id.in_(
                            [member.instrument_id for member in member_rows]
                        )
                    )
                )
                for record in rows.mappings():
                    member_listing = InstrumentView.model_validate(dict(record))
                    permitted[member_listing.instrument_id] = identity(member_listing)
        items = [
            permitted[item.instrument_id]
            for item in member_rows
            if item.instrument_id in permitted
        ]
        more = (
            ("First 10 shown. Narrow the watchlist for more detail.",)
            if len(items) > 10
            else ()
        )
        return Result(
            label, (f"{len(items)} permitted synthetic listings.", *items[:10], *more)
        )
    market = ctx.spec.market if isinstance(ctx, ScreenContext) else ctx.market
    research = Research(db, settings, market, now, ai=True)
    at = LAST_CLOSE[market]
    if at > now:
        raise ToolUnavailable
    if isinstance(ctx, ScreenContext):
        if "net_margin" in [
            ctx.spec.sort.field,
            *(item.field for item in ctx.spec.filters),
        ] and not await research.rights_window(financial=True, derive=True):
            raise ToolUnavailable
        data_screen = await run_screen(
            research,
            ScreenRequest(**ctx.spec.model_dump(), limit=10),
            at,
            b"internal-ai-first-page",
        )
        if data_screen.reason:
            raise ToolUnavailable
        lines_screen = [
            f"Synthetic screener · {data_screen.matched_count} of {data_screen.universe_size} listings matched · {data_screen.excluded_missing} excluded for missing fields · {at.date()}."
        ]
        for screen_row in data_screen.items:
            lines_screen.append(
                f"{identity(screen_row.listing)} · {screen_row.period_end or 'Period unavailable'} · {screen_row.basis or 'Basis unavailable'}"
            )
        if data_screen.next_cursor:
            lines_screen.append("First 10 results shown. Open Screener to continue.")
        return Result(
            label,
            tuple(lines_screen),
            evidence([row.source for row in data_screen.items if row.source]),
        )
    if isinstance(ctx, MetadataContext):
        return await metadata(db, settings, market, now, ctx)
    if isinstance(ctx, (SearchContext, MarketContext)):
        matches = await research.search(
            await research.trading_day(at),
            ctx.query if isinstance(ctx, SearchContext) else "",
            None,
            None,
            10,
        )
        if matches.reason:
            raise ToolUnavailable
        ambiguous = isinstance(ctx, SearchContext) and len(matches.items) > 1
        message = (
            "Multiple listings match. Which company and exchange did you mean?"
            if ambiguous
            else "Synthetic catalog results."
        )
        return Result(
            label,
            (message, *(identity(row) for row in matches.items if not ambiguous))
            if matches.items
            else ("No permitted matching listings.",),
            status="ambiguous" if ambiguous else "available",
            choices=tuple(
                ListingChoice(
                    label=identity(item),
                    market=item.market,
                    instrument_id=item.instrument_id,
                )
                for item in matches.items
            )
            if ambiguous
            else (),
        )
    row = await listing(research, ctx.instrument_id)
    if ctx.kind == "quote":
        quote = await research.quote(row.instrument_id, at)
        if quote.price is None or quote.source is None:
            raise ToolUnavailable
        return Result(
            label,
            (
                f"Historical synthetic close: {quote.currency} {exact(quote.price)} · {quote.trading_date} · {quote.freshness}.",
                "Current market price is unavailable.",
            ),
            evidence([quote.source]),
            presentation=present(
                "Historical synthetic close",
                [
                    figure(
                        "Close",
                        quote.price,
                        quote.currency or "unknown",
                        f"{identity(row)} · {quote.trading_date} · {quote.freshness}",
                        [quote.source],
                    )
                ],
                [quote.source],
                "metric",
            ),
        )
    if ctx.kind == "chart":
        assert ctx.start is not None and ctx.through is not None
        candles = await research.candles(
            row.instrument_id, ctx.start, ctx.through, ctx.adjustment, at
        )
        if not candles.bars:
            raise ToolUnavailable
        sample = (
            candles.bars
            if len(candles.bars) <= 2
            else [candles.bars[0], candles.bars[-1]]
        )
        return Result(
            label,
            (
                f"Synthetic historical daily closes · {ctx.adjustment.replace('_', ' ')} · {len(candles.bars)} observations · {candles.status}.",
                f"{len(candles.missing_sessions)} missing sessions · {len(candles.unknown_dates)} unknown dates.",
                *(
                    f"{item.trading_date}: {item.currency} {exact(item.close)}"
                    for item in sample
                ),
            ),
            evidence([item.source for item in sample]),
            presentation=present(
                "Synthetic historical daily closes",
                [
                    figure(
                        item.trading_date.isoformat(),
                        item.close,
                        item.currency,
                        f"{row.symbol} · {ctx.adjustment} · {candles.status}",
                        [item.source],
                    )
                    for item in candles.bars
                ],
                [item.source for item in candles.bars],
                "chart"
                if candles.status == "complete"
                and len(candles.bars) > 1
                and len({item.currency for item in candles.bars}) == 1
                else "table",
            )
            if len(candles.bars) <= 60
            else None,
        )
    if ctx.kind == "metric":
        if ctx.metric == "net_margin":
            if ctx.cadence != "annual" or ctx.statement != "income":
                raise ToolUnavailable
            metrics = await research.issuer_metrics(row.issuer_id, at)
            metric = metrics.values[0]
            period = metrics.period
            if not period or (ctx.period_end and ctx.period_end != period.period_end):
                raise ToolUnavailable
            scope = f"{period.period_end} · {period.basis} · {row.currency}"
        else:
            assert ctx.start is not None and ctx.through is not None
            series = await research.series_metrics(
                row.instrument_id, ctx.start, ctx.through, ctx.adjustment, at
            )
            metric = next(item for item in series.values if item.formula == ctx.metric)
            scope = f"{ctx.start} to {ctx.through} · {ctx.adjustment.replace('_', ' ')} · {row.currency}"
        if metric.value is None:
            raise ToolUnavailable
        value = f"{exact(metric.value, 100 if metric.unit == 'ratio' else 1)}%"
        return Result(
            label,
            (
                f"Synthetic {ctx.metric.replace('_', ' ')}: {value} · {scope}.",
                f"Formula version {metric.formula_version}.",
            ),
            evidence(metric.inputs),
            presentation=present(
                ctx.metric.replace("_", " "),
                [
                    figure(
                        ctx.metric.replace("_", " "),
                        metric.value,
                        "%",
                        f"{scope} · Formula {metric.formula_version}",
                        metric.inputs,
                        100 if metric.unit == "ratio" else 1,
                    )
                ],
                metric.inputs,
                "metric",
            )
            if metric.inputs
            else None,
        )
    statement, facts = await research.statement(
        row.issuer_id, at, ctx.statement, ctx.cadence, period_end=ctx.period_end
    )
    if ctx.revision == "original":
        original = statement.original
        if original is None:
            raise ToolUnavailable
        statement, facts = await research.statement(
            row.issuer_id,
            original.filing.published_at,
            ctx.statement,
            ctx.cadence,
            period_end=ctx.period_end,
        )
        if (
            statement.latest is None
            or statement.latest.filing.accession != original.filing.accession
        ):
            raise ToolUnavailable
    version = statement.latest
    if version is None or (ctx.period_end and ctx.period_end != version.period_end):
        raise ToolUnavailable
    return Result(
        label,
        (
            f"Synthetic {ctx.statement} statement · {version.period_end} · {version.basis}.",
            *(
                f"{code.replace('_', ' ')}: {fact.unit} {exact(fact.value)}"
                for code, fact in facts.items()
                if fact.value is not None
            ),
            f"Filing {version.filing.accession} · Published {version.filing.published_at.date()}.",
        ),
        evidence([fact.source for fact in facts.values()]),
        presentation=present(
            f"Synthetic {ctx.statement} statement",
            [
                figure(
                    code.replace("_", " "),
                    fact.value,
                    fact.currency or fact.unit,
                    f"{identity(row)} · {fact.period_end} · {fact.basis} · Filing {fact.accession}",
                    [fact.source],
                )
                for code, fact in facts.items()
            ],
            [fact.source for fact in facts.values()],
        ),
        period_end=version.period_end,
    )
