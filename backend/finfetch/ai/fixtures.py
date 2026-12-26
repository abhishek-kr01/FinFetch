"""Explicitly authorize only FinFetch-created local fixtures for AI processing."""

import argparse
import asyncio
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database
from finfetch.market.contracts import MarketCode, Operation
from finfetch.market.disclosure_sources import fixture_source as disclosure
from finfetch.market.financial_fixtures import financial_dataset_id
from finfetch.market.fixtures import SyntheticCatalog, dataset_id
from finfetch.market.ingestion import database_time
from finfetch.market.models import Dataset, DatasetRight
from finfetch.market.news_sources import fixture_source as headline
from finfetch.settings import Settings


async def grant(db: AsyncSession, settings: Settings, *, export: bool = False) -> int:
    if not (
        settings.ai_fixtures
        and settings.auth_fixtures
        and settings.research_fixtures
        and settings.app_env in ("local", "test")
        and settings.database.host in ("localhost", "127.0.0.1", "::1")
        and not settings.database.query
    ):
        raise ValueError("Local research and AI fixtures must be enabled.")
    markets: Sequence[MarketCode] = ("US", "IN")
    known = {
        id_: market
        for market in markets
        for id_ in (
            dataset_id(market),
            financial_dataset_id(market),
            headline(market).scope.dataset_id,
            disclosure(market, "reports").scope.dataset_id,
            disclosure(market, "events").scope.dataset_id,
        )
    }
    at = await database_time(db)
    eligible = await db.execute(
        select(Dataset, DatasetRight)
        .join(DatasetRight)
        .where(
            Dataset.id.in_(known),
            Dataset.enabled.is_(True),
            Dataset.feed_scope == "synthetic",
            Dataset.provider_key == SyntheticCatalog.key,
            DatasetRight.operation == Operation.STORE,
            DatasetRight.version == Dataset.rights_version,
            DatasetRight.revoked_at.is_(None),
            DatasetRight.decision == "allowed",
            DatasetRight.reviewed_at <= at,
            DatasetRight.expires_at > at,
        )
        .with_for_update(read=True, of=(Dataset, DatasetRight))
    )
    count = 0
    for dataset, storage in eligible:
        if dataset.market_code != known[dataset.id]:
            continue
        inserted = await db.scalar(
            insert(DatasetRight)
            .values(
                dataset_id=dataset.id,
                version=dataset.rights_version,
                operation=Operation.EXPORT if export else Operation.AI_PROCESS,
                decision="allowed",
                evidence_ref="finfetch:synthetic:local-export"
                if export
                else "finfetch:synthetic:local-ai",
                terms_version="m6d-local-only" if export else "m6b-local-only",
                reviewer="FinFetch fixture provisioning",
                reviewed_at=at,
                expires_at=storage.expires_at,
                retention_seconds=storage.retention_seconds,
                attribution=storage.attribution,
            )
            .on_conflict_do_nothing()
            .returning(DatasetRight.dataset_id)
        )
        count += int(inserted is not None)
    return count


async def main(*, export: bool = False) -> None:
    settings = Settings.load()
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise ValueError("V2 database schema is unavailable.")
        async with database.sessions.begin() as db:
            count = await grant(db, settings, export=export)
        print(
            f"Added {count} local synthetic {'export' if export else 'AI-processing'} grants."
        )
    finally:
        await database.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    try:
        asyncio.run(main(export=args.export))
    except Exception as failure:
        print("Synthetic AI provisioning unavailable:", type(failure).__name__)
        raise SystemExit(1) from None
