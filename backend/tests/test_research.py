import asyncio
import os
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from finfetch.db import Database
from finfetch.main import create_app
from finfetch.market.calculations import indicators, net_margin, price_math
from finfetch.market.catalog_store import store_catalog
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_fixtures import financial_dataset_id, financial_fixture
from finfetch.market.financial_store import store_financial_batch
from finfetch.market.fixtures import LISTINGS, SyntheticCatalog, dataset_id
from finfetch.market.models import DatasetRight
from finfetch.market.service import fetch_catalog, require_catalog_right
from finfetch.market.worker import ingest_financial_fixture, seed_synthetic_catalog
from finfetch.settings import Settings


def test_exact_financial_calculations_and_nulls() -> None:
    change = price_math(
        "price_change",
        Decimal("12345678901234567890.00000001"),
        Decimal("12345678901234567890.00000002"),
    )
    assert change.value is not None and Decimal("8.10e-26") < change.value < Decimal(
        "8.11e-26"
    )
    assert change.unit == "percent"
    with localcontext(prec=2):
        assert price_math("return", Decimal(50), Decimal(55)).value == Decimal("0.1")
        assert price_math(
            "cagr", Decimal(100), Decimal(121), Decimal(2)
        ).value == Decimal("0.1")
        assert net_margin(Decimal(-25), Decimal(100)).value == Decimal("-0.25")
    assert price_math("return", Decimal(0), Decimal(1)).value is None
    assert price_math("cagr", Decimal(1), Decimal(2), Decimal(0)).value is None
    assert net_margin(None, Decimal(1)).reason == "missing_input"
    assert net_margin(Decimal(1), Decimal(0)).value is None


def test_indicator_golden_series_and_warmup() -> None:
    flat = {row.formula: row for row in indicators([Decimal(8)] * 30)}
    assert {
        key: flat[key].value
        for key in ("sma", "ema", "rsi", "macd", "bollinger_lower", "bollinger_upper")
    } == {
        "sma": 8,
        "ema": 8,
        "rsi": 50,
        "macd": 0,
        "bollinger_lower": 8,
        "bollinger_upper": 8,
    }
    increasing = {
        row.formula: row.value for row in indicators([Decimal(n) for n in range(1, 31)])
    }
    assert increasing["sma"] == Decimal("20.5")
    assert increasing["ema"] == Decimal("20.5")
    assert increasing["rsi"] == 100 and increasing["macd"] == 7
    assert all(
        row.reason == "insufficient_history" for row in indicators([Decimal(3)] * 12)
    )
    assert all(
        row.reason == "incomplete_series" for row in indicators([Decimal(1), None])
    )


@pytest.mark.parametrize(
    "scheme,environment,enabled,peer",
    [
        ("http://127.0.0.1", "test", False, "127.0.0.1"),
        ("http://127.0.0.1", "test", True, "192.0.2.10"),
        ("https://example.test", "staging", True, "127.0.0.1"),
    ],
)
def test_fixture_routes_fail_closed_without_opening_database(
    scheme: str, environment: str, enabled: bool, peer: str
) -> None:
    settings = Settings.model_validate(
        {
            "app_env": environment,
            "app_origin": scheme,
            "research_fixtures": enabled,
            "database_url": SecretStr("postgresql+asyncpg://demo@127.0.0.1:1/unused"),
        }
    )
    with TestClient(
        create_app(settings), base_url=scheme, client=(peer, 4444)
    ) as client:
        assert client.get("/api/v1/instruments?market=US").status_code == 404
        assert client.get("/api/v1/research/home?market=US").status_code == 404
        assert client.get("/api/v1/capabilities").json()["markets"] == {
            "US": False,
            "IN": False,
        }


async def prepare_research_database(session: AsyncSession, settings: Settings) -> None:
    await seed_synthetic_catalog(session)
    markets: tuple[MarketCode, ...] = ("US", "IN")
    for market in markets:
        scope = CatalogScope(dataset_id(market), market)
        catalog, _ = await fetch_catalog(session, settings, scope, SyntheticCatalog())
        grant = await require_catalog_right(session, settings, scope, Operation.STORE)
        await store_catalog(
            session, scope, catalog, grant, date(2020, 1, 1), date(2024, 7, 5)
        )
        await ingest_financial_fixture(session, settings, market)
        batch = financial_fixture(market)
        added = []
        for day in batch.sessions[1:]:
            if day.closes_at is None:
                continue
            for base in batch.candles:
                added.append(
                    base.model_copy(
                        update={
                            "trading_date": day.trading_date,
                            "starts_at": day.opens_at,
                            "ends_at": day.closes_at,
                            "published_at": day.closes_at,
                            "open": "55",
                            "high": "56",
                            "low": "54",
                            "close": "55",
                        }
                    )
                )
        # Retain all fixture identities while supplying complete intervals for the read tests.
        supplemental = batch.model_copy(
            update={
                "candles": tuple(added),
                "quotes": (),
                "filings": (),
                "facts": (),
                "actions": (),
                "metrics": (),
            }
        )
        await store_financial_batch(
            session,
            settings,
            CatalogScope(financial_dataset_id(market), market),
            supplemental,
        )


@pytest.mark.integration
def test_versioned_us_and_india_research_contracts() -> None:
    if os.getenv("FINFETCH_APP_ENV") != "test" or not os.getenv(
        "FINFETCH_DATABASE_URL"
    ):
        pytest.skip("requires isolated PostgreSQL")
    config = Settings.load().model_copy(update={"research_fixtures": True})

    async def verify() -> None:
        app = create_app(config)
        async with app.router.lifespan_context(app):
            database: Database = app.state.database
            async with (
                database.engine.connect() as connection,
                connection.begin() as transaction,
            ):
                database.sessions = async_sessionmaker(
                    connection,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                async with database.sessions.begin() as session:
                    await prepare_research_database(session, config)
                transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 4444))
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://127.0.0.1"
                ) as client:
                    cases: tuple[tuple[MarketCode, str, str], ...] = (
                        ("US", "SYNTH", "USD"),
                        ("IN", "SYNTH&M", "INR"),
                    )
                    for market, ticker, unit in cases:
                        listing = LISTINGS[market][0]
                        end_of_session = (
                            "2024-07-05T22:00:00Z"
                            if market == "US"
                            else "2024-07-05T16:00:00Z"
                        )
                        capabilities = (
                            await client.get(
                                "/api/v1/research/capabilities",
                                params={"market": market},
                            )
                        ).json()
                        assert (
                            capabilities["calculations"]
                            and capabilities["real_data"] is False
                        )
                        home = await client.get(
                            "/api/v1/research/home", params={"market": market}
                        )
                        assert home.status_code == 200
                        assert home.headers["cache-control"] == "no-store"
                        snapshot = home.json()
                        assert snapshot["market"] == market and snapshot["is_demo"]
                        sample = snapshot["sample"]
                        assert sample["listing"]["symbol"] == ticker
                        quote = sample["quote"]
                        assert quote["currency"] == unit
                        assert quote["instrument_id"] == str(listing.instrument_id)
                        assert quote["freshness"] == "stale"
                        assert quote["trading_date"] == "2024-07-03"
                        assert Decimal(quote["price"]) == Decimal("101")
                        response = await client.get(
                            "/api/v1/instruments",
                            params={"market": market, "q": ticker, "limit": 1},
                        )
                        assert response.status_code == 200, response.text
                        page = response.json()
                        assert (
                            page["items"][0]["currency"] == unit
                            and page["is_demo"] is True
                        )
                        assert page["items"][0]["kind"] == "equity"
                        assert response.headers["cache-control"] == "no-store"
                        following = (
                            await client.get(
                                "/api/v1/instruments",
                                params={
                                    "market": market,
                                    "q": ticker,
                                    "limit": 1,
                                    "cursor": page["next_cursor"],
                                },
                            )
                        ).json()
                        assert (
                            following["items"][0]["instrument_id"]
                            != page["items"][0]["instrument_id"]
                        )
                        assert (
                            await client.get(
                                "/api/v1/instruments",
                                params={"market": market, "q": "%"},
                            )
                        ).json()["items"] == []
                        address = f"/api/v1/instruments/{listing.instrument_id}"
                        venue = (
                            await client.get(
                                "/api/v1/instruments",
                                params={
                                    "market": market,
                                    "q": listing.issuer_name.swapcase(),
                                    "exchange": listing.exchange_mic,
                                },
                            )
                        ).json()
                        assert [row["instrument_id"] for row in venue["items"]] == [
                            str(listing.instrument_id)
                        ]
                        assert (
                            await client.get(
                                address,
                                params={"market": "IN" if market == "US" else "US"},
                            )
                        ).status_code == 404
                        assert (
                            await client.get(address, params={"market": market})
                        ).json()["issuer_id"] == str(listing.issuer_id)
                        quote = (
                            await client.get(
                                address + "/quote",
                                params={
                                    "market": market,
                                    "as_of": "2024-07-03T22:00:00Z",
                                },
                            )
                        ).json()
                        assert (
                            quote["price"] == "101.00000000"
                            and quote["freshness"] == "eod"
                        )
                        assert (
                            quote["source"]["feed_scope"] == "synthetic"
                            and quote["source"]["rights_version"] == 1
                        )
                        delayed = (
                            await client.get(
                                address + "/quote",
                                params={
                                    "market": market,
                                    "as_of": end_of_session,
                                },
                            )
                        ).json()
                        assert (
                            delayed["freshness"] == "stale"
                            and delayed["previous_freshness"] == "eod"
                        )
                        params = {
                            "market": market,
                            "start": "2024-07-03",
                            "through": "2024-07-05",
                            "as_of": end_of_session,
                        }
                        series = (
                            await client.get(
                                address + "/candles",
                                params={**params, "adjustment": "split_adjusted"},
                            )
                        ).json()
                        assert series["status"] == "complete" and len(
                            series["bars"]
                        ) == (2 if market == "US" else 3)
                        assert series["bars"][0]["volume"] is None
                        metrics = (
                            await client.get(address + "/metrics", params=params)
                        ).json()
                        values = {row["formula"]: row for row in metrics["values"]}
                        assert abs(
                            Decimal(values["price_change"]["value"])
                            - Decimal("8.91089108910891")
                        ) < Decimal("1e-12")
                        assert values["price_change"]["unit"] == "percent"
                        assert len(values["return"]["inputs"]) == 2
                        incomplete = (
                            await client.get(
                                address + "/metrics",
                                params={
                                    **params,
                                    "through": "2024-07-06",
                                    "as_of": "2024-07-06T22:00:00Z",
                                },
                            )
                        ).json()
                        assert all(
                            row["value"] is None
                            and row["reason"] == "incomplete_series"
                            for row in incomplete["values"]
                        )
                        blocked = (
                            await client.get(
                                address + "/metrics",
                                params={**params, "adjustment": "raw"},
                            )
                        ).json()
                        assert all(
                            row["value"] is None
                            and row["reason"] == "split_requires_adjusted_series"
                            for row in blocked["values"]
                        )
                        issuer = f"/api/v1/companies/{listing.issuer_id}"
                        old = (
                            await client.get(
                                issuer + "/financials",
                                params={
                                    "market": market,
                                    "as_of": "2024-05-12T20:00:00Z",
                                },
                            )
                        ).json()
                        assert {row["accession"] for row in old["facts"]} == {
                            "demo-original"
                        }
                        margin = (
                            await client.get(
                                issuer + "/metrics",
                                params={
                                    "market": market,
                                    "as_of": "2024-06-30T20:00:00Z",
                                },
                            )
                        ).json()["values"][0]
                        assert abs(Decimal(margin["value"]) - Decimal("0.2")) < Decimal(
                            "1e-12"
                        )
                        assert (
                            len(margin["inputs"]) == 2
                            and margin["formula_version"] == "1.0.0"
                        )
                        assert (
                            await client.get(
                                address + "/candles",
                                params={**params, "interval": "1h"},
                            )
                        ).status_code == 422
                        assert (
                            await client.get(
                                f"/api/v1/instruments/{uuid4()}",
                                params={"market": market},
                            )
                        ).status_code == 404

                    definitions = (
                        await client.get("/api/v1/metrics/definitions")
                    ).json()
                    assert len(definitions) == 10 and {
                        entry["version"] for entry in definitions
                    } == {"1.0.0"}
                    async with database.sessions.begin() as session:
                        await session.execute(
                            update(DatasetRight)
                            .where(
                                DatasetRight.dataset_id == financial_dataset_id("US"),
                                DatasetRight.operation == "derive",
                            )
                            .values(revoked_at=datetime.now(UTC))
                        )
                    gated = (
                        await client.get(
                            "/api/v1/research/capabilities", params={"market": "US"}
                        )
                    ).json()
                    assert gated["observation_reads"] and not gated["calculations"]
                    async with database.sessions.begin() as session:
                        await session.execute(
                            update(DatasetRight)
                            .where(
                                DatasetRight.dataset_id == financial_dataset_id("US"),
                                DatasetRight.operation == "store",
                            )
                            .values(revoked_at=datetime.now(UTC))
                        )
                    hidden = (
                        await client.get(
                            f"/api/v1/instruments/{LISTINGS['US'][0].instrument_id}/quote",
                            params={"market": "US", "as_of": "2024-07-03T22:00:00Z"},
                        )
                    ).json()
                    assert (
                        hidden["price"] is None
                        and hidden["source"] is None
                        and hidden["freshness"] == "unavailable"
                    )
                    assert (await client.get("/api/v1/research/home?market=US")).json()[
                        "sample"
                    ] is None
                    assert (await client.get("/api/v1/research/home?market=IN")).json()[
                        "sample"
                    ] is not None
                await transaction.rollback()

    asyncio.run(verify())
