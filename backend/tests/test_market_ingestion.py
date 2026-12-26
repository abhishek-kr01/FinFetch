import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from finfetch.db import Database, Job
from finfetch.market.budget import RequestLimits, reserve_request
from finfetch.market.contracts import CatalogSnapshot, MarketCode, Operation
from finfetch.market.fixtures import RENAME, SyntheticCatalog
from finfetch.market.ingestion import (
    MAX_ATTEMPTS,
    SYNTHETIC_LIMITS,
    CatalogRequest,
    claim,
    complete,
    enqueue,
    prepare_request,
    run_one,
)
from finfetch.market.models import (
    Dataset,
    DatasetRight,
    Exchange,
    InstrumentSymbol,
    Market,
    Provider,
    ProviderBudget,
)
from finfetch.market.provider_http import ProviderError
from finfetch.market.service import resolve_symbol
from finfetch.settings import Settings

pytestmark = pytest.mark.integration
START = date(2020, 1, 1)


class Adapter(SyntheticCatalog):
    def __init__(self) -> None:
        self.identity = uuid4()
        self.key = f"test-{self.identity.hex}"
        self.suffix = self.identity.hex[:10].upper()
        self.calls = 0
        self.error: ProviderError | None = None
        self.paused: tuple[asyncio.Event, asyncio.Event] | None = None
        self.duplicate = False
        self.before_rename = False

    async def list_instruments(
        self, market: MarketCode, exchange_mic: str | None
    ) -> CatalogSnapshot:
        self.calls += 1
        if self.paused is not None:
            started, resume = self.paused
            started.set()
            await resume.wait()
        if self.error is not None:
            raise self.error
        original = await super().list_instruments(market, exchange_mic)
        listings = tuple(
            replace(
                row,
                instrument_id=uuid5(self.identity, str(row.instrument_id)),
                issuer_id=uuid5(self.identity, str(row.issuer_id)),
                symbol=f"{row.symbol}-{self.suffix}",
            )
            for row in original.listings
        )
        if self.duplicate:
            listings = (*listings, listings[0])
        if self.before_rename:
            listings = tuple(
                replace(row, valid_to=None)
                for row in listings
                if row.valid_from < RENAME
            )
        return replace(original, listings=listings)


@asynccontextmanager
async def worker() -> AsyncIterator[tuple[Database, Settings, Adapter]]:
    if os.getenv("FINFETCH_APP_ENV") != "test" or not os.getenv(
        "FINFETCH_DATABASE_URL"
    ):
        pytest.skip("requires isolated PostgreSQL")
    settings = Settings.load()
    database = Database(settings.database)
    adapter = Adapter()
    try:
        async with database.sessions.begin() as db:
            db.add(
                Provider(
                    key=adapter.key, name="Synthetic test", plan="test", enabled=True
                )
            )
        yield database, settings, adapter
    finally:
        await database.close()


async def dataset(
    database: Database, adapter: Adapter, market: MarketCode = "US"
) -> CatalogRequest:
    market_id = uuid4()
    currency, timezone, venues = (
        ("USD", "America/New_York", ("XNAS", "XNYS"))
        if market == "US"
        else ("INR", "Asia/Kolkata", ("XNSE", "XBOM"))
    )
    async with database.sessions.begin() as db:
        await db.execute(
            insert(Market)
            .values(code=market, name=market, currency=currency)
            .on_conflict_do_nothing()
        )
        for mic in venues:
            await db.execute(
                insert(Exchange)
                .values(
                    mic=mic,
                    market_code=market,
                    name=mic,
                    timezone=timezone,
                    calendar_id=mic,
                )
                .on_conflict_do_nothing()
            )
        db.add(
            Dataset(
                id=market_id,
                provider_key=adapter.key,
                key=f"fixture-{market}",
                capability="instruments",
                market_code=market,
                feed_scope="synthetic",
                enabled=True,
            )
        )
        await db.flush()
        now = datetime.now(UTC)
        for operation in (Operation.FETCH, Operation.STORE, Operation.PRIVATE_DISPLAY):
            db.add(
                DatasetRight(
                    dataset_id=market_id,
                    version=1,
                    operation=operation.value,
                    decision="allowed",
                    evidence_ref="finfetch:synthetic:test",
                    terms_version="test-v1",
                    reviewer="test",
                    reviewed_at=now - timedelta(minutes=1),
                    expires_at=now + timedelta(hours=1),
                    retention_seconds=86_400 if operation == Operation.STORE else None,
                )
            )
    return CatalogRequest(
        dataset_id=market_id, market=market, start=START, through=RENAME
    )


async def schedule(
    database: Database, settings: Settings, request: CatalogRequest
) -> bool:
    async with database.sessions.begin() as db:
        return await enqueue(db, settings, request)


async def stored(database: Database, dataset_id: UUID) -> int:
    async with database.sessions() as db:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(InstrumentSymbol)
                .where(InstrumentSymbol.dataset_id == dataset_id)
            )
            or 0
        )


def test_incremental_catalog_and_backfill_deduplicate_us_then_india() -> None:
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            cases: tuple[tuple[MarketCode, str, int], ...] = (
                ("US", "SYNTH", 4),
                ("IN", "SYNTH&M", 4),
            )
            for country, ticker, expected in cases:
                request = await dataset(database, adapter, country)
                backfill = request.model_copy(update={"backfill": True})
                assert await schedule(database, settings, backfill)
                assert not await schedule(database, settings, request)
                assert await run_one(database, settings, adapter) == "succeeded"
                assert await stored(database, request.dataset_id) == expected
                refresh = request.model_copy(
                    update={"start": RENAME, "through": RENAME + timedelta(days=1)}
                )
                assert await schedule(database, settings, refresh)
                assert await run_one(database, settings, adapter) == "succeeded"
                assert await stored(database, request.dataset_id) == expected
                assert not await schedule(database, settings, refresh)
                async with database.sessions() as db:
                    matches = await resolve_symbol(
                        db,
                        settings,
                        request.scope,
                        f"{ticker}-{adapter.suffix}",
                        RENAME,
                    )
                    assert len(matches) == 2
                    assert all(
                        row.data_mode == "synthetic"
                        and row.dataset_id == request.dataset_id
                        for row in matches
                    )
            assert await run_one(database, settings, adapter) == "idle"
            assert adapter.calls == 4

    asyncio.run(verify())


def test_incremental_rename_closes_existing_alias_and_preserves_listing_identity() -> (
    None
):
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            request = await dataset(database, adapter)
            adapter.before_rename = True
            before = request.model_copy(update={"through": RENAME - timedelta(days=1)})
            assert await schedule(database, settings, before)
            assert await run_one(database, settings, adapter) == "succeeded"
            async with database.sessions() as db:
                older = await resolve_symbol(
                    db, settings, request.scope, f"SYNTHOLD-{adapter.suffix}", RENAME
                )
            assert len(older) == 1

            adapter.before_rename = False
            after = request.model_copy(update={"start": RENAME})
            assert await schedule(database, settings, after)
            assert await run_one(database, settings, adapter) == "succeeded"
            async with database.sessions() as db:
                current = await resolve_symbol(
                    db, settings, request.scope, f"SYNTH-{adapter.suffix}", RENAME
                )
                reused = await resolve_symbol(
                    db, settings, request.scope, f"SYNTHOLD-{adapter.suffix}", RENAME
                )
            assert any(row.instrument_id == older[0].instrument_id for row in current)
            assert (
                len(reused) == 1 and reused[0].instrument_id != older[0].instrument_id
            )
            assert await stored(database, request.dataset_id) == 4

    asyncio.run(verify())


def test_two_workers_respect_one_shared_budget_without_spending_retry() -> None:
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            us = await dataset(database, adapter)
            india = await dataset(database, adapter, "IN")
            assert await schedule(database, settings, us)
            assert await schedule(database, settings, india)
            limits = RequestLimits(1, 1)
            assert sorted(
                await asyncio.gather(
                    run_one(database, settings, adapter, limits),
                    run_one(database, settings, adapter, limits),
                )
            ) == ["deferred", "succeeded"]
            assert adapter.calls == 1
            async with database.sessions() as db:
                waiting = (
                    await db.scalars(
                        select(Job).where(
                            Job.job_key.in_([us.job_key, india.job_key]),
                            Job.state == "pending",
                        )
                    )
                ).one()
                assert waiting.attempts == 0 and waiting.lease_token is None

    asyncio.run(verify())


def test_backfill_headroom_and_window_reset() -> None:
    async def verify() -> None:
        async with worker() as (database, _, adapter):
            now = datetime(2026, 12, 12, 23, 59, 0, tzinfo=UTC)
            limits = RequestLimits(5, 5)
            async with database.sessions.begin() as db:
                for _ in range(4):
                    assert (
                        await reserve_request(
                            db, adapter.key, limits, now, backfill=True
                        )
                        is None
                    )
                midnight = now + timedelta(minutes=1)
                assert (
                    await reserve_request(db, adapter.key, limits, now, backfill=True)
                    == midnight
                )
                assert (
                    await reserve_request(db, adapter.key, limits, now, backfill=False)
                    is None
                )
                assert (
                    await reserve_request(db, adapter.key, limits, now, backfill=False)
                    == midnight
                )
                assert (
                    await reserve_request(
                        db, adapter.key, limits, midnight, backfill=True
                    )
                    is None
                )

    asyncio.run(verify())


def test_429_delays_all_jobs_then_recovers() -> None:
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            request = await dataset(database, adapter)
            assert await schedule(database, settings, request)
            adapter.error = ProviderError(
                "provider_throttled", retryable=True, retry_after=timedelta(minutes=3)
            )
            assert await run_one(database, settings, adapter) == "retry"
            followup = request.model_copy(
                update={"through": RENAME + timedelta(days=1)}
            )
            assert await schedule(database, settings, followup)
            assert await run_one(database, settings, adapter) == "deferred"
            assert adapter.calls == 1
            async with database.sessions.begin() as db:
                first = await db.get(Job, request.job_key)
                second = await db.get(Job, followup.job_key)
                assert first and second and first.run_at == second.run_at
                assert first.attempts == 1 and second.attempts == 0
                assert first.run_at > datetime.now(UTC) + timedelta(minutes=2)
                first.run_at = datetime.now(UTC) - timedelta(seconds=1)
                await db.execute(
                    update(ProviderBudget)
                    .where(ProviderBudget.provider_key == adapter.key)
                    .values(blocked_until=None)
                )
            adapter.error = None
            assert await run_one(database, settings, adapter) == "succeeded"
            async with database.sessions() as db:
                completed = await db.get(Job, request.job_key)
                assert completed and completed.attempts == 2
                assert completed.failure_code is None

    asyncio.run(verify())


def test_expired_worker_is_fenced_and_new_worker_finishes() -> None:
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            request = await dataset(database, adapter)
            assert await schedule(database, settings, request)
            old = await claim(database, adapter.key)
            assert old
            async with database.sessions.begin() as db:
                prepared = await prepare_request(
                    db, settings, old, adapter, SYNTHETIC_LIMITS
                )
                assert isinstance(prepared, tuple)
            snapshot = await adapter.list_instruments("US", None)
            async with database.sessions.begin() as db:
                job = await db.get(Job, request.job_key)
                assert job
                job.lease_until = datetime.now(UTC) - timedelta(seconds=1)
            assert await run_one(database, settings, adapter) == "succeeded"
            assert (
                await complete(database, settings, old, request, prepared[1], snapshot)
                == "lease_lost"
            )
            assert await stored(database, request.dataset_id) == 4

    asyncio.run(verify())


def test_rights_revoked_during_provider_call_prevent_all_catalog_writes() -> None:
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            request = await dataset(database, adapter)
            assert await schedule(database, settings, request)
            started, resume = asyncio.Event(), asyncio.Event()
            adapter.paused = (started, resume)
            async with asyncio.TaskGroup() as group:
                job = group.create_task(run_one(database, settings, adapter))
                await asyncio.wait_for(started.wait(), 3)
                # A separate transaction can revoke rights and lock the job during adapter I/O.
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalars(
                            select(Job)
                            .where(Job.job_key == request.job_key)
                            .with_for_update(nowait=True)
                        )
                    ).one().state == "running"
                    await db.execute(
                        update(DatasetRight)
                        .where(DatasetRight.dataset_id == request.dataset_id)
                        .values(revoked_at=datetime.now(UTC))
                    )
                resume.set()
            assert job.result() == "failed"
            assert await stored(database, request.dataset_id) == 0

    asyncio.run(verify())


@pytest.mark.parametrize(
    "failure", ["invalid_catalog", "provider_access_denied", "provider_unavailable"]
)
def test_permanent_failure_and_retry_cap(failure: str) -> None:
    async def verify() -> None:
        async with worker() as (database, settings, adapter):
            request = await dataset(database, adapter)
            assert await schedule(database, settings, request)
            if failure == "invalid_catalog":
                adapter.duplicate = True
            else:
                adapter.error = ProviderError(
                    failure, retryable=failure == "provider_unavailable"
                )
            if failure == "provider_unavailable":
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(Job)
                        .where(Job.job_key == request.job_key)
                        .values(attempts=MAX_ATTEMPTS - 1)
                    )
            assert await run_one(database, settings, adapter) == "failed"
            assert await stored(database, request.dataset_id) == 0
            async with database.sessions() as db:
                job = await db.get(Job, request.job_key)
                assert job and job.failure_code == failure and job.lease_token is None
            assert await run_one(database, settings, adapter) == "idle"

    asyncio.run(verify())
