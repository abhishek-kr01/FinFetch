"""Input contracts shared by contextual entry points and the read-only tools."""

from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from finfetch.calculators import CagrInput, CompoundInput, ReturnInput, SipInput
from finfetch.market.comparison_contracts import ComparisonSpec
from finfetch.market.contracts import MarketCode
from finfetch.market.research_contracts import StatementCadence, StatementKind
from finfetch.market.screen_contracts import ScreenSpec


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class MarketContext(StrictInput):
    kind: Literal["market"]
    market: MarketCode


class ListingContext(StrictInput):
    kind: Literal["company", "quote", "financials", "metric", "chart"]
    market: MarketCode
    instrument_id: UUID
    statement: StatementKind = "income"
    cadence: StatementCadence = "annual"
    period_end: date | None = None
    revision: Literal["latest", "original"] = "latest"
    metric: Literal["net_margin", "return", "cagr", "price_change"] = "net_margin"
    start: date | None = None
    through: date | None = None
    adjustment: Literal["raw", "split_adjusted"] = "split_adjusted"

    @model_validator(mode="after")
    def check_range(self) -> Self:
        needs_series = self.kind == "chart" or (
            self.kind == "metric" and self.metric != "net_margin"
        )
        if needs_series != (self.start is not None and self.through is not None):
            raise ValueError("Select an eligible chart date range.")
        if (
            self.start
            and self.through
            and not 0 <= (self.through - self.start).days < 366
        ):
            raise ValueError("Select at most 366 days.")
        if not needs_series and (self.start or self.through):
            raise ValueError("Date range does not apply to this tool.")
        return self


class CompareContext(StrictInput):
    kind: Literal["comparison"]
    spec: ComparisonSpec


class ScreenContext(StrictInput):
    kind: Literal["screener"]
    spec: ScreenSpec


class WatchlistContext(StrictInput):
    kind: Literal["watchlist"]
    market: MarketCode | None = None
    id: UUID


class MetadataContext(StrictInput):
    kind: Literal["news", "reports", "events"]
    market: MarketCode
    id: UUID | None = None


class CalculatorContext(StrictInput):
    kind: Literal["compound", "cagr", "sip", "return"]
    inputs: CompoundInput | CagrInput | SipInput | ReturnInput

    @model_validator(mode="after")
    def match_calculator(self) -> Self:
        expected = {
            "compound": CompoundInput,
            "cagr": CagrInput,
            "sip": SipInput,
            "return": ReturnInput,
        }
        if not isinstance(self.inputs, expected[self.kind]):
            raise ValueError("Inputs must match the selected calculator.")
        return self


class SearchContext(StrictInput):
    kind: Literal["search"]
    market: MarketCode
    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


ResearchContext = Annotated[
    MarketContext
    | ListingContext
    | CompareContext
    | ScreenContext
    | WatchlistContext
    | MetadataContext
    | CalculatorContext
    | SearchContext,
    Field(discriminator="kind"),
]


class ContextLabel(BaseModel):
    label: str
    details: list[str] = Field(default_factory=list)
    mode: Literal["synthetic", "hypothetical"] = "synthetic"


class ListingChoice(BaseModel):
    label: str
    market: MarketCode
    instrument_id: UUID
