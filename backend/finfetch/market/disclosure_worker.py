"""Refresh vetted original-source metadata using the existing ingestion worker."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import cast

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database
from finfetch.market.budget import RequestLimits
from finfetch.market.contracts import MarketCode, Operation
from finfetch.market.disclosure_sources import (
    EVENTS,
    REPORTS,
    ZONE,
    EventRecord,
    ReportRecord,
    fixture_events,
    fixture_reports,
    fixture_source,
    parse_calendar,
    parse_reports,
)
from finfetch.market.ingestion import Outcome, database_time
from finfetch.market.models import (
    Dataset,
    Issuer,
    IssuerIdentifier,
    NewsSourceState,
    ReportMetadata,
    ScheduledEvent,
)
from finfetch.market.news_sources import NewsSource
from finfetch.market.news_worker import bootstrap, enqueue_source, grants, run_source
from finfetch.market.provider_http import read_json, read_payload
from finfetch.market.research import Research
from finfetch.market.sec_pilot import ISSUERS
from finfetch.market.sec_probe import SecProbeSettings
from finfetch.market.service import CatalogUnavailable
from finfetch.settings import Settings


async def store(
    db: AsyncSession,
    settings: Settings,
    source: NewsSource,
    rows: list[ReportRecord] | list[EventRecord],
    expected_version: int,
) -> None:
    await db.scalar(
        select(Dataset.id)
        .where(Dataset.id == source.scope.dataset_id)
        .with_for_update()
    )
    _, storage, cache = await grants(
        db,
        settings,
        source,
        (Operation.FETCH, Operation.STORE, Operation.CACHE),
        lock=True,
    )
    if (
        storage.version != expected_version
        or storage.retention_seconds is None
        or cache.retention_seconds is None
    ):
        raise CatalogUnavailable
    now = await database_time(db)
    dataset_id = source.scope.dataset_id
    for row in rows:
        values = asdict(row)
        if (
            isinstance(row, ReportRecord) != (source.capability == "reports")
            or (row.original_url is None) != source.synthetic
        ):
            raise CatalogUnavailable
        if row.issuer_id is not None:
            issuer = await db.get(Issuer, row.issuer_id)
            if issuer is None or issuer.mode != (
                "synthetic" if source.synthetic else "real"
            ):
                raise CatalogUnavailable
        if isinstance(row, ReportRecord):
            report = await db.scalar(
                select(ReportMetadata).where(
                    ReportMetadata.dataset_id == dataset_id,
                    ReportMetadata.source_id == row.source_id,
                )
            )
            if report:
                # Accession identity is immutable. Amendments are separate filings.
                if any(getattr(report, key) != value for key, value in values.items()):
                    raise CatalogUnavailable
                report.rights_version = expected_version
                report.revalidated_at = now
            else:
                db.add(
                    ReportMetadata(
                        dataset_id=dataset_id,
                        rights_version=expected_version,
                        retrieved_at=now,
                        revalidated_at=now,
                        **values,
                    )
                )
        else:
            if (
                row.zone != ZONE[source.market]
                or row.starts_on > row.ends_on
                or (
                    row.starts_at is not None
                    and (
                        row.starts_at.utcoffset() is None
                        or await Research(db, settings, source.market, now).trading_day(
                            row.starts_at
                        )
                        != row.starts_on
                    )
                )
            ):
                raise CatalogUnavailable
            event = await db.scalar(
                select(ScheduledEvent)
                .where(
                    ScheduledEvent.dataset_id == dataset_id,
                    ScheduledEvent.source_id == row.source_id,
                )
                .order_by(ScheduledEvent.revision.desc())
                .limit(1)
            )
            if event and all(
                getattr(event, key) == value for key, value in values.items()
            ):
                event.rights_version = expected_version
                event.revalidated_at = now
            else:
                db.add(
                    ScheduledEvent(
                        dataset_id=dataset_id,
                        rights_version=expected_version,
                        revision=event.revision + 1 if event else 1,
                        retrieved_at=now,
                        revalidated_at=now,
                        **values,
                    )
                )
    # Revalidation extends retention only for metadata actually seen at source.
    table = ReportMetadata if source.capability == "reports" else ScheduledEvent
    await db.flush()
    # Never resurrect obsolete events if a newer revision is no longer readable.
    if table is ReportMetadata:
        await db.execute(
            delete(ReportMetadata).where(
                ReportMetadata.dataset_id == dataset_id,
                ReportMetadata.revalidated_at
                <= now - timedelta(seconds=storage.retention_seconds),
            )
        )
    else:
        await db.execute(
            delete(ScheduledEvent).where(
                ScheduledEvent.dataset_id == dataset_id,
                ScheduledEvent.revalidated_at
                <= now - timedelta(seconds=storage.retention_seconds),
            )
        )
    await db.execute(
        insert(NewsSourceState)
        .values(dataset_id=dataset_id, last_success_at=now, invalid_items=0)
        .on_conflict_do_update(
            index_elements=[NewsSourceState.dataset_id],
            set_={"last_success_at": now, "invalid_items": 0},
        )
    )


async def seed_fixture(
    db: AsyncSession, settings: Settings, market: MarketCode
) -> None:
    today = await Research(db, settings, market, await database_time(db)).trading_day(
        await database_time(db)
    )
    for capability in ("reports", "events"):
        source = fixture_source(market, capability)
        await bootstrap(db, settings, source)
        rights = await grants(
            db, settings, source, (Operation.FETCH, Operation.STORE, Operation.CACHE)
        )
        rows = (
            fixture_reports(market)
            if capability == "reports"
            else fixture_events(market, today)
        )
        await store(db, settings, source, rows, rights[0].version)


async def run_one(
    database: Database,
    settings: Settings,
    source: NewsSource,
    client: httpx.AsyncClient,
) -> Outcome:
    cik = next((key for key, candidate in REPORTS.items() if candidate == source), None)
    if cik is None and source not in EVENTS.values():
        raise CatalogUnavailable

    async def fetch(now: datetime) -> list[ReportRecord] | list[EventRecord]:
        if cik is not None:
            return parse_reports(await read_json(client, source.path), cik, now)
        return parse_calendar(
            await read_payload(client, source.path, ("text/html",), 2_000_000), source
        )

    async def persist(
        db: AsyncSession, rows: list[ReportRecord] | list[EventRecord], version: int
    ) -> None:
        if cik is not None:
            issuer = ISSUERS[cik]
            await db.execute(
                insert(Issuer)
                .values(
                    id=issuer.issuer_id, name=issuer.name, domicile="US", mode="real"
                )
                .on_conflict_do_nothing()
            )
            await db.execute(
                insert(IssuerIdentifier)
                .values(
                    issuer_id=issuer.issuer_id,
                    mode="real",
                    namespace="sec_cik",
                    value=str(cik),
                )
                .on_conflict_do_nothing()
            )
            identity = await db.get(IssuerIdentifier, ("real", "sec_cik", str(cik)))
            if identity is None or identity.issuer_id != issuer.issuer_id:
                raise CatalogUnavailable
        await store(db, settings, source, rows, version)

    return await run_source(
        database,
        settings,
        source,
        client,
        fetch,
        persist,
        RequestLimits(per_minute=1, per_day=48),
    )


async def run(args: argparse.Namespace) -> int:
    settings = Settings.load()
    database = Database(settings.database)
    try:
        market = cast(MarketCode, args.market)
        if args.command == "fixture":
            async with database.sessions.begin() as db:
                await seed_fixture(db, settings, market)
            print("Synthetic reports and events refreshed.")
            return 0
        if args.command == "reports":
            if market != "US" or args.cik not in REPORTS:
                raise CatalogUnavailable
            source = REPORTS[args.cik]
            contact = SecProbeSettings().sec_contact_email
            if contact is None:
                raise CatalogUnavailable
            user_agent = f"FinFetch {contact.get_secret_value()}"
        else:
            source = EVENTS[market]
            user_agent = "FinFetch disclosure metadata reader/1.0"
        async with database.sessions.begin() as db:
            await enqueue_source(db, settings, source)
        async with httpx.AsyncClient(
            base_url=source.origin,
            headers={"User-Agent": user_agent},
            follow_redirects=False,
            timeout=10,
        ) as client:
            result = await run_one(database, settings, source, client)
        print(f"Disclosure job: {result}")
        return int(result not in ("succeeded", "idle", "deferred", "retry"))
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fixture", "reports", "events"))
    parser.add_argument("--market", choices=("US", "IN"), required=True)
    parser.add_argument("--cik", type=int)
    try:
        return asyncio.run(run(parser.parse_args()))
    except CatalogUnavailable:
        print("Disclosure source or permission is unavailable.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
