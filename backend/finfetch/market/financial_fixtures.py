"""Invented observations for both markets. All identifiers refer to synthetic issuers."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from finfetch.market.contracts import MarketCode
from finfetch.market.financial_contracts import (
    ActionInput,
    CalendarDay,
    CandleInput,
    FactInput,
    FilingInput,
    FinancialBatch,
    MetricInput,
    QuoteInput,
)
from finfetch.market.fixtures import LISTINGS

FIRST_SESSION = date(2024, 7, 3)
HISTORY_START = date(2024, 5, 13)
EARLIER_SPLIT = date(2024, 6, 17)
MIDDLE_SESSION = date(2024, 7, 4)
LAST_SESSION = date(2024, 7, 5)
LAST_CLOSE: dict[MarketCode, datetime] = {
    "US": datetime(2024, 7, 5, 20, tzinfo=UTC),
    "IN": datetime(2024, 7, 5, 10, tzinfo=UTC),
}
PERIOD_END = date(2024, 3, 31)


def financial_dataset_id(market: MarketCode) -> UUID:
    return uuid5(NAMESPACE_URL, f"finfetch:synthetic:financial:{market}")


def annual_screen_examples(
    market: MarketCode, filing: FilingInput, template: FactInput
) -> tuple[list[FilingInput], list[FactInput]]:
    examples = (
        ((2, "18400000", "-772800", "-2000000"), (3, "0", None, "0"))
        if market == "US"
        else ((2, "240000000", "36000000", "45000000"), (3, "90000000", None, None))
    )
    filings: list[FilingInput] = []
    facts: list[FactInput] = []
    for index, revenue, profit, cash in examples:
        issuer_id = LISTINGS[market][index].issuer_id
        accession = f"demo-screen-{index}"
        filings.append(
            filing.model_copy(update={"issuer_id": issuer_id, "accession": accession})
        )
        for concept, value in (
            ("revenue", revenue),
            ("net_income", profit),
            ("operating_cash_flow", cash),
        ):
            if value is not None:
                facts.append(
                    template.model_copy(
                        update={
                            "issuer_id": issuer_id,
                            "filing_accession": accession,
                            "concept": concept,
                            "value": Decimal(value),
                            "basis": "ifrs"
                            if market == "IN" and index == 3
                            else template.basis,
                        }
                    )
                )
    return filings, facts


def financial_fixture(market: MarketCode) -> FinancialBatch:
    listing = LISTINGS[market][0]
    source = f"finfetch:synthetic:financial:v1:{market}"
    if market == "US":
        opening = datetime(2024, 7, 3, 13, 30, tzinfo=UTC)
        first_close = datetime(2024, 7, 3, 17, tzinfo=UTC)
    else:
        opening = datetime(2024, 7, 3, 3, 45, tzinfo=UTC)
        first_close = datetime(2024, 7, 3, 10, tzinfo=UTC)
    middle = CalendarDay(
        exchange_mic=listing.exchange_mic,
        trading_date=MIDDLE_SESSION,
        opens_at=opening + timedelta(days=1) if market == "IN" else None,
        closes_at=first_close + timedelta(days=1) if market == "IN" else None,
    )
    original_at = datetime(2024, 5, 8, 18, tzinfo=UTC)
    amended_at = datetime(2024, 6, 10, 18, tzinfo=UTC)
    original = FilingInput(
        issuer_id=listing.issuer_id,
        accession="demo-original",
        form="annual",
        period_end=PERIOD_END,
        source_ref=source,
        published_at=original_at,
    )
    amended = FilingInput(
        issuer_id=listing.issuer_id,
        accession="demo-amended",
        form="annual-amended",
        period_end=PERIOD_END,
        source_ref=source,
        published_at=amended_at,
        amended_accession=original.accession,
    )
    annual = FactInput(
        issuer_id=listing.issuer_id,
        filing_accession=original.accession,
        concept="revenue",
        period="annual",
        period_start=date(2023, 4, 1),
        period_end=PERIOD_END,
        fiscal_year=2024,
        basis="us_gaap" if market == "US" else "ind_as",
        unit="currency",
        currency=listing.currency,
        value=Decimal("12000000.00000001"),
        source_ref=source,
        published_at=original_at,
    )
    screen_filings, screen_facts = annual_screen_examples(market, original, annual)
    statement_facts = tuple(
        annual.model_copy(
            update={
                "filing_accession": filing.accession,
                "published_at": filing.published_at,
                "concept": concept,
                "period": period,
                "period_start": annual.period_start if period == "annual" else None,
                "value": Decimal(amount),
            }
        )
        for filing in (original, amended)
        for concept, period, amount in (
            ("assets", "instant", "18000000"),
            ("liabilities", "instant", "6000000"),
            ("equity", "instant", "12000000"),
            ("operating_cash_flow", "annual", "3000000"),
            ("investing_cash_flow", "annual", "-1000000"),
            ("financing_cash_flow", "annual", "0"),
        )
    )
    raw = CandleInput(
        instrument_id=listing.instrument_id,
        trading_date=FIRST_SESSION,
        currency=listing.currency,
        starts_at=opening,
        ends_at=first_close,
        adjustment="raw",
        open=Decimal("100.00000001"),
        high=Decimal("102"),
        low=Decimal("99"),
        close=Decimal("101"),
        volume=1000,
        source_ref=source,
        published_at=first_close,
    )
    # A bounded invented calendar and compatible pre-split history. No actual
    # exchange calendar or market prices are implied by these fixtures.
    history_days: list[CalendarDay] = []
    history_bars: list[CandleInput] = []
    for offset in range((FIRST_SESSION - HISTORY_START).days):
        day = HISTORY_START + timedelta(days=offset)
        is_open = day.weekday() < 5
        starts = datetime.combine(day, opening.time(), tzinfo=UTC)
        ends = datetime.combine(day, LAST_CLOSE[market].time(), tzinfo=UTC)
        history_days.append(
            CalendarDay(
                exchange_mic=listing.exchange_mic,
                trading_date=day,
                opens_at=starts if is_open else None,
                closes_at=ends if is_open else None,
            )
        )
        if is_open:
            price = Decimal(84 + offset % 13 + offset // 5)
            factor = 2 if day < EARLIER_SPLIT else 1
            candle = CandleInput(
                instrument_id=listing.instrument_id,
                trading_date=day,
                currency=listing.currency,
                starts_at=starts,
                ends_at=ends,
                adjustment="raw",
                open=(price + (1 if offset % 3 == 0 else -1)) * factor,
                high=(price + 2) * factor,
                low=(price - 2) * factor,
                close=price * factor,
                volume=1000 + offset * 17,
                source_ref=source,
                published_at=ends,
                revision=2,
            )
            history_bars.extend(
                (
                    candle,
                    candle.model_copy(
                        update={
                            "adjustment": "split_adjusted",
                            "open": candle.open / (2 * factor),
                            "high": candle.high / (2 * factor),
                            "low": candle.low / (2 * factor),
                            "close": candle.close / (2 * factor),
                            "volume": None,
                            "published_at": LAST_CLOSE[market],
                        }
                    ),
                )
            )
    # Five common invented sessions for a second listing in each market.
    peer = LISTINGS[market][2]
    peer_days = tuple(
        day.model_copy(update={"exchange_mic": peer.exchange_mic})
        for day in history_days
        if peer.exchange_mic != listing.exchange_mic
        and date(2024, 6, 17) <= day.trading_date <= date(2024, 6, 21)
    )
    peer_bars = tuple(
        bar.model_copy(
            update={
                "instrument_id": peer.instrument_id,
                "open": bar.open + 10 + (bar.trading_date.day - 17),
                "high": bar.high + 10 + (bar.trading_date.day - 17),
                "low": bar.low + 10 + (bar.trading_date.day - 17),
                "close": bar.close + 10 + (bar.trading_date.day - 17),
            }
        )
        for bar in history_bars
        if bar.adjustment == "split_adjusted"
        and date(2024, 6, 17) <= bar.trading_date <= date(2024, 6, 21)
    )
    return FinancialBatch(
        market=market,
        sessions=(
            CalendarDay(
                exchange_mic=listing.exchange_mic,
                trading_date=FIRST_SESSION,
                opens_at=opening,
                closes_at=first_close,
            ),
            *history_days,
            *peer_days,
            middle,
            CalendarDay(
                exchange_mic=listing.exchange_mic,
                trading_date=LAST_SESSION,
                opens_at=opening + timedelta(days=2),
                closes_at=LAST_CLOSE[market],
            ),
        ),
        quotes=(
            QuoteInput(
                instrument_id=listing.instrument_id,
                trading_date=FIRST_SESSION,
                currency=listing.currency,
                as_of=first_close,
                price=Decimal("101"),
                source_ref=source,
                published_at=first_close,
            ),
        ),
        candles=(
            raw,
            raw.model_copy(
                update={
                    "adjustment": "split_adjusted",
                    "open": "50",
                    "high": "51",
                    "low": "49.5",
                    "close": "50.5",
                    "volume": None,
                    "revision": 2,
                    "published_at": LAST_CLOSE[market],
                }
            ),
            *history_bars,
            *peer_bars,
        ),
        filings=(original, amended, *screen_filings),
        facts=(
            annual,
            annual.model_copy(update={"concept": "net_income", "value": "3000000"}),
            annual.model_copy(
                update={
                    "concept": "net_income",
                    "filing_accession": amended.accession,
                    "published_at": amended_at,
                    "value": "2420000",
                }
            ),
            annual.model_copy(
                update={
                    "filing_accession": amended.accession,
                    "published_at": amended_at,
                    "value": "12100000.00000001",
                }
            ),
            annual.model_copy(
                update={
                    "period": "quarter",
                    "fiscal_quarter": 4,
                    "period_start": date(2024, 1, 1),
                    "value": "3000000",
                }
            ),
            annual.model_copy(update={"period": "year_to_date", "fiscal_quarter": 4}),
            *statement_facts,
            *screen_facts,
        ),
        actions=(
            ActionInput(
                instrument_id=listing.instrument_id,
                event_id="demo-earlier-split",
                kind="split",
                ex_date=EARLIER_SPLIT,
                effective_date=EARLIER_SPLIT,
                factor_or_amount=Decimal("2"),
                source_ref=source,
                published_at=datetime(2024, 6, 14, 16, tzinfo=UTC),
            ),
            ActionInput(
                instrument_id=listing.instrument_id,
                event_id="demo-earlier-cash",
                kind="cash_dividend",
                ex_date=date(2024, 6, 17),
                effective_date=date(2024, 6, 17),
                factor_or_amount=Decimal("0.25"),
                currency=listing.currency,
                source_ref=source,
                published_at=datetime(2024, 6, 14, 16, tzinfo=UTC),
            ),
            ActionInput(
                instrument_id=listing.instrument_id,
                event_id="demo-split",
                kind="split",
                ex_date=LAST_SESSION,
                effective_date=LAST_SESSION,
                factor_or_amount=Decimal("2"),
                source_ref=source,
                published_at=first_close,
            ),
            ActionInput(
                instrument_id=listing.instrument_id,
                event_id="demo-cash",
                kind="cash_dividend",
                ex_date=LAST_SESSION,
                effective_date=LAST_SESSION,
                factor_or_amount=Decimal("0.5"),
                currency=listing.currency,
                source_ref=source,
                published_at=first_close,
            ),
        ),
        metrics=(
            MetricInput(
                issuer_id=listing.issuer_id,
                code="fixture_metric",
                period_end=PERIOD_END,
                formula_version="fixture-v1",
                value=Decimal("12100000.00000001"),
                status="available",
                unit="currency",
                currency=listing.currency,
                input_concept="revenue",
                input_accession=amended.accession,
                source_ref=source,
                published_at=amended_at,
            ),
        ),
    )
