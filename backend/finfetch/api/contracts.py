from typing import Literal

from pydantic import BaseModel, Field


class Health(BaseModel):
    status: Literal["ok", "ready"]


class Markets(BaseModel):
    US: Literal[False] = False
    IN: Literal[False] = False


class Capabilities(BaseModel):
    data_mode: Literal["synthetic"] = "synthetic"
    markets: Markets = Field(default_factory=Markets)
    ai: Literal[False] = False
    native_grounding: Literal[False] = False
    private_document_ai: Literal[False] = False


class Problem(BaseModel):
    code: str
    message: str
    request_id: str
    field_errors: dict[str, str] | None = None
