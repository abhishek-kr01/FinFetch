"""Bounded operations over existing provider, queue and permission records."""

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.admin import data
from finfetch.admin.accounts import record
from finfetch.db import Job
from finfetch.identity.service import IdentityError
from finfetch.market import alerts, financial_tables
from finfetch.market.alert_worker import KIND as ALERT_KIND
from finfetch.market.budget import locked_budget
from finfetch.market.contracts import Operation
from finfetch.market.fixtures import SyntheticCatalog
from finfetch.market.ingestion import KIND as CATALOG_KIND
from finfetch.market.ingestion import CatalogRequest, database_time, release
from finfetch.market.models import Dataset, Provider, ProviderBudget
from finfetch.market.sec_pilot import ISSUERS, SCOPE
from finfetch.market.sec_pilot import KIND as SEC_KIND
from finfetch.market.sec_pilot import PROVIDER as SEC_PROVIDER
from finfetch.market.service import CatalogUnavailable, require_catalog_right
from finfetch.settings import Settings

CLEANUP_KIND = "operational_cleanup"
INTERNAL_PROVIDER = "local-maintenance"
SCHEDULE_LOCK = 74551103
RETRY_CODES = frozenset(
    {
        "provider_timeout",
        "provider_connection",
        "provider_unavailable",
        "provider_throttled",
        "attempts_exhausted",
        "rights_unavailable",
        "source_storage_retry",
        "catalog_storage_retry",
        "sec_storage_retry",
        "alert_evaluation_failed",
        "cleanup_retry",
    }
)
RETRY_KINDS = (
    CATALOG_KIND,
    SEC_KIND,
    ALERT_KIND,
    "news-refresh",
    "report-refresh",
    "event-refresh",
    CLEANUP_KIND,
)


def provider_ref(provider: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"finfetch:provider:{provider}")


async def provider_rows(db: AsyncSession, key: str) -> tuple[Provider, list[Dataset]]:
    if data.provider_limits(key) is None:
        raise IdentityError(404, "provider_unavailable", "Provider unavailable.")
    datasets = list(
        await db.scalars(
            select(Dataset)
            .where(Dataset.provider_key == key, Dataset.id.in_(data.POLICIES))
            .order_by(Dataset.id)
            .with_for_update()
        )
    )
    provider = await db.get(Provider, key, with_for_update=True)
    if provider is None or not any(data.policy_for(row) for row in datasets):
        raise IdentityError(404, "provider_unavailable", "Provider unavailable.")
    return provider, datasets


async def suspend_provider(
    db: AsyncSession,
    settings: Settings,
    actor: UUID,
    key: str,
    enabled: bool,
    previous: bool,
    reason: str,
    request_id: str,
) -> None:
    provider, datasets = await provider_rows(db, key)
    if provider.enabled == enabled:
        return
    if provider.enabled != previous:
        raise IdentityError(
            409, "provider_changed", "Refresh the provider before trying again."
        )
    if enabled:
        qualified = False
        for dataset in datasets:
            policy = data.policy_for(dataset)
            if (
                policy
                and dataset.enabled
                and await data.grants_for(
                    db, settings, dataset, policy, lock=True, candidate_provider=True
                )
            ):
                qualified = True
        if not qualified:
            raise IdentityError(
                409,
                "provider_gated",
                "No configured dataset has current permission to resume.",
            )
    provider.enabled = enabled
    record(
        db,
        actor,
        "resume_provider" if enabled else "suspend_provider",
        "provider",
        provider_ref(key),
        reason,
        request_id,
        {"previous_enabled": previous, "enabled": enabled},
    )


async def change_budget(
    db: AsyncSession,
    actor: UUID,
    key: str,
    minute: int | None,
    day: int | None,
    previous_minute: int | None,
    previous_day: int | None,
    request_id: str,
) -> None:
    await provider_rows(db, key)
    maximum = data.provider_limits(key)
    if maximum is None:
        raise IdentityError(404, "provider_unavailable", "Provider unavailable.")
    if (minute is not None and not 1 <= minute <= maximum.per_minute) or (
        day is not None and not 1 <= day <= maximum.per_day
    ):
        raise IdentityError(
            409,
            "quota_exceeds_limit",
            "Choose limits within the approved application budget.",
        )
    budget = await locked_budget(db, key, await database_time(db))
    current = (budget.minute_override, budget.day_override)
    if current == (minute, day):
        return
    if current != (previous_minute, previous_day):
        raise IdentityError(
            409, "quota_changed", "Refresh the quota before trying again."
        )
    budget.minute_override, budget.day_override = minute, day
    record(
        db,
        actor,
        "change_quota",
        "provider",
        provider_ref(key),
        "quota_review",
        request_id,
        {
            "previous_minute": current[0],
            "previous_day": current[1],
            "minute": minute,
            "day": day,
        },
    )


def retry_candidate(kind: str, state: str, code: str | None, retries: int) -> bool:
    return (
        kind in RETRY_KINDS
        and state == "failed"
        and code in RETRY_CODES
        and retries == 0
    )


def cleanup_key(at: datetime) -> str:
    hour = at.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return f"{CLEANUP_KIND}:{hour.isoformat()}"


def valid_cleanup(job: Job) -> bool:
    try:
        hour = datetime.fromisoformat(job.payload["hour"])
        return (
            job.kind == CLEANUP_KIND
            and job.payload_version == 1
            and job.payload
            == {"provider_key": INTERNAL_PROVIDER, "hour": hour.isoformat()}
            and hour.tzinfo is not None
            and job.job_key == cleanup_key(hour)
            and hour.minute == hour.second == hour.microsecond == 0
        )
    except (KeyError, TypeError, ValueError):
        return False


async def validate_retry(
    db: AsyncSession, settings: Settings, job: Job, at: datetime
) -> str:
    if job.payload_version != 1 or not isinstance(job.payload, dict):
        raise CatalogUnavailable
    payload = job.payload
    provider = payload.get("provider_key")
    if job.kind == CLEANUP_KIND:
        if not valid_cleanup(job):
            raise CatalogUnavailable
        await db.execute(select(func.pg_advisory_xact_lock(SCHEDULE_LOCK)))
        if await db.scalar(
            select(Job.admin_ref)
            .where(
                Job.kind == CLEANUP_KIND,
                Job.admin_ref != job.admin_ref,
                Job.state.in_(("pending", "running")),
            )
            .limit(1)
        ):
            raise CatalogUnavailable
        return INTERNAL_PROVIDER
    if job.kind == CATALOG_KIND:
        try:
            request = CatalogRequest.model_validate(payload.get("request"))
        except ValidationError:
            raise CatalogUnavailable from None
        if provider != SyntheticCatalog.key or request.job_key != job.job_key:
            raise CatalogUnavailable
        selected = request.dataset_id
        policy = data.POLICIES.get(selected)
        if (
            policy is None
            or policy.market != request.market
            or policy.capability != "instruments"
        ):
            raise CatalogUnavailable
    elif job.kind == SEC_KIND:
        cik = payload.get("cik")
        day = at.astimezone(UTC).date().isoformat()
        if (
            provider != SEC_PROVIDER
            or type(cik) is not int
            or cik not in ISSUERS
            or payload.get("day") != day
            or job.job_key != f"{SEC_KIND}:{cik}:{day}"
        ):
            raise CatalogUnavailable
        selected = SCOPE.dataset_id
    elif job.kind == ALERT_KIND:
        market = payload.get("market")
        if provider != SyntheticCatalog.key or market not in ("US", "IN"):
            raise CatalogUnavailable
        try:
            observation = UUID(payload["observation_id"])
            if "cursor" in payload:
                UUID(payload["cursor"])
        except (KeyError, ValueError, TypeError, AttributeError):
            raise CatalogUnavailable from None
        if job.job_key != f"{ALERT_KIND}:{observation}":
            raise CatalogUnavailable
        selected = alerts.dataset_id(market)
    else:
        try:
            selected = UUID(payload["dataset_id"])
        except (KeyError, ValueError, TypeError, AttributeError):
            raise CatalogUnavailable from None
        source_policy = data.POLICIES.get(selected)
        source = source_policy.source if source_policy else None
        if (
            source is None
            or source.synthetic
            or job.kind != source.job_kind
            or provider != source.provider
            or not job.job_key.startswith(f"{source.job_kind}:{selected}:")
        ):
            raise CatalogUnavailable
        try:
            bucket = datetime.fromisoformat(job.job_key.rsplit(f"{selected}:", 1)[1])
            if bucket.tzinfo is None or bucket > at:
                raise ValueError
        except (ValueError, IndexError):
            raise CatalogUnavailable from None

    dataset = await db.get(Dataset, selected, with_for_update=True)
    policy = data.policy_for(dataset) if dataset else None
    if (
        dataset is None
        or policy is None
        or not dataset.enabled
        or policy.provider != provider
    ):
        raise CatalogUnavailable
    grants = await data.grants_for(db, settings, dataset, policy, lock=True)
    if not grants:
        raise CatalogUnavailable
    if job.kind == CATALOG_KIND and request.exchange_mic is not None:
        for operation in (Operation.FETCH, Operation.STORE):
            await require_catalog_right(
                db, settings, request.scope, operation, lock=True
            )
    if job.kind == SEC_KIND or policy.source is not None:
        if (
            type(payload.get("rights_version")) is not int
            or payload["rights_version"] != dataset.rights_version
        ):
            raise CatalogUnavailable
    if policy.source is not None:
        # An ongoing or newer refresh supersedes an old failed source bucket.
        competing = await db.scalar(
            select(Job.admin_ref)
            .where(
                Job.kind == job.kind,
                Job.payload["dataset_id"].as_string() == str(selected),
                Job.admin_ref != job.admin_ref,
                or_(Job.state.in_(("pending", "running")), Job.job_key > job.job_key),
            )
            .limit(1)
        )
        if competing:
            raise CatalogUnavailable
    if job.kind == ALERT_KIND:
        q = financial_tables.quotes.c
        retention = grants[Operation.STORE].retention_seconds
        if retention is None or not await db.scalar(
            select(q.id).where(
                q.id == observation,
                q.dataset_id == selected,
                q.rights_version == dataset.rights_version,
                q.source_ref == alerts.source_ref(policy.market),
                q.revision == 1,
                q.retrieved_at > at - timedelta(seconds=retention),
                q.retrieved_at <= at,
            )
        ):
            raise CatalogUnavailable
    return policy.provider


async def retry_job(
    db: AsyncSession,
    settings: Settings,
    actor: UUID,
    ref: UUID,
    attempts: int,
    request_id: str,
) -> bool:
    job = await db.scalar(
        select(Job).where(Job.admin_ref == ref).with_for_update(skip_locked=True)
    )
    if job is None:
        raise IdentityError(
            409, "job_unavailable", "Job unavailable or in use. Refresh jobs."
        )
    if job.manual_retries:
        return False
    if (
        not retry_candidate(job.kind, job.state, job.failure_code, job.manual_retries)
        or job.attempts != attempts
    ):
        raise IdentityError(
            409, "job_not_retryable", "This job is ineligible for retry. Refresh jobs."
        )
    at = await database_time(db)
    try:
        provider = await validate_retry(db, settings, job, at)
    except CatalogUnavailable:
        raise IdentityError(
            409,
            "job_gated",
            "Current job parameters, permissions or environment block retry.",
        ) from None
    budget = await db.get(ProviderBudget, provider)
    limits = data.provider_budget(provider, budget, at)
    next_at = max(at, job.run_at, limits.next_at if limits and limits.next_at else at)
    if next_at.year >= 9999:
        raise IdentityError(
            409, "provider_blocked", "Provider cooldown requires review."
        )
    # A single manual cycle can run the existing capped retry policy. The old
    # worker token is invalidated and no work executes in the request.
    job.manual_retries += 1
    job.attempts = 0
    job.run_at = next_at
    release(job, "pending")
    record(
        db,
        actor,
        "retry_job",
        "job",
        ref,
        "recovery_review",
        request_id,
        {"previous_attempts": attempts, "manual_retries": 1},
    )
    return True
