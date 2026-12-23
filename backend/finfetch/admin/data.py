"""Read operational data and guard changes through the existing rights policy."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Table, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.admin.accounts import record
from finfetch.identity.service import IdentityError
from finfetch.market import alerts, financial_tables
from finfetch.market.budget import RequestLimits, effective_limits
from finfetch.market.contracts import CatalogScope, MarketCode, Operation, Right
from finfetch.market.financial_fixtures import financial_dataset_id
from finfetch.market.financial_store import CAPABILITY
from finfetch.market.fixtures import SyntheticCatalog, dataset_id
from finfetch.market.ingestion import SYNTHETIC_LIMITS
from finfetch.market.maintenance import SOURCES
from finfetch.market.models import Dataset, InstrumentSymbol, Provider, ProviderBudget
from finfetch.market.news import source_status
from finfetch.market.news_sources import NewsSource
from finfetch.market.news_worker import LIMITS as NEWS_LIMITS
from finfetch.market.sec_pilot import PROVIDER as SEC_PROVIDER
from finfetch.market.sec_pilot import SCOPE as SEC_SCOPE
from finfetch.market.sec_worker import LIMITS as SEC_LIMITS
from finfetch.market.service import (
    SEC_CAPABILITY,
    SEC_FEED,
    CatalogUnavailable,
    require_catalog_right,
)
from finfetch.settings import Settings

CORE = (Operation.STORE, Operation.PRIVATE_DISPLAY)
CATALOG_OPERATIONS = (Operation.FETCH, *CORE)
FINANCIAL_OPERATIONS = (*CORE, Operation.DERIVE)


@dataclass(frozen=True)
class Policy:
    provider: str
    market: MarketCode
    capability: str
    feed: str
    operations: tuple[Operation, ...]
    source: NewsSource | None = None
    observations: Table | None = None


POLICIES = {
    source.scope.dataset_id: Policy(
        source.provider,
        source.market,
        source.capability,
        source.feed_scope,
        (
            Operation.FETCH,
            *CORE,
            Operation.CACHE,
            *((Operation.PUBLIC_DISPLAY,) if not source.synthetic else ()),
        ),
        source=source,
    )
    for source in SOURCES
}
MARKETS: tuple[MarketCode, ...] = ("US", "IN")
for market in MARKETS:
    POLICIES[dataset_id(market)] = Policy(
        SyntheticCatalog.key, market, "instruments", "synthetic", CATALOG_OPERATIONS
    )
    POLICIES[financial_dataset_id(market)] = Policy(
        SyntheticCatalog.key,
        market,
        CAPABILITY,
        "synthetic",
        FINANCIAL_OPERATIONS,
        observations=financial_tables.filings,
    )
    POLICIES[alerts.dataset_id(market)] = Policy(
        SyntheticCatalog.key,
        market,
        CAPABILITY,
        "synthetic",
        FINANCIAL_OPERATIONS,
        observations=financial_tables.quotes,
    )
POLICIES[SEC_SCOPE.dataset_id] = Policy(
    SEC_PROVIDER,
    "US",
    SEC_CAPABILITY,
    SEC_FEED,
    CATALOG_OPERATIONS,
    observations=financial_tables.filings,
)


class Budget(BaseModel):
    minute_used: int
    minute_limit: int
    day_used: int
    day_limit: int
    next_at: datetime | None
    maximum_minute: int
    maximum_day: int
    minute_override: int | None = None
    day_override: int | None = None


class ProviderRow(BaseModel):
    key: str
    name: str
    enabled: bool
    budget: Budget | None
    can_suspend: bool = False
    can_resume: bool = False


class DatasetRow(BaseModel):
    id: UUID
    key: str
    market: str
    provider: str
    capability: str
    mode: Literal["fixture", "pilot", "unqualified"]
    configured: bool
    rights_verified: bool
    required_operations: list[Operation]
    status: Literal[
        "disabled",
        "gated",
        "available",
        "unavailable",
        "stale",
        "failed",
        "quota_deferred",
    ]
    checked_source_at: datetime | None = None
    latest_observation_at: datetime | None = None
    observation_kind: Literal["filing_publication", "quote_as_of"] | None = None
    can_toggle: bool


class DataView(BaseModel):
    providers: list[ProviderRow]
    datasets: list[DatasetRow]
    next_offset: int | None


def policy_for(row: Dataset) -> Policy | None:
    policy = POLICIES.get(row.id)
    if policy and (
        row.provider_key,
        row.market_code,
        row.capability,
        row.feed_scope,
        row.exchange_mic,
    ) == (policy.provider, policy.market, policy.capability, policy.feed, None):
        return policy
    return None


async def grants_for(
    db: AsyncSession,
    settings: Settings,
    dataset: Dataset,
    policy: Policy,
    *,
    lock: bool = False,
    candidate_provider: bool = False,
) -> dict[Operation, Right]:
    if policy.feed == "synthetic" and not settings.research_fixtures:
        return {}
    if dataset.id == alerts.dataset_id(policy.market) and not alerts.enabled(settings):
        return {}
    result = {}
    for operation in policy.operations:
        try:
            result[operation] = await require_catalog_right(
                db,
                settings,
                CatalogScope(dataset.id, policy.market),
                operation,
                capability=policy.capability,
                feed_scope=policy.feed,
                lock=lock,
                candidate_enablement=True,
                candidate_provider_enablement=candidate_provider,
            )
        except CatalogUnavailable:
            return {}
    return result


def provider_limits(provider: str) -> RequestLimits | None:
    # SEC's filings and fundamentals workers share a counter with different limits.
    # Display the lower application budget, without implying an upstream quota.
    return (
        SYNTHETIC_LIMITS
        if provider == SyntheticCatalog.key
        else RequestLimits(
            min(SEC_LIMITS.per_minute, NEWS_LIMITS.per_minute),
            min(SEC_LIMITS.per_day, NEWS_LIMITS.per_day),
        )
        if provider == SEC_PROVIDER
        else NEWS_LIMITS
        if any(source.provider == provider for source in SOURCES)
        else None
    )


def provider_budget(
    provider: str, counters: ProviderBudget | None, at: datetime
) -> Budget | None:
    maximum = provider_limits(provider)
    if maximum is None:
        return None
    limits = effective_limits(maximum, counters)
    minute = at.astimezone(UTC).replace(second=0, microsecond=0)
    day = minute.replace(hour=0, minute=0)
    minute_used = (
        counters.minute_used if counters and counters.minute_start == minute else 0
    )
    day_used = counters.day_used if counters and counters.day_start == day else 0
    deadlines = []
    if counters and counters.blocked_until and counters.blocked_until > at:
        deadlines.append(counters.blocked_until)
    if minute_used >= limits.per_minute:
        deadlines.append(minute + timedelta(minutes=1))
    if day_used >= limits.per_day:
        deadlines.append(day + timedelta(days=1))
    return Budget(
        minute_used=minute_used,
        minute_limit=limits.per_minute,
        day_used=day_used,
        day_limit=limits.per_day,
        next_at=max(deadlines, default=None),
        maximum_minute=maximum.per_minute,
        maximum_day=maximum.per_day,
        minute_override=counters.minute_override if counters else None,
        day_override=counters.day_override if counters else None,
    )


async def view(
    db: AsyncSession, settings: Settings, at: datetime, offset: int, limit: int
) -> DataView:
    candidates = (
        await db.execute(
            select(Dataset, Provider, ProviderBudget)
            .join(Provider, Dataset.provider_key == Provider.key)
            .outerjoin(ProviderBudget, Provider.key == ProviderBudget.provider_key)
            .order_by(Dataset.market_code, Dataset.key, Dataset.id)
            .offset(offset)
            .limit(limit + 1)
        )
    ).all()
    providers: dict[str, ProviderRow] = {}
    items = []
    for dataset, provider, counters in candidates[:limit]:
        policy = policy_for(dataset)
        budget = provider_budget(provider.key, counters, at) if policy else None
        if provider.key not in providers or (
            policy is not None and providers[provider.key].budget is None
        ):
            providers[provider.key] = ProviderRow(
                key=provider.key,
                name=provider.name,
                enabled=provider.enabled,
                budget=budget,
                can_suspend=bool(policy and provider.enabled),
            )
        row = DatasetRow(
            id=dataset.id,
            key=dataset.key if policy else "Unqualified dataset",
            market=dataset.market_code,
            provider=provider.name,
            capability=policy.capability if policy else "unqualified",
            mode="unqualified",
            configured=dataset.enabled,
            rights_verified=False,
            required_operations=[],
            status="gated",
            can_toggle=False,
        )
        items.append(row)
        if policy is None:
            continue
        row.mode = "fixture" if policy.feed == "synthetic" else "pilot"
        grants = await grants_for(db, settings, dataset, policy)
        if (
            not provider.enabled
            and dataset.enabled
            and not providers[provider.key].can_resume
        ):
            providers[provider.key].can_resume = bool(
                await grants_for(db, settings, dataset, policy, candidate_provider=True)
            )
        row.required_operations = list(policy.operations)
        row.rights_verified = bool(grants)
        row.can_toggle = dataset.enabled or bool(grants)
        if not dataset.enabled:
            row.status = "disabled" if grants else "gated"
        elif not grants:
            row.status = "gated"
        else:
            row.status = "unavailable"
            retention = grants[Operation.STORE].retention_seconds
            if policy.source and retention is not None:
                cache = grants[Operation.CACHE].retention_seconds
                status = await source_status(
                    db,
                    policy.source,
                    at,
                    True,
                    retained_since=at
                    - timedelta(seconds=min(retention, cache or retention)),
                )
                row.checked_source_at = status.last_success_at
                row.status = "available" if status.status == "fresh" else status.status
            elif retention is not None:
                checked_at: ColumnElement[datetime]
                if policy.observations is None:
                    columns = InstrumentSymbol.__table__.c
                    checked_at = columns.recorded_at
                else:
                    columns = policy.observations.c
                    checked_at = func.coalesce(
                        columns.revalidated_at, columns.retrieved_at
                    )
                row.checked_source_at = await db.scalar(
                    select(func.max(checked_at)).where(
                        columns.dataset_id == dataset.id,
                        columns.rights_version == dataset.rights_version,
                        checked_at <= at,
                    )
                )
                if row.checked_source_at is not None:
                    row.status = (
                        "available"
                        if row.checked_source_at > at - timedelta(seconds=retention)
                        else "stale"
                    )
                if policy.observations is not None:
                    if policy.observations is financial_tables.quotes:
                        row.observation_kind = "quote_as_of"
                        observation_at = columns.as_of
                    else:
                        row.observation_kind = "filing_publication"
                        observation_at = columns.published_at
                    row.latest_observation_at = await db.scalar(
                        select(func.max(observation_at)).where(
                            columns.dataset_id == dataset.id,
                            columns.rights_version == dataset.rights_version,
                            checked_at <= at,
                            checked_at > at - timedelta(seconds=retention),
                            columns.published_at <= at,
                            observation_at <= at,
                        )
                    )
            if budget and budget.next_at is not None and row.status == "unavailable":
                row.status = "quota_deferred"
    return DataView(
        providers=list(providers.values()),
        datasets=items,
        next_offset=offset + limit if len(candidates) > limit else None,
    )


async def toggle(
    db: AsyncSession,
    settings: Settings,
    actor: UUID,
    target: UUID,
    enable: bool,
    previous: bool,
    reason: str,
    request_id: str,
) -> None:
    dataset = await db.get(Dataset, target, with_for_update=True)
    if dataset is None:
        raise IdentityError(404, "dataset_not_found", "Dataset unavailable.")
    policy = policy_for(dataset)
    if policy is None or (
        enable and not await grants_for(db, settings, dataset, policy, lock=True)
    ):
        raise IdentityError(
            409,
            "dataset_gated",
            "Current source permissions or environment settings block this change.",
        )
    if dataset.enabled == enable:
        return
    if dataset.enabled != previous:
        raise IdentityError(
            409,
            "dataset_changed",
            "Dataset configuration changed. Refresh before trying again.",
        )
    dataset.enabled = enable
    record(
        db,
        actor,
        "enable_dataset" if enable else "disable_dataset",
        "dataset",
        target,
        reason,
        request_id,
    )
