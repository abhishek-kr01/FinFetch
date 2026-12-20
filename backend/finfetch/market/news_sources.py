"""Fixed, attributed first-party feeds and explicitly invented test headlines."""

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit
from uuid import NAMESPACE_URL, UUID, uuid5

from finfetch.market.contracts import CatalogScope, MarketCode
from finfetch.market.fixtures import LISTINGS, SyntheticCatalog
from finfetch.market.provider_http import ProviderError

CAPABILITY = "news"
KIND = "news-refresh"
MAX_BYTES = 512 * 1024
MAX_ITEMS = 100
SECTORS = ("Energy", "Industrials", "Consumer goods", "Technology")
logger = logging.getLogger("finfetch.market.news")


@dataclass(frozen=True)
class NewsSource:
    key: str
    market: MarketCode
    publisher: str
    origin: str
    path: str
    evidence: str
    capability: str = CAPABILITY
    feed_override: str | None = None
    provider_override: str | None = None
    job_kind: str = KIND
    refresh_minutes: int = 30
    freshness_hours: int = 2

    @property
    def scope(self) -> CatalogScope:
        return CatalogScope(
            uuid5(
                NAMESPACE_URL, f"finfetch:{self.capability}:{self.key}:{self.market}"
            ),
            self.market,
        )

    @property
    def synthetic(self) -> bool:
        return self.key == "synthetic"

    @property
    def provider(self) -> str:
        return (
            SyntheticCatalog.key
            if self.synthetic
            else (self.provider_override or self.key)
        )

    @property
    def feed_scope(self) -> str:
        return self.feed_override or self.key


FED = NewsSource(
    "fed_press",
    "US",
    "Federal Reserve Board",
    "https://www.federalreserve.gov",
    "/feeds/press_all.xml",
    "https://www.federalreserve.gov/disclaimer.htm",
)
RBI = NewsSource(
    "rbi_press",
    "IN",
    "Reserve Bank of India",
    "https://rbi.org.in",
    "/pressreleases_rss.xml",
    "https://www.rbi.org.in/Scripts/Disclaimer.aspx",
)
LIVE = (FED, RBI)


def fixture_source(market: MarketCode) -> NewsSource:
    return NewsSource(
        "synthetic",
        market,
        "FinFetch synthetic fixture",
        "",
        "",
        "finfetch:synthetic:news:v1",
    )


@dataclass(frozen=True)
class Headline:
    canonical_url: str
    source_id: str | None
    title: str
    published_date: date
    published_at: datetime | None
    category: str
    sector: str | None = None
    instruments: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class ParsedFeed:
    items: list[Headline]
    invalid_items: int


def canonical_link(value: str, source: NewsSource) -> str:
    try:
        url = urlsplit(value)
        hosts = (
            {"www.federalreserve.gov"}
            if source == FED
            else {"www.rbi.org.in", "rbi.org.in"}
        )
        if (
            url.scheme != "https"
            or url.hostname not in hosts
            or url.username is not None
            or url.password is not None
            or url.port is not None
            or not url.path.startswith("/")
            or url.path.startswith("//")
            or any(ord(ch) <= 32 or ch == "\\" for ch in value)
            or len(value) > 1000
        ):
            raise ValueError
        return urlunsplit(("https", url.hostname, url.path, url.query, ""))
    except ValueError:
        raise ProviderError("invalid_news_url") from None


def parse_feed(payload: bytes, source: NewsSource, now: datetime) -> ParsedFeed:
    if source not in LIVE or len(payload) > MAX_BYTES:
        raise ProviderError("invalid_news_feed")
    try:
        # Check decoded XML before parsing to reject UTF-16/entity-based bypasses.
        xml = payload.decode("utf-8-sig")
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.IGNORECASE):
            raise ValueError
        root = ET.fromstring(xml)
        if root.tag != "rss" or root.find("channel") is None:
            raise ValueError
        nodes = root.findall("./channel/item")
        stack = [(root, 1)]
        while stack:
            node, depth = stack.pop()
            if depth > 12:
                raise ValueError
            stack.extend((child, depth + 1) for child in node)
        if len(nodes) > MAX_ITEMS:
            raise ValueError
    except (ValueError, UnicodeError, ET.ParseError):
        raise ProviderError("invalid_news_feed") from None
    rows: list[Headline] = []
    seen: set[str] = set()
    ids: set[str] = set()
    invalid = 0
    for node in nodes:
        try:
            title = node.findtext("title", "").strip()
            link = canonical_link(node.findtext("link", "").strip(), source)
            guid = node.findtext("guid", "").strip() or None
            if (
                not title
                or len(title) > 500
                or any(ord(ch) < 32 for ch in title)
                or re.search(r"<[^>]*>", title)
            ):
                raise ValueError
            if guid is not None and (
                len(guid) > 500 or any(ord(ch) < 32 for ch in guid)
            ):
                raise ValueError
            timestamp = parsedate_to_datetime(node.findtext("pubDate", ""))
            day = timestamp.date()
            aware = timestamp.utcoffset() is not None
            if (
                (not aware and source != RBI)
                or (
                    not aware
                    and day
                    > now.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
                )
                or (aware and timestamp > now)
            ):
                raise ValueError
            if link in seen or (guid is not None and guid in ids):
                continue
            seen.add(link)
            if guid is not None:
                ids.add(guid)
            rows.append(
                Headline(
                    link,
                    guid,
                    title,
                    day,
                    timestamp.astimezone(UTC) if aware else None,
                    "Official announcements",
                )
            )
        except (ValueError, TypeError, OverflowError, ProviderError):
            # Invalid records never become user-visible; an entirely broken feed fails.
            invalid += 1
            continue
    if nodes and not rows:
        raise ProviderError("invalid_news_items")
    if invalid:
        logger.warning(
            "event=news_invalid_items source=%s count=%d", source.key, invalid
        )
    return ParsedFeed(rows, invalid)


def synthetic_headlines(market: MarketCode) -> list[Headline]:
    listings = LISTINGS[market]
    day = date(2024, 7, 5)
    result: list[Headline] = []
    for index, (name, sector, message) in enumerate(
        (
            ("Maple Grid", "Energy", "announces a fictional capacity expansion"),
            ("Birch Supply", "Industrials", "publishes a fictional operating update"),
            ("Cedar Works", "Technology", "announces a fictional research investment"),
        )
        if market == "US"
        else (
            (
                "Monsoon Textiles",
                "Consumer goods",
                "announces a fictional manufacturing update",
            ),
            ("River Systems", "Technology", "publishes a fictional operating update"),
            ("Lotus Works", "Industrials", "announces a fictional facility expansion"),
        )
    ):
        ids = tuple(
            dict.fromkeys(
                row.instrument_id
                for row in listings
                if row.issuer_name == f"Synthetic {name}"
            )
        )
        result.append(
            Headline(
                f"https://example.invalid/finfetch/{market.lower()}/{index}",
                str(index),
                f"Synthetic {name} {message}",
                day,
                datetime(2024, 7, 5, 16 - index, tzinfo=UTC) if index != 2 else None,
                "Company news",
                sector,
                ids,
            )
        )
    result.append(
        Headline(
            f"https://example.invalid/finfetch/{market.lower()}/macro",
            "macro",
            f"Synthetic {market} monetary policy update",
            day,
            datetime(2024, 7, 5, 12, tzinfo=UTC),
            "Macro",
        )
    )
    return result
