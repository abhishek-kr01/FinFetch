import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update

from finfetch.db import Database
from finfetch.market import financial_tables as tables
from finfetch.market.catalog_store import store_catalog
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_contracts import FinancialBatch
from finfetch.market.financial_fixtures import (
    LAST_CLOSE,
    MIDDLE_SESSION,
    financial_dataset_id,
    financial_fixture,
)
from finfetch.market.financial_store import (
    InvalidFinancialData,
    candle_freshness,
    store_financial_batch,
)
from finfetch.market.fixtures import SyntheticCatalog, dataset_id
from finfetch.market.models import DatasetRight, InstrumentSymbol
from finfetch.market.research import Research
from finfetch.market.service import (
    CatalogUnavailable,
    fetch_catalog,
    require_catalog_right,
)
from finfetch.market.worker import (
    ingest_financial_fixture,
    refresh_fixtures,
    seed_synthetic_catalog,
)
from finfetch.settings import Settings


@pytest.mark.parametrize(
    "change",
    [
        {"low": "102"},
        {"close": 0.1},
        {"close": "Infinity"},
        {"close": "1.000000001"},
        {"volume": -1},
        {"currency": "inr"},
        {"published_at": "2024-07-03T17:00:00"},
    ],
)
def test_rejects_malformed_financial_input(change: dict[str, object]) -> None:
    batch = financial_fixture("US")
    with pytest.raises(ValidationError):
        FinancialBatch.model_validate(
            batch.model_copy(
                update={"candles": (batch.candles[0].model_copy(update=change),)}
            )
        )


@pytest.mark.integration
def test_financial_pipeline_preserves_revisions_basis_calendars_and_rights() -> None:
    if os.getenv("FINFETCH_APP_ENV") != "test" or not os.getenv(
        "FINFETCH_DATABASE_URL"
    ):
        pytest.skip("requires isolated PostgreSQL")

    async def verify() -> None:
        settings = Settings.load()
        database = Database(settings.database)
        try:
            markets: tuple[MarketCode, ...] = ("US", "IN")
            for market in markets:
                batch = financial_fixture(market)
                scope = CatalogScope(financial_dataset_id(market), market)
                first = batch.candles[0]
                # Use the historical fixture clock for state tests and keep retrieval before the lookup.
                fixture_retrieved = batch.sessions[0].closes_at
                assert fixture_retrieved
                async with database.sessions() as db:
                    await seed_synthetic_catalog(db)
                    catalog_scope = CatalogScope(dataset_id(market), market)
                    snapshot, _ = await fetch_catalog(
                        db, settings, catalog_scope, SyntheticCatalog()
                    )
                    allowed = await require_catalog_right(
                        db, settings, catalog_scope, Operation.STORE
                    )
                    await store_catalog(
                        db,
                        catalog_scope,
                        snapshot,
                        allowed,
                        date(2020, 1, 1),
                        date(2024, 7, 5),
                    )
                    await ingest_financial_fixture(db, settings, market)
                    await store_financial_batch(db, settings, scope, batch)
                    for table, count in (
                        (tables.candles, len(batch.candles)),
                        (tables.quotes, 1),
                        (tables.filings, len(batch.filings)),
                        (tables.facts, len(batch.facts)),
                        (tables.actions, len(batch.actions)),
                        (tables.metrics, 1),
                    ):
                        assert (
                            await db.scalar(
                                select(func.count())
                                .select_from(table)
                                .filter_by(dataset_id=scope.dataset_id)
                            )
                            == count
                        )
                    written = (
                        await db.execute(
                            select(
                                tables.candles.c.open,
                                tables.candles.c.volume,
                                tables.candles.c.source_ref,
                            ).filter_by(
                                dataset_id=scope.dataset_id,
                                adjustment="raw",
                                trading_date=first.trading_date,
                            )
                        )
                    ).one()
                    assert written.open == Decimal("100.00000001")
                    assert written.source_ref.startswith("finfetch:synthetic:")
                    assert (
                        await db.scalar(
                            select(tables.candles.c.volume).filter_by(
                                dataset_id=scope.dataset_id, adjustment="split_adjusted"
                            )
                        )
                        is None
                    )
                    revisions = list(
                        await db.scalars(
                            select(tables.facts.c.value)
                            .filter_by(
                                dataset_id=scope.dataset_id,
                                issuer_id=batch.filings[0].issuer_id,
                                period="annual",
                                concept="revenue",
                            )
                            .order_by(tables.facts.c.published_at)
                        )
                    )
                    assert revisions == [
                        Decimal("12000000.00000001"),
                        Decimal("12100000.00000001"),
                    ]
                    assert await db.scalar(
                        select(tables.filings.c.amended_filing_id).filter_by(
                            dataset_id=scope.dataset_id, accession="demo-amended"
                        )
                    )
                    # Age only the disposable observations; expiry denies reads,
                    # explicit revalidation restores access without changing revisions.
                    before = datetime.now(UTC) - timedelta(hours=25)
                    for table in (
                        tables.quotes,
                        tables.candles,
                        tables.filings,
                        tables.facts,
                        tables.actions,
                        tables.metrics,
                    ):
                        await db.execute(
                            update(table)
                            .where(table.c.dataset_id == scope.dataset_id)
                            .values(retrieved_at=before, revalidated_at=None)
                        )
                    denied = await Research(
                        db, settings, market, datetime.now(UTC)
                    ).quote(first.instrument_id, LAST_CLOSE[market])
                    assert denied.price is None
                    await refresh_fixtures(db, settings, market)
                    await refresh_fixtures(db, settings, market)
                    restored = await Research(
                        db, settings, market, datetime.now(UTC)
                    ).quote(first.instrument_id, LAST_CLOSE[market])
                    assert (
                        restored.price == Decimal(101) and restored.source is not None
                    )
                    assert (
                        restored.source.retrieved_at == before
                        and restored.source.revalidated_at is not None
                    )
                    assert restored.source.revalidated_at > before
                    await db.execute(
                        update(InstrumentSymbol)
                        .where(InstrumentSymbol.dataset_id == catalog_scope.dataset_id)
                        .values(recorded_at=before)
                    )
                    assert (
                        await Research(db, settings, market, datetime.now(UTC)).quote(
                            first.instrument_id, LAST_CLOSE[market]
                        )
                    ).price is None
                    await refresh_fixtures(db, settings, market)
                    assert (
                        await Research(db, settings, market, datetime.now(UTC)).quote(
                            first.instrument_id, LAST_CLOSE[market]
                        )
                    ).price == Decimal(101)
                    async with db.begin_nested() as expired:
                        await db.execute(
                            update(DatasetRight)
                            .where(DatasetRight.dataset_id == scope.dataset_id)
                            .values(
                                reviewed_at=datetime.now(UTC) - timedelta(days=31),
                                expires_at=datetime.now(UTC) - timedelta(days=1),
                            )
                        )
                        with pytest.raises(CatalogUnavailable):
                            await refresh_fixtures(db, settings, market)
                        await expired.rollback()
                    assert await db.scalar(
                        select(tables.metrics.c.input_fact_id).filter_by(
                            dataset_id=scope.dataset_id
                        )
                    )
                    for patch in (
                        {"close": Decimal("100")},
                        {"currency": "INR" if market == "US" else "USD"},
                        {"published_at": datetime.now(UTC) + timedelta(days=1)},
                        {"trading_date": MIDDLE_SESSION},
                    ):
                        with pytest.raises(InvalidFinancialData):
                            await store_financial_batch(
                                db,
                                settings,
                                scope,
                                batch.model_copy(
                                    update={
                                        "candles": (first.model_copy(update=patch),)
                                    }
                                ),
                            )
                    await db.execute(
                        update(tables.candles)
                        .where(
                            tables.candles.c.dataset_id == scope.dataset_id,
                            tables.candles.c.adjustment == "raw",
                        )
                        .values(retrieved_at=fixture_retrieved, revalidated_at=None)
                    )
                    friday = batch.sessions[-1].closes_at
                    assert friday
                    assert await candle_freshness(
                        db,
                        settings,
                        scope,
                        first.instrument_id,
                        "raw",
                        now=fixture_retrieved + timedelta(minutes=1),
                    ) == ("eod", "latest_completed_session")
                    # Increase retention only inside this isolated fixture to cover the holiday interval.
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == scope.dataset_id,
                            DatasetRight.operation == "store",
                        )
                        .values(retention_seconds=300_000)
                    )
                    assert await candle_freshness(
                        db,
                        settings,
                        scope,
                        first.instrument_id,
                        "raw",
                        now=friday + timedelta(minutes=1),
                    ) == ("stale", "missing_latest_session")
                    assert await candle_freshness(
                        db,
                        settings,
                        scope,
                        first.instrument_id,
                        "raw",
                        now=friday + timedelta(days=1),
                    ) == ("unavailable", "calendar_unknown")
                    await db.execute(
                        update(DatasetRight)
                        .where(DatasetRight.dataset_id == scope.dataset_id)
                        .values(revoked_at=datetime.now(UTC))
                    )
                    assert await candle_freshness(
                        db,
                        settings,
                        scope,
                        first.instrument_id,
                        "raw",
                        now=fixture_retrieved,
                    ) == ("unavailable", "rights_unavailable")
                    with pytest.raises(CatalogUnavailable):
                        await store_financial_batch(db, settings, scope, batch)
                    with pytest.raises(CatalogUnavailable):
                        await refresh_fixtures(db, settings, market)
        finally:
            await database.close()

    asyncio.run(verify())
