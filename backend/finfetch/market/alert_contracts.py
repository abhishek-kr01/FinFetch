from datetime import datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from finfetch.market.contracts import MarketCode
from finfetch.market.financial_contracts import Price
from finfetch.market.research_contracts import InstrumentView

type RuleKind = Literal["price", "movement"]
type Direction = Literal["above", "below"]


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: RuleKind
    direction: Direction
    threshold: Price

    @model_validator(mode="after")
    def positive_move(self) -> Self:
        if (
            self.kind == "movement"
            and self.direction == "below"
            and self.threshold > 100
        ):
            raise ValueError("A downward percentage cannot exceed 100.")
        return self


class CreateAlert(Condition):
    instrument_id: UUID
    market: MarketCode


class UpdateAlert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    condition: Condition | None = None
    enabled: bool | None = None

    @model_validator(mode="after")
    def changed(self) -> Self:
        if self.condition is None and self.enabled is None:
            raise ValueError("Provide a condition or enabled state.")
        return self


class AlertView(BaseModel):
    id: UUID
    instrument_id: UUID
    market: MarketCode
    currency: Literal["USD", "INR"]
    listing: InstrumentView | None
    kind: RuleKind
    direction: Direction
    threshold: Decimal
    enabled: bool
    status: Literal["active", "paused", "awaiting_data", "unavailable"]
    last_evaluated_at: datetime | None
    last_triggered_at: datetime | None
    data_mode: Literal["synthetic"] = "synthetic"

    @field_serializer("threshold")
    def serialize_threshold(self, value: Decimal) -> str:
        return format(value, "f")


class AlertList(BaseModel):
    items: list[AlertView]
    eligible_markets: list[MarketCode]
    email_available: Literal[False] = False


class ReadState(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    read: bool


class NotificationView(BaseModel):
    id: UUID
    listing: InstrumentView | None
    market: MarketCode
    currency: Literal["USD", "INR"]
    kind: RuleKind
    direction: Direction
    threshold: Decimal
    created_at: datetime
    read_at: datetime | None
    observation_at: datetime | None = None
    observed_value: Decimal | None = None
    close: Decimal | None = None
    data_mode: Literal["synthetic"] = "synthetic"

    @field_serializer("threshold", "observed_value", "close")
    def serialize_amount(self, value: Decimal | None) -> str | None:
        return format(value, "f") if value is not None else None


class Inbox(BaseModel):
    items: list[NotificationView]
    unread_count: int = Field(ge=0)
    next_cursor: UUID | None = None
    email_available: Literal[False] = False
