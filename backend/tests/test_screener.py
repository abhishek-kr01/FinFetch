import asyncio
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import cast

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_identity import ORIGIN, address, csrf, login, register, send, verified_account

from finfetch.db import Database
from finfetch.main import create_app
from finfetch.market.catalog_store import store_catalog
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_fixtures import financial_dataset_id
from finfetch.market.fixtures import SyntheticCatalog, dataset_id
from finfetch.market.models import DatasetRight
from finfetch.market.screen_contracts import ScreenRequest
from finfetch.market.service import fetch_catalog, require_catalog_right
from finfetch.market.worker import ingest_financial_fixture, seed_synthetic_catalog
from finfetch.settings import Settings

SCREEN = "/api/v1/research/screen"
SAVED = "/research/saved-screens"


@pytest.mark.parametrize(
    "payload",
    [
        {"exchange": "XNSE"},
        {"sort": {"field": "ticker_price"}},
        {"limit": 100},
        {"filters": [{"field": "revenue", "op": "eq", "value": "2"}]},
        {"filters": [{"field": "revenue", "op": "gte", "value": 2.3}]},
        {"filters": [{"field": "revenue", "op": "gte", "value": "NaN"}]},
        {
            "filters": [
                {"field": "revenue", "op": "gte", "value": "2"},
                {"field": "revenue", "op": "lte", "value": "3"},
            ]
        },
    ],
)
def test_screen_request_rejects_unsupported_inputs(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ScreenRequest.model_validate({"market": "US", **payload})


def test_screen_requires_enabled_loopback_fixture() -> None:
    settings = Settings(
        app_env="test",
        app_origin=ORIGIN,
        research_fixtures=False,
        database_url=SecretStr("postgresql+asyncpg://localhost:1/unused"),
    )
    with TestClient(
        create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 50000)
    ) as client:
        assert client.post(SCREEN, json={"market": "US"}).status_code == 404


@pytest.fixture
def config() -> Settings:
    url = os.getenv("FINFETCH_DATABASE_URL")
    if os.getenv("FINFETCH_APP_ENV") != "test" or not url:
        pytest.skip("requires isolated PostgreSQL")
    return Settings(
        app_env="test",
        app_origin=ORIGIN,
        research_fixtures=True,
        auth_fixtures=True,
        database_url=SecretStr(url),
        sec_fundamentals_pilot=False,
    )


@pytest.mark.integration
def test_screen_financial_rules_paging_and_grants(config: Settings) -> None:
    async def scenario() -> None:
        app = create_app(config)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as client,
        ):
            database = cast(Database, app.state.database)
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                async with database.sessions.begin() as db:
                    await seed_synthetic_catalog(db)
                    markets: tuple[MarketCode, ...] = ("US", "IN")
                    for market in markets:
                        scope = CatalogScope(dataset_id(market), market)
                        catalog, _ = await fetch_catalog(
                            db, config, scope, SyntheticCatalog()
                        )
                        grant = await require_catalog_right(
                            db, config, scope, Operation.STORE
                        )
                        await store_catalog(
                            db,
                            scope,
                            catalog,
                            grant,
                            date(2020, 1, 1),
                            date(2024, 7, 5),
                        )
                        await ingest_financial_fixture(db, config, market)

                async def screen(**spec: object) -> dict[str, object]:
                    response = await client.post(SCREEN, json={"market": "US", **spec})
                    response.raise_for_status()
                    return cast(dict[str, object], response.json())

                def names(response: dict[str, object]) -> list[str]:
                    items = cast(list[dict[str, dict[str, str]]], response["items"])
                    return [item["listing"]["issuer_name"] for item in items]

                ranked = {"sort": {"field": "revenue", "direction": "desc"}, "limit": 1}
                first = await screen(**ranked)
                assert first["universe_size"] == first["matched_count"] == 3
                assert names(first) == ["Synthetic Birch Supply"]
                assert first["next_cursor"]
                second = await screen(**ranked, cursor=first["next_cursor"])
                assert names(second) == ["Synthetic Maple Grid"]
                assert names(await screen(**ranked, cursor=second["next_cursor"])) == [
                    "Synthetic Cedar Works"
                ]
                assert (
                    await client.post(
                        SCREEN, json={"market": "IN", "cursor": first["next_cursor"]}
                    )
                ).status_code == 422

                assert names(
                    await screen(
                        filters=[
                            {
                                "field": "revenue",
                                "op": "gte",
                                "value": "12100000.00000001",
                            }
                        ]
                    )
                ) == ["Synthetic Birch Supply", "Synthetic Maple Grid"]
                assert names(
                    await screen(
                        filters=[
                            {
                                "field": "revenue",
                                "op": "gte",
                                "value": "12100000.00000002",
                            }
                        ]
                    )
                ) == ["Synthetic Birch Supply"]
                assert names(
                    await screen(
                        as_of="2024-06-01T00:00:00Z",
                        filters=[
                            {"field": "revenue", "op": "gte", "value": "12100000"}
                        ],
                    )
                ) == ["Synthetic Birch Supply"]
                loss = await screen(
                    filters=[
                        {"field": "net_margin", "op": "lte", "value": "-0.042"},
                        {"field": "operating_cash_flow", "op": "lte", "value": "-1"},
                    ]
                )
                assert (
                    names(loss) == ["Synthetic Birch Supply"]
                    and loss["excluded_missing"] == 1
                )
                row = cast(list[dict[str, str]], loss["items"])[0]
                assert (
                    Decimal(row["net_margin"]) == Decimal("-0.042")
                    and Decimal(row["operating_cash_flow"]) == -2_000_000
                )
                assert names(
                    await screen(
                        filters=[{"field": "revenue", "op": "lte", "value": "0"}]
                    )
                ) == ["Synthetic Cedar Works"]
                india = await screen(
                    market="IN",
                    filters=[{"field": "revenue", "op": "gte", "value": "0"}],
                )
                assert names(india) == [
                    "Synthetic Monsoon Textiles",
                    "Synthetic Monsoon Textiles",
                    "Synthetic River Systems",
                ]
                assert india["excluded_missing"] == 1
                assert names(
                    await screen(
                        market="IN",
                        exchange="XBOM",
                        filters=[{"field": "revenue", "op": "gte", "value": "0"}],
                    )
                ) == ["Synthetic Monsoon Textiles"]

                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == financial_dataset_id("US"),
                            DatasetRight.operation == Operation.DERIVE.value,
                        )
                        .values(revoked_at=datetime.now().astimezone())
                    )
                denied = await screen(
                    filters=[{"field": "net_margin", "op": "gte", "value": "0"}]
                )
                assert denied["reason"] == "metric_unavailable" and not denied["items"]
                raw = await screen()
                assert not raw["margin_available"] and all(
                    item["net_margin"] is None
                    for item in cast(list[dict[str, object]], raw["items"])
                )
                assert (
                    await client.post(
                        SCREEN,
                        json={"market": "US", **ranked, "cursor": first["next_cursor"]},
                    )
                ).status_code == 422
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == financial_dataset_id("US"),
                            DatasetRight.operation == Operation.STORE.value,
                        )
                        .values(
                            expires_at=datetime.now().astimezone()
                            + timedelta(seconds=1)
                        )
                    )
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == financial_dataset_id("US"),
                            DatasetRight.operation == Operation.STORE.value,
                        )
                        .values(revoked_at=datetime.now().astimezone())
                    )
                assert (await screen())["reason"] == "rights_unavailable"
                assert names(await screen(market="IN"))
                await transaction.rollback()

    asyncio.run(scenario())


@pytest.mark.integration
def test_saved_screens_require_verified_owner_csrf_and_active_session(
    config: Settings,
) -> None:
    spec = {
        "title": "Annual screen",
        "spec": {
            "market": "US",
            "filters": [{"field": "revenue", "op": "gte", "value": "10000000"}],
        },
    }
    with (
        TestClient(
            create_app(config), base_url=ORIGIN, client=("127.0.0.1", 50000)
        ) as owner,
        TestClient(
            create_app(config), base_url=ORIGIN, client=("127.0.0.1", 50001)
        ) as other,
    ):
        assert send(owner, SAVED, spec).status_code == 401
        verified_account(owner, address())
        assert owner.post("/api/v1" + SAVED, json=spec).status_code == 403
        assert (
            owner.post(
                "/api/v1" + SAVED,
                json=spec,
                headers={**csrf(owner), "Origin": "https://other.example"},
            ).status_code
            == 404
        )
        saved = send(owner, SAVED, spec)
        assert saved.status_code == 201
        assert send(owner, SAVED, spec).status_code == 409
        assert send(owner, SAVED, method="GET").json() == [saved.json()]
        unverified = address()
        assert register(other, unverified).status_code == 202
        assert login(other, unverified).status_code == 200
        assert send(other, SAVED, spec).status_code == 403
        verified_account(other, address())
        assert send(other, SAVED, method="GET").json() == []
        assert send(other, SAVED, spec).json()["id"] != saved.json()["id"]
        assert send(owner, "/auth/logout").status_code == 204
        assert send(owner, SAVED, method="GET").status_code == 401
