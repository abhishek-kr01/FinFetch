from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Format = Literal["pdf", "csv", "xlsx", "png", "jpg", "txt", "docx"]
MAX_FILE = 3 * 1024 * 1024
MAX_FILES = 3
MAX_PAGES = 20
ACCOUNT_BYTES = 100 * 1024 * 1024
GLOBAL_BYTES = 256 * 1024 * 1024
ACCOUNT_FILES = 100
GLOBAL_FILES = 1000
FileScope = Literal["chat", "library"]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: UUID
    page_from: int | None = Field(default=None, ge=1, le=100, strict=True)
    page_to: int | None = Field(default=None, ge=1, le=100, strict=True)
    sheet: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None
    cell_range: (
        Annotated[
            str,
            StringConstraints(
                pattern=r"^[A-Z]{1,2}[1-9][0-9]{0,3}:[A-Z]{1,2}[1-9][0-9]{0,3}$"
            ),
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def scope(self) -> "Selection":
        if (
            (self.page_from is None) != (self.page_to is None)
            or (self.sheet is None) != (self.cell_range is None)
            or (self.page_from is not None and self.sheet is not None)
            or (
                self.page_from is not None
                and self.page_to is not None
                and not 1 <= self.page_to - self.page_from + 1 <= MAX_PAGES
            )
        ):
            raise ValueError("Choose one valid page or sheet scope.")
        return self


class Sheet(BaseModel):
    name: str
    rows: int
    columns: int


class Details(BaseModel):
    pages: int | None = None
    sheets: list[Sheet] | None = None
    width: int | None = None
    height: int | None = None
    lines: int | None = None


class FileView(BaseModel):
    id: UUID
    filename: str | None = None
    label: str | None = None
    format: Format | None = None
    size_bytes: int | None = None
    details: Details | None = None
    expires_at: datetime | None = None
    scope: FileScope | None = None
    created_at: datetime | None = None
    saved_at: datetime | None = None
    updated_at: datetime | None = None
    original_available: bool | None = None
    state: Literal["ready", "unavailable"]
    selection: Selection | None = None


class Limits(BaseModel):
    max_file_bytes: int = MAX_FILE
    max_files: int = MAX_FILES
    max_total_bytes: int = MAX_FILE * MAX_FILES
    account_bytes: int = ACCOUNT_BYTES
    max_pdf_pages: int = MAX_PAGES
    max_selection_cells: int = 400
    account_files: int = ACCOUNT_FILES


class StorageUsage(BaseModel):
    used_bytes: int = 0
    used_files: int = 0
    account_bytes: int = ACCOUNT_BYTES
    account_files: int = ACCOUNT_FILES


class FileCollection(BaseModel):
    items: list[FileView]
    usage: StorageUsage
    enabled: bool


class FileLabel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    title: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=120,
            pattern=r"^[^\x00-\x1f\x7f]+$",
        ),
    ]


class FilePreview(BaseModel):
    summary: str
    text: str | None = None
    image: str | None = None
    image_mime: Literal["image/png", "image/jpeg"] | None = None


class FileImpact(BaseModel):
    conversations: int
    saved_responses: int
