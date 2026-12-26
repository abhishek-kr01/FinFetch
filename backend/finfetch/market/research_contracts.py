from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_serializer

from finfetch.market.calculations import FORMULA_VERSION, Calculation, Formula
from finfetch.market.contracts import MarketCode
from finfetch.market.financial_contracts import Adjustment


class DemoResponse(BaseModel):
    data_mode: Literal["synthetic"] = "synthetic"
    is_demo: Literal[True] = True


class ResearchCapabilities(DemoResponse):
    market: MarketCode
    instrument_reads: bool
    observation_reads: bool
    calculations: bool
    real_data: Literal[False] = False


class FormulaDefinition(BaseModel):
    code: Formula
    version: str = FORMULA_VERSION
    definition: str


class ObservationSource(BaseModel):
    id: UUID
    dataset_id: UUID
    rights_version: int
    feed_scope: Literal["synthetic", "sec_edgar"] = "synthetic"
    source_ref: str
    revision: int
    published_at: datetime
    retrieved_at: datetime
    revalidated_at: datetime | None = None


class InstrumentView(DemoResponse):
    instrument_id: UUID
    issuer_id: UUID
    issuer_name: str
    market: MarketCode
    exchange_mic: str
    symbol: str
    currency: str
    kind: Literal["equity"]
    timezone: str
    dataset_id: UUID
    rights_version: int
    source_ref: str


class InstrumentPage(DemoResponse):
    items: list[InstrumentView]
    next_cursor: UUID | None = None
    reason: str | None = None


class QuoteView(DemoResponse):
    instrument_id: UUID
    adjustment: Literal["raw"] = "raw"
    currency: str | None = None
    price: Decimal | None = None
    freshness: Literal["eod", "stale", "unavailable"] = "unavailable"
    previous_freshness: Literal["eod"] | None = None
    availability: Literal["available", "unavailable"] = "unavailable"
    reason: str | None = None
    trading_date: date | None = None
    as_of: datetime | None = None
    source: ObservationSource | None = None


class HomeSample(BaseModel):
    listing: InstrumentView
    quote: QuoteView


class HomeMarket(DemoResponse):
    market: MarketCode
    sample: HomeSample | None = None


class CandleView(BaseModel):
    trading_date: date
    starts_at: datetime
    ends_at: datetime
    currency: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None
    source: ObservationSource


class CandleSeries(DemoResponse):
    instrument_id: UUID
    interval: Literal["1d"] = "1d"
    adjustment: Adjustment
    bars: list[CandleView] = Field(default_factory=list)
    missing_sessions: list[date] = Field(default_factory=list)
    unknown_dates: list[date] = Field(default_factory=list)
    closed_dates: list[date] = Field(default_factory=list)
    status: Literal["complete", "partial", "unavailable"] = "unavailable"
    reason: str | None = None


PriceStudy = Literal["none", "sma", "ema", "bollinger"]
Oscillator = Literal["none", "rsi", "macd"]


class ChartPoint(BaseModel):
    trading_date: date
    observation: CandleView | None = None
    volume_exact: str | None = None
    status: Literal["observed", "missing", "unknown", "closed"]
    studies: list[Calculation] = Field(default_factory=list)
    change: Calculation | None = None


class ChartAction(BaseModel):
    event_id: str
    kind: Literal["split", "cash_dividend"]
    trading_date: date
    ex_date: date
    effective_date: date
    factor_or_amount: Decimal
    currency: str | None
    source: ObservationSource


class ChartHistory(DemoResponse):
    instrument_id: UUID
    market: MarketCode
    adjustment: Adjustment
    as_of: datetime
    start: date
    through: date
    study: PriceStudy
    oscillator: Oscillator
    points: list[ChartPoint] = Field(default_factory=list)
    actions: list[ChartAction] = Field(default_factory=list)
    reason: str | None = None
    calculation_reason: str | None = None


class MetricValue(Calculation):
    inputs: list[ObservationSource] = Field(default_factory=list)
    currency: str | None = None


class SeriesMetrics(DemoResponse):
    instrument_id: UUID
    adjustment: Adjustment
    as_of: datetime
    values: list[MetricValue]


StatementKind = Literal["income", "balance", "cash-flow"]
StatementCadence = Literal["annual", "quarter"]

STATEMENT_CONCEPTS: dict[StatementKind, tuple[str, ...]] = {
    "income": ("revenue", "net_income"),
    "balance": ("assets", "liabilities", "equity"),
    "cash-flow": ("operating_cash_flow", "investing_cash_flow", "financing_cash_flow"),
}


class FilingView(BaseModel):
    accession: str
    form: str
    period_end: date
    published_at: datetime
    retrieved_at: datetime
    revision: int
    source_ref: str
    amends_accession: str | None
    amends_revision: int | None


class FinancialFact(BaseModel):
    filing_id: UUID
    concept: str
    period: Literal["instant", "quarter", "year_to_date", "annual", "ttm"]
    period_start: date | None
    period_end: date
    fiscal_year: int
    fiscal_quarter: int | None
    basis: str
    dimensions: dict[str, str]
    unit: str
    currency: str | None
    value: Decimal
    accession: str
    filing: FilingView
    source: ObservationSource


class Financials(DemoResponse):
    issuer_id: UUID
    as_of: datetime
    facts: list[FinancialFact] = Field(default_factory=list)
    reason: str | None = None


class SecFundamentals(BaseModel):
    data_mode: Literal["real"] = "real"
    coverage: Literal["sec_annual_fundamentals_pilot"] = "sec_annual_fundamentals_pilot"
    market: Literal["US"] = "US"
    cik: int
    issuer: str
    ticker: str
    issuer_id: UUID
    as_of: datetime
    attribution: str | None = None
    filing_date: date | None = None
    accepted_at: datetime | None = None
    verified_at: datetime | None = None
    source_tags: dict[str, str] = Field(default_factory=dict)
    facts: list[FinancialFact] = Field(default_factory=list)
    reason: (
        Literal[
            "rights_unavailable",
            "review_required",
            "no_permitted_facts",
            "verification_expired",
        ]
        | None
    ) = None


class StatementVersion(BaseModel):
    filing: FilingView
    period_start: date | None
    period_end: date
    fiscal_year: int
    fiscal_quarter: int | None
    basis: str
    currency: str
    rows: dict[str, Decimal | None]

    @field_serializer("rows", when_used="json")
    def serialize_rows(self, rows: dict[str, Decimal | None]) -> dict[str, str | None]:
        return {
            key: format(value, "f") if value is not None else None
            for key, value in rows.items()
        }


class StatementView(DemoResponse):
    issuer_id: UUID
    market: MarketCode
    statement: StatementKind
    cadence: StatementCadence
    as_of: datetime
    latest: StatementVersion | None = None
    original: StatementVersion | None = None
    reason: str | None = None


class IssuerMetrics(DemoResponse):
    issuer_id: UUID
    market: MarketCode
    as_of: datetime
    values: list[MetricValue]
    period: StatementVersion | None = None
