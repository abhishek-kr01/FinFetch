import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database
from finfetch.market.contracts import (
    CatalogScope,
    CatalogSnapshot,
    MarketCode,
    Operation,
)
from finfetch.market.fixtures import RENAME, SyntheticCatalog
from finfetch.market.models import (
    Dataset,
    DatasetRight,
    Exchange,
    Instrument,
    InstrumentSymbol,
    Issuer,
    IssuerIdentifier,
    Market,
    Provider,
)
from finfetch.market.service import (
    CatalogUnavailable,
    fetch_catalog,
    require_catalog_right,
    resolve_symbol,
)
from finfetch.settings import Settings

FIXTURE_PROVIDER = SyntheticCatalog()
pytestmark = pytest.mark.integration


@asynccontextmanager
async def catalog() -> AsyncIterator[tuple[AsyncSession, Settings]]:
    if os.getenv("FINFETCH_APP_ENV") != "test" or not os.getenv(
        "FINFETCH_DATABASE_URL"
    ):
        pytest.skip("requires the isolated test PostgreSQL database")
    settings = Settings.load()
    database = Database(settings.database)
    try:
        async with database.sessions() as db:
            db.add(
                Provider(
                    key=FIXTURE_PROVIDER.key,
                    name="Synthetic",
                    plan="test",
                    enabled=True,
                )
            )
            yield db, settings
    finally:
        await database.close()


async def seed_catalog(
    db: AsyncSession, settings: Settings, market: MarketCode
) -> tuple[CatalogScope, CatalogSnapshot]:
    currency = "USD" if market == "US" else "INR"
    venues = ("XNAS", "XNYS") if market == "US" else ("XNSE", "XBOM")
    timezone = "America/New_York" if market == "US" else "Asia/Kolkata"
    await db.execute(
        insert(Market)
        .values(code=market, name=market, currency=currency)
        .on_conflict_do_nothing()
    )
    await db.execute(
        insert(Exchange)
        .values(
            [
                {
                    "mic": mic,
                    "market_code": market,
                    "name": mic,
                    "timezone": timezone,
                    "calendar_id": mic,
                }
                for mic in venues
            ]
        )
        .on_conflict_do_nothing()
    )
    dataset = Dataset(
        provider_key=FIXTURE_PROVIDER.key,
        key=f"instruments-{market.lower()}",
        market_code=market,
        capability="instruments",
        feed_scope="synthetic",
        enabled=True,
    )
    db.add(dataset)
    await db.flush()
    now = datetime.now(UTC)
    db.add_all(
        DatasetRight(
            dataset_id=dataset.id,
            version=1,
            operation=operation.value,
            decision=decision,
            reviewed_at=now - timedelta(days=1),
            expires_at=now + timedelta(days=1),
            evidence_ref="finfetch:synthetic:catalog:v1",
            terms_version="synthetic-v1",
            reviewer="test",
            attribution="Synthetic FinFetch fixture",
            retention_seconds=86_400 if operation == Operation.STORE else None,
        )
        for operation, decision in (
            (Operation.FETCH, "allowed"),
            (Operation.STORE, "allowed"),
            (Operation.PRIVATE_DISPLAY, "allowed"),
            (Operation.CACHE, "unknown"),
            (Operation.DERIVE, "denied"),
        )
    )
    scope = CatalogScope(dataset.id, market)
    snapshot, fetch = await fetch_catalog(db, settings, scope, FIXTURE_PROVIDER)
    store = await require_catalog_right(db, settings, scope, Operation.STORE)
    assert fetch.version == store.version
    assert store.attribution == "Synthetic FinFetch fixture"
    issuers = {row.issuer_id: row for row in snapshot.listings}
    instruments = {row.instrument_id: row for row in snapshot.listings}
    db.add_all(
        Issuer(
            id=row.issuer_id,
            name=row.issuer_name,
            domicile=row.issuer_domicile,
            mode="synthetic",
        )
        for row in issuers.values()
    )
    await db.flush()
    for row in issuers.values():
        db.add(
            IssuerIdentifier(
                issuer_id=row.issuer_id,
                mode="synthetic",
                namespace="fixture",
                value=str(row.issuer_id),
            )
        )
    db.add_all(
        Instrument(
            id=row.instrument_id,
            issuer_id=row.issuer_id,
            exchange_mic=row.exchange_mic,
            mode="synthetic",
            currency=row.currency,
        )
        for row in instruments.values()
    )
    await db.flush()
    db.add_all(
        InstrumentSymbol(
            instrument_id=row.instrument_id,
            exchange_mic=row.exchange_mic,
            mode="synthetic",
            symbol=row.symbol,
            valid_from=row.valid_from,
            valid_to=row.valid_to,
            dataset_id=dataset.id,
            rights_version=store.version,
            source_ref=snapshot.source_ref,
        )
        for row in snapshot.listings
    )
    await db.flush()
    return scope, snapshot


def test_symbol_identity_ambiguity_and_reuse_in_us_then_india() -> None:
    async def verify() -> None:
        async with catalog() as (db, settings):
            us, _ = await seed_catalog(db, settings, "US")
            before = await resolve_symbol(
                db, settings, us, "SYNTHOLD", RENAME - timedelta(days=1)
            )
            after = await resolve_symbol(db, settings, us, " synth ", RENAME)
            assert len(before) == 1
            assert [(row.exchange_mic, row.currency) for row in after] == [
                ("XNAS", "USD"),
                ("XNYS", "USD"),
            ]
            assert after[0].instrument_id == before[0].instrument_id
            reused = await resolve_symbol(db, settings, us, "SYNTHOLD", RENAME)
            assert (
                len(reused) == 1 and reused[0].instrument_id != before[0].instrument_id
            )
            assert after[0].timezone == "America/New_York"
            assert await resolve_symbol(db, settings, us, "SYNTH%", RENAME) == ()

            india, _ = await seed_catalog(db, settings, "IN")
            dual = await resolve_symbol(db, settings, india, "synth&m", RENAME)
            assert [row.exchange_mic for row in dual] == ["XBOM", "XNSE"]
            assert dual[0].issuer_id == dual[1].issuer_id
            assert dual[0].instrument_id != dual[1].instrument_id
            assert all(
                row.data_mode == "synthetic"
                and row.issuer_name.startswith("Synthetic ")
                for row in dual
            )
            assert all(
                row.currency == "INR" and row.timezone == "Asia/Kolkata" for row in dual
            )
            assert dual[1].calendar_id == "XNSE"
            assert dual[1].source_ref == "finfetch:synthetic:catalog:v1:IN"
            chosen = await resolve_symbol(
                db, settings, replace(india, exchange_mic="XBOM"), "SYNTH&M", RENAME
            )
            assert chosen == dual[:1]
            with pytest.raises(CatalogUnavailable):
                await resolve_symbol(
                    db, settings, replace(india, exchange_mic="XNAS"), "SYNTH", RENAME
                )

    asyncio.run(verify())


@pytest.mark.parametrize(
    "symbol,exchange,row_index",
    [("SYNTH", "XNAS", 3), ("SYNTHALT", "XNAS", 1), ("SYNTHALT", "XNYS", 1)],
)
def test_constraints_block_overlapping_symbols_and_mismatched_listings(
    symbol: str, exchange: str, row_index: int
) -> None:
    async def verify() -> None:
        async with catalog() as (db, settings):
            scope, snapshot = await seed_catalog(db, settings, "US")
            with pytest.raises(IntegrityError):
                async with db.begin_nested():
                    db.add(
                        InstrumentSymbol(
                            instrument_id=snapshot.listings[row_index].instrument_id,
                            exchange_mic=exchange,
                            mode="synthetic",
                            symbol=symbol,
                            valid_from=RENAME + timedelta(days=1),
                            dataset_id=scope.dataset_id,
                            rights_version=1,
                            source_ref=snapshot.source_ref,
                        )
                    )
                    await db.flush()

    asyncio.run(verify())


def test_operation_market_and_environment_are_independent() -> None:
    async def verify() -> None:
        async with catalog() as (db, settings):
            scope, _ = await seed_catalog(db, settings, "US")
            assert (
                await require_catalog_right(db, settings, scope, Operation.FETCH)
            ).version == 1
            for operation in (
                Operation.CACHE,
                Operation.DERIVE,
                Operation.PUBLIC_DISPLAY,
                Operation.EXPORT,
                Operation.AI_PROCESS,
                Operation.AI_TRANSFER,
            ):
                with pytest.raises(CatalogUnavailable):
                    await require_catalog_right(db, settings, scope, operation)
            for invalid in (
                replace(scope, market="IN"),
                replace(scope, dataset_id=uuid4()),
            ):
                with pytest.raises(CatalogUnavailable):
                    await require_catalog_right(db, settings, invalid, Operation.FETCH)
            for environment in ("staging", "local"):
                remote = Settings(
                    app_env=environment,
                    app_origin="https://example.test",
                    database_url=settings.database_url,
                )
                with pytest.raises(CatalogUnavailable):
                    await require_catalog_right(db, remote, scope, Operation.FETCH)
            dataset = await db.get(Dataset, scope.dataset_id)
            assert dataset
            dataset.exchange_mic = "XNAS"
            for broadened in (scope, replace(scope, exchange_mic="XNYS")):
                with pytest.raises(CatalogUnavailable):
                    await require_catalog_right(
                        db, settings, broadened, Operation.FETCH
                    )
            restricted = replace(scope, exchange_mic="XNAS")
            assert (
                await require_catalog_right(db, settings, restricted, Operation.FETCH)
            ).version == 1
            await db.execute(
                update(Dataset)
                .where(Dataset.id == scope.dataset_id)
                .values(feed_scope="venue_only")
            )
            with pytest.raises(CatalogUnavailable):
                await require_catalog_right(db, settings, restricted, Operation.FETCH)

    asyncio.run(verify())


@pytest.mark.parametrize(
    "failure", ["expired", "revoked", "disabled", "unreviewed_version"]
)
def test_policy_changes_block_already_stored_catalog(failure: str) -> None:
    async def verify() -> None:
        async with catalog() as (db, settings):
            scope, _ = await seed_catalog(db, settings, "US")
            assert await resolve_symbol(db, settings, scope, "SYNTH", RENAME)
            right = await db.get(
                DatasetRight, (scope.dataset_id, 1, Operation.PRIVATE_DISPLAY.value)
            )
            assert right
            if failure == "revoked":
                right.revoked_at = datetime.now(UTC)
            elif failure == "expired":
                right.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            elif failure == "unreviewed_version":
                dataset = await db.get(Dataset, scope.dataset_id)
                assert dataset
                dataset.rights_version = 2
            else:
                provider = await db.get(Provider, FIXTURE_PROVIDER.key)
                assert provider
                provider.enabled = False
            with pytest.raises(CatalogUnavailable):
                await resolve_symbol(db, settings, scope, "SYNTH", RENAME)

    asyncio.run(verify())


def test_catalog_retention_and_provenance_are_checked_on_read() -> None:
    async def verify() -> None:
        async with catalog() as (db, settings):
            scope, _ = await seed_catalog(db, settings, "US")
            await db.execute(
                update(InstrumentSymbol)
                .where(InstrumentSymbol.exchange_mic == "XNAS")
                .values(recorded_at=datetime.now(UTC) - timedelta(days=2))
            )
            results = await resolve_symbol(db, settings, scope, "SYNTH", RENAME)
            assert [row.exchange_mic for row in results] == ["XNYS"]
            await db.execute(
                update(InstrumentSymbol)
                .where(InstrumentSymbol.exchange_mic == "XNYS")
                .values(rights_version=2)
            )
            assert await resolve_symbol(db, settings, scope, "SYNTH", RENAME) == ()

    asyncio.run(verify())


def test_fetch_checks_rights_before_call_and_rejects_incompatible_payload() -> None:
    class FakeProvider(SyntheticCatalog):
        calls = 0

        async def list_instruments(
            self, market: MarketCode, exchange_mic: str | None
        ) -> CatalogSnapshot:
            self.calls += 1
            snapshot = await super().list_instruments(market, exchange_mic)
            return replace(snapshot, data_mode="real")

    async def verify() -> None:
        async with catalog() as (db, settings):
            scope, _ = await seed_catalog(db, settings, "US")
            provider = FakeProvider()
            for invalid in (
                replace(scope, exchange_mic="XNSE"),
                CatalogScope(UUID(int=0), "US"),
            ):
                with pytest.raises(CatalogUnavailable):
                    await fetch_catalog(db, settings, invalid, provider)
            assert provider.calls == 0
            with pytest.raises(CatalogUnavailable):
                await fetch_catalog(db, settings, scope, provider)
            assert provider.calls == 1

    asyncio.run(verify())
