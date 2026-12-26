"""Probe two public EDGAR JSON endpoints without storing their contents."""

import argparse
import asyncio
import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

import httpx
from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from finfetch.market.provider_http import REQUEST_TIMEOUT, ProviderError, read_json
from finfetch.settings import BACKEND_ROOT

SEC_ORIGIN = "https://data.sec.gov"
type Accession = Annotated[str, Field(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")]


class SecProbeSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINFETCH_",
        env_file=BACKEND_ROOT / ".env.v2",
        extra="ignore",
        hide_input_in_errors=True,
    )

    sec_contact_email: SecretStr | None = None

    @field_validator("sec_contact_email", mode="before")
    @classmethod
    def validate_contact(cls, value: object) -> object:
        if value is None or value == "":
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if (
            not isinstance(raw, str)
            or len(raw) > 254
            or not re.fullmatch(
                r"[A-Za-z0-9_.+\-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", raw
            )
            or raw.rsplit("@", 1)[1].lower()
            in ("example.com", "example.org", "example.net")
            or raw.lower().endswith((".test", ".invalid", ".localhost"))
        ):
            raise ValueError("Supply an owner-controlled project email address.")
        return SecretStr(raw)


class RecentFilings(BaseModel):
    accessionNumber: list[Accession]
    filingDate: list[date]

    @model_validator(mode="after")
    def paired_fields(self) -> Self:
        if not self.accessionNumber or len(self.accessionNumber) != len(
            self.filingDate
        ):
            raise ValueError("Missing or mismatched filings")
        return self


class FilingIndex(BaseModel):
    recent: RecentFilings


class Submissions(BaseModel):
    cik: int
    filings: FilingIndex


class AssetFact(BaseModel):
    end: date
    val: Decimal
    accn: Accession


class AssetsConcept(BaseModel):
    cik: int
    taxonomy: Literal["us-gaap"]
    tag: Literal["Assets"]
    units: dict[str, list[AssetFact]]


class SecEdgarProbe:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def audit(self, cik: int) -> tuple[int, int]:
        if not 1 <= cik <= 9_999_999_999:
            raise ValueError("CIK is out of range.")
        try:
            submissions = Submissions.model_validate_json(
                await read_json(self.client, f"/submissions/CIK{cik:010d}.json")
            )
            if submissions.cik != cik:
                raise ProviderError("wrong_issuer")
            # One sequential request per second in this manually invoked probe.
            await asyncio.sleep(1)
            concept = AssetsConcept.model_validate_json(
                await read_json(
                    self.client,
                    f"/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/Assets.json",
                )
            )
        except ValidationError:
            raise ProviderError("invalid_response") from None
        if concept.cik != cik:
            raise ProviderError("wrong_issuer")
        assets = concept.units.get("USD")
        if not assets:
            raise ProviderError("missing_usd_facts")
        return len(submissions.filings.recent.accessionNumber), len(assets)


async def audit(cik: int, contact: SecretStr) -> tuple[int, int]:
    async with httpx.AsyncClient(
        base_url=SEC_ORIGIN,
        headers={
            "User-Agent": f"FinFetch {contact.get_secret_value()}",
            "Accept": "application/json",
        },
        timeout=REQUEST_TIMEOUT,
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
    ) as client:
        return await SecEdgarProbe(client).audit(cik)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cik", type=int, default=1045810)
    parser.add_argument(
        "--live", action="store_true", help="Send two bounded requests to the SEC."
    )
    args = parser.parse_args(argv)
    if not args.live:
        parser.error("--live is required for external requests")
    if not 1 <= args.cik <= 9_999_999_999:
        parser.error("CIK must be a positive number of at most 10 digits")
    try:
        contact = SecProbeSettings().sec_contact_email
    except ValidationError:
        contact = None
    if contact is None:
        print("Supply an authorized project email in FINFETCH_SEC_CONTACT_EMAIL.")
        return 1
    try:
        filings, facts = asyncio.run(audit(args.cik, contact))
    except ProviderError as exc:
        print(f"SEC probe stopped ({exc.code}).")
        return 1
    print(
        f"SEC payloads validated. Recent filing rows={filings}, USD Assets facts={facts}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
