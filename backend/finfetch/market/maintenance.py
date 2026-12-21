"""Local diagnostic and bounded expired-metadata housekeeping for approved sources."""

import argparse
import asyncio
import json
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import Table, and_, case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database, Job
from finfetch.market.alert_worker import KIND as ALERT_KIND
from finfetch.market.disclosure_sources import EVENTS, REPORTS
from finfetch.market.disclosure_sources import fixture_source as disclosure_fixture
from finfetch.market.fixtures import SyntheticCatalog
from finfetch.market.ingestion import KIND as CATALOG_KIND
from finfetch.market.ingestion import database_time
from finfetch.market.models import (
    Dataset,
    DatasetRight,
    NewsItem,
    ProviderBudget,
    ReportMetadata,
    ScheduledEvent,
)
from finfetch.market.news import eligibility, source_status
from finfetch.market.news_sources import LIVE, NewsSource, fixture_source
from finfetch.market.news_worker import enabled
from finfetch.market.sec_pilot import KIND as SEC_KIND
from finfetch.market.service import CatalogUnavailable, local_catalog_enabled
from finfetch.settings import Settings

JOB_KINDS = (
    CATALOG_KIND,
    SEC_KIND,
    "news-refresh",
    "report-refresh",
    "event-refresh",
    ALERT_KIND,
)
PROVIDERS = (SyntheticCatalog.key, "sec-edgar", *[source.provider for source in LIVE])
SOURCES = (
    *LIVE,
    *REPORTS.values(),
    *EVENTS.values(),
    fixture_source("US"),
    fixture_source("IN"),
    disclosure_fixture("US", "reports"),
    disclosure_fixture("IN", "reports"),
    disclosure_fixture("US", "events"),
    disclosure_fixture("IN", "events"),
)
BATCH_LIMIT = 500


def local(settings: Settings) -> bool:
    return (
        local_catalog_enabled(settings)
        and settings.database.host in ("localhost", "127.0.0.1", "::1")
        and not settings.database.query
    )


async def diagnostics(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    if not local(settings):
        raise CatalogUnavailable
    now = await database_time(db)
    rows = await db.execute(
        select(
            Job.kind,
            Job.state,
            func.count(),
            func.count().filter(
                Job.state == "running",
                or_(Job.lease_until.is_(None), Job.lease_until <= now),
            ),
            func.count().filter(Job.state == "pending", Job.run_at > now),
            func.count().filter(
                Job.state == "pending", Job.failure_code == "provider_budget"
            ),
            func.count().filter(
                Job.state == "pending",
                Job.failure_code.is_not(None),
                Job.failure_code != "provider_budget",
            ),
        )
        .where(Job.kind.in_(JOB_KINDS))
        .group_by(Job.kind, Job.state)
        .order_by(Job.kind, Job.state)
    )
    jobs = [
        dict(
            kind=kind,
            state=state,
            count=count,
            expired_leases=expired,
            delayed=delayed,
            quota_deferrals=quota,
            retry_pending=retry,
        )
        for kind, state, count, expired, delayed, quota, retry in rows
    ]
    reason = case(
        (
            Job.failure_code.in_(
                (
                    "provider_budget",
                    "provider_throttled",
                    "provider_unavailable",
                    "provider_timeout",
                    "provider_connection",
                    "provider_access_denied",
                    "retry_after_outside_limit",
                    "rights_unavailable",
                    "invalid_news_feed",
                    "invalid_news_items",
                    "invalid_source_metadata",
                    "calendar_requires_review",
                    "unverified_report_metadata",
                    "source_storage_retry",
                    "catalog_storage_retry",
                    "sec_storage_retry",
                    "alert_evaluation_retry",
                    "alert_evaluation_failed",
                    "attempts_exhausted",
                    "invalid_response",
                    "response_too_large",
                )
            ),
            Job.failure_code,
        ),
        else_="other_failure",
    ).label("reason")
    failures = (
        await db.execute(
            select(Job.kind, reason, func.count())
            .where(
                Job.kind.in_(JOB_KINDS),
                Job.failure_code.is_not(None),
                Job.state.in_(("pending", "failed", "running")),
            )
            .group_by(Job.kind, reason)
            .order_by(Job.kind, reason)
        )
    ).all()
    budgets = list(
        await db.scalars(
            select(ProviderBudget)
            .where(ProviderBudget.provider_key.in_(PROVIDERS))
            .order_by(ProviderBudget.provider_key)
        )
    )
    sources = []
    for source in SOURCES:
        if not enabled(settings, source):
            continue
        allowed = await eligibility(db, settings, source, now, False)
        status = await source_status(
            db,
            source,
            now,
            allowed is not None,
            retained_since=allowed[1] if allowed else None,
        )
        sources.append(
            {
                "source": source.key,
                "market": source.market,
                "capability": source.capability,
                **status.model_dump(mode="json"),
            }
        )
    minute = now.replace(second=0, microsecond=0)
    day = minute.replace(hour=0, minute=0)
    return {
        "checked_at": now.isoformat(),
        "jobs": jobs,
        "failure_reasons": [
            {"kind": kind, "reason": code, "count": count}
            for kind, code, count in failures
        ],
        "sources": sources,
        "budgets": [
            {
                "provider": budget.provider_key,
                "minute_used": budget.minute_used
                if budget.minute_start == minute
                else 0,
                "day_used": budget.day_used if budget.day_start == day else 0,
                "blocked_until": budget.blocked_until.isoformat()
                if budget.blocked_until and budget.blocked_until > now
                else None,
            }
            for budget in budgets
        ],
        "external_email": "disabled",
    }


async def prune_source(db: AsyncSession, source: NewsSource, now: datetime) -> int:
    # Keep existing identity, grants and publication evidence. The recorded
    # storage term of each row's grant defines its deadline even after revocation.
    dataset_id = source.scope.dataset_id
    await db.scalar(
        select(Dataset.id).where(Dataset.id == dataset_id).with_for_update()
    )
    rights = (
        await db.execute(
            select(DatasetRight.version, DatasetRight.retention_seconds).where(
                DatasetRight.dataset_id == dataset_id,
                DatasetRight.operation == "store",
                DatasetRight.decision == "allowed",
                DatasetRight.retention_seconds.is_not(None),
            )
        )
    ).all()
    table = cast(
        Table,
        (
            NewsItem.__table__
            if source.capability == "news"
            else ReportMetadata.__table__
            if source.capability == "reports"
            else ScheduledEvent.__table__
        ),
    )
    timestamp = (
        table.c.retrieved_at if source.capability == "news" else table.c.revalidated_at
    )
    expired = [
        and_(
            table.c.rights_version == version,
            timestamp <= now - timedelta(seconds=retention),
        )
        for version, retention in rights
        if retention is not None
    ]
    if not expired:
        return 0
    candidates = select(table.c.id).where(
        table.c.dataset_id == dataset_id, or_(*expired)
    )
    if source.capability == "events":
        # Remove the oldest revision first, even across a change in rights
        # versions, so an earlier schedule can never be resurrected by cleanup.
        older = table.alias()
        candidates = candidates.where(
            ~select(older.c.id)
            .where(
                older.c.dataset_id == dataset_id,
                older.c.source_id == table.c.source_id,
                older.c.revision < table.c.revision,
            )
            .exists()
        )
    deleted = await db.scalars(
        delete(table)
        .where(
            table.c.id.in_(
                candidates.order_by(timestamp, table.c.id).limit(BATCH_LIMIT)
            )
        )
        .returning(table.c.id)
    )
    return len(list(deleted))


async def run(command: str) -> int:
    settings = Settings.load()
    if not local(settings):
        raise CatalogUnavailable
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise CatalogUnavailable
        async with database.sessions.begin() as db:
            if command == "status":
                print(json.dumps(await diagnostics(db, settings), indent=2))
            else:
                now = await database_time(db)
                total = sum([await prune_source(db, source, now) for source in SOURCES])
                print(f"Expired metadata removed: {total}")
        return 0
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "prune-expired-metadata"))
    try:
        return asyncio.run(run(parser.parse_args().command))
    except CatalogUnavailable:
        print("Local operational scope or database is unavailable.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
