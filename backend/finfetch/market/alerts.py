"""Owned, explicitly synthetic alert evaluation and permission-checked inbox."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import RowMapping, and_, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.identity.service import IdentityError
from finfetch.market import financial_tables as tables
from finfetch.market.alert_contracts import (
    AlertList,
    AlertView,
    CreateAlert,
    Inbox,
    NotificationView,
    UpdateAlert,
)
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_store import CAPABILITY
from finfetch.market.models import Alert, AlertNotification
from finfetch.market.research import Research, RightsWindow
from finfetch.market.research_contracts import InstrumentView
from finfetch.market.service import (
    CatalogUnavailable,
    local_catalog_enabled,
    require_catalog_right,
)
from finfetch.market.watchlists import permitted_listing
from finfetch.settings import Settings

MAX_ALERTS = 50


def dataset_id(market: MarketCode) -> UUID:
    return uuid5(NAMESPACE_URL, f"finfetch:synthetic:alerts:{market}")


def source_ref(market: MarketCode) -> str:
    return f"finfetch:synthetic:alerts:v1:{market}"


def enabled(settings: Settings) -> bool:
    return (
        settings.alert_fixtures
        and settings.research_fixtures
        and settings.auth_fixtures
        and local_catalog_enabled(settings)
        and settings.database.host in ("127.0.0.1", "localhost", "::1")
        and not settings.database.query
    )


async def rights(research: Research) -> RightsWindow | None:
    if not enabled(research.settings):
        return None
    selected = dataset_id(research.market)
    try:
        grants = [
            await require_catalog_right(
                research.db,
                research.settings,
                CatalogScope(selected, research.market),
                operation,
                capability=CAPABILITY,
                lock=True,
            )
            for operation in (
                Operation.STORE,
                Operation.PRIVATE_DISPLAY,
                Operation.DERIVE,
            )
        ]
    except CatalogUnavailable:
        return None
    retention = grants[0].retention_seconds
    if retention is None or len({grant.version for grant in grants}) != 1:
        return None
    return RightsWindow(
        selected, grants[0].version, research.now - timedelta(seconds=retention)
    )


@dataclass(frozen=True)
class Sample:
    id: UUID
    trading_date: date
    as_of: datetime
    retrieved_at: datetime
    price: Decimal
    previous_price: Decimal | None
    previous_id: UUID | None

    def value(self, kind: str) -> Decimal | None:
        if kind == "price":
            return self.price
        if self.previous_price is None or self.previous_price <= 0:
            return None
        with localcontext() as context:
            context.prec = 64
            return (self.price / self.previous_price - 1) * 100


def crossed(
    previous: Decimal, current: Decimal, threshold: Decimal, direction: str, kind: str
) -> bool:
    # Percentage decreases use a positive magnitude in the rule's input.
    boundary = -threshold if kind == "movement" and direction == "below" else threshold
    return (
        previous < boundary <= current
        if direction == "above"
        else previous > boundary >= current
    )


async def sample(
    research: Research,
    grant: RightsWindow,
    listing: InstrumentView,
    observation: UUID,
) -> Sample | None:
    q = tables.quotes.c
    s = tables.sessions.c
    query = (
        research.observations(tables.quotes, grant, research.now)
        .join(
            tables.sessions,
            (s.exchange_mic == listing.exchange_mic)
            & (s.trading_date == q.trading_date)
            & (s.closes_at == q.as_of),
        )
        .where(
            q.instrument_id == listing.instrument_id,
            q.currency == listing.currency,
            q.source_ref == source_ref(research.market),
            q.revision == 1,
            q.retrieved_at > grant.retained_since,
        )
    )
    current = (
        (await research.db.execute(query.where(q.id == observation)))
        .mappings()
        .one_or_none()
    )
    if current is None:
        return None

    async def corrected(row: RowMapping) -> bool:
        return bool(
            await research.db.scalar(
                select(q.id)
                .where(
                    q.dataset_id == grant.dataset_id,
                    q.instrument_id == listing.instrument_id,
                    q.trading_date == row["trading_date"],
                    q.revision > 1,
                )
                .limit(1)
            )
        )

    if await corrected(current):
        return None
    previous_day = await research.db.scalar(
        select(func.max(s.trading_date)).where(
            s.exchange_mic == listing.exchange_mic,
            s.trading_date < current["trading_date"],
            s.closes_at.is_not(None),
        )
    )
    previous = None
    if previous_day is not None:
        days = (current["trading_date"] - previous_day).days + 1
        known_days = await research.db.scalar(
            select(func.count())
            .select_from(tables.sessions)
            .where(
                s.exchange_mic == listing.exchange_mic,
                s.trading_date.between(previous_day, current["trading_date"]),
            )
        )
        action = tables.actions.c
        split = await research.db.scalar(
            select(action.id)
            .where(
                action.instrument_id == listing.instrument_id,
                action.kind == "split",
                or_(
                    and_(
                        action.ex_date > previous_day,
                        action.ex_date <= current["trading_date"],
                    ),
                    and_(
                        action.effective_date > previous_day,
                        action.effective_date <= current["trading_date"],
                    ),
                ),
            )
            .limit(1)
        )
        if known_days == days and split is None:
            previous = (
                (await research.db.execute(query.where(q.trading_date == previous_day)))
                .mappings()
                .one_or_none()
            )
            if previous is not None and await corrected(previous):
                previous = None
    return Sample(
        current["id"],
        current["trading_date"],
        current["as_of"],
        current["retrieved_at"],
        current["price"],
        previous["price"] if previous else None,
        previous["id"] if previous else None,
    )


async def latest_id(research: Research, listing: InstrumentView) -> UUID | None:
    # The explicit fixture source has its own simulated clock. A delayed job for
    # an older session cannot produce a new notification after a newer update.
    q = tables.quotes.c
    return await research.db.scalar(
        select(q.id)
        .where(
            q.dataset_id == dataset_id(research.market),
            q.instrument_id == listing.instrument_id,
        )
        .order_by(q.trading_date.desc(), q.revision.desc(), q.as_of.desc())
        .limit(1)
    )


async def evaluate(research: Research, rule: Alert, observation: UUID) -> bool:
    listing = await permitted_listing(research, rule.instrument_id)
    grant = await rights(research)
    if (
        not rule.enabled
        or listing is None
        or grant is None
        or listing.currency != rule.currency
    ):
        rule.last_observation_id = None
        return False
    if await latest_id(research, listing) != observation:
        return False
    current = await sample(research, grant, listing, observation)
    if current is None:
        rule.last_observation_id = None
        return False
    if (
        current.retrieved_at <= rule.activated_at
        or observation == rule.last_observation_id
    ):
        return False
    previous = None
    # Only contiguous accepted sessions are comparable, including the price basis.
    if (
        rule.last_observation_id is not None
        and current.previous_id == rule.last_observation_id
    ):
        previous = await sample(research, grant, listing, rule.last_observation_id)
    value = current.value(rule.kind)
    baseline = previous.value(rule.kind) if previous is not None else None
    rule.last_evaluated_at = research.now
    rule.last_observation_id = current.id if value is not None else None
    if (
        value is None
        or baseline is None
        or not crossed(baseline, value, rule.threshold, rule.direction, rule.kind)
    ):
        return False
    event_key = f"{rule.id}:{rule.version}:{current.id}"
    inserted = await research.db.scalar(
        insert(AlertNotification)
        .values(
            owner_id=rule.owner_id,
            alert_id=rule.id,
            instrument_id=rule.instrument_id,
            observation_id=current.id,
            event_key=event_key,
            market=rule.market,
            currency=rule.currency,
            kind=rule.kind,
            direction=rule.direction,
            threshold=rule.threshold,
            created_at=research.now,
        )
        .on_conflict_do_nothing(index_elements=["owner_id", "event_key"])
        .returning(AlertNotification.id)
    )
    if inserted is not None:
        rule.last_triggered_at = research.now
        return True
    return False


async def owned(db: AsyncSession, owner: UUID, rule_id: UUID) -> Alert:
    row = await db.scalar(
        select(Alert)
        .where(Alert.id == rule_id, Alert.owner_id == owner)
        .with_for_update()
    )
    if row is None:
        raise IdentityError(404, "alert_not_found", "Alert unavailable.")
    return row


async def view(
    db: AsyncSession, settings: Settings, rule: Alert, now: datetime
) -> AlertView:
    research = Research(db, settings, cast(MarketCode, rule.market), now)
    listing = await permitted_listing(research, rule.instrument_id)
    grant = await rights(research)
    status = "paused" if not rule.enabled else "unavailable"
    if rule.enabled and listing is not None and grant is not None:
        latest = await latest_id(research, listing)
        current = (
            await sample(research, grant, listing, latest)
            if latest is not None
            else None
        )
        if latest is not None and current is None:
            status = "unavailable"
        elif (
            current
            and current.value(rule.kind) is not None
            and rule.last_observation_id == latest
        ):
            status = "active"
        else:
            status = "awaiting_data"
    return AlertView.model_validate(
        {
            "id": rule.id,
            "instrument_id": rule.instrument_id,
            "market": rule.market,
            "currency": rule.currency,
            "listing": listing,
            "kind": rule.kind,
            "direction": rule.direction,
            "threshold": rule.threshold,
            "enabled": rule.enabled,
            "status": status,
            "last_evaluated_at": rule.last_evaluated_at,
            "last_triggered_at": rule.last_triggered_at,
        }
    )


async def list_alerts(
    db: AsyncSession, settings: Settings, owner: UUID, now: datetime
) -> AlertList:
    markets: tuple[MarketCode, ...] = ("US", "IN")
    eligible = [
        market
        for market in markets
        if await rights(Research(db, settings, market, now)) is not None
    ]
    items = list(
        await db.scalars(
            select(Alert)
            .where(Alert.owner_id == owner)
            .order_by(Alert.created_at, Alert.id)
            .limit(MAX_ALERTS)
        )
    )
    return AlertList(
        items=[await view(db, settings, row, now) for row in items],
        eligible_markets=eligible,
    )


async def create(
    db: AsyncSession, settings: Settings, owner: UUID, body: CreateAlert, now: datetime
) -> AlertView:
    research = Research(db, settings, body.market, now)
    listing = await permitted_listing(research, body.instrument_id)
    if listing is None or await rights(research) is None:
        raise IdentityError(
            422,
            "alert_unavailable",
            "Qualified monitoring is unavailable for this listing.",
        )
    if await db.scalar(
        select(Alert.id).where(
            Alert.owner_id == owner,
            Alert.instrument_id == listing.instrument_id,
            Alert.kind == body.kind,
            Alert.direction == body.direction,
            Alert.threshold == body.threshold,
        )
    ):
        raise IdentityError(
            409, "duplicate_alert", "An alert with this condition already exists."
        )
    count = await db.scalar(
        select(func.count()).select_from(Alert).where(Alert.owner_id == owner)
    )
    if count is not None and count >= MAX_ALERTS:
        raise IdentityError(409, "alert_limit", "You can create up to 50 alerts.")
    row = Alert(
        owner_id=owner,
        instrument_id=listing.instrument_id,
        market=body.market,
        currency=listing.currency,
        kind=body.kind,
        direction=body.direction,
        threshold=body.threshold,
        enabled=True,
        version=1,
        activated_at=now,
    )
    db.add(row)
    await db.flush()
    return await view(db, settings, row, now)


async def update(
    db: AsyncSession, settings: Settings, row: Alert, body: UpdateAlert, now: datetime
) -> AlertView:
    changed = body.condition is not None and (
        body.condition.kind,
        body.condition.direction,
        body.condition.threshold,
    ) != (row.kind, row.direction, row.threshold)
    toggled = body.enabled is not None and body.enabled != row.enabled
    if changed or toggled:
        if (
            changed
            and body.condition is not None
            and await db.scalar(
                select(Alert.id).where(
                    Alert.owner_id == row.owner_id,
                    Alert.instrument_id == row.instrument_id,
                    Alert.kind == body.condition.kind,
                    Alert.direction == body.condition.direction,
                    Alert.threshold == body.condition.threshold,
                    Alert.id != row.id,
                )
            )
        ):
            raise IdentityError(
                409, "duplicate_alert", "An alert with this condition already exists."
            )
        if body.enabled is True or (
            changed and row.enabled and body.enabled is not False
        ):
            research = Research(db, settings, cast(MarketCode, row.market), now)
            if (
                await rights(research) is None
                or await permitted_listing(research, row.instrument_id) is None
            ):
                raise IdentityError(
                    422, "alert_unavailable", "Monitoring is unavailable."
                )
        if body.condition is not None:
            row.kind, row.direction, row.threshold = (
                body.condition.kind,
                body.condition.direction,
                body.condition.threshold,
            )
        if body.enabled is not None:
            row.enabled = body.enabled
        row.version += 1
        row.activated_at = now
        row.last_observation_id = None
        row.last_evaluated_at = None
        if changed:
            row.last_triggered_at = None
    return await view(db, settings, row, now)


async def notification_view(
    db: AsyncSession, settings: Settings, row: AlertNotification, now: datetime
) -> NotificationView:
    research = Research(db, settings, cast(MarketCode, row.market), now)
    listing = await permitted_listing(research, row.instrument_id)
    grant = await rights(research)
    observation = (
        await sample(research, grant, listing, row.observation_id)
        if grant and listing
        else None
    )
    value = observation.value(row.kind) if observation else None
    with localcontext() as context:
        context.prec = 64
        display_value = (
            value.quantize(Decimal("0.00000001")) if value is not None else None
        )
    return NotificationView.model_validate(
        {
            "id": row.id,
            "market": row.market,
            "currency": row.currency,
            "kind": row.kind,
            "direction": row.direction,
            "threshold": row.threshold,
            "created_at": row.created_at,
            "read_at": row.read_at,
            "listing": listing if value is not None else None,
            "observation_at": observation.as_of
            if observation and value is not None
            else None,
            "observed_value": display_value,
            "close": observation.price if observation and value is not None else None,
        }
    )


async def inbox(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    now: datetime,
    unread: bool,
    cursor: UUID | None,
    limit: int,
) -> Inbox:
    query = select(AlertNotification).where(AlertNotification.owner_id == owner)
    if unread:
        query = query.where(AlertNotification.read_at.is_(None))
    if cursor:
        anchor = await db.scalar(query.where(AlertNotification.id == cursor))
        if anchor is None:
            raise IdentityError(
                422, "invalid_cursor", "Refresh your notifications to continue."
            )
        query = query.where(
            tuple_(AlertNotification.created_at, AlertNotification.id)
            < (anchor.created_at, anchor.id)
        )
    rows = list(
        await db.scalars(
            query.order_by(
                AlertNotification.created_at.desc(), AlertNotification.id.desc()
            ).limit(limit + 1)
        )
    )
    count = await db.scalar(
        select(func.count())
        .select_from(AlertNotification)
        .where(AlertNotification.owner_id == owner, AlertNotification.read_at.is_(None))
    )
    return Inbox(
        items=[await notification_view(db, settings, row, now) for row in rows[:limit]],
        unread_count=count or 0,
        next_cursor=rows[limit - 1].id if len(rows) > limit else None,
    )


async def mark_read(
    db: AsyncSession, owner: UUID, notification_id: UUID, read: bool, now: datetime
) -> None:
    row = await db.scalar(
        select(AlertNotification)
        .where(
            AlertNotification.id == notification_id, AlertNotification.owner_id == owner
        )
        .with_for_update()
    )
    if row is None:
        raise IdentityError(404, "notification_not_found", "Notification unavailable.")
    row.read_at = (row.read_at or now) if read else None
