import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_identity import ORIGIN, PASSWORD, address

from finfetch.db import Database
from finfetch.main import create_app
from finfetch.market import financial_tables as tables
from finfetch.market.catalog_store import store_catalog
from finfetch.market.comparison_contracts import ComparisonRequest
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.financial_fixtures import financial_dataset_id, financial_fixture
from finfetch.market.financial_store import store_financial_batch
from finfetch.market.fixtures import LISTINGS, SyntheticCatalog, dataset_id
from finfetch.market.models import DatasetRight
from finfetch.market.service import fetch_catalog, require_catalog_right
from finfetch.market.worker import ingest_financial_fixture, seed_synthetic_catalog
from finfetch.settings import Settings

PATH = "/api/v1/research/compare"
SAVED = "/research/saved-comparisons"


def selection(market: MarketCode, index: int) -> dict[str, str]:
    return {
        "market": market,
        "instrument_id": str(LISTINGS[market][index].instrument_id),
    }


US = [selection("US", 0), selection("US", 2)]
IN = [selection("IN", 0), selection("IN", 2)]


@pytest.mark.parametrize(
    "body",
    [
        {"listings": US[:1]},
        {"listings": [*US, *IN, *US]},
        {"listings": [US[0], US[0]]},
        {"listings": US, "period": "ttm"},
        {"listings": US, "metrics": ["market_cap"]},
        {"listings": US, "metrics": ["revenue", "revenue"]},
    ],
)
def test_comparison_validates_bounded_spec(body: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ComparisonRequest.model_validate(body)


def test_comparison_default_off() -> None:
    settings = Settings(
        app_env="test",
        app_origin=ORIGIN,
        research_fixtures=False,
        database_url=SecretStr("postgresql+asyncpg://localhost:1/unused"),
    )
    with TestClient(
        create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 50000)
    ) as client:
        assert client.post(PATH, json={"listings": US}).status_code == 404


@pytest.fixture
def settings() -> Settings:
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


async def seed(database: Database, settings: Settings) -> None:
    async with database.sessions.begin() as db:
        await seed_synthetic_catalog(db)
        markets: tuple[MarketCode, ...] = ("US", "IN")
        for market in markets:
            scope = CatalogScope(dataset_id(market), market)
            catalog, _ = await fetch_catalog(db, settings, scope, SyntheticCatalog())
            grant = await require_catalog_right(db, settings, scope, Operation.STORE)
            await store_catalog(
                db, scope, catalog, grant, date(2020, 1, 1), date(2024, 7, 5)
            )
            await ingest_financial_fixture(db, settings, market)


@pytest.mark.integration
def test_comparison_financial_context_permitted_returns_and_partial(
    settings: Settings,
) -> None:
    async def scenario() -> None:
        app = create_app(settings)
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
                await seed(database, settings)

                async def compare(
                    listings: list[dict[str, str]], **extra: object
                ) -> dict[str, object]:
                    response = await client.post(
                        PATH, json={"listings": listings, **extra}
                    )
                    response.raise_for_status()
                    assert response.headers["cache-control"] == "no-store"
                    return cast(dict[str, object], response.json())

                mixed = await compare([US[0], US[1], IN[0]], performance=True)
                data = cast(list[dict[str, object]], mixed["columns"])
                cells = cast(
                    list[dict[str, dict[str, object]]],
                    [column["cells"] for column in data],
                )
                assert Decimal(str(cells[0]["revenue"]["value"])) == Decimal(
                    "12100000.00000001"
                )
                assert Decimal(str(cells[1]["net_margin"]["value"])) == Decimal(
                    "-0.042"
                )
                assert cells[2]["net_income"]["currency"] == "INR"
                assert cells[0]["assets"]["period_start"] is None
                assert cells[0]["revenue"]["filing"] != cells[1]["revenue"]["filing"]
                assert set(cast(list[str], mixed["warnings"])) >= {
                    "currency",
                    "basis",
                    "partial",
                    "price_currency",
                }
                chart = cast(dict[str, object], mixed["performance"])
                assert (
                    chart["start"] == "2024-06-17" and chart["through"] == "2024-06-21"
                )
                for series in cast(list[dict[str, object]], chart["series"]):
                    points = cast(list[dict[str, str]], series["points"])
                    assert len(points) == 5 and Decimal(points[0]["value"]) == 0
                    assert all(point["session"] <= "2024-06-21" for point in points)

                # Same issuer on two venues shares facts, but not listing identity or price series.
                shared = await compare([IN[0], selection("IN", 1)], performance=True)
                assert "shared_issuer" in cast(list[str], shared["warnings"])
                assert cast(dict[str, object], shared["performance"])["reason"]
                missing = await compare([US[0], selection("US", 3), selection("IN", 3)])
                missing_cells = cast(
                    list[dict[str, dict[str, dict[str, object]]]], missing["columns"]
                )
                assert missing_cells[1]["cells"]["revenue"]["value"] == "0.00000000"
                assert missing_cells[1]["cells"]["net_margin"]["value"] is None
                assert missing_cells[2]["cells"]["revenue"]["basis"] == "ifrs"
                partial = await compare(
                    [US[0], {"market": "IN", "instrument_id": US[1]["instrument_id"]}]
                )
                assert (
                    cast(list[dict[str, object]], partial["columns"])[1]["listing"]
                    is None
                )

                # A later annual publication for Birch has a different fiscal window. The
                # newest common annual window stays comparable. A request without a common
                # period exposes the actual contexts rather than aligning dates artificially.
                batch = financial_fixture("US")
                birch = LISTINGS["US"][2].issuer_id
                published = datetime(2024, 6, 20, tzinfo=UTC)
                new = next(
                    filing for filing in batch.filings if filing.issuer_id == birch
                ).model_copy(
                    update={
                        "accession": "comparison-new-period",
                        "period_end": date(2024, 4, 30),
                        "published_at": published,
                    }
                )
                newer = tuple(
                    fact.model_copy(
                        update={
                            "filing_accession": new.accession,
                            "period_start": date(2023, 5, 1),
                            "period_end": new.period_end,
                            "published_at": published,
                        }
                    )
                    for fact in batch.facts
                    if fact.issuer_id == birch
                )
                async with database.sessions.begin() as db:
                    await store_financial_batch(
                        db,
                        settings,
                        CatalogScope(financial_dataset_id("US"), "US"),
                        batch.model_copy(
                            update={
                                "sessions": (),
                                "quotes": (),
                                "candles": (),
                                "filings": (new,),
                                "facts": newer,
                                "metrics": (),
                                "actions": (),
                            }
                        ),
                    )
                aligned = await compare(US)
                assert "period" not in cast(list[str], aligned["warnings"])
                aligned_cells = cast(
                    list[dict[str, dict[str, dict[str, object]]]], aligned["columns"]
                )
                assert (
                    aligned_cells[1]["cells"]["revenue"]["period_end"] == "2024-03-31"
                )
                earlier = await compare(US, as_of="2024-06-01T00:00:00Z")
                earlier_cells = cast(
                    list[dict[str, dict[str, dict[str, object]]]], earlier["columns"]
                )
                assert Decimal(
                    str(earlier_cells[0]["cells"]["revenue"]["value"])
                ) == Decimal("12000000.00000001")
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(tables.facts)
                        .where(
                            tables.facts.c.issuer_id == birch,
                            tables.facts.c.period_end == date(2024, 3, 31),
                        )
                        .values(
                            retrieved_at=datetime.now(UTC) - timedelta(hours=25),
                            revalidated_at=None,
                        )
                    )
                mismatched = await compare(US)
                assert "period" in cast(list[str], mismatched["warnings"])
                mismatch_cells = cast(
                    list[dict[str, dict[str, dict[str, object]]]], mismatched["columns"]
                )
                assert (
                    mismatch_cells[1]["cells"]["revenue"]["period_end"] == "2024-04-30"
                )
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == financial_dataset_id("US"),
                            DatasetRight.operation == Operation.DERIVE.value,
                        )
                        .values(revoked_at=datetime.now(UTC))
                    )
                denied = await compare(US, performance=True)
                assert cast(dict[str, object], denied["performance"])["series"] == []
                denied_cells = cast(
                    list[dict[str, dict[str, dict[str, object]]]], denied["columns"]
                )
                assert all(
                    column["cells"]["net_margin"]["value"] is None
                    for column in denied_cells
                )
                assert denied_cells[0]["cells"]["revenue"]["value"] is not None
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == financial_dataset_id("US"),
                            DatasetRight.operation == Operation.STORE.value,
                        )
                        .values(revoked_at=datetime.now(UTC))
                    )
                revoked = await compare([US[0], IN[0]])
                revoked_cells = cast(
                    list[dict[str, dict[str, dict[str, object]]]], revoked["columns"]
                )
                assert (
                    revoked_cells[0]["cells"]["revenue"]["value"] is None
                    and revoked_cells[1]["cells"]["revenue"]["value"] is not None
                )
                await transaction.rollback()

    asyncio.run(scenario())


@pytest.mark.integration
def test_saved_comparisons_owner_and_csrf(settings: Settings) -> None:
    async def scenario() -> None:
        app = create_app(settings)

        async def send(
            client: httpx.AsyncClient,
            path: str,
            body: object = None,
            origin: str = ORIGIN,
        ) -> httpx.Response:
            context = await client.get("/api/v1/auth/context")
            return await client.post(
                "/api/v1" + path,
                json=body,
                headers={"Origin": origin, "X-FinFetch-CSRF": context.json()["csrf"]},
            )

        async def verified(client: httpx.AsyncClient) -> None:
            email = address()
            assert (
                await send(
                    client,
                    "/auth/register",
                    {
                        "email": email,
                        "name": "Fixture Researcher",
                        "password": PASSWORD,
                    },
                )
            ).status_code == 202
            message = await send(client, "/auth/fixture/message?purpose=verify")
            token = str(message.json()["link"]).partition("#token=")[2]
            assert (
                await send(client, "/auth/verify", {"token": token})
            ).status_code == 200
            assert (
                await send(
                    client, "/auth/login", {"email": email, "password": PASSWORD}
                )
            ).status_code == 200

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as owner,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as other,
        ):
            database = cast(Database, app.state.database)
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                await seed(database, settings)
                title = f"Synthetic comparison {uuid4().hex}"
                spec = {"title": title, "spec": {"listings": US, "performance": True}}
                assert (await send(owner, SAVED, spec)).status_code == 401
                await verified(owner)
                await verified(other)
                assert (
                    await owner.post("/api/v1" + SAVED, json=spec)
                ).status_code == 403
                assert (
                    await send(owner, SAVED, spec, origin="https://other.example")
                ).status_code == 404
                saved = await send(owner, SAVED, spec)
                assert saved.status_code == 201
                assert (await send(owner, SAVED, spec)).status_code == 409
                assert (await owner.get("/api/v1" + SAVED)).json() == [saved.json()]
                assert (await other.get("/api/v1" + SAVED)).json() == []
                assert (await send(other, SAVED, spec)).json()["id"] != saved.json()[
                    "id"
                ]
                assert (
                    await send(
                        other,
                        SAVED,
                        {
                            "title": "Unknown",
                            "spec": {
                                "listings": [
                                    US[0],
                                    {"market": "IN", "instrument_id": str(uuid4())},
                                ]
                            },
                        },
                    )
                ).status_code == 422
                assert (await send(owner, "/auth/logout")).status_code == 204
                assert (await owner.get("/api/v1" + SAVED)).status_code == 401
                await transaction.rollback()

    asyncio.run(scenario())
