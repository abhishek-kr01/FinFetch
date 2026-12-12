"""Run one bounded batch of queued V2 account purges."""

import argparse
import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from finfetch.db import Database, Job
from finfetch.identity.models import PURGE_KIND, Account
from finfetch.settings import Settings

MAX_BATCH_SIZE = 100
logger = logging.getLogger("finfetch.identity.purge")


@dataclass(frozen=True)
class PurgeResult:
    purged: int
    already_absent: int
    invalid: int


def target(job: Job) -> UUID | None:
    if job.payload_version != 1 or not isinstance(job.payload, dict):
        return None
    raw = job.payload.get("account_id")
    if not isinstance(raw, str) or len(raw) != 36:
        return None
    try:
        account_id = UUID(raw)
    except ValueError:
        return None
    if job.job_key != f"account-purge:{account_id}":
        return None
    return account_id


async def purge_accounts(database: Database, limit: int = 25) -> PurgeResult:
    if not 1 <= limit <= MAX_BATCH_SIZE:
        raise ValueError(f"Batch size must be between 1 and {MAX_BATCH_SIZE}.")
    purged = absent = invalid = 0
    async with database.sessions.begin() as db:
        await db.execute(text("SET LOCAL lock_timeout = '2s'"))
        await db.execute(text("SET LOCAL statement_timeout = '10s'"))
        jobs = await db.scalars(
            select(Job)
            .where(
                Job.kind == PURGE_KIND, Job.state == "pending", Job.run_at <= func.now()
            )
            .order_by(Job.run_at, Job.job_key)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        # A batch either commits both account and job deletion or leaves jobs retryable.
        for job in jobs:
            account_id = target(job)
            account = (
                await db.get(Account, account_id, with_for_update=True)
                if account_id is not None
                else None
            )
            if account_id is None or (
                account is not None and account.deleting_at is None
            ):
                job.state = "failed"
                job.attempts += 1
                job.payload = {}
                invalid += 1
                continue
            if account is None:
                absent += 1
            else:
                # Current V2 private records reference accounts with ON DELETE CASCADE.
                await db.delete(account)
                purged += 1
            await db.delete(job)
    return PurgeResult(purged, absent, invalid)


async def run(limit: int) -> PurgeResult:
    database = Database(Settings.load().database)
    try:
        if not await database.ready():
            raise RuntimeError(
                "The V2 database is unavailable or its schema is out of date."
            )
        return await purge_accounts(database, limit)
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=25)
    limit = parser.parse_args().limit
    if not 1 <= limit <= MAX_BATCH_SIZE:
        parser.error(f"--limit must be between 1 and {MAX_BATCH_SIZE}")
    try:
        result = asyncio.run(run(limit))
    except (ValidationError, RuntimeError, SQLAlchemyError, OSError) as exc:
        logger.error("event=account_purge_failed error_type=%s", type(exc).__name__)
        return 1
    print(
        f"Purged: {result.purged}. Already absent: {result.already_absent}. Failed validation: {result.invalid}."
    )
    return int(result.invalid > 0)


if __name__ == "__main__":
    raise SystemExit(main())
