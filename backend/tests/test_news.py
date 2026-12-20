import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from typing import cast
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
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
from finfetch.market.models import DatasetRight, NewsBookmark, NewsItem
from finfetch.market.news_sources import FED, RBI, fixture_source, parse_feed
from finfetch.market.news_worker import enqueue, run_one, seed_fixture
from finfetch.market.provider_http import ProviderError
from finfetch.market.service import CatalogUnavailable
from finfetch.settings import Settings

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
BASE = "/api/v1/news"


def rss(*items: tuple[str, str, str, str]) -> bytes:
    return (
        "<rss><channel>"
        + "".join(
            f"<item><title>{title}</title><link>{link}</link><pubDate>{day}</pubDate><guid>{guid}</guid></item>"
            for title, link, day, guid in items
        )
        + "</channel></rss>"
    ).encode()


FED_XML = rss(
    (
        "Example agency headline",
        "https://www.federalreserve.gov/news/a.html",
        "Fri, 18 Dec 2026 15:00:00 GMT",
        "a",
    ),
    (
        "Duplicate",
        "https://www.federalreserve.gov/news/a.html#duplicate",
        "Fri, 18 Dec 2026 15:00:00 GMT",
        "a",
    ),
)


def test_feed_metadata_dedup_and_date_precision() -> None:
    rows = parse_feed(FED_XML, FED, NOW).items
    assert len(rows) == 1 and rows[0].published_at == datetime(
        2026, 12, 18, 15, tzinfo=UTC
    )
    assert rows[0].canonical_url == "https://www.federalreserve.gov/news/a.html"
    rows = parse_feed(
        rss(
            (
                "Example RBI headline",
                "https://www.rbi.org.in/news/a",
                "Sat, 19 Dec 2026 17:25:00",
                "b",
            )
        ),
        RBI,
        NOW,
    ).items
    assert len(rows) == 1 and rows[0].published_date == date(2026, 12, 19)
    assert rows[0].published_at is None


@pytest.mark.parametrize(
    "payload",
    [
        b'<!DOCTYPE rss [<!ENTITY x "secret">]><rss><channel/></rss>',
        b"<rss><channel>" + b"<a>" * 15 + b"</a>" * 15 + b"</channel></rss>",
        b"<html>unexpected</html>",
        b"x" * (512 * 1024 + 1),
        rss(
            ("headline", "https://evil.example/a", "Fri, 18 Dec 2026 15:00:00 GMT", "a")
        ),
        rss(
            (
                "headline",
                "http://www.federalreserve.gov/a",
                "Fri, 18 Dec 2026 15:00:00 GMT",
                "a",
            )
        ),
        rss(
            (
                "headline",
                "https://www.federalreserve.gov@evil.example/a",
                "Fri, 18 Dec 2026 15:00:00 GMT",
                "a",
            )
        ),
        rss(
            (
                "headline",
                "https://www.federalreserve.gov/a",
                "Fri, 18 Dec 2026 15:00:00",
                "a",
            )
        ),
        rss(
            (
                "headline",
                "https://www.federalreserve.gov/a",
                "Fri, 25 Dec 2026 15:00:00 GMT",
                "a",
            )
        ),
    ],
)
def test_invalid_news_feed(payload: bytes) -> None:
    with pytest.raises(ProviderError):
        parse_feed(payload, FED, NOW)


@pytest.mark.integration
def test_news_read_bookmarks_watchlists_and_rights() -> None:
    url = os.getenv("FINFETCH_DATABASE_URL")
    if os.getenv("FINFETCH_APP_ENV") != "test" or not url:
        pytest.skip("requires isolated PostgreSQL")
    settings = Settings(
        app_env="test",
        app_origin=ORIGIN,
        auth_fixtures=True,
        research_fixtures=True,
        news_pilot=False,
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
                async with database.sessions.begin() as db:
                    await seed_fixture(db, settings, "US")
                    await seed_fixture(db, settings, "US")
                    await seed_fixture(db, settings, "IN")
                response = await owner.get(BASE, params={"market": "US", "limit": 2})
                assert (
                    response.status_code == 200
                    and response.headers["cache-control"] == "no-store"
                )
                result = response.json()
                assert len(result["items"]) == 2 and result["next_cursor"]
                more = (
                    await owner.get(
                        BASE,
                        params={
                            "market": "US",
                            "limit": 2,
                            "cursor": result["next_cursor"],
                        },
                    )
                ).json()
                all_rows = result["items"] + more["items"]
                assert len({row["id"] for row in all_rows}) == 4
                assert all(
                    row["mode"] == "synthetic" and row["original_url"] is None
                    for row in all_rows
                )
                assert any(row["published_at"] is None for row in all_rows)
                maple = next(row for row in all_rows if "Maple" in row["headline"])
                assert maple["companies"][0]["instrument_id"] == US[0]["instrument_id"]
                assert (
                    len(
                        (await owner.get(BASE, params={"market": "IN"})).json()["items"]
                    )
                    == 4
                )
                for params in (
                    {"instrument_id": US[0]["instrument_id"]},
                    {"sector": "Energy"},
                    {"q": "Maple"},
                ):
                    rows = (
                        await owner.get(BASE, params={"market": "US", **params})
                    ).json()["items"]
                    assert [row["id"] for row in rows] == [maple["id"]]
                assert (
                    await owner.get(
                        BASE, params={"market": "US", "after": "2024-07-06"}
                    )
                ).json()["items"] == []
                assert (
                    await owner.get(BASE, params={"market": "US", "view": "saved"})
                ).status_code == 401
                path = f"{BASE}/{maple['id']}/bookmark"

                async def send(
                    client: httpx.AsyncClient,
                    method: str,
                    path: str,
                    body: object = None,
                ) -> httpx.Response:
                    csrf = (await client.get("/api/v1/auth/context")).json()["csrf"]
                    return await client.request(
                        method,
                        path,
                        json=body,
                        headers={"Origin": ORIGIN, "X-FinFetch-CSRF": csrf},
                    )

                async def register(client: httpx.AsyncClient) -> str:
                    email = address()
                    assert (
                        await send(
                            client,
                            "POST",
                            "/api/v1/auth/register",
                            {
                                "email": email,
                                "name": "Fixture Researcher",
                                "password": PASSWORD,
                            },
                        )
                    ).status_code == 202
                    verification = (
                        await send(
                            client,
                            "POST",
                            "/api/v1/auth/fixture/message?purpose=verify",
                        )
                    ).json()["link"]
                    assert (
                        await send(
                            client,
                            "POST",
                            "/api/v1/auth/verify",
                            {"token": verification.split("#token=")[1]},
                        )
                    ).status_code == 200
                    assert (
                        await send(
                            client,
                            "POST",
                            "/api/v1/auth/login",
                            {"email": email, "password": PASSWORD},
                        )
                    ).status_code == 200
                    return email

                assert (await owner.put(path)).status_code == 403
                email = await register(owner)
                await register(other)
                assert (await send(owner, "PUT", path)).status_code == 204
                assert (await send(owner, "PUT", path)).status_code == 204
                saved = {"market": "US", "view": "saved"}
                assert [
                    row["id"]
                    for row in (await owner.get(BASE, params=saved)).json()["items"]
                ] == [maple["id"]]
                assert (await other.get(BASE, params=saved)).json()["items"] == []
                assert (await send(other, "DELETE", path)).status_code == 204
                watch = (
                    await send(
                        owner, "POST", "/api/v1/watchlists", {"name": "Owned news list"}
                    )
                ).json()["id"]
                for item in (US[0], IN[0]):
                    assert (
                        await send(
                            owner, "POST", f"/api/v1/watchlists/{watch}/items", item
                        )
                    ).status_code == 200
                params = {"market": "US", "view": "watchlist", "watchlist_id": watch}
                assert len((await owner.get(BASE, params=params)).json()["items"]) == 1
                assert (
                    len(
                        (
                            await owner.get(BASE, params={**params, "market": "IN"})
                        ).json()["items"]
                    )
                    == 1
                )
                assert (await other.get(BASE, params=params)).status_code == 404
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id
                            == fixture_source("US").scope.dataset_id,
                            DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                        )
                        .values(revoked_at=datetime.now(UTC))
                    )
                assert (await owner.get(BASE, params=saved)).json()["items"] == []
                assert (await send(owner, "PUT", path)).status_code == 404
                async with database.sessions.begin() as db:
                    account = (
                        await db.scalars(select(Account).where(Account.email == email))
                    ).one()
                    account_id = account.id
                    await queue_deletion(db, account)
                    await db.flush()
                    job = await db.get(Job, f"account-purge:{account_id}")
                    assert job
                    job.run_at = (await db.execute(select(func.now()))).scalar_one()
                await purge_accounts(database)
                async with database.sessions.begin() as db:
                    assert (
                        await db.get(NewsBookmark, (account_id, UUID(maple["id"])))
                        is None
                    )
                await transaction.rollback()

    asyncio.run(scenario())


@pytest.mark.integration
def test_news_worker_uses_lease_and_operation_permissions() -> None:
    url = os.getenv("FINFETCH_DATABASE_URL")
    if os.getenv("FINFETCH_APP_ENV") != "test" or not url:
        pytest.skip("requires isolated PostgreSQL")
    settings = Settings(
        app_env="test", app_origin=ORIGIN, news_pilot=True, database_url=SecretStr(url)
    )

    async def scenario() -> None:
        database = Database(settings.database)
        try:
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                async with database.sessions.begin() as db:
                    assert await enqueue(db, settings, FED)
                    assert not await enqueue(db, settings, FED)
                called = 0

                def responder(request: httpx.Request) -> httpx.Response:
                    nonlocal called
                    called += 1
                    assert request.url.path == FED.path
                    payload = rss(
                        (
                            "Example agency headline",
                            "https://www.federalreserve.gov/news/a.html",
                            format_datetime(datetime.now(UTC) - timedelta(hours=1)),
                            "a",
                        )
                    )
                    return httpx.Response(
                        200, content=payload, headers={"Content-Type": "text/xml"}
                    )

                async with httpx.AsyncClient(
                    base_url=FED.origin, transport=httpx.MockTransport(responder)
                ) as client:
                    assert await run_one(database, settings, FED, client) == "succeeded"
                    assert await run_one(database, settings, FED, client) == "idle"
                    assert called == 1
                async with database.sessions.begin() as db:
                    row = (
                        await db.scalars(
                            select(NewsItem).where(
                                NewsItem.dataset_id == FED.scope.dataset_id
                            )
                        )
                    ).one()
                    assert (
                        row.publisher == FED.publisher
                        and row.headline == "Example agency headline"
                    )
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == FED.scope.dataset_id,
                            DatasetRight.operation == Operation.FETCH.value,
                        )
                        .values(revoked_at=datetime.now(UTC))
                    )
                    with pytest.raises(
                        CatalogUnavailable
                    ):  # Grant cannot be silently renewed by bootstrap.
                        await enqueue(db, settings, FED)
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())
