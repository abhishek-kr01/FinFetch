from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, field_serializer, model_validator

from finfetch.market.contracts import MarketCode
from finfetch.market.research_contracts import (
    DemoResponse,
    FilingView,
    InstrumentView,
    ObservationSource,
)
from finfetch.market.screen_contracts import ScreenInput

type ComparisonMetric = Literal[
    "revenue",
    "net_income",
    "net_margin",
    "operating_cash_flow",
    "assets",
    "liabilities",
    "equity",
]
ANNUAL = ("revenue", "net_income", "operating_cash_flow")
BALANCE = ("assets", "liabilities", "equity")
DEFAULT_METRICS: tuple[ComparisonMetric, ...] = (
    "revenue",
    "net_income",
    "net_margin",
    "operating_cash_flow",
    "assets",
    "liabilities",
    "equity",
)


class ListingSelection(ScreenInput):
    market: MarketCode
    instrument_id: UUID


class ComparisonSpec(ScreenInput):
    listings: list[ListingSelection] = Field(min_length=2, max_length=5)
    period: Literal["annual"] = "annual"
    metrics: list[ComparisonMetric] = Field(
        default_factory=lambda: list(DEFAULT_METRICS), min_length=1, max_length=7
    )
    performance: bool = False

    @model_validator(mode="after")
    def unique_selection(self) -> Self:
        if len({item.instrument_id for item in self.listings}) != len(self.listings):
            raise ValueError("Choose distinct instrument identifiers.")
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("Choose distinct metrics.")
        return self


class ComparisonRequest(ComparisonSpec):
    as_of: AwareDatetime | None = None


class ComparisonCell(BaseModel):
    value: Decimal | None = None
    unit: Literal["currency", "ratio"] = "currency"
    currency: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    basis: str | None = None
    filing: FilingView | None = None
    sources: list[ObservationSource] = Field(default_factory=list)
    reason: str | None = None

    @field_serializer("value")
    def exact(self, value: Decimal | None) -> str | None:
        return format(value, "f") if value is not None else None


class ComparisonColumn(BaseModel):
    selection: ListingSelection
    listing: InstrumentView | None = None
    cells: dict[ComparisonMetric, ComparisonCell] = Field(default_factory=dict)
    shared_issuer: bool = False
    reason: str | None = None


class ReturnPoint(BaseModel):
    session: date
    value: Decimal
    source: ObservationSource

    @field_serializer("value")
    def exact(self, value: Decimal) -> str:
        return format(value, "f")


class ReturnSeries(BaseModel):
    instrument_id: UUID
    currency: str
    points: list[ReturnPoint]


class ComparisonPerformance(BaseModel):
    adjustment: Literal["split_adjusted"] = "split_adjusted"
    start: date | None = None
    through: date | None = None
    series: list[ReturnSeries] = Field(default_factory=list)
    reason: str | None = None


class ComparisonResults(DemoResponse):
    as_of: datetime
    columns: list[ComparisonColumn]
    warnings: list[
        Literal[
            "currency", "basis", "period", "partial", "shared_issuer", "price_currency"
        ]
    ] = Field(default_factory=list)
    performance: ComparisonPerformance | None = None


class SaveComparison(ScreenInput):
    title: Annotated[
        str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")
    ]
    spec: ComparisonSpec

    @model_validator(mode="after")
    def title_required(self) -> Self:
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("Enter a comparison name.")
        return self


class SavedComparison(SaveComparison):
    id: UUID
