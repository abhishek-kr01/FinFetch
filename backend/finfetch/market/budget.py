from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.market.models import ProviderBudget


@dataclass(frozen=True)
class RequestLimits:
    per_minute: int
    per_day: int

    def __post_init__(self) -> None:
        if min(self.per_minute, self.per_day) < 1:
            raise ValueError("Request limits must be positive.")


async def reserve_request(
    db: AsyncSession,
    provider_key: str,
    limits: RequestLimits,
    now: datetime,
    *,
    backfill: bool,
) -> datetime | None:
    budget = await locked_budget(db, provider_key, now)
    now = now.astimezone(UTC)
    minute = now.replace(second=0, microsecond=0)
    day = minute.replace(hour=0, minute=0)
    if budget.blocked_until is not None and now < budget.blocked_until:
        return budget.blocked_until

    if budget.minute_start < minute:
        budget.minute_start, budget.minute_used = minute, 0
    if budget.day_start < day:
        budget.day_start, budget.day_used = day, 0

    limits = effective_limits(limits, budget)
    # Leave at least one request (normally 20%) in each window for incremental refresh.
    minute_limit = limits.per_minute * 4 // 5 if backfill else limits.per_minute
    day_limit = limits.per_day * 4 // 5 if backfill else limits.per_day
    if budget.day_used >= day_limit:
        return budget.day_start + timedelta(days=1)
    if budget.minute_used >= minute_limit:
        return budget.minute_start + timedelta(minutes=1)
    budget.minute_used += 1
    budget.day_used += 1
    return None


def effective_limits(
    limits: RequestLimits, budget: ProviderBudget | None
) -> RequestLimits:
    if budget is None:
        return limits
    return RequestLimits(
        min(limits.per_minute, budget.minute_override or limits.per_minute),
        min(limits.per_day, budget.day_override or limits.per_day),
    )


async def locked_budget(
    db: AsyncSession, provider_key: str, now: datetime
) -> ProviderBudget:
    now = now.astimezone(UTC)
    minute = now.replace(second=0, microsecond=0)
    day = minute.replace(hour=0, minute=0)
    await db.execute(
        insert(ProviderBudget)
        .values(
            provider_key=provider_key,
            minute_start=minute,
            minute_used=0,
            day_start=day,
            day_used=0,
        )
        .on_conflict_do_nothing()
    )
    return (
        await db.scalars(
            select(ProviderBudget)
            .where(ProviderBudget.provider_key == provider_key)
            .with_for_update()
        )
    ).one()


async def defer_provider(db: AsyncSession, provider_key: str, until: datetime) -> None:
    budget = (
        await db.scalars(
            select(ProviderBudget)
            .where(ProviderBudget.provider_key == provider_key)
            .with_for_update()
        )
    ).one()
    if budget.blocked_until is None or budget.blocked_until < until:
        budget.blocked_until = until
