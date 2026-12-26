import asyncio
import os
from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_comparison import IN, US, seed
from test_identity import ORIGIN, PASSWORD, address

from finfetch.db import Database, Job
from finfetch.identity.models import Account
from finfetch.identity.purge import purge_accounts
from finfetch.identity.service import queue_deletion
from finfetch.main import create_app
from finfetch.market.contracts import Operation
from finfetch.market.financial_fixtures import financial_dataset_id
from finfetch.market.fixtures import dataset_id
from finfetch.market.models import DatasetRight, Watchlist, WatchlistItem
from finfetch.market.watchlist_contracts import MemberUpdate, WatchlistName
from finfetch.settings import Settings

BASE = "/api/v1/watchlists"


@pytest.mark.parametrize("name", ["", "   ", "a" * 61, "name\x00"])
def test_watchlist_names_are_bounded(name: str) -> None:
    with pytest.raises(ValidationError):
        WatchlistName(name=name)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"note": "a" * 501},
        {"note": "null\x00"},
        {"position": -1},
        {"position": 50},
        {"position": 1.2},
        {"owner_id": str(uuid4())},
    ],
)
def test_watchlist_member_inputs(body: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        MemberUpdate.model_validate(body)


@pytest.mark.integration
def test_private_watchlists_members_permissions_and_purge() -> None:
    url = os.getenv("FINFETCH_DATABASE_URL")
    if os.getenv("FINFETCH_APP_ENV") != "test" or not url:
        pytest.skip("requires isolated PostgreSQL")
    settings = Settings(
        app_env="test",
        app_origin=ORIGIN,
        auth_fixtures=True,
        research_fixtures=True,
        database_url=SecretStr(url),
    )

    async def scenario() -> None:
        app = create_app(settings)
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

                async def send(
                    client: httpx.AsyncClient,
                    path: str,
                    body: object = None,
                    method: str = "POST",
                    origin: str = ORIGIN,
                ) -> httpx.Response:
                    token = (await client.get("/api/v1/auth/context")).json()["csrf"]
                    return await client.request(
                        method,
                        path,
                        json=body,
                        headers={"Origin": origin, "X-FinFetch-CSRF": token},
                    )

                async def verified(client: httpx.AsyncClient) -> str:
                    email = address()
                    assert (
                        await send(
                            client,
                            "/api/v1/auth/register",
                            {
                                "email": email,
                                "name": "Fixture Researcher",
                                "password": PASSWORD,
                            },
                        )
                    ).status_code == 202
                    message = await send(
                        client, "/api/v1/auth/fixture/message?purpose=verify"
                    )
                    token = str(message.json()["link"]).partition("#token=")[2]
                    assert (
                        await send(client, "/api/v1/auth/verify", {"token": token})
                    ).status_code == 200
                    assert (
                        await send(
                            client,
                            "/api/v1/auth/login",
                            {"email": email, "password": PASSWORD},
                        )
                    ).status_code == 200
                    return email

                assert (await owner.get(BASE)).status_code == 401
                email = await verified(owner)
                await verified(other)
                assert (
                    await owner.post(BASE, json={"name": "Private"})
                ).status_code == 403
                assert (
                    await send(
                        owner, BASE, {"name": "Private"}, origin="https://other.example"
                    )
                ).status_code == 403
                created = await send(owner, BASE, {"name": "  Core US  India  "})
                assert (
                    created.status_code == 201
                    and created.json()["name"] == "Core US India"
                )
                identifier = created.json()["id"]
                path = f"{BASE}/{identifier}"
                assert (
                    await send(owner, BASE, {"name": "core us india"})
                ).status_code == 409
                assert (
                    await send(other, BASE, {"name": "core us india"})
                ).status_code == 201
                assert (await owner.get(BASE)).json() == [created.json()]
                assert (
                    await send(owner, path, {"name": "Cross-market"}, "PATCH")
                ).json()["name"] == "Cross-market"
                assert (await other.get(path)).status_code == 404
                assert (
                    await send(other, path, {"name": "Unauthorized"}, "PATCH")
                ).status_code == 404
                assert (await send(other, path, method="DELETE")).status_code == 404

                first = await send(owner, path + "/items", US[0])
                assert first.status_code == 200
                assert (
                    await send(owner, path + "/items", US[0])
                ).json() == first.json()
                assert (await send(owner, path + "/items", IN[0])).status_code == 200
                assert (
                    await send(
                        owner,
                        path + "/items",
                        {"market": "IN", "instrument_id": US[1]["instrument_id"]},
                    )
                ).status_code == 422
                assert (await send(other, path + "/items", US[1])).status_code == 404
                first_path = path + "/items/" + US[0]["instrument_id"]
                assert (
                    await send(
                        owner,
                        first_path,
                        {"note": "Private synthetic note", "position": 1},
                        "PATCH",
                    )
                ).status_code == 200
                assert (
                    await send(other, first_path, {"note": "Cross-user"}, "PATCH")
                ).status_code == 404
                assert (
                    await send(other, first_path, method="DELETE")
                ).status_code == 404
                assert (await other.get(first_path + "/research")).status_code == 404
                detail = await owner.get(path)
                assert (
                    detail.status_code == 200
                    and detail.headers["cache-control"] == "no-store"
                )
                items = detail.json()["items"]
                assert [item["instrument_id"] for item in items] == [
                    IN[0]["instrument_id"],
                    US[0]["instrument_id"],
                ]
                assert items[1]["note"] == "Private synthetic note"
                assert items[1]["quote"]["price"] is not None
                assert items[1]["change"]["value"] is not None
                summary = await owner.get(first_path + "/research")
                assert (
                    summary.status_code == 200
                    and summary.json()["revenue"] is not None
                    and summary.json()["performance"]["value"] is not None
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
                denied = (await owner.get(path)).json()["items"][1]
                assert denied["quote"]["price"] is not None and denied["change"] is None
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == dataset_id("US"),
                            DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                        )
                        .values(revoked_at=datetime.now(UTC))
                    )
                denied = (await owner.get(path)).json()["items"][1]
                assert (
                    denied["listing"] is None
                    and denied["quote"] is None
                    and denied["note"] == "Private synthetic note"
                )
                assert (await owner.get(first_path + "/research")).status_code == 404
                assert (
                    await send(owner, first_path, {"note": ""}, "PATCH")
                ).status_code == 200
                assert (
                    await send(owner, first_path, method="DELETE")
                ).status_code == 204
                assert (
                    await send(owner, first_path, method="DELETE")
                ).status_code == 204
                assert (await owner.get(path)).json()["items"][0]["sort_order"] == 0
                assert (await send(owner, path + "/items", US[0])).status_code == 422
                # Purging the owner removes its list, item and note while leaving another account's list.
                async with database.sessions.begin() as db:
                    account = await db.scalar(
                        select(Account).where(Account.email == email)
                    )
                    assert account is not None
                    await queue_deletion(db, account)
                    await db.flush()
                    job = await db.get(Job, f"account-purge:{account.id}")
                    assert job is not None
                    job.run_at = (await db.execute(select(func.now()))).scalar_one()
                await purge_accounts(database)
                async with database.sessions.begin() as db:
                    assert await db.get(Account, account.id) is None
                    assert await db.get(Watchlist, UUID(identifier)) is None
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(WatchlistItem)
                            .where(WatchlistItem.watchlist_id == UUID(identifier))
                        )
                        == 0
                    )
                assert (await owner.get(BASE)).status_code == 401
                assert len((await other.get(BASE)).json()) == 1
                await transaction.rollback()

    asyncio.run(scenario())
