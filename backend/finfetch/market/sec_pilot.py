"""Translate a fixed set of independently reconciled SEC US annual filings."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from json import loads
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ValidationError

from finfetch.market.contracts import CatalogScope
from finfetch.market.financial_contracts import (
    Amount,
    FactInput,
    FilingInput,
    Timestamp,
)
from finfetch.market.provider_http import ProviderError
from finfetch.market.sec_probe import Accession

PROVIDER = "sec-edgar"
SCOPE = CatalogScope(uuid5(NAMESPACE_URL, f"finfetch:{PROVIDER}:us:annual-pilot"), "US")
KIND = "sec_fundamentals_pilot"
REVIEW_HOLD = (
    "unreviewed_amendment",
    "unverified_filing",
    "unverified_concept",
    "unverified_value",
    "conflicting_revision",
)
EVIDENCE = "https://www.sec.gov/about/webmaster-frequently-asked-questions"
ATTRIBUTION = "SEC EDGAR · issuer-filed US GAAP"
FRESHNESS = timedelta(hours=24)


@dataclass(frozen=True)
class FieldCheck:
    concept: str
    tag: str
    usd_millions: int
    instant: bool = False


@dataclass(frozen=True)
class IssuerCheck:
    cik: int
    ticker: str
    name: str
    year: int
    starts: date
    ends: date
    accession: str
    document: str
    fields: tuple[FieldCheck, ...]

    @property
    def issuer_id(self) -> UUID:
        return uuid5(
            NAMESPACE_URL, f"https://data.sec.gov/submissions/CIK{self.cik:010d}.json"
        )

    @property
    def source(self) -> str:
        accession = self.accession.replace("-", "")
        return f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{accession}/{self.document}"


def assets(value: int) -> FieldCheck:
    return FieldCheck("assets", "Assets", value, instant=True)


REVENUE_TAG = "RevenueFromContractWithCustomerExcludingAssessedTax"
CASH_TAG = "NetCashProvidedByUsedInOperatingActivities"
ISSUERS = {
    issuer.cik: issuer
    for issuer in (
        IssuerCheck(
            1045810,
            "NVDA",
            "NVIDIA Corporation",
            2026,
            date(2025, 1, 27),
            date(2026, 1, 25),
            "0001045810-26-000021",
            "nvda-20260125.htm",
            (
                assets(206803),
                FieldCheck("revenue", "Revenues", 215938),
                FieldCheck("net_income", "NetIncomeLoss", 120067),
                FieldCheck("operating_cash_flow", CASH_TAG, 102718),
            ),
        ),
        IssuerCheck(
            789019,
            "MSFT",
            "Microsoft Corporation",
            2026,
            date(2025, 7, 1),
            date(2026, 6, 30),
            "0001193125-26-323660",
            "msft-20260630.htm",
            (assets(758376), FieldCheck("revenue", REVENUE_TAG, 331839)),
        ),
        IssuerCheck(
            320193,
            "AAPL",
            "Apple Inc.",
            2026,
            date(2025, 9, 28),
            date(2026, 9, 26),
            "0000320193-26-000026",
            "aapl-20260926.htm",
            (assets(404548), FieldCheck("revenue", REVENUE_TAG, 478834)),
        ),
        IssuerCheck(
            80424,
            "PG",
            "The Procter & Gamble Company",
            2026,
            date(2025, 7, 1),
            date(2026, 6, 30),
            "0000080424-26-000103",
            "pg-20260630.htm",
            (assets(126521), FieldCheck("operating_cash_flow", CASH_TAG, 19556)),
        ),
        IssuerCheck(
            18230,
            "CAT",
            "Caterpillar Inc.",
            2025,
            date(2025, 1, 1),
            date(2025, 12, 31),
            "0000018230-26-000008",
            "cat-20251231.htm",
            (assets(98585),),
        ),
    )
}


class Recent(BaseModel):
    accessionNumber: list[Accession]
    filingDate: list[str]
    reportDate: list[str]
    acceptanceDateTime: list[str]
    form: list[str]
    primaryDocument: list[str]


class FilingIndex(BaseModel):
    recent: Recent


class Submissions(BaseModel):
    cik: int
    filings: FilingIndex


class ConceptFact(BaseModel):
    start: date | None = None
    end: date
    accn: Accession
    form: str
    filed: date
    val: Amount


class Concept(BaseModel):
    cik: int
    taxonomy: Literal["us-gaap"]
    tag: str
    units: dict[str, list[ConceptFact]]


type Fetch = Callable[[str], Awaitable[bytes]]


class SecFiling(FilingInput):
    sec_filing_date: date
    sec_accepted_at: Timestamp


async def observations(
    issuer: IssuerCheck, fetch: Fetch
) -> tuple[SecFiling, list[FactInput]]:
    try:
        data = Submissions.model_validate_json(
            await fetch(f"/submissions/CIK{issuer.cik:010d}.json")
        )
        recent = data.filings.recent
        entries = list(
            zip(
                recent.accessionNumber,
                recent.form,
                recent.reportDate,
                recent.filingDate,
                recent.acceptanceDateTime,
                recent.primaryDocument,
                strict=True,
            )
        )
        exact = [row for row in entries if row[0] == issuer.accession]
        if data.cik != issuer.cik or len(exact) != 1:
            raise ProviderError("unverified_filing")
        _, form, period, filed, accepted, document = exact[0]
        filing_date = date.fromisoformat(filed)
        accepted_at = datetime.fromisoformat(accepted)
        if (
            form != "10-K"
            or period != issuer.ends.isoformat()
            or document != issuer.document
            or filing_date <= issuer.ends
            or accepted_at.utcoffset() is None
            or abs((accepted_at.date() - filing_date).days) > 1
        ):
            raise ProviderError("unverified_filing")
        if any(
            row[0] != issuer.accession
            and row[3] >= filed
            and (
                (row[1] in ("10-K", "10-K/A") and row[2] == period)
                or (row[1] == "10-K/A" and not row[2])
            )
            for row in entries
        ):
            raise ProviderError("unreviewed_amendment")
        # The submission index offers acceptance and filing dates, without exact dissemination.
        # 05:00 UTC following the filing date is at or after midnight US Eastern year-round.
        publication_bound = max(
            accepted_at, datetime.combine(filing_date + timedelta(days=1), time(5), UTC)
        )
        filing = SecFiling(
            issuer_id=issuer.issuer_id,
            accession=issuer.accession,
            form=form,
            period_end=issuer.ends,
            source_ref=issuer.source,
            published_at=publication_bound,
            sec_filing_date=filing_date,
            sec_accepted_at=accepted_at,
        )
        facts = []
        for field in issuer.fields:
            payload = await fetch(
                f"/api/xbrl/companyconcept/CIK{issuer.cik:010d}/us-gaap/{field.tag}.json"
            )
            concept = Concept.model_validate(loads(payload, parse_float=Decimal))
            start = None if field.instant else issuer.starts
            if concept.cik != issuer.cik or concept.tag != field.tag:
                raise ProviderError("unverified_concept")
            matched = {
                fact.val
                for fact in concept.units.get("USD", [])
                if fact.accn == issuer.accession
                and fact.form == form
                and fact.filed == filing_date
                and fact.start == start
                and fact.end == issuer.ends
            }
            if matched != {field.usd_millions * 1_000_000}:
                raise ProviderError("unverified_value")
            facts.append(
                FactInput(
                    issuer_id=issuer.issuer_id,
                    filing_accession=issuer.accession,
                    concept=field.concept,
                    period="instant" if field.instant else "annual",
                    period_start=start,
                    period_end=issuer.ends,
                    fiscal_year=issuer.year,
                    basis="us_gaap",
                    unit="currency",
                    currency="USD",
                    value=matched.pop(),
                    source_ref=issuer.source,
                    published_at=publication_bound,
                )
            )
    except (ValidationError, ValueError, OverflowError):
        raise ProviderError("invalid_response") from None
    return filing, facts
