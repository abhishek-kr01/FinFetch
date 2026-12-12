"""Seed or run bounded local synthetic catalog jobs."""

import argparse
import asyncio
from collections.abc import Sequence
from datetime import date, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_fixtures import financial_dataset_id, financial_fixture
from finfetch.market.financial_store import (
    CAPABILITY,
    InvalidFinancialData,
    store_financial_batch,
)
from finfetch.market.fixtures import SyntheticCatalog
from finfetch.market.ingestion import CatalogRequest, database_time, enqueue, run_one
from finfetch.market.models import Dataset, DatasetRight, Exchange, Market, Provider
from finfetch.market.service import CatalogUnavailable, local_catalog_enabled
from finfetch.settings import Settings


def dataset_id(market: MarketCode) -> UUID:
    return uuid5(NAMESPACE_URL, f"finfetch:synthetic:catalog:{market}")


async def seed_synthetic_catalog(db: AsyncSession) -> None:
    provider = SyntheticCatalog.key
    await db.execute(
        insert(Provider)
        .values(
            key=provider,
            name="Synthetic FinFetch catalog",
            plan="local fixture",
            enabled=True,
        )
        .on_conflict_do_nothing()
    )
    now = await database_time(db)
    markets: tuple[tuple[MarketCode, str, str, str, tuple[str, ...]], ...] = (
        ("US", "United States", "USD", "America/New_York", ("XNAS", "XNYS")),
        ("IN", "India", "INR", "Asia/Kolkata", ("XNSE", "XBOM")),
    )
    for market, name, currency, timezone, venues in markets:
        await db.execute(
            insert(Market)
            .values(code=market, name=name, currency=currency)
            .on_conflict_do_nothing()
        )
        await db.execute(
            insert(Exchange)
            .values(
                [
                    {
                        "mic": mic,
                        "market_code": market,
                        "name": mic,
                        "timezone": timezone,
                        "calendar_id": mic,
                    }
                    for mic in venues
                ]
            )
            .on_conflict_do_nothing()
        )
        selected = dataset_id(market)
        await db.execute(
            insert(Dataset)
            .values(
                id=selected,
                provider_key=provider,
                key=f"catalog-{market.lower()}",
                capability="instruments",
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
                        "evidence_ref": "finfetch:synthetic:catalog:v1",
                        "terms_version": "synthetic-v1",
                        "reviewer": "local bootstrap",
                        "reviewed_at": now,
                        "expires_at": now + timedelta(days=30),
                        "retention_seconds": 86_400
                        if operation == Operation.STORE
                        else None,
                        "attribution": "Synthetic FinFetch fixture",
                    }
                    for operation in (
                        Operation.FETCH,
                        Operation.STORE,
                        Operation.PRIVATE_DISPLAY,
                    )
                ]
            )
            .on_conflict_do_nothing()
        )


async def ingest_financial_fixture(
    db: AsyncSession, settings: Settings, market: MarketCode
) -> None:
    selected = financial_dataset_id(market)
    now = await database_time(db)
    await db.execute(
        insert(Dataset)
        .values(
            id=selected,
            provider_key=SyntheticCatalog.key,
            key=f"financial-{market.lower()}",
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
                    "evidence_ref": "finfetch:synthetic:financial:v1",
                    "terms_version": "synthetic-v1",
                    "reviewer": "local bootstrap",
                    "reviewed_at": now,
                    "expires_at": now + timedelta(days=30),
                    "retention_seconds": 86_400
                    if operation == Operation.STORE
                    else None,
                    "attribution": "Synthetic FinFetch fixture",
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
    await store_financial_batch(
        db,
        settings,
        CatalogScope(selected, market),
        financial_fixture(market),
    )


async def run(args: argparse.Namespace) -> int:
    settings = Settings.load()
    if not local_catalog_enabled(settings):
        raise CatalogUnavailable
    database = Database(settings.database)
    try:
        if not await database.ready():
            print("Catalog database is unavailable or has pending migrations.")
            return 1

        if args.command == "seed":
            async with database.sessions.begin() as db:
                await seed_synthetic_catalog(db)
            print("Synthetic US and India catalog configuration checked.")
            return 0

        if args.command == "observe":
            async with database.sessions.begin() as db:
                await ingest_financial_fixture(db, settings, args.market)
            print(f"Stored synthetic financial observations for {args.market}.")
            return 0

        if args.command == "enqueue":
            request = CatalogRequest(
                dataset_id=dataset_id(args.market),
                market=args.market,
                exchange_mic=args.exchange,
                start=args.start,
                through=args.through,
                backfill=args.backfill,
            )
            async with database.sessions.begin() as db:
                scheduled = await enqueue(db, settings, request)
            print(
                "Synthetic job enqueued."
                if scheduled
                else "Matching synthetic job already exists."
            )
            return 0

        counts: dict[str, int] = {}
        for _ in range(args.limit):
            result = await run_one(database, settings)
            if result == "idle":
                break
            counts[result] = counts.get(result, 0) + 1
        print(
            ", ".join(f"{status}={count}" for status, count in sorted(counts.items()))
            or "No due synthetic jobs."
        )
        return int(bool(counts.get("failed")))
    finally:
        await database.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed")
    observe = commands.add_parser("observe")
    observe.add_argument("--market", required=True, choices=("US", "IN"))
    schedule = commands.add_parser("enqueue")
    schedule.add_argument("--market", required=True, choices=("US", "IN"))
    schedule.add_argument("--exchange")
    schedule.add_argument("--start", required=True, type=date.fromisoformat)
    schedule.add_argument("--through", required=True, type=date.fromisoformat)
    schedule.add_argument("--backfill", action="store_true")
    work = commands.add_parser("run")
    work.add_argument("--limit", type=int, default=10)
    args = parser.parse_args(argv)
    if args.command == "run" and not 1 <= args.limit <= 50:
        parser.error("--limit must be between 1 and 50")
    try:
        return asyncio.run(run(args))
    except (
        CatalogUnavailable,
        InvalidFinancialData,
        ValidationError,
        SQLAlchemyError,
        OSError,
    ) as exc:
        print(f"Catalog command failed ({type(exc).__name__}).")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
