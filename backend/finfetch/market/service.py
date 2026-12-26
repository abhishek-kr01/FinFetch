import re
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.market.contracts import (
    CatalogProvider,
    CatalogScope,
    CatalogSnapshot,
    Operation,
    Right,
    SymbolMatch,
)
from finfetch.market.models import (
    Dataset,
    DatasetRight,
    Exchange,
    Instrument,
    Issuer,
    Market,
    Provider,
)
from finfetch.market.models import InstrumentSymbol as Symbol
from finfetch.settings import Settings


class CatalogUnavailable(Exception):
    """The requested catalog operation is unavailable in the approved scope."""


def local_catalog_enabled(settings: Settings) -> bool:
    return settings.app_env in ("local", "test") and urlsplit(
        settings.app_origin
    ).hostname in ("localhost", "127.0.0.1", "::1")


SEC_FEED = "sec_edgar"
SEC_CAPABILITY = "sec_fundamentals"
SEC_OPERATIONS = (Operation.FETCH, Operation.STORE, Operation.PRIVATE_DISPLAY)
NEWS_FEEDS = {"fed_press": "US", "rbi_press": "IN"}
NEWS_OPERATIONS = (
    Operation.FETCH,
    Operation.STORE,
    Operation.CACHE,
    Operation.PUBLIC_DISPLAY,
    Operation.PRIVATE_DISPLAY,
)
DISCLOSURE_FEEDS = {
    ("reports", "sec_reports"): "US",
    ("events", "fed_calendar"): "US",
    ("events", "rbi_calendar"): "IN",
}


def local_disclosures_enabled(settings: Settings) -> bool:
    return (
        settings.disclosures_pilot
        and local_catalog_enabled(settings)
        and settings.database.host in ("localhost", "127.0.0.1", "::1")
        and not settings.database.query
    )


def local_news_enabled(settings: Settings) -> bool:
    return (
        settings.news_pilot
        and local_catalog_enabled(settings)
        and settings.database.host in ("localhost", "127.0.0.1", "::1")
        and not settings.database.query
    )


def local_sec_enabled(settings: Settings) -> bool:
    return (
        settings.sec_fundamentals_pilot
        and local_catalog_enabled(settings)
        and settings.database.host in ("localhost", "127.0.0.1", "::1")
        and not settings.database.query
    )


async def require_catalog_right(
    db: AsyncSession,
    settings: Settings,
    scope: CatalogScope,
    operation: Operation,
    *,
    capability: str = "instruments",
    feed_scope: str = "synthetic",
    lock: bool = False,
    candidate_enablement: bool = False,
    candidate_provider_enablement: bool = False,
) -> Right:
    if feed_scope == "synthetic":
        enabled = local_catalog_enabled(settings) and operation in (
            Operation.FETCH,
            Operation.STORE,
            Operation.PRIVATE_DISPLAY,
            Operation.CACHE,
            Operation.DERIVE,
        )
        if operation in (Operation.AI_PROCESS, Operation.EXPORT):
            enabled = (
                settings.ai_fixtures
                and settings.research_fixtures
                and local_catalog_enabled(settings)
                and settings.database.host in ("localhost", "127.0.0.1", "::1")
                and not settings.database.query
            )
    elif capability == "news":
        enabled = (
            feed_scope in NEWS_FEEDS
            and NEWS_FEEDS[feed_scope] == scope.market
            and scope.exchange_mic is None
            and local_news_enabled(settings)
            and operation in NEWS_OPERATIONS
        )
    elif capability in ("reports", "events"):
        enabled = (
            DISCLOSURE_FEEDS.get((capability, feed_scope)) == scope.market
            and scope.exchange_mic is None
            and local_disclosures_enabled(settings)
            and operation in NEWS_OPERATIONS
        )
    else:
        enabled = (
            feed_scope == SEC_FEED
            and capability == SEC_CAPABILITY
            and scope.market == "US"
            and scope.exchange_mic is None
            and local_sec_enabled(settings)
            and operation in SEC_OPERATIONS
        )
    if not enabled:
        raise CatalogUnavailable

    clock = func.clock_timestamp()
    known_exchange = (
        select(Exchange.mic)
        .where(Exchange.mic == scope.exchange_mic, Exchange.market_code == scope.market)
        .exists()
    )
    statement = (
        select(
            DatasetRight.version,
            Dataset.provider_key,
            DatasetRight.retention_seconds,
            DatasetRight.attribution,
        )
        .join(Dataset, Dataset.id == DatasetRight.dataset_id)
        .join(Provider, Provider.key == Dataset.provider_key)
        .where(
            Dataset.id == scope.dataset_id,
            Dataset.market_code == scope.market,
            Dataset.capability == capability,
            Dataset.feed_scope == feed_scope,
            or_(literal(scope.exchange_mic is None), known_exchange),
            or_(Dataset.enabled.is_(True), literal(candidate_enablement)),
            or_(Provider.enabled.is_(True), literal(candidate_provider_enablement)),
            or_(
                Dataset.exchange_mic.is_(None),
                Dataset.exchange_mic == scope.exchange_mic,
            ),
            DatasetRight.version == Dataset.rights_version,
            DatasetRight.operation == operation.value,
            DatasetRight.decision == "allowed",
            DatasetRight.revoked_at.is_(None),
            DatasetRight.reviewed_at <= clock,
            DatasetRight.expires_at > clock,
        )
    )
    if lock:
        statement = statement.with_for_update(
            read=True, of=(DatasetRight, Dataset, Provider)
        )
    grant = (await db.execute(statement)).one_or_none()
    if grant is None:
        raise CatalogUnavailable
    return Right(*grant)


async def fetch_catalog(
    db: AsyncSession,
    settings: Settings,
    scope: CatalogScope,
    provider: CatalogProvider,
) -> tuple[CatalogSnapshot, Right]:
    right = await require_catalog_right(db, settings, scope, Operation.FETCH)
    if provider.key != right.provider_key:
        raise CatalogUnavailable

    snapshot = await provider.list_instruments(scope.market, scope.exchange_mic)
    await validate_catalog(db, scope, snapshot)
    return snapshot, right


async def validate_catalog(
    db: AsyncSession, scope: CatalogScope, snapshot: CatalogSnapshot
) -> None:
    venues = await db.execute(
        select(Exchange.mic, Market.currency)
        .join(Market, Market.code == Exchange.market_code)
        .where(Exchange.market_code == scope.market)
    )
    currencies = {mic: currency for mic, currency in venues}
    if (
        snapshot.data_mode != "synthetic"
        or snapshot.market != scope.market
        or snapshot.exchange_mic != scope.exchange_mic
        or not snapshot.source_ref.startswith("finfetch:synthetic:")
        or len(snapshot.source_ref) > 200
        or len(snapshot.listings) > 500
        or any(
            row.exchange_mic not in currencies
            or row.currency != currencies[row.exchange_mic]
            or not re.fullmatch(r"[A-Z0-9][A-Z0-9.&-]{0,31}", row.symbol)
            or not row.issuer_name.startswith("Synthetic ")
            or len(row.issuer_name) > 200
            or (row.valid_to is not None and row.valid_to <= row.valid_from)
            or (
                scope.exchange_mic is not None
                and row.exchange_mic != scope.exchange_mic
            )
            for row in snapshot.listings
        )
    ):
        raise CatalogUnavailable


async def resolve_symbol(
    db: AsyncSession,
    settings: Settings,
    scope: CatalogScope,
    query: str,
    as_of: date,
) -> tuple[SymbolMatch, ...]:
    display = await require_catalog_right(
        db, settings, scope, Operation.PRIVATE_DISPLAY
    )
    storage = await require_catalog_right(db, settings, scope, Operation.STORE)
    if storage.version != display.version or storage.retention_seconds is None:
        raise CatalogUnavailable

    symbol = query.strip().upper()
    if not query.isascii() or not re.fullmatch(r"[A-Z0-9][A-Z0-9.&-]{0,31}", symbol):
        return ()

    cutoff = datetime.now(UTC) - timedelta(seconds=storage.retention_seconds)
    statement = (
        select(
            Instrument.id,
            Issuer.id,
            Issuer.name,
            Symbol.symbol,
            Exchange.mic,
            Instrument.currency,
            Exchange.timezone,
            Exchange.calendar_id,
            Symbol.source_ref,
            Symbol.dataset_id,
            Symbol.rights_version,
        )
        .select_from(Symbol)
        .join(Instrument, Instrument.id == Symbol.instrument_id)
        .join(Issuer, Issuer.id == Instrument.issuer_id)
        .join(Exchange, Exchange.mic == Symbol.exchange_mic)
        .where(
            Symbol.dataset_id == scope.dataset_id,
            Symbol.rights_version == display.version,
            Symbol.recorded_at > cutoff,
            Symbol.mode == "synthetic",
            Exchange.market_code == scope.market,
            Symbol.symbol == symbol,
            Symbol.valid_from <= as_of,
            or_(Symbol.valid_to.is_(None), Symbol.valid_to > as_of),
        )
        .order_by(Exchange.mic)
    )
    if scope.exchange_mic is not None:
        statement = statement.where(Exchange.mic == scope.exchange_mic)
    return tuple(SymbolMatch(*row) for row in await db.execute(statement))
