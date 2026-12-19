from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self
from unicodedata import normalize
from uuid import UUID

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
    model_validator,
)

from finfetch.market.comparison_contracts import ListingSelection
from finfetch.market.research_contracts import (
    DemoResponse,
    InstrumentView,
    MetricValue,
    QuoteView,
)
from finfetch.market.screen_contracts import ScreenInput

MAX_LISTS = 20
MAX_MEMBERS = 50
type Note = Annotated[str, StringConstraints(max_length=500, pattern=r"^[^\x00]*$")]


class WatchlistName(ScreenInput):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=60,
            pattern=r"^[^\x00-\x1f\x7f]+$",
        ),
    ]

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        clean = " ".join(value.split())
        if not clean or len(normalize("NFKC", clean).casefold()) > 180:
            raise ValueError("Enter a valid watchlist name.")
        return clean


class MemberUpdate(ScreenInput):
    note: Note | None = None
    position: int | None = Field(default=None, ge=0, lt=MAX_MEMBERS, strict=True)

    @model_validator(mode="after")
    def has_change(self) -> Self:
        if self.note is None and self.position is None:
            raise ValueError("Supply a note or position.")
        return self


class WatchlistSummary(BaseModel):
    id: UUID
    name: str
    count: int = 0


class MemberReference(BaseModel):
    instrument_id: UUID
    sort_order: int
    note: str


class MemberView(MemberReference):
    listing: InstrumentView | None = None
    quote: QuoteView | None = None
    change: MetricValue | None = None


class WatchlistView(WatchlistSummary, DemoResponse):
    as_of: datetime
    items: list[MemberView]


class MemberResearch(DemoResponse):
    listing: InstrumentView
    revenue: Decimal | None = None
    margin: MetricValue | None = None
    performance: MetricValue | None = None
    period_end: str | None = None
    reporting_currency: str | None = None
    basis: str | None = None
    filing_source: str | None = None
    return_start: str | None = None
    return_end: str | None = None

    @field_serializer("revenue")
    def exact(self, value: Decimal | None) -> str | None:
        return format(value, "f") if value is not None else None


class AddMember(ListingSelection):
    pass
