"""Run the opt-in EDGAR pilot on isolated loopback PostgreSQL."""

import argparse
import asyncio
from collections.abc import Sequence
from datetime import UTC, date, timedelta

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database, Job
from finfetch.market import financial_tables as tables
from finfetch.market.budget import RequestLimits, reserve_request
from finfetch.market.contracts import Operation
from finfetch.market.financial_store import (
    InvalidFinancialData,
    fact_key,
    store_revision,
    values,
)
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
    Issuer,
    IssuerIdentifier,
    Market,
    Provider,
)
from finfetch.market.provider_http import REQUEST_TIMEOUT, ProviderError, read_json
from finfetch.market.sec_pilot import (
    ATTRIBUTION,
    EVIDENCE,
    ISSUERS,
    KIND,
    PROVIDER,
    SCOPE,
    observations,
)
from finfetch.market.sec_probe import SEC_ORIGIN, SecProbeSettings
from finfetch.market.service import (
    SEC_CAPABILITY,
    SEC_FEED,
    SEC_OPERATIONS,
    CatalogUnavailable,
    local_sec_enabled,
    require_catalog_right,
)
from finfetch.settings import Settings

LIMITS = RequestLimits(per_minute=20, per_day=60)


async def bootstrap(db: AsyncSession) -> None:
    """Insert one bounded grant. Repeat execution never renews or reinstates it."""
    now = await database_time(db)
    await db.execute(
        insert(Market)
        .values(code="US", name="United States", currency="USD")
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(Provider)
        .values(
            key=PROVIDER, name="SEC EDGAR", plan="Free public filings", enabled=True
        )
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(Dataset)
        .values(
            id=SCOPE.dataset_id,
            provider_key=PROVIDER,
            key="us-annual-pilot",
            capability=SEC_CAPABILITY,
            market_code=SCOPE.market,
            feed_scope=SEC_FEED,
            enabled=True,
        )
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(DatasetRight)
        .values(
            [
                {
                    "dataset_id": SCOPE.dataset_id,
                    "version": 1,
                    "operation": operation.value,
                    "decision": "allowed",
                    "evidence_ref": EVIDENCE,
                    "terms_version": "bounded-us-filing-facts-v1",
                    "reviewer": "FinFetch pre-M4A pilot",
                    "reviewed_at": now,
                    "expires_at": now + timedelta(days=30),
                    "retention_seconds": 30 * 86400
                    if operation == Operation.STORE
                    else None,
                    "attribution": ATTRIBUTION,
                }
                for operation in SEC_OPERATIONS
            ]
        )
        .on_conflict_do_nothing()
    )


def job_key(cik: int, day: date) -> str:
    return f"{KIND}:{cik}:{day.isoformat()}"


async def checked_version(db: AsyncSession, settings: Settings) -> int:
    rights = [
        await require_catalog_right(
            db,
            settings,
            SCOPE,
            operation,
            capability=SEC_CAPABILITY,
            feed_scope=SEC_FEED,
            lock=True,
        )
        for operation in (Operation.FETCH, Operation.STORE)
    ]
    if not all(
        right.provider_key == PROVIDER and right.version == rights[0].version
        for right in rights
    ):
        raise CatalogUnavailable
    return rights[0].version


async def enqueue(db: AsyncSession, settings: Settings, cik: int) -> bool:
    if cik not in ISSUERS or not local_sec_enabled(settings):
        raise CatalogUnavailable
    await bootstrap(db)
    version = await checked_version(db, settings)
    day = (await database_time(db)).astimezone(UTC).date()
    key = await db.scalar(
        insert(Job)
        .values(
            job_key=job_key(cik, day),
            kind=KIND,
            payload={
                "provider_key": PROVIDER,
                "cik": cik,
                "day": day.isoformat(),
                "rights_version": version,
            },
        )
        .on_conflict_do_nothing()
        .returning(Job.job_key)
    )
    return key is not None


class BudgetDeferred(Exception):
    pass


async def run_one(
    database: Database,
    settings: Settings,
    client: httpx.AsyncClient,
    *,
    requested_key: str | None = None,
) -> Outcome:
    if (
        not local_sec_enabled(settings)
        or str(client.base_url).rstrip("/") != SEC_ORIGIN
    ):
        raise CatalogUnavailable
    lease = await claim(database, PROVIDER, kind=KIND, job_key=requested_key)
    if lease is None:
        return "idle"
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease, kind=KIND)
        if job is None:
            return "lease_lost"
        cik, day, version = (
            job.payload.get(key) for key in ("cik", "day", "rights_version")
        )
        now = await database_time(db)
        if (
            type(cik) is not int
            or cik not in ISSUERS
            or job.payload_version != 1
            or job.job_key != f"{KIND}:{cik}:{day}"
            or type(version) is not int
            or day != now.astimezone(UTC).date().isoformat()
        ):
            release(job, "failed", "invalid_or_expired_job")
            return "failed"
        if job.attempts >= MAX_ATTEMPTS:
            release(job, "failed", "attempts_exhausted")
            return "failed"
    issuer = ISSUERS[cik]
    first = True

    async def fetch(path: str) -> bytes:
        nonlocal first
        if not first:
            await asyncio.sleep(1)
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=KIND)
            if job is None:
                raise LeaseExpired
            if await checked_version(db, settings) != version:
                raise CatalogUnavailable
            now = await database_time(db)
            blocked = await reserve_request(db, PROVIDER, LIMITS, now, backfill=False)
            if blocked is None:
                job.lease_until = now + LEASE_DURATION
                if first:
                    job.attempts += 1
            else:
                job.run_at = blocked
                release(job, "pending", "provider_budget")
        if blocked is not None:
            raise BudgetDeferred
        first = False
        return await read_json(client, path)

    try:
        filing, facts = await observations(issuer, fetch)
        async with database.sessions.begin() as db:
            job = await owned_job(db, lease, kind=KIND)
            if job is None:
                raise LeaseExpired
            await db.scalar(
                select(Dataset.id)
                .where(Dataset.id == SCOPE.dataset_id)
                .with_for_update()
            )
            if await checked_version(db, settings) != version:
                raise CatalogUnavailable
            now = await database_time(db)
            if filing.published_at > now:
                raise ProviderError("unverified_filing")
            await db.execute(
                insert(Issuer)
                .values(
                    id=issuer.issuer_id, mode="real", name=issuer.name, domicile="US"
                )
                .on_conflict_do_nothing()
            )
            await db.execute(
                insert(IssuerIdentifier)
                .values(
                    mode="real",
                    namespace="sec_cik",
                    value=str(cik),
                    issuer_id=issuer.issuer_id,
                )
                .on_conflict_do_nothing()
            )
            identity = await db.scalar(
                select(IssuerIdentifier.issuer_id)
                .join(Issuer, Issuer.id == IssuerIdentifier.issuer_id)
                .where(
                    IssuerIdentifier.mode == "real",
                    IssuerIdentifier.namespace == "sec_cik",
                    IssuerIdentifier.value == str(cik),
                    Issuer.domicile == "US",
                )
            )
            if identity != issuer.issuer_id:
                raise InvalidFinancialData("CIK conflicts with recorded identity.")
            filing_fields = values(filing, exclude={"amended_accession"})
            await store_revision(
                db,
                tables.filings,
                ("accession", "revision"),
                filing_fields,
                SCOPE,
                version,
                now,
                revalidate=True,
                feed_scope=SEC_FEED,
            )
            filing_id = await db.scalar(
                select(tables.filings.c.id).filter_by(
                    dataset_id=SCOPE.dataset_id,
                    issuer_id=issuer.issuer_id,
                    accession=filing.accession,
                    revision=filing.revision,
                )
            )
            for fact in facts:
                fields = {
                    **values(fact, exclude={"filing_accession", "filing_revision"}),
                    "filing_id": filing_id,
                    "fact_key": fact_key(fact),
                }
                await store_revision(
                    db,
                    tables.facts,
                    ("filing_id", "fact_key", "revision"),
                    fields,
                    SCOPE,
                    version,
                    now,
                    revalidate=True,
                    feed_scope=SEC_FEED,
                )
            if job.lease_until is None or job.lease_until <= await database_time(db):
                raise LeaseExpired
            release(job, "succeeded")
        return "succeeded"
    except BudgetDeferred:
        return "deferred"
    except LeaseExpired:
        return "lease_lost"
    except SQLAlchemyError:
        return await record_failure(
            database,
            lease,
            PROVIDER,
            ProviderError("sec_storage_retry", retryable=True),
            kind=KIND,
        )
    except (ProviderError, CatalogUnavailable, InvalidFinancialData) as failure:
        error = (
            failure
            if isinstance(failure, ProviderError)
            else ProviderError(
                "rights_unavailable"
                if isinstance(failure, CatalogUnavailable)
                else "conflicting_revision"
            )
        )
        return await record_failure(database, lease, PROVIDER, error, kind=KIND)


async def live(cik: int) -> int:
    settings = Settings.load()
    contact = SecProbeSettings().sec_contact_email
    if not local_sec_enabled(settings) or contact is None:
        raise CatalogUnavailable
    database = Database(settings.database)
    try:
        async with database.sessions.begin() as db:
            scheduled = await enqueue(db, settings, cik)
            key = job_key(cik, (await database_time(db)).astimezone(UTC).date())
        print(
            f"CIK {cik}: {'queued' if scheduled else 'already queued for this UTC day'}"
        )
        async with httpx.AsyncClient(
            base_url=SEC_ORIGIN,
            headers={
                "User-Agent": f"FinFetch {contact.get_secret_value()}",
                "Accept": "application/json",
            },
            timeout=REQUEST_TIMEOUT,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        ) as client:
            outcome = await run_one(database, settings, client, requested_key=key)
        async with database.sessions.begin() as db:
            job = await db.get(Job, key)
            if job is None:
                raise CatalogUnavailable
            print(
                f"CIK {cik}: {job.state}; {job.failure_code or 'no error'} (worker: {outcome})"
            )
            return 0 if job.state == "succeeded" else 1
    finally:
        await database.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cik", type=int, choices=sorted(ISSUERS))
    parser.add_argument(
        "--live",
        required=True,
        action="store_true",
        help="Use the configured contact to access SEC",
    )
    args = parser.parse_args(argv)
    try:
        return asyncio.run(live(args.cik))
    except (CatalogUnavailable, ValidationError, SQLAlchemyError):
        print(
            "Pilot unavailable. Check the local opt-in, isolated PostgreSQL, grants and SEC contact configuration."
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
