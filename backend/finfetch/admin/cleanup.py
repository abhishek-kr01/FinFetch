"""Schedule and execute one bounded local maintenance batch using the durable queue."""

import argparse
import asyncio
import logging
from datetime import UTC, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.admin.access import enabled
from finfetch.admin.accounts import record
from finfetch.admin.recovery import (
    CLEANUP_KIND,
    INTERNAL_PROVIDER,
    SCHEDULE_LOCK,
    cleanup_key,
    valid_cleanup,
)
from finfetch.ai.attachments import cleanup as attachment_cleanup
from finfetch.db import Database, Job
from finfetch.identity.purge import purge_accounts
from finfetch.identity.service import IdentityError
from finfetch.market.ingestion import (
    LEASE_DURATION,
    MAX_ATTEMPTS,
    Lease,
    claim,
    database_time,
    owned_job,
    release,
)
from finfetch.market.maintenance import SOURCES, prune_source
from finfetch.settings import Settings

logger = logging.getLogger("finfetch.admin.cleanup")


async def schedule(db: AsyncSession, actor: UUID | None, request_id: str) -> bool:
    await db.execute(select(func.pg_advisory_xact_lock(SCHEDULE_LOCK)))
    if await db.scalar(
        select(Job.admin_ref)
        .where(Job.kind == CLEANUP_KIND, Job.state.in_(("pending", "running")))
        .limit(1)
    ):
        return False
    at = await database_time(db)
    hour = at.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    ref = await db.scalar(
        insert(Job)
        .values(
            job_key=cleanup_key(hour),
            kind=CLEANUP_KIND,
            payload={"provider_key": INTERNAL_PROVIDER, "hour": hour.isoformat()},
            run_at=at,
        )
        .on_conflict_do_nothing()
        .returning(Job.admin_ref)
    )
    if ref is None:
        return False
    record(db, actor, "schedule_cleanup", "job", ref, "retention_cleanup", request_id)
    return True


async def renew(database: Database, lease: Lease) -> bool:
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease, kind=CLEANUP_KIND)
        if job is None:
            return False
        job.lease_until = await database_time(db) + LEASE_DURATION
        return True


async def run_one(database: Database, settings: Settings) -> str:
    if not enabled(settings):
        raise IdentityError(404, "admin_unavailable", "Administration is unavailable.")
    lease = await claim(database, INTERNAL_PROVIDER, kind=CLEANUP_KIND, internal=True)
    if lease is None:
        return "idle"
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease, kind=CLEANUP_KIND)
        if job is None:
            return "lease_lost"
        if not valid_cleanup(job):
            release(job, "failed", "invalid_job")
            return "failed"
        if job.attempts >= MAX_ATTEMPTS:
            release(job, "failed", "attempts_exhausted")
            return "failed"
        job.attempts += 1
        cutoff = await database_time(db)
    try:
        # Each existing bounded handler commits independently. Replaying a
        # partially completed batch is safe and never widens its deletion scope.
        purged = await purge_accounts(database)
        if not await renew(database, lease):
            return "lease_lost"
        files = await attachment_cleanup(settings, cutoff)
        if not await renew(database, lease):
            return "lease_lost"
        metadata = 0
        for source in SOURCES:
            async with database.sessions.begin() as db:
                job = await owned_job(db, lease, kind=CLEANUP_KIND)
                if job is None:
                    return "lease_lost"
                metadata += await prune_source(db, source, cutoff)
                job.lease_until = await database_time(db) + LEASE_DURATION
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=CLEANUP_KIND)
            if job is None:
                return "lease_lost"
            release(job, "succeeded")
        logger.info(
            "event=cleanup_completed accounts=%s invalid_purge_jobs=%s files=%s metadata=%s",
            purged.purged,
            purged.invalid,
            files,
            metadata,
        )
        return "succeeded"
    except (SQLAlchemyError, OSError):
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=CLEANUP_KIND)
            if job is None:
                return "lease_lost"
            if job.attempts >= MAX_ATTEMPTS:
                release(job, "failed", "cleanup_retry")
                return "failed"
            job.run_at = await database_time(db) + timedelta(seconds=2**job.attempts)
            release(job, "pending", "cleanup_retry")
            return "retry"


async def run(command: str) -> int:
    settings = Settings.load()
    if not enabled(settings):
        raise IdentityError(404, "admin_unavailable", "Administration is unavailable.")
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise IdentityError(
                503, "not_ready", "Apply migrations to the isolated database first."
            )
        if command in ("schedule", "tick"):
            async with database.sessions.begin() as db:
                scheduled = await schedule(db, None, uuid4().hex)
            print(
                "Cleanup queued."
                if scheduled
                else "Cleanup already queued or scheduled this hour."
            )
            if command == "schedule":
                return 0
        result = await run_one(database, settings)
        print(f"Cleanup outcome: {result}")
        return int(result == "failed")
    finally:
        await database.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("schedule", "run", "tick"))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        raise SystemExit(asyncio.run(run(parser.parse_args().command)))
    except (IdentityError, SQLAlchemyError, OSError, ValueError):
        raise SystemExit(
            "Local cleanup unavailable. Review configuration and queue status."
        ) from None


if __name__ == "__main__":
    main()
