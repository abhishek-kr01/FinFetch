from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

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
    feed_scope: Literal["synthetic"] = "synthetic"
    source_ref: str
    revision: int
    published_at: datetime
    retrieved_at: datetime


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
    status: Literal["complete", "partial", "unavailable"] = "unavailable"
    reason: str | None = None


class MetricValue(Calculation):
    inputs: list[ObservationSource] = Field(default_factory=list)
    currency: str | None = None


class SeriesMetrics(DemoResponse):
    instrument_id: UUID
    adjustment: Adjustment
    as_of: datetime
    values: list[MetricValue]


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
    source: ObservationSource


class Financials(DemoResponse):
    issuer_id: UUID
    as_of: datetime
    facts: list[FinancialFact] = Field(default_factory=list)
    reason: str | None = None


class IssuerMetrics(DemoResponse):
    issuer_id: UUID
    as_of: datetime
    values: list[MetricValue]
