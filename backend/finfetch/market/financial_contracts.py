from datetime import UTC, date
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)


def reject_float(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("Use an exact decimal string, integer, or Decimal.")
    return value


type Amount = Annotated[
    Decimal,
    BeforeValidator(reject_float),
    Field(max_digits=28, decimal_places=8, allow_inf_nan=False),
]
type Price = Annotated[Amount, Field(gt=0)]
type Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
type Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,64}$")]
type Mic = Annotated[str, Field(pattern=r"^[A-Z0-9]{4}$")]
type Adjustment = Literal["raw", "split_adjusted", "total_return"]
type Timestamp = Annotated[
    AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))
]


class FinancialInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
        hide_input_in_errors=True,
    )


class CalendarDay(FinancialInput):
    exchange_mic: Mic
    trading_date: date
    opens_at: Timestamp | None = None
    closes_at: Timestamp | None = None

    @model_validator(mode="after")
    def bounds(self) -> Self:
        if (self.opens_at is None) != (self.closes_at is None) or (
            self.opens_at is not None
            and self.closes_at is not None
            and self.opens_at >= self.closes_at
        ):
            raise ValueError(
                "Supply both session boundaries in order, or mark the day closed."
            )
        return self


class Observation(FinancialInput):
    source_ref: Annotated[
        str, Field(pattern=r"^finfetch:synthetic:[A-Za-z0-9_.:-]{1,150}$")
    ]
    published_at: Timestamp
    revision: int = Field(default=1, ge=1, le=2_147_483_647)


type FilingSource = Annotated[
    str,
    Field(
        pattern=(
            r"^(finfetch:synthetic:[A-Za-z0-9_.:-]{1,150}|"
            r"https://www\.sec\.gov/Archives/edgar/data/[0-9]{1,10}/[0-9]{18}/[A-Za-z0-9._-]+\.html?)$"
        )
    ),
]


class ListingPrice(Observation):
    instrument_id: UUID
    trading_date: date
    currency: Currency


class QuoteInput(ListingPrice):
    as_of: Timestamp
    price: Price


class CandleInput(ListingPrice):
    starts_at: Timestamp
    ends_at: Timestamp
    adjustment: Adjustment
    open: Price
    high: Price
    low: Price
    close: Price
    volume: int | None = Field(default=None, ge=0, le=9_223_372_036_854_775_807)

    @model_validator(mode="after")
    def ohlcv(self) -> Self:
        if (
            self.starts_at >= self.ends_at
            or not self.low
            <= min(self.open, self.close)
            <= max(self.open, self.close)
            <= self.high
        ):
            raise ValueError("Invalid candle time or price range.")
        return self


class FilingInput(Observation):
    source_ref: FilingSource
    issuer_id: UUID
    accession: Code
    form: Code
    period_end: date
    amended_accession: Code | None = None


class FactInput(Observation):
    source_ref: FilingSource
    issuer_id: UUID
    filing_accession: Code
    filing_revision: int = Field(default=1, ge=1)
    concept: Code
    period: Literal["instant", "quarter", "year_to_date", "annual", "ttm"]
    period_start: date | None = None
    period_end: date
    fiscal_year: int = Field(ge=1900, le=9999)
    fiscal_quarter: int | None = Field(default=None, ge=1, le=4)
    basis: Literal["us_gaap", "ind_as", "ifrs"]
    dimensions: Annotated[dict[Code, Code], Field(max_length=12)] = Field(
        default_factory=dict
    )
    unit: Literal["currency", "shares", "currency_per_share", "ratio"]
    currency: Currency | None = None
    value: Amount

    @model_validator(mode="after")
    def period_and_unit(self) -> Self:
        if (
            (self.period_start is None) != (self.period == "instant")
            or (self.period_start is not None and self.period_start > self.period_end)
            or (self.fiscal_quarter is not None)
            != (self.period in ("quarter", "year_to_date"))
            or (
                (self.currency is not None)
                != (self.unit in ("currency", "currency_per_share"))
            )
        ):
            raise ValueError("Invalid fiscal period or unit.")
        return self


class ActionInput(Observation):
    instrument_id: UUID
    event_id: Code
    kind: Literal["split", "cash_dividend"]
    ex_date: date
    effective_date: date
    factor_or_amount: Price
    currency: Currency | None = None

    @model_validator(mode="after")
    def action_unit(self) -> Self:
        if (self.currency is not None) != (self.kind == "cash_dividend"):
            raise ValueError(
                "Cash dividends require a currency and splits are unitless."
            )
        return self


class MetricInput(Observation):
    issuer_id: UUID
    code: Code
    period_end: date
    formula_version: Code
    value: Amount | None
    status: Literal["available", "unavailable"]
    unit: Literal["currency", "shares", "currency_per_share", "ratio"]
    currency: Currency | None = None
    input_concept: Code
    input_accession: Code

    @model_validator(mode="after")
    def metric_status(self) -> Self:
        if (self.value is None) != (self.status == "unavailable") or (
            (self.currency is not None)
            != (self.unit in ("currency", "currency_per_share"))
        ):
            raise ValueError("A missing metric requires unavailable status.")
        return self


class FinancialBatch(FinancialInput):
    data_mode: Literal["synthetic"] = "synthetic"
    market: Literal["US", "IN"]
    sessions: tuple[CalendarDay, ...] = Field(max_length=60)
    quotes: tuple[QuoteInput, ...] = Field(max_length=200)
    candles: tuple[CandleInput, ...] = Field(max_length=200)
    filings: tuple[FilingInput, ...] = Field(max_length=60)
    facts: tuple[FactInput, ...] = Field(max_length=200)
    actions: tuple[ActionInput, ...] = Field(max_length=60)
    metrics: tuple[MetricInput, ...] = Field(max_length=60)
