"""Invented listed equities for local and integration testing."""

from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

from finfetch.market.contracts import CatalogListing, CatalogSnapshot, MarketCode


def dataset_id(market: MarketCode) -> UUID:
    return uuid5(NAMESPACE_URL, f"finfetch:synthetic:catalog:{market}")


def listing(
    issuer: str,
    domicile: MarketCode,
    mic: str,
    symbol: str,
    start: date,
    end: date | None = None,
) -> CatalogListing:
    issuer_ref = f"finfetch:synthetic:issuer:{domicile}:{issuer}"
    return CatalogListing(
        instrument_id=uuid5(NAMESPACE_URL, f"{issuer_ref}:{mic}"),
        issuer_id=uuid5(NAMESPACE_URL, issuer_ref),
        issuer_name=f"Synthetic {issuer}",
        issuer_domicile=domicile,
        exchange_mic=mic,
        currency="USD" if domicile == "US" else "INR",
        symbol=symbol,
        valid_from=start,
        valid_to=end,
    )


START = date(2020, 1, 1)
RENAME = date(2024, 7, 1)
LISTINGS: dict[MarketCode, tuple[CatalogListing, ...]] = {
    "US": (
        listing("Maple Grid", "US", "XNAS", "SYNTHOLD", START, RENAME),
        listing("Maple Grid", "US", "XNAS", "SYNTH", RENAME),
        listing("Birch Supply", "US", "XNYS", "SYNTH", START),
        listing("Cedar Works", "US", "XNAS", "SYNTHOLD", RENAME),
    ),
    "IN": (
        listing("Monsoon Textiles", "IN", "XNSE", "SYNTH&M", START),
        listing("Monsoon Textiles", "IN", "XBOM", "SYNTH&M", START),
        listing("River Systems", "IN", "XNSE", "SYNRIV", START),
        listing("Lotus Works", "IN", "XBOM", "SYNLOT", START),
    ),
}


class SyntheticCatalog:
    key: str = "finfetch-synthetic"

    async def list_instruments(
        self, market: MarketCode, exchange_mic: str | None
    ) -> CatalogSnapshot:
        return CatalogSnapshot(
            market=market,
            exchange_mic=exchange_mic,
            source_ref=f"finfetch:synthetic:catalog:v1:{market}",
            listings=tuple(
                row
                for row in LISTINGS[market]
                if exchange_mic is None or row.exchange_mic == exchange_mic
            ),
            data_mode="synthetic",
        )
