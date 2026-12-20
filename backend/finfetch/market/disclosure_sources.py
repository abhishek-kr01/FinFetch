"""Bounded first-party filing and calendar metadata, without document processing."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from html.parser import HTMLParser
from uuid import UUID

from pydantic import ValidationError

from finfetch.market.contracts import MarketCode
from finfetch.market.financial_fixtures import financial_fixture
from finfetch.market.fixtures import LISTINGS
from finfetch.market.news_sources import NewsSource
from finfetch.market.provider_http import ProviderError
from finfetch.market.sec_pilot import EVIDENCE, ISSUERS, PROVIDER, Submissions
from finfetch.market.sec_probe import SEC_ORIGIN

ZONE = {"US": "America/New_York", "IN": "Asia/Kolkata"}
REPORTS = {
    cik: NewsSource(
        f"sec-{cik}",
        "US",
        "SEC EDGAR",
        SEC_ORIGIN,
        f"/submissions/CIK{cik:010d}.json",
        EVIDENCE,
        "reports",
        "sec_reports",
        PROVIDER,
        "report-refresh",
        1440,
        48,
    )
    for cik in ISSUERS
}
FED = NewsSource(
    "fed_calendar",
    "US",
    "Federal Reserve Board",
    "https://www.federalreserve.gov",
    "/monetarypolicy/fomccalendars.htm",
    "https://www.federalreserve.gov/disclaimer.htm",
    "events",
    "fed_calendar",
    "fed_press",
    "event-refresh",
    1440,
    48,
)
RBI = NewsSource(
    "rbi_calendar",
    "IN",
    "Reserve Bank of India",
    "https://www.rbi.org.in",
    "/scripts/FS_PressRelease.aspx?prid=62422",
    "https://www.rbi.org.in/Scripts/Disclaimer.aspx",
    "events",
    "rbi_calendar",
    "rbi_press",
    "event-refresh",
    1440,
    48,
)
EVENTS = {"US": FED, "IN": RBI}
REPORT_KINDS = ("annual", "quarterly", "presentation", "other")
EVENT_KINDS = ("earnings", "dividend", "corporate_action", "economic", "market_holiday")


def fixture_source(market: MarketCode, capability: str) -> NewsSource:
    return NewsSource(
        "synthetic",
        market,
        "FinFetch synthetic fixture",
        "",
        "",
        f"finfetch:synthetic:{capability}:v1",
        capability,
        job_kind="report-refresh" if capability == "reports" else "event-refresh",
        freshness_hours=48,
    )


@dataclass(frozen=True)
class ReportRecord:
    source_id: str
    issuer_id: UUID
    title: str
    form: str
    kind: str
    period_end: date | None
    filing_date: date
    accepted_at: datetime | None
    original_url: str | None
    amended: bool


@dataclass(frozen=True)
class EventRecord:
    source_id: str
    title: str
    kind: str
    status: str
    starts_on: date
    ends_on: date
    zone: str
    original_url: str | None = None
    publication_date: date | None = None
    issuer_id: UUID | None = None
    instrument_id: UUID | None = None
    starts_at: datetime | None = None


def parse_reports(raw: bytes, cik: int, now: datetime) -> list[ReportRecord]:
    issuer = ISSUERS[cik]
    try:
        data = Submissions.model_validate_json(raw)
        recent = data.filings.recent
        if data.cik != cik:
            raise ValueError
        rows: dict[str, ReportRecord] = {}
        for accession, form, period, filed, accepted, document in zip(
            recent.accessionNumber,
            recent.form,
            recent.reportDate,
            recent.filingDate,
            recent.acceptanceDateTime,
            recent.primaryDocument,
            strict=True,
        ):
            if form not in ("10-K", "10-Q", "10-K/A", "10-Q/A"):
                continue
            end, filed_on = date.fromisoformat(period), date.fromisoformat(filed)
            stamp = datetime.fromisoformat(accepted) if accepted else None
            if (
                end > filed_on
                or filed_on > now.date()
                or (
                    stamp is not None
                    and (
                        stamp.utcoffset() is None
                        or stamp > now
                        or abs((stamp.date() - filed_on).days) > 1
                    )
                )
                or not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}\.htm[l]?", document, re.I
                )
            ):
                raise ValueError
            kind = "annual" if form.startswith("10-K") else "quarterly"
            row = ReportRecord(
                accession,
                issuer.issuer_id,
                f"{issuer.name} — {form}",
                form,
                kind,
                end,
                filed_on,
                stamp,
                f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}",
                form.endswith("/A"),
            )
            if accession in rows and rows[accession] != row:
                raise ValueError
            rows[accession] = row
        if not rows:
            raise ValueError
        return sorted(
            rows.values(),
            key=lambda row: (row.filing_date, row.source_id),
            reverse=True,
        )[:12]
    except (ValueError, ValidationError, OverflowError) as exc:
        raise ProviderError("unverified_report_metadata") from exc


class PageText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def parse_calendar(raw: bytes, source: NewsSource) -> list[EventRecord]:
    # The small reviewed schedule is deliberately held for requalification if the
    # official text changes. It does not infer dates from unrelated page text.
    parser = PageText()
    parser.feed(raw.decode("utf-8", errors="replace"))
    body = " ".join(" ".join(parser.parts).split())
    if source == FED and re.search(r"2027 FOMC Meetings January 26[-\u2013]27", body):
        return [
            EventRecord(
                "fomc-2027-01",
                "FOMC meeting",
                "economic",
                "tentative",
                date(2027, 1, 26),
                date(2027, 1, 27),
                ZONE["US"],
                source.origin + source.path,
            )
        ]
    if (
        source == RBI
        and "February 3, 4 and 5, 2027" in body
        and "2025-2026/2306" in body
    ):
        return [
            EventRecord(
                "mpc-2026-27-06",
                "Monetary Policy Committee meeting",
                "economic",
                "confirmed",
                date(2027, 2, 3),
                date(2027, 2, 5),
                ZONE["IN"],
                source.origin + source.path,
                date(2026, 3, 23),
            )
        ]
    raise ProviderError("calendar_requires_review")


def fixture_reports(market: MarketCode) -> list[ReportRecord]:
    return [
        ReportRecord(
            row.accession,
            row.issuer_id,
            "Synthetic " + row.form.replace("-", " ") + " filing",
            row.form,
            "quarterly" if "quarter" in row.form else "annual",
            row.period_end,
            row.published_at.date(),
            None,
            None,
            row.amended_accession is not None,
        )
        for row in financial_fixture(market).filings
    ]


def fixture_events(market: MarketCode, today: date) -> list[EventRecord]:
    listing = LISTINGS[market][1]
    start = today + timedelta(days=3)
    # Invented examples use date precision unless an exact fixture timestamp exists.
    return [
        EventRecord(
            "demo-earnings",
            "Synthetic earnings announcement",
            "earnings",
            "tentative",
            start,
            start,
            ZONE[market],
            issuer_id=listing.issuer_id,
            instrument_id=listing.instrument_id,
            starts_at=datetime.combine(
                start, time(18 if market == "US" else 10), tzinfo=UTC
            ),
        ),
        EventRecord(
            "demo-dividend",
            "Synthetic dividend date",
            "dividend",
            "changed",
            today + timedelta(days=7),
            today + timedelta(days=7),
            ZONE[market],
            issuer_id=listing.issuer_id,
        ),
        EventRecord(
            "demo-economic",
            "Synthetic policy meeting",
            "economic",
            "confirmed",
            today + timedelta(days=9),
            today + timedelta(days=10),
            ZONE[market],
        ),
        EventRecord(
            "demo-cancelled",
            "Synthetic cancelled corporate event",
            "corporate_action",
            "cancelled",
            today + timedelta(days=12),
            today + timedelta(days=12),
            ZONE[market],
            issuer_id=listing.issuer_id,
        ),
    ]
