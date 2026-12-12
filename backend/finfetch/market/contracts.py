from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

type MarketCode = Literal["US", "IN"]


class Operation(StrEnum):
    FETCH = "fetch"
    STORE = "store"
    CACHE = "cache"
    PUBLIC_DISPLAY = "public_display"
    PRIVATE_DISPLAY = "private_display"
    EXPORT = "export"
    DERIVE = "derive"
    AI_PROCESS = "ai_process"
    AI_TRANSFER = "ai_transfer"


@dataclass(frozen=True)
class CatalogScope:
    dataset_id: UUID
    market: MarketCode
    exchange_mic: str | None = None


@dataclass(frozen=True)
class Right:
    version: int
    provider_key: str
    retention_seconds: int | None
    attribution: str | None


@dataclass(frozen=True)
class CatalogListing:
    instrument_id: UUID
    issuer_id: UUID
    issuer_name: str
    issuer_domicile: str
    exchange_mic: str
    currency: str
    symbol: str
    valid_from: date
    valid_to: date | None = None


@dataclass(frozen=True)
class CatalogSnapshot:
    market: MarketCode
    exchange_mic: str | None
    source_ref: str
    listings: tuple[CatalogListing, ...]
    data_mode: Literal["synthetic", "real"]


class CatalogProvider(Protocol):
    key: str

    async def list_instruments(
        self, market: MarketCode, exchange_mic: str | None
    ) -> CatalogSnapshot: ...


@dataclass(frozen=True)
class SymbolMatch:
    instrument_id: UUID
    issuer_id: UUID
    issuer_name: str
    symbol: str
    exchange_mic: str
    currency: str
    timezone: str
    calendar_id: str
    source_ref: str
    dataset_id: UUID
    rights_version: int
    data_mode: Literal["synthetic"] = "synthetic"
