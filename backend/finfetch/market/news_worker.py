"""Refresh authorized news via existing durable leases and provider budgets."""

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import cast

import httpx
from sqlalchemy import delete, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database, Job
from finfetch.market.budget import RequestLimits, reserve_request
from finfetch.market.contracts import MarketCode, Operation, Right
from finfetch.market.ingestion import (
    LEASE_DURATION,
    MAX_ATTEMPTS,
    LeaseExpired,
    Outcome,
    claim,
    database_time,
    owned_job,
    record_failure,
    release,
)
from finfetch.market.models import (
    Dataset,
    DatasetRight,
    Instrument,
    Market,
    NewsInstrument,
    NewsItem,
    NewsSourceState,
    Provider,
)
from finfetch.market.news_sources import (
    CAPABILITY,
    LIVE,
    MAX_BYTES,
    Headline,
    NewsSource,
    ParsedFeed,
    fixture_source,
    parse_feed,
    synthetic_headlines,
)
from finfetch.market.provider_http import ProviderError, read_payload
from finfetch.market.service import (
    CatalogUnavailable,
    local_catalog_enabled,
    local_disclosures_enabled,
    local_news_enabled,
    require_catalog_right,
)
from finfetch.settings import Settings

LIMITS = RequestLimits(per_minute=1, per_day=48)
RETENTION = 7 * 86400


def enabled(settings: Settings, source: NewsSource) -> bool:
    return (
        (settings.research_fixtures and local_catalog_enabled(settings))
        if source.synthetic
        else local_news_enabled(settings)
        if source.capability == CAPABILITY
        else local_disclosures_enabled(settings)
    )


async def bootstrap(db: AsyncSession, settings: Settings, source: NewsSource) -> None:
    if not enabled(settings, source):
        raise CatalogUnavailable
    now = await database_time(db)
    await db.execute(
        insert(Market)
        .values(
            code=source.market,
            name="United States" if source.market == "US" else "India",
            currency="USD" if source.market == "US" else "INR",
        )
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(Provider)
        .values(
            key=source.provider,
            name=source.publisher,
            plan="local fixture" if source.synthetic else "first-party free metadata",
            enabled=True,
        )
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(Dataset)
        .values(
            id=source.scope.dataset_id,
            provider_key=source.provider,
            key=f"news-{source.market.lower()}"
            if source.capability == CAPABILITY
            else f"{source.capability}-{source.key}-{source.market.lower()}",
            capability=source.capability,
            market_code=source.market,
            feed_scope=source.feed_scope,
            enabled=True,
        )
        .on_conflict_do_nothing()
    )
    operations = [
        Operation.FETCH,
        Operation.STORE,
        Operation.CACHE,
        Operation.PRIVATE_DISPLAY,
    ]
    if not source.synthetic:
        operations.append(Operation.PUBLIC_DISPLAY)
    await db.execute(
        insert(DatasetRight)
        .values(
            [
                {
                    "dataset_id": source.scope.dataset_id,
                    "version": 1,
                    "operation": op.value,
                    "decision": "allowed",
                    "evidence_ref": source.evidence,
                    "terms_version": "m5a-headline-metadata-v1"
                    if source.capability == CAPABILITY
                    else "m5b-disclosure-metadata-v1",
                    "reviewer": "FinFetch bounded local pilot",
                    "reviewed_at": now,
                    "expires_at": now + timedelta(days=30),
                    "retention_seconds": RETENTION
                    if op in (Operation.STORE, Operation.CACHE)
                    else None,
                    "attribution": source.publisher,
                }
                for op in operations
            ]
        )
        .on_conflict_do_nothing()
    )


async def grants(
    db: AsyncSession,
    settings: Settings,
    source: NewsSource,
    operations: tuple[Operation, ...],
    *,
    lock: bool = False,
) -> list[Right]:
    if not enabled(settings, source):
        raise CatalogUnavailable
    results = [
        await require_catalog_right(
            db,
            settings,
            source.scope,
            operation,
            capability=source.capability,
            feed_scope=source.feed_scope,
            lock=lock,
        )
        for operation in operations
    ]
    if len({right.version for right in results}) != 1 or any(
        r.provider_key != source.provider for r in results
    ):
        raise CatalogUnavailable
    return results


async def store_headlines(
    db: AsyncSession,
    settings: Settings,
    source: NewsSource,
    rows: list[Headline],
    expected_version: int,
    invalid_items: int = 0,
) -> None:
    await db.scalar(
        select(Dataset.id)
        .where(Dataset.id == source.scope.dataset_id)
        .with_for_update()
    )
    fetch, storage, cache = await grants(
        db,
        settings,
        source,
        (Operation.FETCH, Operation.STORE, Operation.CACHE),
        lock=True,
    )
    if (
        fetch.version != expected_version
        or storage.retention_seconds is None
        or cache.retention_seconds is None
    ):
        raise CatalogUnavailable
    now = await database_time(db)
    for row in rows:
        conditions = [NewsItem.canonical_url == row.canonical_url]
        if row.source_id is not None:
            conditions.append(NewsItem.source_article_id == row.source_id)
        existing = list(
            await db.scalars(
                select(NewsItem).where(
                    NewsItem.dataset_id == source.scope.dataset_id, or_(*conditions)
                )
            )
        )
        if len(existing) > 1:
            # Do not merge distinct publisher items when identifiers disagree.
            invalid_items += 1
            continue
        if existing:
            previous = existing[0]
            if (
                previous.canonical_url != row.canonical_url
                or (
                    previous.source_article_id is not None
                    and row.source_id is not None
                    and previous.source_article_id != row.source_id
                )
                or previous.published_date != row.published_date
                or (
                    previous.published_at is not None
                    and row.published_at is not None
                    and previous.published_at != row.published_at
                )
            ):
                # Reject conflicting identities and publication times. Leave
                # the previous record eligible only within its original rights.
                invalid_items += 1
                continue
        item = existing[0] if existing else NewsItem(dataset_id=source.scope.dataset_id)
        item.rights_version = storage.version
        item.source_article_id = (
            (item.source_article_id or row.source_id) if existing else row.source_id
        )
        item.canonical_url = row.canonical_url
        item.headline = row.title
        item.publisher = source.publisher
        item.category = row.category
        item.sector = row.sector
        item.published_date = row.published_date
        item.published_at = (
            (item.published_at or row.published_at) if existing else row.published_at
        )
        item.retrieved_at = now
        if not existing:
            db.add(item)
        await db.flush()
        if source.synthetic and row.instruments:
            await db.execute(
                insert(NewsInstrument)
                .from_select(
                    ["news_id", "instrument_id", "association_basis"],
                    select(
                        literal(item.id), Instrument.id, literal("verified-fixture")
                    ).where(
                        Instrument.id.in_(row.instruments),
                        Instrument.mode == "synthetic",
                    ),
                )
                .on_conflict_do_nothing()
            )
    # Remove expired content only under the active retention grant for this source.
    await db.execute(
        delete(NewsItem).where(
            NewsItem.dataset_id == source.scope.dataset_id,
            NewsItem.retrieved_at <= now - timedelta(seconds=storage.retention_seconds),
        )
    )
    await db.execute(
        insert(NewsSourceState)
        .values(
            dataset_id=source.scope.dataset_id,
            last_success_at=now,
            invalid_items=invalid_items,
        )
        .on_conflict_do_update(
            index_elements=[NewsSourceState.dataset_id],
            set_={"last_success_at": now, "invalid_items": invalid_items},
        )
    )


async def enqueue(db: AsyncSession, settings: Settings, source: NewsSource) -> bool:
    if source not in LIVE:
        raise CatalogUnavailable
    return await enqueue_source(db, settings, source)


async def enqueue_source(
    db: AsyncSession, settings: Settings, source: NewsSource
) -> bool:
    await bootstrap(db, settings, source)
    await db.scalar(
        select(Dataset.id)
        .where(Dataset.id == source.scope.dataset_id)
        .with_for_update()
    )
    rights = await grants(
        db, settings, source, (Operation.FETCH, Operation.STORE, Operation.CACHE)
    )
    now = await database_time(db)
    if await db.scalar(
        select(Job.job_key)
        .where(
            Job.kind == source.job_kind,
            Job.payload["dataset_id"].as_string() == str(source.scope.dataset_id),
            Job.state.in_(("pending", "running")),
        )
        .limit(1)
    ):
        return False
    bucket = (
        now.replace(hour=0, minute=0, second=0, microsecond=0)
        if source.refresh_minutes == 1440
        else now.replace(minute=(now.minute // 30) * 30, second=0, microsecond=0)
    )
    key = f"{source.job_kind}:{source.scope.dataset_id}:{bucket.isoformat()}"
    return (
        await db.scalar(
            insert(Job)
            .values(
                job_key=key,
                kind=source.job_kind,
                payload={
                    "provider_key": source.provider,
                    "dataset_id": str(source.scope.dataset_id),
                    "rights_version": rights[0].version,
                },
                run_at=now,
            )
            .on_conflict_do_nothing()
            .returning(Job.job_key)
        )
        is not None
    )


async def run_one(
    database: Database,
    settings: Settings,
    source: NewsSource,
    client: httpx.AsyncClient,
) -> Outcome:
    if source not in LIVE:
        raise CatalogUnavailable

    async def fetch(now: datetime) -> ParsedFeed:
        raw = await read_payload(
            client,
            source.path,
            ("text/xml", "application/xml", "application/rss+xml"),
            MAX_BYTES,
        )
        return parse_feed(raw, source, now)

    async def persist(db: AsyncSession, batch: ParsedFeed, version: int) -> None:
        await store_headlines(
            db, settings, source, batch.items, version, batch.invalid_items
        )

    return await run_source(database, settings, source, client, fetch, persist, LIMITS)


async def run_source[T](
    database: Database,
    settings: Settings,
    source: NewsSource,
    client: httpx.AsyncClient,
    fetch: Callable[[datetime], Awaitable[T]],
    persist: Callable[[AsyncSession, T, int], Awaitable[None]],
    limits: RequestLimits,
) -> Outcome:
    if (
        not enabled(settings, source)
        or str(client.base_url).rstrip("/") != source.origin
    ):
        raise CatalogUnavailable
    kind = source.job_kind
    lease = await claim(
        database, source.provider, kind=kind, dataset_id=source.scope.dataset_id
    )
    if lease is None:
        return "idle"
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease, kind=kind)
        if job is None:
            return "lease_lost"
        if job.payload.get("dataset_id") != str(source.scope.dataset_id):
            release(job, "failed", "invalid_news_job")
            return "failed"
        if job.payload_version != 1 or not job.job_key.startswith(
            f"{kind}:{source.scope.dataset_id}:"
        ):
            release(job, "failed", "invalid_news_job")
            return "failed"
        if job.attempts >= MAX_ATTEMPTS:
            release(job, "failed", "attempts_exhausted")
            return "failed"
        try:
            rights = await grants(
                db,
                settings,
                source,
                (Operation.FETCH, Operation.STORE, Operation.CACHE),
                lock=True,
            )
            version = rights[0].version
            if job.payload.get("rights_version") != version:
                raise CatalogUnavailable
        except CatalogUnavailable:
            release(job, "failed", "rights_unavailable")
            return "failed"
        now = await database_time(db)
        blocked = await reserve_request(
            db, source.provider, limits, now, backfill=False
        )
        if blocked:
            job.run_at = blocked
            release(job, "pending", job.failure_code or "provider_budget")
            return "deferred"
        job.attempts += 1
        job.lease_until = now + LEASE_DURATION
    try:
        batch = await fetch(now)
    except ProviderError as exc:
        return await record_failure(database, lease, source.provider, exc, kind=kind)
    try:
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=kind)
            if job is None:
                return "lease_lost"
            try:
                async with db.begin_nested():
                    await persist(db, batch, version)
                    # A slow or blocked database transaction must not commit a
                    # result after its lease expires.
                    if (
                        job.lease_until is None
                        or job.lease_until <= await database_time(db)
                    ):
                        raise LeaseExpired
            except CatalogUnavailable:
                release(job, "failed", "rights_unavailable")
                return "failed"
            release(job, "succeeded")
            return "succeeded"
    except LeaseExpired:
        return "lease_lost"
    except IntegrityError:
        return await record_failure(
            database,
            lease,
            source.provider,
            ProviderError("invalid_source_metadata"),
            kind=kind,
        )
    except SQLAlchemyError:
        return await record_failure(
            database,
            lease,
            source.provider,
            ProviderError("source_storage_retry", retryable=True),
            kind=kind,
        )


async def seed_fixture(
    db: AsyncSession, settings: Settings, market: MarketCode
) -> None:
    source = fixture_source(market)
    await bootstrap(db, settings, source)
    rights = await grants(
        db, settings, source, (Operation.FETCH, Operation.STORE, Operation.CACHE)
    )
    await store_headlines(
        db, settings, source, synthetic_headlines(market), rights[0].version
    )


async def run(args: argparse.Namespace) -> int:
    settings = Settings.load()
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise CatalogUnavailable
        market = cast(MarketCode, args.market)
        if args.command == "fixture":
            async with database.sessions.begin() as db:
                await seed_fixture(db, settings, market)
            print("Synthetic news refreshed.")
            return 0
        source = next(s for s in LIVE if s.market == market)
        async with database.sessions.begin() as db:
            await enqueue(db, settings, source)
        async with httpx.AsyncClient(
            base_url=source.origin,
            follow_redirects=False,
            headers={"User-Agent": "FinFetch news reader/1.0"},
            timeout=10,
        ) as client:
            result = await run_one(database, settings, source, client)
        print(f"News job: {result}")
        return int(result not in ("succeeded", "idle", "deferred", "retry"))
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fixture", "refresh"))
    parser.add_argument("--market", choices=("US", "IN"), required=True)
    try:
        return asyncio.run(run(parser.parse_args()))
    except CatalogUnavailable:
        print("News source or permission is unavailable.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
