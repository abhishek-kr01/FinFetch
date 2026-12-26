"""Bounded server-generated evidence projections for research responses."""

import json
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finfetch.ai.research_context import ResearchContext


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    label: str = Field(max_length=200)
    details: str = Field(max_length=1000)


class Figure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(max_length=200)
    value: str = Field(pattern=r"^-?[0-9]+(?:\.[0-9]+)?$", max_length=80)
    unit: str = Field(max_length=32)
    scope: str = Field(max_length=300)
    refs: list[str] = Field(min_length=1, max_length=60)


class Presentation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["metric", "table", "chart", "sources"]
    title: str = Field(max_length=150)
    rows: list[Figure] = Field(default_factory=list, max_length=60)
    citations: list[Citation] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def validate_evidence(self) -> "Presentation":
        ids = {item.id for item in self.citations}
        if len(ids) != len(self.citations) or any(
            not set(row.refs) <= ids for row in self.rows
        ):
            raise ValueError("Unknown or duplicate evidence.")
        if self.kind == "chart" and (
            len(self.rows) < 2
            or len({row.unit for row in self.rows}) != 1
            or any(left.label >= right.label for left, right in pairwise(self.rows))
        ):
            raise ValueError("Incompatible chart observations.")
        if (
            len(json.dumps(self.model_dump(mode="json"), ensure_ascii=True).encode())
            > 28_000
        ):
            raise ValueError("Evidence exceeds response budget.")
        return self


class Suggestion(BaseModel):
    question: str = Field(max_length=200)
    context: ResearchContext | None = None
