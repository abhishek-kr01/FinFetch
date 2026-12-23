from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from finfetch.ai.attachment_contracts import FileView, StorageUsage
from finfetch.market.comparison_contracts import ComparisonSpec
from finfetch.market.contracts import MarketCode
from finfetch.market.screen_contracts import ScreenSpec

Kind = Literal[
    "screener", "comparison", "news", "report", "note", "response", "chat", "file"
]
Category = Literal[
    "all",
    "screener",
    "comparison",
    "news",
    "report",
    "note",
    "response",
    "chat",
    "file",
]
Sort = Literal["updated", "saved", "title", "size"]
FileFilter = Literal["all", "library", "chat"]
Title = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=120,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
NoteText = Annotated[str, StringConstraints(max_length=4000, pattern=r"^[^\x00]*$")]


class NoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    title: Title
    content: NoteText


class RenameInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    title: Title


class Item(BaseModel):
    kind: Kind
    id: UUID
    title: str
    saved_at: datetime | None
    updated_at: datetime | None
    available: bool = True
    markets: list[MarketCode] = Field(default_factory=list)
    mode: Literal["synthetic", "real"] | None = None
    metadata: list[str] = Field(default_factory=list)
    source_url: str | None = None
    screen: ScreenSpec | None = None
    comparison: ComparisonSpec | None = None
    content: str | None = None
    conversation_id: UUID | None = None
    response_id: UUID | None = None
    file: FileView | None = None


class Page(BaseModel):
    items: list[Item]
    counts: dict[Kind, int]
    total: int
    all_count: int
    file_counts: dict[FileFilter, int]
    storage: StorageUsage
    files_enabled: bool
    next_cursor: str | None = None
