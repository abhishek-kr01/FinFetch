import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from random import uniform
from typing import Literal, Self, cast
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database, Job
from finfetch.market.budget import RequestLimits, defer_provider, reserve_request
from finfetch.market.catalog_store import store_catalog
from finfetch.market.contracts import (
    CatalogProvider,
    CatalogScope,
    CatalogSnapshot,
    MarketCode,
    Operation,
    Right,
)
from finfetch.market.fixtures import SyntheticCatalog
from finfetch.market.models import Dataset, Provider
from finfetch.market.provider_http import REQUEST_TIMEOUT, ProviderError
from finfetch.market.service import (
    CatalogUnavailable,
    local_catalog_enabled,
    require_catalog_right,
    validate_catalog,
)
from finfetch.settings import Settings

KIND = "catalog_ingestion"
MAX_ATTEMPTS = 5
LEASE_DURATION = timedelta(seconds=60)
SYNTHETIC_LIMITS = RequestLimits(per_minute=10, per_day=50)
type Outcome = Literal["idle", "deferred", "succeeded", "retry", "failed", "lease_lost"]


class CatalogRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    dataset_id: UUID
    market: MarketCode
    exchange_mic: str | None = Field(default=None, pattern=r"^[A-Z0-9]{4}$")
    start: date
    through: date
    backfill: bool = False

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if not 0 <= (self.through - self.start).days <= 3660:
            raise ValueError("Catalog window must span zero to 3660 days.")
        return self

    @property
    def scope(self) -> CatalogScope:
        return CatalogScope(self.dataset_id, self.market, self.exchange_mic)

    @property
    def job_key(self) -> str:
        mic = self.exchange_mic or "all"
        return (
            f"{KIND}:{self.dataset_id}:{self.market}:{mic}:{self.start}:{self.through}"
        )


@dataclass(frozen=True)
class Lease:
    job_key: str
    token: UUID


class LeaseExpired(Exception):
    pass


async def database_time(db: AsyncSession) -> datetime:
    return cast(datetime, await db.scalar(select(func.clock_timestamp())))


async def enqueue(
    db: AsyncSession, settings: Settings, request: CatalogRequest
) -> bool:
    fetch = await require_catalog_right(db, settings, request.scope, Operation.FETCH)
    store = await require_catalog_right(db, settings, request.scope, Operation.STORE)
    if fetch.version != store.version or fetch.provider_key != store.provider_key:
        raise CatalogUnavailable
    key = await db.scalar(
        insert(Job)
        .values(
            job_key=request.job_key,
            kind=KIND,
            payload={
                "provider_key": fetch.provider_key,
                "request": request.model_dump(mode="json"),
            },
        )
        .on_conflict_do_nothing()
        .returning(Job.job_key)
    )
    return key is not None


async def claim(
    database: Database,
    provider_key: str,
    *,
    kind: str = KIND,
    job_key: str | None = None,
    dataset_id: UUID | None = None,
    internal: bool = False,
) -> Lease | None:
    async with database.sessions.begin() as db:
        now = await database_time(db)
        if not internal and not await db.scalar(
            select(Provider.enabled).where(Provider.key == provider_key)
        ):
            return None
        query = select(Job).where(
            Job.kind == kind, Job.payload["provider_key"].as_string() == provider_key
        )
        if job_key is not None:
            query = query.where(Job.job_key == job_key)
        if dataset_id is not None:
            query = query.where(
                Job.payload["dataset_id"].as_string() == str(dataset_id)
            )
        job = await db.scalar(
            query.where(
                or_(
                    and_(Job.state == "pending", Job.run_at <= now),
                    and_(
                        Job.state == "running",
                        or_(Job.lease_until <= now, Job.lease_until.is_(None)),
                    ),
                ),
            )
            .order_by(Job.run_at, Job.job_key)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        token = uuid4()
        job.state = "running"
        job.lease_until = now + LEASE_DURATION
        job.lease_token = token
        return Lease(job.job_key, token)


async def owned_job(db: AsyncSession, lease: Lease, *, kind: str = KIND) -> Job | None:
    return await db.scalar(
        select(Job)
        .where(
            Job.job_key == lease.job_key,
            Job.kind == kind,
            Job.state == "running",
            Job.lease_token == lease.token,
            Job.lease_until > func.clock_timestamp(),
        )
        .with_for_update()
    )


def release(
    job: Job, state: Literal["pending", "succeeded", "failed"], code: str | None = None
) -> None:
    job.state = state
    job.failure_code = code
    job.lease_token = None
    job.lease_until = None


async def prepare_request(
    db: AsyncSession,
    settings: Settings,
    lease: Lease,
    provider: CatalogProvider,
    limits: RequestLimits,
) -> tuple[CatalogRequest, Right] | Outcome:
    job = await owned_job(db, lease)
    if job is None:
        return "lease_lost"
    if job.attempts >= MAX_ATTEMPTS:
        release(job, "failed", "attempts_exhausted")
        return "failed"
    try:
        request = CatalogRequest.model_validate(
            job.payload.get("request") if isinstance(job.payload, dict) else None
        )
        if (
            job.payload_version != 1
            or request.job_key != job.job_key
            or job.payload.get("provider_key") != provider.key
        ):
            raise ValueError("Unrecognized catalog job.")
    except (ValidationError, ValueError):
        release(job, "failed", "invalid_job")
        return "failed"

    try:
        fetch = await require_catalog_right(
            db, settings, request.scope, Operation.FETCH, lock=True
        )
        grant = await require_catalog_right(
            db, settings, request.scope, Operation.STORE, lock=True
        )
        if fetch.version != grant.version or grant.provider_key != provider.key:
            raise CatalogUnavailable
    except CatalogUnavailable:
        release(job, "failed", "rights_unavailable")
        return "failed"

    blocked_until = await reserve_request(
        db, provider.key, limits, await database_time(db), backfill=request.backfill
    )
    if blocked_until is not None:
        job.run_at = blocked_until
        release(job, "pending", "provider_budget")
        return "deferred"

    now = await database_time(db)
    if job.lease_until is None or job.lease_until <= now:
        return "lease_lost"
    job.lease_until = now + LEASE_DURATION
    job.attempts += 1
    return request, grant


async def record_failure(
    database: Database,
    lease: Lease,
    provider_key: str,
    error: ProviderError,
    *,
    kind: str = KIND,
) -> Outcome:
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease, kind=kind)
        if job is None:
            return "lease_lost"
        if error.code == "retry_after_outside_limit":
            # A delay outside the automatic policy requires an operator review.
            await defer_provider(db, provider_key, datetime.max.replace(tzinfo=UTC))
        if error.retryable:
            now = await database_time(db)
            delay = timedelta(seconds=2**job.attempts + uniform(0, 1))
            if error.code == "provider_throttled" or error.retry_after is not None:
                delay = max(delay, error.retry_after or timedelta(seconds=30))
                await defer_provider(db, provider_key, now + delay)
            if job.attempts < MAX_ATTEMPTS:
                job.run_at = now + delay
                release(job, "pending", error.code)
                return "retry"
        release(job, "failed", error.code)
        return "failed"


async def complete(
    database: Database,
    settings: Settings,
    lease: Lease,
    request: CatalogRequest,
    grant: Right,
    snapshot: CatalogSnapshot,
) -> Outcome:
    async with database.sessions.begin() as db:
        job = await owned_job(db, lease)
        if job is None:
            return "lease_lost"

        # Serialize catalog writes for this dataset. No provider I/O occurs in this transaction.
        await db.scalar(
            select(Dataset.id).where(Dataset.id == request.dataset_id).with_for_update()
        )
        if job.lease_until is None or job.lease_until <= await database_time(db):
            return "lease_lost"

        try:
            fetch = await require_catalog_right(
                db, settings, request.scope, Operation.FETCH, lock=True
            )
            current = await require_catalog_right(
                db, settings, request.scope, Operation.STORE, lock=True
            )
            if current != grant or fetch.version != grant.version:
                raise CatalogUnavailable
        except CatalogUnavailable:
            release(job, "failed", "rights_unavailable")
            return "failed"

        try:
            async with db.begin_nested():
                await validate_catalog(db, request.scope, snapshot)
                await store_catalog(
                    db, request.scope, snapshot, grant, request.start, request.through
                )
                if job.lease_until <= await database_time(db):
                    raise LeaseExpired
        except LeaseExpired:
            return "lease_lost"
        except (CatalogUnavailable, IntegrityError):
            release(job, "failed", "invalid_catalog")
            return "failed"

        release(job, "succeeded")
        return "succeeded"


async def run_one(
    database: Database,
    settings: Settings,
    provider: CatalogProvider | None = None,
    limits: RequestLimits = SYNTHETIC_LIMITS,
) -> Outcome:
    if not local_catalog_enabled(settings):
        raise CatalogUnavailable
    adapter = SyntheticCatalog() if provider is None else provider
    lease = await claim(database, adapter.key)
    if lease is None:
        return "idle"
    async with database.sessions.begin() as db:
        prepared = await prepare_request(db, settings, lease, adapter, limits)
    if isinstance(prepared, str):
        return prepared
    request, grant = prepared

    try:
        # Network work is bounded well below the lease and happens after commit.
        async with asyncio.timeout(REQUEST_TIMEOUT):
            snapshot = await adapter.list_instruments(
                request.market, request.exchange_mic
            )
    except TimeoutError:
        return await record_failure(
            database,
            lease,
            adapter.key,
            ProviderError("provider_timeout", retryable=True),
        )
    except ProviderError as exc:
        return await record_failure(database, lease, adapter.key, exc)

    try:
        return await complete(database, settings, lease, request, grant, snapshot)
    except SQLAlchemyError:
        return await record_failure(
            database,
            lease,
            adapter.key,
            ProviderError("catalog_storage_retry", retryable=True),
        )
