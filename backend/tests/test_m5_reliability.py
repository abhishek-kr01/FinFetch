import asyncio
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from test_comparison import settings as settings
from test_news import rss

from finfetch.admin.recovery import retry_job
from finfetch.db import Database, Job
from finfetch.identity.service import IdentityError
from finfetch.market.contracts import MarketCode
from finfetch.market.disclosure_sources import FED as FED_CALENDAR
from finfetch.market.disclosure_worker import run_one as run_disclosure
from finfetch.market.disclosures import page as disclosure_page
from finfetch.market.ingestion import MAX_ATTEMPTS, database_time
from finfetch.market.maintenance import diagnostics, prune_source
from finfetch.market.models import (
    NewsItem,
    NewsSourceState,
    ProviderBudget,
    ScheduledEvent,
)
from finfetch.market.news import eligibility, source_status
from finfetch.market.news import page as news_page
from finfetch.market.news_sources import FED, RBI, Headline
from finfetch.market.news_worker import (
    LIMITS,
    enqueue_source,
    run_one,
    run_source,
    store_headlines,
)
from finfetch.settings import Settings


def feed_response(
    now: datetime, *, title: str = "Original headline", key: str = "a", offset: int = 1
) -> httpx.Response:
    data = rss(
        (
            title,
            f"https://www.federalreserve.gov/news/{key}.html",
            format_datetime(now - timedelta(hours=offset)),
            key,
        )
    )
    return httpx.Response(200, content=data, headers={"Content-Type": "text/xml"})


@pytest.mark.integration
def test_news_quota_retry_and_source_freshness(settings: Settings) -> None:
    configured = settings.model_copy(
        update={
            "news_pilot": True,
            "disclosures_pilot": True,
            "research_fixtures": False,
        }
    )

    async def scenario() -> None:
        database = Database(configured.database)
        try:
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                async with database.sessions.begin() as db:
                    assert await enqueue_source(db, configured, FED)
                    assert await enqueue_source(db, configured, FED_CALENDAR)
                    assert await enqueue_source(db, configured, RBI)
                    now = await database_time(db)
                calls = 0

                def throttled(request: httpx.Request) -> httpx.Response:
                    nonlocal calls
                    calls += 1
                    assert request.url.path == FED.path
                    return httpx.Response(429, headers={"Retry-After": "120"})

                async with httpx.AsyncClient(
                    base_url=FED.origin, transport=httpx.MockTransport(throttled)
                ) as client:
                    assert await run_one(database, configured, FED, client) == "retry"
                    assert (
                        await run_disclosure(database, configured, FED_CALENDAR, client)
                        == "deferred"
                    )
                    assert calls == 1
                async with database.sessions.begin() as db:
                    job = await db.scalar(
                        select(Job).where(
                            Job.kind == FED.job_kind,
                            Job.payload["dataset_id"].as_string()
                            == str(FED.scope.dataset_id),
                        )
                    )
                    calendar_job = await db.scalar(
                        select(Job).where(Job.kind == FED_CALENDAR.job_kind)
                    )
                    budget = await db.get(ProviderBudget, FED.provider)
                    assert (
                        job is not None
                        and calendar_job is not None
                        and budget is not None
                    )
                    assert (
                        job.attempts == 1 and job.failure_code == "provider_throttled"
                    )
                    assert (
                        budget.blocked_until is not None
                        and job.run_at >= now + timedelta(seconds=120)
                    )
                    assert (
                        calendar_job.attempts == 0
                        and calendar_job.failure_code == "provider_budget"
                    )
                    totals = await diagnostics(db, configured)
                    assert any(
                        row["reason"] == "provider_throttled"
                        for row in totals["failure_reasons"]
                    )
                    assert any(row["quota_deferrals"] == 1 for row in totals["jobs"])
                    # A different provider is unaffected by the Fed's throttle.
                    job.run_at = now - timedelta(seconds=1)
                    budget.blocked_until = now - timedelta(seconds=1)
                    budget.minute_start = now - timedelta(minutes=2)
                    calendar_job.run_at = now - timedelta(seconds=1)
                async with httpx.AsyncClient(
                    base_url=RBI.origin,
                    transport=httpx.MockTransport(lambda _: httpx.Response(403)),
                ) as client:
                    assert await run_one(database, configured, RBI, client) == "failed"
                async with httpx.AsyncClient(
                    base_url=FED.origin,
                    transport=httpx.MockTransport(lambda _: feed_response(now)),
                ) as client:
                    assert (
                        await run_one(database, configured, FED, client) == "succeeded"
                    )
                async with database.sessions.begin() as db:
                    current = await database_time(db)
                    allowed = await eligibility(db, configured, FED, current, False)
                    assert allowed is not None
                    status = await source_status(
                        db, FED, current, True, retained_since=allowed[1]
                    )
                    assert status.status == "fresh"
                    original = await db.scalar(
                        select(NewsItem).where(
                            NewsItem.dataset_id == FED.scope.dataset_id
                        )
                    )
                    assert original is not None
                    original_id, original_at = original.id, original.published_at
                    original.retrieved_at = current - timedelta(hours=3)
                    # Repeat a conflicting publication timestamp, then accept a distinct item.
                    await store_headlines(
                        db,
                        configured,
                        FED,
                        [
                            Headline(
                                original.canonical_url,
                                original.source_article_id,
                                "Conflict",
                                original.published_date,
                                current - timedelta(minutes=1),
                                original.category,
                            ),
                            Headline(
                                "https://www.federalreserve.gov/news/b.html",
                                "b",
                                "New headline",
                                current.date(),
                                current,
                                original.category,
                            ),
                        ],
                        allowed[0],
                    )
                    await db.refresh(original)
                    assert (
                        original.published_at == original_at
                        and original.headline == "Original headline"
                    )
                    state = await db.get(NewsSourceState, FED.scope.dataset_id)
                    assert state is not None and state.invalid_items == 1
                    view = await news_page(
                        db,
                        configured,
                        "US",
                        await database_time(db),
                        None,
                        "all",
                        None,
                        None,
                        "",
                        None,
                        None,
                        None,
                        15,
                    )
                    assert {row.headline: row.source_status for row in view.items} == {
                        "Original headline": "stale",
                        "New headline": "fresh",
                    }
                    original.retrieved_at = current - timedelta(days=8)
                    await db.flush()
                    assert await prune_source(db, FED, current) == 1
                    assert (
                        await db.scalar(
                            select(NewsItem.id).where(NewsItem.id == original_id)
                        )
                        is None
                    )
                    # The successful run is followed by a failed refresh and a
                    # fresh queued attempt; the failure remains visible.
                    prior = await db.scalar(
                        select(Job).where(
                            Job.kind == FED.job_kind, Job.state == "succeeded"
                        )
                    )
                    assert prior is not None
                    prior.state, prior.failure_code = "failed", "provider_timeout"
                    db.add(
                        Job(
                            job_key=f"{prior.job_key}:next",
                            kind=FED.job_kind,
                            payload=prior.payload,
                            run_at=current,
                        )
                    )
                    await db.flush()
                    status = await source_status(db, FED, current, True)
                    assert status.status == "failed"
                    with pytest.raises(IdentityError, match="job_gated"):
                        await retry_job(
                            db,
                            configured,
                            uuid4(),
                            prior.admin_ref,
                            prior.attempts,
                            uuid4().hex,
                        )
                    assert prior.state == "failed" and prior.manual_retries == 0
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())


@pytest.mark.integration
def test_disclosure_stale_and_storage_failure_recovery(settings: Settings) -> None:
    configured = settings.model_copy(
        update={"disclosures_pilot": True, "research_fixtures": False}
    )

    async def scenario() -> None:
        database = Database(configured.database)
        try:
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                async with database.sessions.begin() as db:
                    assert await enqueue_source(db, configured, FED_CALENDAR)
                async with httpx.AsyncClient(
                    base_url=FED_CALENDAR.origin,
                    transport=httpx.MockTransport(
                        lambda _: httpx.Response(
                            200,
                            content=b"<h4>2027 FOMC Meetings</h4><div>January</div><div>26-27</div>",
                            headers={"Content-Type": "text/html"},
                        )
                    ),
                ) as client:
                    # Storage error after an otherwise valid fetch must not commit metadata.
                    async def fetch(now: datetime) -> datetime:
                        return now

                    async def broken(
                        db: AsyncSession, timestamp: datetime, version: int
                    ) -> None:
                        db.add(
                            NewsSourceState(
                                dataset_id=FED_CALENDAR.scope.dataset_id,
                                last_success_at=timestamp,
                                invalid_items=0,
                            )
                        )
                        await db.flush()
                        raise OperationalError(None, None, Exception("fixture failure"))

                    assert (
                        await run_source(
                            database,
                            configured,
                            FED_CALENDAR,
                            client,
                            fetch,
                            broken,
                            LIMITS,
                        )
                        == "retry"
                    )
                    async with database.sessions.begin() as db:
                        now = await database_time(db)
                        assert (
                            await db.get(NewsSourceState, FED_CALENDAR.scope.dataset_id)
                            is None
                        )
                        job = await db.scalar(
                            select(Job).where(Job.kind == FED_CALENDAR.job_kind)
                        )
                        budget = await db.get(ProviderBudget, FED_CALENDAR.provider)
                        assert job is not None and budget is not None
                        assert (
                            job.attempts == 1
                            and job.failure_code == "source_storage_retry"
                        )
                        job.run_at = now - timedelta(seconds=1)
                        budget.minute_start = now - timedelta(minutes=2)
                    assert (
                        await run_disclosure(database, configured, FED_CALENDAR, client)
                        == "succeeded"
                    )
                async with database.sessions.begin() as db:
                    now = await database_time(db)
                    schedule = await db.scalar(
                        select(ScheduledEvent).where(
                            ScheduledEvent.dataset_id == FED_CALENDAR.scope.dataset_id
                        )
                    )
                    assert schedule is not None and schedule.starts_at is None
                    market: MarketCode = "US"
                    args = (
                        db,
                        configured,
                        market,
                        "events",
                        now,
                        None,
                        None,
                        None,
                        "",
                        None,
                        date(2027, 1, 1),
                        date(2027, 2, 1),
                        30,
                        None,
                        15,
                    )
                    result = await disclosure_page(*args)
                    assert len(result.items) == 1
                    state = await db.get(NewsSourceState, FED_CALENDAR.scope.dataset_id)
                    assert state is not None
                    initial_revalidation = schedule.revalidated_at
                    schedule.revalidated_at = now - timedelta(hours=49)
                    await db.flush()
                    result = await disclosure_page(*args)
                    assert result.coverage_unavailable and result.items == []
                    assert result.sources[0].status == "stale"
                    schedule.revalidated_at = initial_revalidation
                    state.last_success_at = now - timedelta(hours=49)
                    await db.flush()
                    result = await disclosure_page(*args)
                    assert (
                        result.coverage_unavailable
                        and result.items == []
                        and result.sources[0].status == "stale"
                    )
                    # An expired retained schedule is not resurrected after cleanup.
                    schedule.revalidated_at = now - timedelta(days=8)
                    await db.flush()
                    assert await prune_source(db, FED_CALENDAR, now) == 1
                    assert (
                        await db.scalar(
                            select(func.count()).select_from(ScheduledEvent)
                        )
                        == 0
                    )
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())


@pytest.mark.integration
def test_news_retry_exhaustion_and_expired_lease(settings: Settings) -> None:
    configured = settings.model_copy(update={"news_pilot": True})

    async def scenario() -> None:
        database = Database(configured.database)
        try:
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                async with database.sessions.begin() as db:
                    await enqueue_source(db, configured, FED)
                async with httpx.AsyncClient(
                    base_url=FED.origin,
                    transport=httpx.MockTransport(
                        lambda _: httpx.Response(503, headers={"Retry-After": "1"})
                    ),
                ) as client:
                    for attempt in range(MAX_ATTEMPTS):
                        outcome = await run_one(database, configured, FED, client)
                        assert outcome == (
                            "failed" if attempt == MAX_ATTEMPTS - 1 else "retry"
                        )
                        async with database.sessions.begin() as db:
                            job = await db.scalar(
                                select(Job).where(Job.kind == FED.job_kind)
                            )
                            budget = await db.get(ProviderBudget, FED.provider)
                            assert (
                                job is not None
                                and budget is not None
                                and job.attempts == attempt + 1
                            )
                            assert job.lease_token is None
                            now = await database_time(db)
                            job.run_at = now - timedelta(seconds=1)
                            budget.blocked_until = now - timedelta(seconds=1)
                            budget.minute_start = now - timedelta(minutes=2)
                    assert await run_one(database, configured, FED, client) == "idle"
                async with database.sessions.begin() as db:
                    job = await db.scalar(select(Job).where(Job.kind == FED.job_kind))
                    assert job is not None and job.state == "failed"
                    job.state = "running"
                    job.lease_token = uuid4()
                    job.lease_until = await database_time(db) - timedelta(seconds=1)
                    job.attempts = MAX_ATTEMPTS - 1
                    job.failure_code = None
                    await db.flush()
                    assert (
                        await source_status(db, FED, await database_time(db), True)
                    ).status == "failed"
                async with httpx.AsyncClient(
                    base_url=FED.origin,
                    transport=httpx.MockTransport(
                        lambda _: feed_response(datetime.now(UTC))
                    ),
                ) as client:
                    assert (
                        await run_one(database, configured, FED, client) == "succeeded"
                    )
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(select(func.count()).select_from(NewsItem)) == 1
                    )
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())


@pytest.mark.integration
def test_alert_delivery_rolls_back_and_retries(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uuid import UUID

    from test_comparison import US, seed
    from test_identity import address

    from finfetch.identity.models import Account
    from finfetch.market import alerts
    from finfetch.market.alert_contracts import CreateAlert
    from finfetch.market.alert_worker import KIND, bootstrap, publish_step
    from finfetch.market.alert_worker import run_one as run_alert
    from finfetch.market.models import Alert, AlertNotification
    from finfetch.market.research import Research

    configured = settings.model_copy(update={"alert_fixtures": True})

    async def scenario() -> None:
        database = Database(configured.database)
        try:
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                await seed(database, configured)
                async with database.sessions.begin() as db:
                    await bootstrap(db, configured, "US")
                    account = Account(
                        email=address(),
                        name="Fixture alert retry",
                        verified_at=await database_time(db),
                    )
                    db.add(account)
                    await db.flush()
                    owner = account.id
                    rule = await alerts.create(
                        db,
                        configured,
                        owner,
                        CreateAlert.model_validate(
                            {
                                **US[0],
                                "kind": "price",
                                "direction": "above",
                                "threshold": "45",
                            }
                        ),
                        await database_time(db),
                    )
                    rule_id = rule.id
                    await publish_step(db, configured, "US", 1)
                for _ in range(10):
                    outcome = await run_alert(database, configured)
                    if outcome == "idle":
                        break
                    assert outcome == "succeeded"
                else:
                    pytest.fail("Alert queue did not drain.")
                async with database.sessions.begin() as db:
                    await publish_step(db, configured, "US", 2)
                original = alerts.evaluate

                async def fail_after_insert(
                    research: Research, rule: Alert, observation: UUID
                ) -> bool:
                    inserted = await original(research, rule, observation)
                    if inserted:
                        raise OperationalError(
                            None, None, Exception("simulated transaction failure")
                        )
                    return inserted

                monkeypatch.setattr(alerts, "evaluate", fail_after_insert)
                outcomes = []
                for _ in range(10):
                    outcome = await run_alert(database, configured)
                    outcomes.append(outcome)
                    if outcome == "idle":
                        break
                assert outcomes.count("retry") == 1
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(AlertNotification)
                            .where(AlertNotification.owner_id == owner)
                        )
                        == 0
                    )
                    failing = await db.scalar(
                        select(Job).where(
                            Job.kind == KIND,
                            Job.failure_code == "alert_evaluation_retry",
                        )
                    )
                    assert (
                        failing is not None
                        and failing.attempts == 1
                        and failing.state == "pending"
                    )
                    key = failing.job_key
                    failing.run_at = await database_time(db) - timedelta(seconds=1)
                monkeypatch.setattr(alerts, "evaluate", original)
                assert await run_alert(database, configured) == "succeeded"
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(AlertNotification)
                            .where(AlertNotification.owner_id == owner)
                        )
                        == 1
                    )
                    failing = await db.get(Job, key)
                    assert failing is not None and failing.state == "succeeded"
                    # Simulate the durable job being reclaimed after a lost
                    # scheduler acknowledgement. Persistent rule state and the
                    # uniqueness constraint protect the inbox.
                    failing.state = "running"
                    failing.lease_until = await database_time(db) - timedelta(seconds=1)
                    failing.lease_token = uuid4()
                assert await run_alert(database, configured) == "succeeded"
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(AlertNotification)
                            .where(AlertNotification.owner_id == owner)
                        )
                        == 1
                    )
                    stored = await db.get(Alert, rule_id)
                    assert stored is not None and stored.last_triggered_at is not None
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())
