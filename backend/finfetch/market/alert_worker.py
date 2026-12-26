"""Explicit, bounded synthetic EOD alert simulation. No network or email calls."""

import argparse
import asyncio
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database, Job
from finfetch.identity.models import Account
from finfetch.market import alerts
from finfetch.market import financial_tables as tables
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_contracts import CalendarDay, FinancialBatch, QuoteInput
from finfetch.market.financial_store import CAPABILITY, store_financial_batch
from finfetch.market.fixtures import LISTINGS, SyntheticCatalog
from finfetch.market.ingestion import (
    MAX_ATTEMPTS,
    LeaseExpired,
    Outcome,
    claim,
    database_time,
    owned_job,
    release,
)
from finfetch.market.models import Alert, Dataset, DatasetRight
from finfetch.market.research import Research
from finfetch.market.service import CatalogUnavailable
from finfetch.market.worker import seed_synthetic_catalog
from finfetch.settings import Settings

KIND = "alert-evaluation"
BATCH_LIMIT = 50
DAYS = (
    date(2024, 7, 8),
    date(2024, 7, 9),
    date(2024, 7, 10),
    date(2024, 7, 11),
    date(2024, 7, 12),
    date(2024, 7, 15),
)
PRICES = (40, 46, 47, 43, 46, 42)


async def bootstrap(db: AsyncSession, settings: Settings, market: MarketCode) -> None:
    if not alerts.enabled(settings):
        raise CatalogUnavailable
    await seed_synthetic_catalog(db)
    now = await database_time(db)
    selected = alerts.dataset_id(market)
    await db.execute(
        insert(Dataset)
        .values(
            id=selected,
            provider_key=SyntheticCatalog.key,
            key=f"alert-demo-{market.lower()}",
            capability=CAPABILITY,
            market_code=market,
            feed_scope="synthetic",
            enabled=True,
        )
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(DatasetRight)
        .values(
            [
                {
                    "dataset_id": selected,
                    "version": 1,
                    "operation": operation.value,
                    "decision": "allowed",
                    "evidence_ref": "finfetch:synthetic:alert-evaluation-inbox:v1",
                    "terms_version": "local-alert-fixture-v1",
                    "reviewer": "FinFetch local synthetic alert pilot",
                    "reviewed_at": now,
                    "expires_at": now + timedelta(days=30),
                    "retention_seconds": 7 * 86400
                    if operation == Operation.STORE
                    else None,
                    "attribution": "FinFetch synthetic EOD simulation",
                }
                for operation in (
                    Operation.STORE,
                    Operation.PRIVATE_DISPLAY,
                    Operation.DERIVE,
                )
            ]
        )
        .on_conflict_do_nothing()
    )


def fixture(market: MarketCode, step: int) -> FinancialBatch:
    if not 1 <= step <= len(DAYS):
        raise ValueError("Step is outside the reviewed simulation.")
    on = DAYS[step - 1]
    previous_day = DAYS[step - 2] if step > 1 else DAYS[0]
    listings = {
        row.instrument_id: row for row in LISTINGS[market] if row.valid_to is None
    }
    venues = {row.exchange_mic for row in listings.values()}
    open_time = time(13, 30) if market == "US" else time(3, 45)
    close_time = time(20) if market == "US" else time(10)
    close = datetime.combine(on, close_time, UTC)
    sessions = [
        CalendarDay(
            exchange_mic=venue,
            trading_date=day,
            opens_at=datetime.combine(day, open_time, UTC)
            if day.weekday() < 5
            else None,
            closes_at=datetime.combine(day, close_time, UTC)
            if day.weekday() < 5
            else None,
        )
        for venue in sorted(venues)
        for day in (
            previous_day + timedelta(days=i)
            for i in range((on - previous_day).days + 1)
        )
    ]
    quotes = tuple(
        QuoteInput(
            source_ref=alerts.source_ref(market),
            published_at=close,
            instrument_id=row.instrument_id,
            trading_date=on,
            as_of=close,
            currency=row.currency,
            price=Decimal(
                (PRICES[step - 1] + index * 5) * (1 if market == "US" else 25)
            ),
        )
        for index, row in enumerate(listings.values())
    )
    return FinancialBatch(
        market=market,
        sessions=tuple(sessions),
        quotes=quotes,
        candles=(),
        filings=(),
        facts=(),
        actions=(),
        metrics=(),
    )


async def publish_step(
    db: AsyncSession, settings: Settings, market: MarketCode, step: int
) -> int:
    if not alerts.enabled(settings):
        raise CatalogUnavailable
    batch = fixture(market, step)
    selected = alerts.dataset_id(market)
    await db.scalar(select(Dataset.id).where(Dataset.id == selected).with_for_update())
    grant = await alerts.rights(Research(db, settings, market, await database_time(db)))
    if grant is None:
        raise CatalogUnavailable
    q = tables.quotes.c
    latest = await db.scalar(
        select(func.max(q.trading_date)).where(q.dataset_id == selected)
    )
    if (latest is None and step != 1) or (
        latest is not None
        and batch.quotes[0].trading_date > latest
        and (step == 1 or latest != DAYS[step - 2])
    ):
        raise ValueError("Advance the simulation one completed session at a time.")
    existing = set(
        await db.scalars(
            select(q.id).where(
                q.dataset_id == selected, q.trading_date == DAYS[step - 1]
            )
        )
    )
    await store_financial_batch(db, settings, CatalogScope(selected, market), batch)
    added = list(
        await db.scalars(
            select(q.id).where(
                q.dataset_id == selected,
                q.trading_date == DAYS[step - 1],
                q.revision == 1,
            )
        )
    )
    count = 0
    for observation in added:
        if observation in existing:
            continue
        inserted = await db.scalar(
            insert(Job)
            .values(
                job_key=f"{KIND}:{observation}",
                kind=KIND,
                payload={
                    "provider_key": SyntheticCatalog.key,
                    "market": market,
                    "observation_id": str(observation),
                },
            )
            .on_conflict_do_nothing()
            .returning(Job.job_key)
        )
        count += int(inserted is not None)
    return count


async def run_one(database: Database, settings: Settings) -> Outcome:
    if not alerts.enabled(settings):
        raise CatalogUnavailable
    lease = await claim(database, SyntheticCatalog.key, kind=KIND)
    if lease is None:
        return "idle"
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease, kind=KIND)
        if job is None:
            return "lease_lost"
        if job.attempts >= MAX_ATTEMPTS:
            release(job, "failed", "alert_evaluation_failed")
            return "failed"
        job.attempts += 1
    try:
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=KIND)
            if job is None:
                return "lease_lost"
            try:
                market = job.payload["market"]
                observation = UUID(job.payload["observation_id"])
                cursor = (
                    UUID(job.payload["cursor"]) if "cursor" in job.payload else None
                )
                if (
                    market not in ("US", "IN")
                    or job.job_key != f"{KIND}:{observation}"
                    or job.payload_version != 1
                ):
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                release(job, "failed", "invalid_alert_job")
                return "failed"
            market = cast(MarketCode, market)
            q = tables.quotes.c
            accepted = (
                await db.execute(
                    select(q.instrument_id, q.retrieved_at).where(
                        q.id == observation,
                        q.dataset_id == alerts.dataset_id(market),
                        q.source_ref == alerts.source_ref(market),
                        q.revision == 1,
                    )
                )
            ).one_or_none()
            if accepted is None:
                release(job, "failed", "invalid_observation")
                return "failed"
            query = select(Alert.id, Alert.owner_id).where(
                Alert.market == market,
                Alert.instrument_id == accepted.instrument_id,
                Alert.enabled.is_(True),
                Alert.activated_at < accepted.retrieved_at,
            )
            if cursor is not None:
                query = query.where(Alert.id > cursor)
            targets = (
                await db.execute(query.order_by(Alert.id).limit(BATCH_LIMIT + 1))
            ).all()
            chunk = targets[:BATCH_LIMIT]
            owners = set(
                await db.scalars(
                    select(Account.id)
                    .where(
                        Account.id.in_({row.owner_id for row in chunk}),
                        Account.deleting_at.is_(None),
                        Account.verified_at.is_not(None),
                    )
                    .order_by(Account.id)
                    .with_for_update()
                )
            )
            now = await database_time(db)
            for target in chunk:
                if target.owner_id not in owners:
                    continue
                rule = await db.scalar(
                    select(Alert)
                    .where(
                        Alert.id == target.id,
                        Alert.owner_id == target.owner_id,
                        Alert.enabled.is_(True),
                        Alert.activated_at < accepted.retrieved_at,
                    )
                    .with_for_update()
                )
                if rule is not None:
                    await alerts.evaluate(
                        Research(db, settings, market, now), rule, observation
                    )
            if job.lease_until is None or job.lease_until <= await database_time(db):
                raise LeaseExpired
            if len(targets) > BATCH_LIMIT:
                job.payload = {**job.payload, "cursor": str(chunk[-1].id)}
                job.attempts = 0
                release(job, "pending")
            else:
                release(job, "succeeded")
            return "succeeded"
    except LeaseExpired:
        return "lease_lost"
    except SQLAlchemyError:
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=KIND)
            if job is None:
                return "lease_lost"
            if job.attempts >= MAX_ATTEMPTS:
                release(job, "failed", "alert_evaluation_failed")
                return "failed"
            job.run_at = await database_time(db) + timedelta(seconds=2**job.attempts)
            release(job, "pending", "alert_evaluation_retry")
            return "retry"


async def run(args: argparse.Namespace) -> int:
    settings = Settings.load()
    database = Database(settings.database)
    try:
        if not alerts.enabled(settings):
            raise CatalogUnavailable
        if args.command == "seed":
            async with database.sessions.begin() as db:
                await bootstrap(db, settings, cast(MarketCode, args.market))
            print("Synthetic alert grants checked.")
            return 0
        if args.command == "step":
            async with database.sessions.begin() as db:
                count = await publish_step(
                    db, settings, cast(MarketCode, args.market), args.step
                )
            print(f"Synthetic session accepted; {count} new evaluation jobs.")
        for _ in range(200):
            outcome = await run_one(database, settings)
            if outcome == "idle":
                return 0
            if outcome not in ("succeeded",):
                print(f"Alert job: {outcome}")
                return 1
        print("Evaluation batch limit reached. Run again to continue.")
        return 0
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("seed", "step", "drain"))
    parser.add_argument("--market", choices=("US", "IN"), required=True)
    parser.add_argument("--step", type=int, default=1)
    try:
        return asyncio.run(run(parser.parse_args()))
    except (CatalogUnavailable, ValueError):
        print("Synthetic alert scope or requested step is unavailable.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
