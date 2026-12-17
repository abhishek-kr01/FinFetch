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
MIDDLE_SESSION = date(2024, 7, 4)
LAST_SESSION = date(2024, 7, 5)
LAST_CLOSE: dict[MarketCode, datetime] = {
    "US": datetime(2024, 7, 5, 20, tzinfo=UTC),
    "IN": datetime(2024, 7, 5, 10, tzinfo=UTC),
}
PERIOD_END = date(2024, 3, 31)


def financial_dataset_id(market: MarketCode) -> UUID:
    return uuid5(NAMESPACE_URL, f"finfetch:synthetic:financial:{market}")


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
    return FinancialBatch(
        market=market,
        sessions=(
            CalendarDay(
                exchange_mic=listing.exchange_mic,
                trading_date=FIRST_SESSION,
                opens_at=opening,
                closes_at=first_close,
            ),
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
                }
            ),
        ),
        filings=(original, amended),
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
        ),
        actions=(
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
