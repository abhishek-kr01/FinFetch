"""Compare permitted filed figures and compatible local-currency price returns."""

from collections import Counter
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.market.calculations import net_margin, price_math
from finfetch.market.comparison_contracts import (
    ANNUAL,
    BALANCE,
    ComparisonCell,
    ComparisonColumn,
    ComparisonMetric,
    ComparisonPerformance,
    ComparisonRequest,
    ComparisonResults,
    ReturnPoint,
    ReturnSeries,
)
from finfetch.market.contracts import MarketCode
from finfetch.market.research import Research, choose_statement
from finfetch.market.research_contracts import (
    FinancialFact,
    InstrumentView,
    StatementVersion,
)
from finfetch.settings import Settings

PERFORMANCE_START = date(2024, 6, 17)
PERFORMANCE_END = date(2024, 6, 21)
type Statement = tuple[StatementVersion, dict[str, FinancialFact]]
type Window = tuple[date | None, date]


def snapshots(
    facts: list[FinancialFact], concepts: tuple[str, ...]
) -> dict[Window, Statement]:
    """Use the latest eligible publication per reporting window with one filing context."""
    grouped: dict[Window, list[FinancialFact]] = {}
    for fact in facts:
        if fact.period_end != fact.filing.period_end:
            continue
        if (
            fact.period_start
            and not 349 <= (fact.period_end - fact.period_start).days <= 384
        ):
            continue
        grouped.setdefault((fact.period_start, fact.period_end), []).append(fact)
    result: dict[Window, Statement] = {}
    for window, rows in grouped.items():
        priority = max(
            (fact.filing.published_at, fact.filing.revision) for fact in rows
        )
        newest = [
            fact
            for fact in rows
            if (fact.filing.published_at, fact.filing.revision) == priority
        ]
        selected = choose_statement(newest, concepts)
        if selected is not None:
            result[window] = selected
    return result


async def eligible_statements(
    research: Research,
    issuer: UUID,
    as_of: datetime,
    period: str,
    concepts: tuple[str, ...],
) -> dict[Window, Statement]:
    response = await research.financials(issuer, as_of, period, 201, concepts=concepts)
    if response.reason or len(response.facts) > 200:
        return {}
    return snapshots(response.facts, concepts)


def cell(
    statement: Statement | None, metric_code: ComparisonMetric, derived: bool
) -> ComparisonCell:
    if statement is None:
        return ComparisonCell(
            unit="ratio" if metric_code == "net_margin" else "currency",
            reason="no_permitted_facts",
        )
    version, selected = statement
    if metric_code == "net_margin":
        if not derived:
            return ComparisonCell(unit="ratio", reason="rights_unavailable")
        calculation = net_margin(
            version.rows.get("net_income"), version.rows.get("revenue")
        )
        value = calculation.value
        inputs = [
            selected[key].source for key in ("net_income", "revenue") if key in selected
        ]
        reason = calculation.reason
    else:
        fact = selected.get(metric_code)
        value = fact.value if fact else None
        inputs = [fact.source] if fact else []
        reason = None if fact else "missing_input"
    return ComparisonCell(
        value=value,
        unit="ratio" if metric_code == "net_margin" else "currency",
        currency=version.currency,
        basis=version.basis,
        period_start=version.period_start,
        period_end=version.period_end,
        filing=version.filing,
        sources=inputs,
        reason=reason,
    )


async def performance(
    researchers: dict[MarketCode, Research],
    listings: list[InstrumentView | None],
    as_of: datetime,
) -> ComparisonPerformance:
    result = ComparisonPerformance()
    if any(listing is None for listing in listings):
        result.reason = "listing_unavailable"
        return result
    available = [listing for listing in listings if listing is not None]
    series = [
        await researchers[listing.market].candles(
            listing.instrument_id,
            PERFORMANCE_START,
            PERFORMANCE_END,
            "split_adjusted",
            as_of,
            derive=True,
        )
        for listing in available
    ]
    if any(item.status != "complete" or len(item.bars) < 2 for item in series):
        result.reason = "insufficient_compatible_history_or_rights"
        return result
    common = sorted(
        set.intersection(
            *(set(bar.trading_date for bar in item.bars) for item in series)
        )
    )
    if len(common) < 2:
        result.reason = "insufficient_common_sessions"
        return result
    result.start, result.through = common[0], common[-1]
    for listing, item in zip(available, series, strict=True):
        by_date = {bar.trading_date: bar for bar in item.bars}
        start = by_date[common[0]].close
        points = []
        for day in common:
            bar = by_date[day]
            calculation = price_math("return", start, bar.close)
            if calculation.value is None:
                return ComparisonPerformance(reason="invalid_price_input")
            points.append(
                ReturnPoint(session=day, value=calculation.value, source=bar.source)
            )
        result.series.append(
            ReturnSeries(
                instrument_id=listing.instrument_id,
                currency=listing.currency,
                points=points,
            )
        )
    return result


async def compare(
    db: AsyncSession,
    settings: Settings,
    request: ComparisonRequest,
    now: datetime,
    as_of: datetime,
    *,
    ai: bool = False,
) -> ComparisonResults:
    markets: tuple[MarketCode, ...] = ("US", "IN")
    researchers = {
        market: Research(db, settings, market, now, ai=ai) for market in markets
    }
    listings: list[InstrumentView | None] = []
    annuals: list[dict[Window, Statement]] = []
    balances: list[dict[Window, Statement]] = []
    derivations: list[bool] = []
    for selection in request.listings:
        research = researchers[selection.market]
        listing = await research.listing(
            selection.instrument_id, await research.trading_day(as_of)
        )
        listings.append(listing)
        annuals.append(
            await eligible_statements(
                research, listing.issuer_id, as_of, "annual", ANNUAL
            )
            if listing
            else {}
        )
        balances.append(
            await eligible_statements(
                research, listing.issuer_id, as_of, "instant", BALANCE
            )
            if listing
            else {}
        )
        derivations.append(
            listing is not None
            and await research.rights_window(financial=True, derive=True) is not None
        )
    common = set.intersection(*(set(annual) for annual in annuals))
    common_window = max(common, key=lambda window: window[1]) if common else None
    result = ComparisonResults(as_of=as_of, columns=[])
    counts = Counter(listing.issuer_id for listing in listings if listing is not None)
    for selection, listing, annual, balance, derived in zip(
        request.listings, listings, annuals, balances, derivations, strict=True
    ):
        column = ComparisonColumn(selection=selection, listing=listing)
        if listing is None:
            column.reason = "listing_or_rights_unavailable"
        else:
            column.shared_issuer = counts[listing.issuer_id] > 1
            chosen = (
                annual.get(common_window)
                if common_window
                else max(
                    annual.values(), key=lambda row: row[0].period_end, default=None
                )
            )
            balance_selected = (
                balance.get((None, chosen[0].period_end)) if chosen else None
            )
            if balance_selected is None:
                balance_selected = max(
                    balance.values(), key=lambda row: row[0].period_end, default=None
                )
            for code in request.metrics:
                column.cells[code] = cell(
                    balance_selected if code in BALANCE else chosen, code, derived
                )
        result.columns.append(column)
    warnings: set[
        Literal[
            "currency", "basis", "period", "partial", "shared_issuer", "price_currency"
        ]
    ] = set()
    for code in request.metrics:
        cells = [
            column.cells[code]
            for column in result.columns
            if code in column.cells and column.cells[code].value is not None
        ]
        if len({item.currency for item in cells}) > 1:
            warnings.add("currency")
        if len({item.basis for item in cells}) > 1:
            warnings.add("basis")
        if len({(item.period_start, item.period_end) for item in cells}) > 1:
            warnings.add("period")
        if len(cells) != len(request.listings):
            warnings.add("partial")
    if any(column.shared_issuer for column in result.columns):
        warnings.add("shared_issuer")
    if request.performance:
        result.performance = await performance(researchers, listings, as_of)
        if len({series.currency for series in result.performance.series}) > 1:
            warnings.add("price_currency")
    result.warnings = sorted(warnings)
    return result
