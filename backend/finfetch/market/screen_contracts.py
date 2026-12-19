from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    model_validator,
)

from finfetch.market.contracts import MarketCode
from finfetch.market.research_contracts import (
    DemoResponse,
    InstrumentView,
    ObservationSource,
)

type Metric = Literal["revenue", "net_margin", "operating_cash_flow"]
type SortField = Literal[
    "company", "revenue", "net_margin", "operating_cash_flow", "period_end"
]
type Threshold = Annotated[
    str, StringConstraints(pattern=r"^-?[0-9]{1,20}(\.[0-9]{1,12})?$", max_length=34)
]
type Cursor = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}\.[a-f0-9]{64}$")]
EXCHANGES = {"US": ("XNYS", "XNAS"), "IN": ("XNSE", "XBOM")}


class ScreenInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Predicate(ScreenInput):
    field: Metric
    op: Literal["gte", "lte"]
    value: Threshold


class ScreenSort(ScreenInput):
    field: SortField = "company"
    direction: Literal["asc", "desc"] = "asc"


class ScreenSpec(ScreenInput):
    market: MarketCode
    exchange: Literal["XNYS", "XNAS", "XNSE", "XBOM"] | None = None
    filters: list[Predicate] = Field(default_factory=list, max_length=3)
    sort: ScreenSort = Field(default_factory=ScreenSort)

    @model_validator(mode="after")
    def compatible_filters(self) -> Self:
        if self.exchange and self.exchange not in EXCHANGES[self.market]:
            raise ValueError("Exchange does not belong to the selected market.")
        if len({item.field for item in self.filters}) != len(self.filters):
            raise ValueError("Use one threshold for each metric.")
        return self


class ScreenRequest(ScreenSpec):
    as_of: AwareDatetime | None = None
    limit: int = Field(default=25, ge=1, le=25, strict=True)
    cursor: Cursor | None = None


class ScreenRow(BaseModel):
    listing: InstrumentView
    revenue: Decimal | None
    net_margin: Decimal | None
    operating_cash_flow: Decimal | None
    period_end: date | None = None
    basis: str | None = None
    accession: str | None = None
    source: ObservationSource | None = None

    @field_serializer("revenue", "net_margin", "operating_cash_flow")
    def exact_decimal(self, value: Decimal | None) -> str | None:
        return format(value, "f") if value is not None else None


class ScreenResults(DemoResponse):
    market: MarketCode
    as_of: datetime
    items: list[ScreenRow] = Field(default_factory=list)
    universe_size: int = 0
    matched_count: int = 0
    excluded_missing: int = 0
    next_cursor: str | None = None
    margin_available: bool = False
    reason: (
        Literal["rights_unavailable", "data_unavailable", "metric_unavailable"] | None
    ) = None


class SaveScreen(ScreenInput):
    title: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=80,
            pattern=r"^[^\x00-\x1f\x7f]+$",
        ),
    ]
    spec: ScreenSpec


class SavedScreen(SaveScreen):
    id: UUID
