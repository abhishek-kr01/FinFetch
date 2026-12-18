from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from json import dumps
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import Date, Table, func, or_, select, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.market import financial_tables as tables
from finfetch.market.contracts import CatalogScope, Operation
from finfetch.market.financial_contracts import (
    CandleInput,
    FactInput,
    FinancialBatch,
    Observation,
    QuoteInput,
)
from finfetch.market.financial_fixtures import LAST_CLOSE
from finfetch.market.ingestion import database_time
from finfetch.market.models import Dataset, Exchange, Instrument, InstrumentSymbol
from finfetch.market.service import CatalogUnavailable, require_catalog_right
from finfetch.settings import Settings

CAPABILITY = "financial_observations"


class InvalidFinancialData(ValueError):
    """Invalid, conflicting or incomplete normalized source data."""


def digest(fields: dict[str, Any]) -> str:
    def encode(value: object) -> str:
        if isinstance(value, Decimal):
            with localcontext() as context:
                context.prec = 32
                return format(value.normalize() if value else Decimal(0), "f")
        if isinstance(value, (date, UUID)):
            return str(value)
        raise TypeError("Unsupported financial field")

    return sha256(
        dumps(fields, sort_keys=True, separators=(",", ":"), default=encode).encode()
    ).hexdigest()


def values(row: Observation, *, exclude: set[str] | None = None) -> dict[str, Any]:
    return row.model_dump(exclude=exclude)


def fact_key(fact: FactInput) -> str:
    return digest(
        fact.model_dump(
            include={
                "concept",
                "period",
                "period_start",
                "period_end",
                "fiscal_year",
                "fiscal_quarter",
                "basis",
                "dimensions",
                "unit",
                "currency",
            }
        )
    )


async def store_revision(
    db: AsyncSession,
    table: Table,
    key: tuple[str, ...],
    fields: dict[str, Any],
    scope: CatalogScope,
    rights_version: int,
    retrieved_at: datetime,
    *,
    revalidate: bool = False,
    feed_scope: str = "synthetic",
) -> None:
    identity = {column: fields[column] for column in key}
    fingerprint = digest(fields)
    existing = (
        await db.execute(
            select(table.c.id, table.c.fingerprint, table.c.rights_version).filter_by(
                dataset_id=scope.dataset_id, **identity
            )
        )
    ).one_or_none()
    if existing is not None:
        if (
            existing.fingerprint != fingerprint
            or existing.rights_version != rights_version
        ):
            raise InvalidFinancialData("Revision conflicts with a stored observation.")
        if revalidate:
            await db.execute(
                update(table)
                .where(table.c.id == existing.id)
                .values(revalidated_at=retrieved_at)
            )
        return
    await db.execute(
        insert(table).values(
            **fields,
            id=uuid4(),
            dataset_id=scope.dataset_id,
            rights_version=rights_version,
            feed_scope=feed_scope,
            retrieved_at=retrieved_at,
            fingerprint=fingerprint,
        )
    )


async def store_financial_batch(
    db: AsyncSession,
    settings: Settings,
    scope: CatalogScope,
    batch: FinancialBatch,
    *,
    revalidate: bool = False,
) -> None:
    # This internal path accepts only explicit synthetic observations from a reviewed dataset.
    batch = FinancialBatch.model_validate(batch)
    if any(
        not row.source_ref.startswith("finfetch:synthetic:")
        for row in (*batch.filings, *batch.facts)
    ):
        raise InvalidFinancialData("Synthetic facts require synthetic provenance.")
    if batch.market != scope.market:
        raise InvalidFinancialData("Market mismatch.")
    async with db.begin_nested():
        # Keep the authorization and deduplication checks consistent with concurrent writes.
        await db.scalar(
            select(Dataset.id).where(Dataset.id == scope.dataset_id).with_for_update()
        )
        grant = await require_catalog_right(
            db, settings, scope, Operation.STORE, capability=CAPABILITY, lock=True
        )
        if batch.metrics:
            await require_catalog_right(
                db, settings, scope, Operation.DERIVE, capability=CAPABILITY, lock=True
            )
        now = await database_time(db)
        exchange_rows = await db.execute(
            select(Exchange.mic, Exchange.timezone).where(
                Exchange.market_code == scope.market
            )
        )
        venues = {mic: zone for mic, zone in exchange_rows}
        if scope.exchange_mic is not None:
            venues = {scope.exchange_mic: venues[scope.exchange_mic]}

        for session in batch.sessions:
            zone = venues.get(session.exchange_mic)
            if zone is None:
                raise InvalidFinancialData("Unknown exchange session.")
            if session.opens_at is not None and session.closes_at is not None:
                local_dates = (
                    await db.execute(
                        select(
                            sql_cast(func.timezone(zone, session.opens_at), Date),
                            sql_cast(func.timezone(zone, session.closes_at), Date),
                        )
                    )
                ).one()
                if (
                    local_dates[0] != session.trading_date
                    or local_dates[1] != session.trading_date
                ):
                    raise InvalidFinancialData(
                        "Session date does not match its exchange timezone."
                    )
            entry = session.model_dump()
            existing = (
                await db.execute(
                    select(
                        tables.sessions.c.opens_at, tables.sessions.c.closes_at
                    ).filter_by(
                        exchange_mic=session.exchange_mic,
                        trading_date=session.trading_date,
                    )
                )
            ).one_or_none()
            if existing is None:
                await db.execute(
                    insert(tables.sessions)
                    .values(**entry, source_ref="finfetch:synthetic:calendar:v1")
                    .on_conflict_do_nothing()
                )
                existing = (
                    await db.execute(
                        select(
                            tables.sessions.c.opens_at, tables.sessions.c.closes_at
                        ).filter_by(
                            exchange_mic=session.exchange_mic,
                            trading_date=session.trading_date,
                        )
                    )
                ).one()
            if (existing.opens_at, existing.closes_at) != (
                session.opens_at,
                session.closes_at,
            ):
                raise InvalidFinancialData("Conflicting trading session.")

        listings = {
            item.id: item
            for item in await db.scalars(
                select(Instrument).where(
                    Instrument.mode == "synthetic",
                    Instrument.exchange_mic.in_(venues),
                )
            )
        }
        issuer_ids = {item.issuer_id for item in listings.values()}

        async def save(
            table: Table, key: tuple[str, ...], row: Observation, entry: dict[str, Any]
        ) -> None:
            if row.published_at > now:
                raise InvalidFinancialData("Future source timestamp.")
            await store_revision(
                db, table, key, entry, scope, grant.version, now, revalidate=revalidate
            )

        prices: tuple[QuoteInput | CandleInput, ...] = (*batch.quotes, *batch.candles)
        for price in prices:
            instrument = listings.get(price.instrument_id)
            if instrument is None or price.currency != instrument.currency:
                raise InvalidFinancialData("Price identity or currency mismatch.")
            trading = (
                await db.execute(
                    select(
                        tables.sessions.c.opens_at, tables.sessions.c.closes_at
                    ).filter_by(
                        exchange_mic=instrument.exchange_mic,
                        trading_date=price.trading_date,
                    )
                )
            ).one_or_none()
            if trading is None or trading.opens_at is None or trading.closes_at is None:
                raise InvalidFinancialData("An open exchange session is required.")
            if not await db.scalar(
                select(InstrumentSymbol.instrument_id).where(
                    InstrumentSymbol.instrument_id == instrument.id,
                    InstrumentSymbol.valid_from <= price.trading_date,
                    or_(
                        InstrumentSymbol.valid_to.is_(None),
                        InstrumentSymbol.valid_to > price.trading_date,
                    ),
                )
            ):
                raise InvalidFinancialData("Listing is inactive on the trading date.")
            if isinstance(price, QuoteInput):
                quote = price
                if (
                    not trading.opens_at
                    <= quote.as_of
                    <= min(trading.closes_at, quote.published_at)
                ):
                    raise InvalidFinancialData(
                        "Quote falls outside its session or publication time."
                    )
                await save(
                    tables.quotes,
                    ("instrument_id", "as_of", "revision"),
                    quote,
                    values(quote),
                )
            else:
                bar = price
                if (
                    bar.adjustment == "split_adjusted"
                    and bar.published_at < LAST_CLOSE[scope.market]
                ):
                    raise InvalidFinancialData(
                        "Adjusted fixture publication predates the verified split snapshot."
                    )
                if (bar.starts_at, bar.ends_at) != (
                    trading.opens_at,
                    trading.closes_at,
                ) or bar.ends_at > bar.published_at:
                    raise InvalidFinancialData(
                        "Daily candle must match its complete session."
                    )
                await save(
                    tables.candles,
                    (
                        "instrument_id",
                        "interval",
                        "trading_date",
                        "adjustment",
                        "revision",
                    ),
                    bar,
                    {**values(bar), "interval": "1d"},
                )

        for filing in sorted(batch.filings, key=lambda item: item.published_at):
            if (
                filing.issuer_id not in issuer_ids
                or filing.period_end > filing.published_at.date()
            ):
                raise InvalidFinancialData("Invalid issuer or filing period.")
            amended = None
            if filing.amended_accession:
                amended = await db.scalar(
                    select(tables.filings.c.id)
                    .filter_by(
                        issuer_id=filing.issuer_id,
                        dataset_id=scope.dataset_id,
                        accession=filing.amended_accession,
                        period_end=filing.period_end,
                    )
                    .where(tables.filings.c.published_at < filing.published_at)
                    .order_by(tables.filings.c.revision.desc())
                    .limit(1)
                )
                if amended is None or filing.amended_accession == filing.accession:
                    raise InvalidFinancialData(
                        "Amended filing lacks an earlier original."
                    )
            await save(
                tables.filings,
                ("accession", "revision"),
                filing,
                {
                    **values(filing, exclude={"amended_accession"}),
                    "amended_filing_id": amended,
                },
            )

        for fact in batch.facts:
            linked = (
                await db.execute(
                    select(
                        tables.filings.c.id,
                        tables.filings.c.published_at,
                        tables.filings.c.period_end,
                    ).filter_by(
                        issuer_id=fact.issuer_id,
                        dataset_id=scope.dataset_id,
                        accession=fact.filing_accession,
                        revision=fact.filing_revision,
                        rights_version=grant.version,
                    )
                )
            ).one_or_none()
            if (
                fact.issuer_id not in issuer_ids
                or linked is None
                or fact.period_end > linked.period_end
                or fact.published_at != linked.published_at
            ):
                raise InvalidFinancialData("Fact lacks its matching source filing.")
            await save(
                tables.facts,
                ("filing_id", "fact_key", "revision"),
                fact,
                {
                    **values(fact, exclude={"filing_accession", "filing_revision"}),
                    "filing_id": linked.id,
                    "fact_key": fact_key(fact),
                },
            )

        for action in batch.actions:
            listing = listings.get(action.instrument_id)
            if listing is None or (
                action.currency is not None and action.currency != listing.currency
            ):
                raise InvalidFinancialData("Action identity or currency mismatch.")
            await save(tables.actions, ("event_id", "revision"), action, values(action))

        for metric in batch.metrics:
            if (
                metric.issuer_id not in issuer_ids
                or metric.period_end > metric.published_at.date()
            ):
                raise InvalidFinancialData("Invalid metric identity or period.")
            candidates = list(
                await db.scalars(
                    select(tables.facts.c.id)
                    .filter_by(
                        issuer_id=metric.issuer_id,
                        dataset_id=scope.dataset_id,
                        concept=metric.input_concept,
                        period_end=metric.period_end,
                        rights_version=grant.version,
                    )
                    .where(
                        tables.facts.c.published_at <= metric.published_at,
                        tables.facts.c.dimensions == {},
                        func.coalesce(
                            tables.facts.c.revalidated_at, tables.facts.c.retrieved_at
                        )
                        > now - timedelta(seconds=grant.retention_seconds or 0),
                        tables.facts.c.filing_id.in_(
                            select(tables.filings.c.id).filter_by(
                                dataset_id=scope.dataset_id,
                                accession=metric.input_accession,
                                revision=1,
                            )
                        ),
                    )
                    .order_by(
                        tables.facts.c.published_at.desc(),
                        tables.facts.c.revision.desc(),
                        tables.facts.c.fact_key,
                    )
                    .limit(2)
                )
            )
            if metric.value is not None and len(candidates) != 1:
                raise InvalidFinancialData("Metric lacks permissible input lineage.")
            await save(
                tables.metrics,
                (
                    "issuer_id",
                    "code",
                    "period_end",
                    "formula_version",
                    "published_at",
                    "revision",
                ),
                metric,
                {
                    **values(metric, exclude={"input_concept", "input_accession"}),
                    "input_fact_id": candidates[0]
                    if metric.value is not None
                    else None,
                },
            )


type Freshness = Literal["eod", "stale", "unavailable"]


async def candle_freshness(
    db: AsyncSession,
    settings: Settings,
    scope: CatalogScope,
    instrument_id: UUID,
    adjustment: str,
    *,
    now: datetime,
) -> tuple[Freshness, str]:
    try:
        display = await require_catalog_right(
            db, settings, scope, Operation.PRIVATE_DISPLAY, capability=CAPABILITY
        )
        storage = await require_catalog_right(
            db, settings, scope, Operation.STORE, capability=CAPABILITY
        )
    except CatalogUnavailable:
        return "unavailable", "rights_unavailable"
    if (
        display.version != storage.version
        or storage.retention_seconds is None
        or now.utcoffset() is None
    ):
        return "unavailable", "invalid_context"

    instrument = await db.get(Instrument, instrument_id)
    exchange = await db.get(Exchange, instrument.exchange_mic) if instrument else None
    if (
        instrument is None
        or instrument.mode != "synthetic"
        or exchange is None
        or exchange.market_code != scope.market
        or (scope.exchange_mic is not None and exchange.mic != scope.exchange_mic)
    ):
        return "unavailable", "instrument_unavailable"
    today = await db.scalar(
        select(sql_cast(func.timezone(exchange.timezone, now), Date))
    )
    expected = await db.scalar(
        select(func.max(tables.sessions.c.trading_date))
        .filter_by(exchange_mic=exchange.mic)
        .where(tables.sessions.c.closes_at <= now)
    )
    if expected is None:
        return "unavailable", "no_completed_session"
    covered = await db.scalar(
        select(func.count())
        .select_from(tables.sessions)
        .filter_by(exchange_mic=exchange.mic)
        .where(tables.sessions.c.trading_date.between(expected, today))
    )
    if covered != (today - expected).days + 1:
        return "unavailable", "calendar_unknown"
    latest = await db.scalar(
        select(func.max(tables.candles.c.trading_date))
        .filter_by(
            dataset_id=scope.dataset_id,
            instrument_id=instrument_id,
            adjustment=adjustment,
            rights_version=storage.version,
        )
        .where(
            tables.candles.c.published_at <= now,
            or_(
                tables.candles.c.adjustment != "split_adjusted",
                tables.candles.c.published_at >= LAST_CLOSE[scope.market],
            ),
            func.coalesce(
                tables.candles.c.revalidated_at, tables.candles.c.retrieved_at
            )
            > now - timedelta(seconds=storage.retention_seconds),
            func.coalesce(
                tables.candles.c.revalidated_at, tables.candles.c.retrieved_at
            )
            <= now,
        )
    )
    if latest is None:
        return "unavailable", "no_permitted_observation"
    if latest < expected:
        return "stale", "missing_latest_session"
    return "eod", "latest_completed_session"
