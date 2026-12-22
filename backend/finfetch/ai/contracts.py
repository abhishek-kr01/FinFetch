from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from finfetch.ai.attachment_contracts import FileView, Limits, Selection
from finfetch.ai.presentation import Presentation, Suggestion
from finfetch.ai.research_context import ContextLabel, ListingChoice, ResearchContext
from finfetch.market.contracts import MarketCode
from finfetch.market.fixtures import LISTINGS
from finfetch.market.screen_contracts import ScreenSpec

RunState = Literal["queued", "running", "completed", "failed", "cancelled"]
Mode = Literal["off", "fixture"]
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Prompt = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rename(Input):
    title: Title

    @field_validator("title")
    @classmethod
    def plain_title(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("Use a single-line title.")
        return value


class Ask(Input):
    content: Prompt
    context_market: MarketCode | None = None
    research_context: ResearchContext | None = None
    attachments: list[Selection] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def one_context(self) -> "Ask":
        if self.context_market and self.research_context:
            raise ValueError("Choose one research context.")
        if len({item.file_id for item in self.attachments}) != len(self.attachments):
            raise ValueError("Each attachment may be selected once.")
        return self

    @field_validator("content")
    @classmethod
    def bounded_text(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 6000 or any(
            ord(char) < 32 and char not in "\n\t\r" for char in value
        ):
            raise ValueError("Use a bounded plain-text question.")
        return value


class ContextReference(BaseModel):
    market: MarketCode
    instrument_id: UUID
    label: str
    symbol: str
    exchange: str
    currency: str
    data_mode: Literal["synthetic"] = "synthetic"


def fixture_context(market: MarketCode) -> ContextReference:
    row = LISTINGS[market][1 if market == "US" else 0]
    return ContextReference(
        market=market,
        instrument_id=row.instrument_id,
        label=row.issuer_name,
        symbol=row.symbol,
        exchange=row.exchange_mic,
        currency=row.currency,
    )


class ConversationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class RunView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    conversation_id: UUID
    prompt_id: UUID
    response_id: UUID
    state: RunState
    failure_code: str | None
    created_at: datetime
    finished_at: datetime | None
    revision: int
    content: str
    screen_proposal: ScreenSpec | None = None
    choices: list[ListingChoice] = Field(default_factory=list)
    presentation: Presentation | None = None
    suggestions: list[Suggestion] = Field(default_factory=list)
    can_export: bool = False
    can_save: bool = False
    saved: bool = False
    mode: Literal["fixture"] = "fixture"


class MessageView(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    parent_id: UUID | None
    replaces_id: UUID | None
    context: ContextReference | None
    run: RunView | None
    research: ContextLabel | None = None
    research_context: ResearchContext | None = None
    attachments: list[FileView] = Field(default_factory=list)


class History(BaseModel):
    conversation: ConversationView
    messages: list[MessageView]
    next_before: UUID | None = None
    branch: UUID | None = None


class Status(BaseModel):
    mode: Mode
    contexts: list[ContextReference] = Field(default_factory=list)
    active_run: RunView | None = None
    message_limit: int = 2000
    live_inference: Literal[False] = False
    research_tools: bool = False
    attachments: bool = False
    attachment_limits: Limits = Field(default_factory=Limits)
    grounding: Literal[False] = False
