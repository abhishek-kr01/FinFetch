import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_comparison import IN, US, seed
from test_comparison import settings as settings
from test_identity import ORIGIN, PASSWORD, address

from finfetch.db import Database, Job
from finfetch.identity.models import Account
from finfetch.identity.purge import purge_accounts
from finfetch.identity.service import queue_deletion
from finfetch.main import create_app
from finfetch.market import alerts
from finfetch.market import financial_tables as tables
from finfetch.market.alert_contracts import Condition
from finfetch.market.alert_worker import KIND, bootstrap, publish_step, run_one
from finfetch.market.contracts import Operation
from finfetch.market.ingestion import database_time
from finfetch.market.models import Alert, AlertNotification, DatasetRight
from finfetch.settings import Settings


@pytest.mark.parametrize(
    ("previous", "current", "threshold", "direction", "kind", "expected"),
    [
        ("44", "45", "45", "above", "price", True),
        ("45", "46", "45", "above", "price", False),
        ("46", "45", "45", "below", "price", True),
        ("45", "44", "45", "below", "price", False),
        ("-4.99999999", "-5", "5", "below", "movement", True),
        ("-5", "-6", "5", "below", "movement", False),
        ("4.99999999", "5", "5", "above", "movement", True),
    ],
)
def test_crossing(
    previous: str,
    current: str,
    threshold: str,
    direction: str,
    kind: str,
    expected: bool,
) -> None:
    assert (
        alerts.crossed(
            Decimal(previous), Decimal(current), Decimal(threshold), direction, kind
        )
        == expected
    )


def test_condition_exact_and_bounded() -> None:
    assert Condition.model_validate(
        {"kind": "price", "direction": "above", "threshold": "0.00000001"}
    ).threshold == Decimal("0.00000001")
    for body in (
        {"kind": "price", "direction": "above", "threshold": 2.3},
        {"kind": "price", "direction": "above", "threshold": "-1"},
        {"kind": "movement", "direction": "below", "threshold": "100.01"},
    ):
        with pytest.raises(ValidationError):
            Condition.model_validate(body)


@pytest.mark.integration
def test_alerts_worker_inbox_ownership_permissions_and_purge(
    settings: Settings,
) -> None:
    async def scenario() -> None:
        configured = settings.model_copy(update={"alert_fixtures": True})
        app = create_app(configured)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as client,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as other,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as guest,
        ):
            database: Database = app.state.database
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                await seed(database, configured)
                for market in ("US", "IN"):
                    async with database.sessions.begin() as db:
                        await bootstrap(db, configured, market)

                async def send(
                    browser: httpx.AsyncClient,
                    method: str,
                    path: str,
                    body: object = None,
                ) -> httpx.Response:
                    csrf = (await browser.get("/api/v1/auth/context")).json()["csrf"]
                    return await browser.request(
                        method,
                        path,
                        json=body,
                        headers={"Origin": ORIGIN, "X-FinFetch-CSRF": csrf},
                    )

                email = address()
                for browser, mail in ((client, email), (other, address())):
                    assert (
                        await send(
                            browser,
                            "POST",
                            "/api/v1/auth/register",
                            {
                                "email": mail,
                                "name": "Alert fixture",
                                "password": PASSWORD,
                            },
                        )
                    ).status_code == 202
                    link = (
                        await send(
                            browser,
                            "POST",
                            "/api/v1/auth/fixture/message?purpose=verify",
                        )
                    ).json()["link"]
                    assert (
                        await send(
                            browser,
                            "POST",
                            "/api/v1/auth/verify",
                            {"token": link.split("#token=")[1]},
                        )
                    ).status_code == 200
                    assert (
                        await send(
                            browser,
                            "POST",
                            "/api/v1/auth/login",
                            {"email": mail, "password": PASSWORD},
                        )
                    ).status_code == 200
                rule_body = {
                    **US[0],
                    "kind": "price",
                    "direction": "above",
                    "threshold": "45",
                }
                assert (await guest.get("/api/v1/alerts")).status_code == 401
                assert (
                    await client.post("/api/v1/alerts", json=rule_body)
                ).status_code == 403
                response = await send(client, "POST", "/api/v1/alerts", rule_body)
                assert response.status_code == 201, response.text
                rule_id = response.json()["id"]
                assert (
                    await send(client, "POST", "/api/v1/alerts", rule_body)
                ).status_code == 409
                assert (
                    await send(
                        client, "POST", "/api/v1/alerts", {**rule_body, "market": "IN"}
                    )
                ).status_code == 422
                movement_id = (
                    await send(
                        client,
                        "POST",
                        "/api/v1/alerts",
                        {
                            **IN[0],
                            "kind": "movement",
                            "direction": "below",
                            "threshold": "5",
                        },
                    )
                ).json()["id"]
                pause_id = (
                    await send(
                        client,
                        "POST",
                        "/api/v1/alerts",
                        {
                            **US[0],
                            "kind": "price",
                            "direction": "below",
                            "threshold": "44",
                        },
                    )
                ).json()["id"]
                assert (
                    await send(
                        other, "PATCH", f"/api/v1/alerts/{rule_id}", {"enabled": False}
                    )
                ).status_code == 404
                assert (
                    await send(other, "DELETE", f"/api/v1/alerts/{rule_id}")
                ).status_code == 404
                assert (await other.get("/api/v1/alerts")).json()["items"] == []
                assert (await client.get("/api/v1/alerts")).json()[
                    "email_available"
                ] is False
                assert (
                    await send(
                        client,
                        "PATCH",
                        "/api/v1/me",
                        {
                            "name": "Alert fixture",
                            "theme": "system",
                            "email_alerts": True,
                        },
                    )
                ).status_code == 200
                assert (await client.get("/api/v1/notifications")).json()[
                    "email_available"
                ] is False

                async def drain() -> None:
                    for _ in range(30):
                        outcome = await run_one(database, configured)
                        if outcome == "idle":
                            return
                        assert outcome == "succeeded", outcome
                    pytest.fail("Queue did not drain")

                async def step(market: str, number: int) -> None:
                    async with database.sessions.begin() as db:
                        if market == "US":
                            assert await publish_step(db, configured, "US", number) > 0
                        else:
                            assert await publish_step(db, configured, "IN", number) > 0
                    await drain()

                async def notices() -> list[dict[str, object]]:
                    return (await client.get("/api/v1/notifications")).json()["items"]  # type: ignore[no-any-return]

                await step("US", 1)
                await step("IN", 1)
                assert await notices() == []
                assert (
                    await send(
                        client,
                        "PATCH",
                        f"/api/v1/alerts/{pause_id}",
                        {"enabled": False},
                    )
                ).status_code == 200
                await step("US", 2)
                await step("IN", 2)
                assert len(await notices()) == 1
                first = (await notices())[0]
                notice_id = first["id"]
                assert (
                    first["observed_value"] == "46.00000000"
                    and first["currency"] == "USD"
                )
                assert (await other.get("/api/v1/notifications")).json()["items"] == []
                assert (
                    await send(
                        other,
                        "PATCH",
                        f"/api/v1/notifications/{notice_id}",
                        {"read": True},
                    )
                ).status_code == 404
                assert (
                    await send(
                        client,
                        "PATCH",
                        f"/api/v1/notifications/{notice_id}",
                        {"read": True},
                    )
                ).status_code == 204
                assert (await client.get("/api/v1/notifications?unread=true")).json()[
                    "items"
                ] == []
                assert (
                    await send(
                        client,
                        "PATCH",
                        f"/api/v1/notifications/{notice_id}",
                        {"read": False},
                    )
                ).status_code == 204
                async with database.sessions.begin() as db:
                    assert await publish_step(db, configured, "US", 2) == 0
                    # Recover a previously delivered job and verify idempotency.
                    job = await db.scalar(
                        select(Job)
                        .where(
                            Job.kind == KIND,
                            Job.payload["market"].as_string() == "US",
                            Job.state == "succeeded",
                        )
                        .limit(1)
                    )
                    assert job is not None
                    job.state = "running"
                    job.lease_until = await database_time(db) - timedelta(seconds=1)
                await drain()
                assert len(await notices()) == 1
                await step("US", 3)
                await step("IN", 3)
                assert len(await notices()) == 1
                assert (
                    await send(
                        client, "PATCH", f"/api/v1/alerts/{pause_id}", {"enabled": True}
                    )
                ).status_code == 200
                await step("US", 4)
                await step("IN", 4)
                assert (
                    len(await notices()) == 2
                )  # First resumed observation is only a baseline.
                await step("US", 5)
                await step("IN", 5)
                assert (
                    len(await notices()) == 3
                )  # Price re-armed after returning below 45.
                await step("IN", 6)
                assert (
                    len(await notices()) == 4
                )  # Percentage re-armed across the opposite boundary.
                assert sum(row["kind"] == "movement" for row in await notices()) == 2
                assert all(row["data_mode"] == "synthetic" for row in await notices())
                # Revoke display after a successful ingestion but before evaluation.
                async with database.sessions.begin() as db:
                    assert await publish_step(db, configured, "US", 6) > 0
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == alerts.dataset_id("US"),
                            DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                        )
                        .values(revoked_at=await database_time(db))
                    )
                await drain()
                assert len(await notices()) == 4
                assert all(
                    row["observed_value"] is None and row["listing"] is None
                    for row in await notices()
                    if row["market"] == "US"
                )
                # Expired source observations withhold notification values under current retention.
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(tables.quotes)
                        .where(tables.quotes.c.dataset_id == alerts.dataset_id("IN"))
                        .values(
                            retrieved_at=await database_time(db) - timedelta(days=8)
                        )
                    )
                assert all(row["observed_value"] is None for row in await notices())
                assert (
                    await send(client, "DELETE", f"/api/v1/alerts/{movement_id}")
                ).status_code == 204
                assert len(await notices()) == 4
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(Job)
                            .where(Job.kind.like("%email%"))
                        )
                        == 0
                    )
                    account = await db.scalar(
                        select(Account).where(Account.email == email)
                    )
                    assert account is not None
                    owner_id: UUID = account.id
                    await queue_deletion(db, account)
                assert (await purge_accounts(database)).purged == 1
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(Alert)
                            .where(Alert.owner_id == owner_id)
                        )
                        == 0
                    )
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(AlertNotification)
                            .where(AlertNotification.owner_id == owner_id)
                        )
                        == 0
                    )
                await transaction.rollback()

    asyncio.run(scenario())


@pytest.mark.integration
def test_stale_and_corrected_updates_reset_baseline(settings: Settings) -> None:
    from finfetch.identity.service import IdentityError
    from finfetch.market.alert_contracts import CreateAlert
    from finfetch.market.alert_worker import fixture
    from finfetch.market.contracts import CatalogScope
    from finfetch.market.financial_store import store_financial_batch

    async def scenario() -> None:
        configured = settings.model_copy(update={"alert_fixtures": True})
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
                    now = await database_time(db)
                    account = Account(
                        email=address(), name="Stale fixture", verified_at=now
                    )
                    db.add(account)
                    await db.flush()
                    body = CreateAlert.model_validate(
                        {
                            **US[0],
                            "kind": "price",
                            "direction": "above",
                            "threshold": "45",
                        }
                    )
                    with pytest.raises(IdentityError):
                        await alerts.create(db, settings, account.id, body, now)
                    result = await alerts.create(db, configured, account.id, body, now)
                    owner = account.id
                    rule_id = result.id

                async def drain() -> None:
                    for _ in range(30):
                        state = await run_one(database, configured)
                        if state == "idle":
                            return
                        assert state == "succeeded"
                    pytest.fail("Queue did not drain")

                async with database.sessions.begin() as db:
                    await publish_step(db, configured, "US", 1)
                await drain()
                async with database.sessions.begin() as db:
                    # A queued observation whose storage permission expired cannot cross.
                    await publish_step(db, configured, "US", 2)
                    now = await database_time(db)
                    row = await db.get(Alert, rule_id)
                    assert row is not None
                    row.activated_at = now - timedelta(days=10)
                    await db.execute(
                        update(tables.quotes)
                        .where(
                            tables.quotes.c.dataset_id == alerts.dataset_id("US"),
                            tables.quotes.c.instrument_id == row.instrument_id,
                            tables.quotes.c.trading_date
                            == fixture("US", 2).quotes[0].trading_date,
                        )
                        .values(retrieved_at=now - timedelta(days=8))
                    )
                await drain()
                async with database.sessions.begin() as db:
                    row = await db.get(Alert, rule_id)
                    assert row is not None and row.last_observation_id is None
                    assert (
                        await db.scalar(
                            select(func.count()).select_from(AlertNotification)
                        )
                        == 0
                    )
                    await publish_step(db, configured, "US", 3)
                    original = fixture("US", 3)
                    corrected = original.quotes[0].model_copy(
                        update={"revision": 2, "price": Decimal("48")}
                    )
                    await store_financial_batch(
                        db,
                        configured,
                        CatalogScope(alerts.dataset_id("US"), "US"),
                        original.model_copy(
                            update={"quotes": (corrected,), "sessions": ()}
                        ),
                    )
                await drain()
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count()).select_from(AlertNotification)
                        )
                        == 0
                    )
                    await publish_step(db, configured, "US", 4)
                await drain()
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count()).select_from(AlertNotification)
                        )
                        == 0
                    )
                    await publish_step(db, configured, "US", 5)
                await drain()
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(AlertNotification)
                            .where(AlertNotification.owner_id == owner)
                        )
                        == 1
                    )
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())
