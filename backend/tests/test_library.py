import asyncio
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_comparison import IN, US, seed
from test_comparison import settings as settings
from test_identity import ORIGIN, PASSWORD, address

from finfetch.db import Database
from finfetch.identity.models import Account
from finfetch.identity.purge import purge_accounts
from finfetch.identity.service import queue_deletion
from finfetch.library.contracts import NoteInput
from finfetch.library.models import ReportBookmark, ResearchNote
from finfetch.main import create_app
from finfetch.market import disclosure_worker, news_worker
from finfetch.market.contracts import Operation
from finfetch.market.disclosure_sources import fixture_source as disclosure_source
from finfetch.market.fixtures import dataset_id
from finfetch.market.ingestion import database_time
from finfetch.market.models import DatasetRight, NewsItem, ReportMetadata
from finfetch.market.news_sources import fixture_source as news_source
from finfetch.settings import Settings


def test_note_input_bounds() -> None:
    for body in (
        {"title": " ", "content": "note"},
        {"title": "a" * 121, "content": "note"},
        {"title": "note", "content": "a" * 4001},
        {"title": "note", "content": "null\x00"},
        {"title": "note", "content": "ok", "owner_id": str(uuid4())},
    ):
        with pytest.raises(ValidationError):
            NoteInput.model_validate(body)
    assert NoteInput(title=" Note ", content="<script>\nplain text").title == "Note"


@pytest.mark.integration
def test_library_ownership_reuse_permissions_and_purge(settings: Settings) -> None:
    configured = settings.model_copy(update={"ai_fixtures": True})

    async def scenario() -> None:
        app = create_app(configured)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as client,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as stranger,
        ):
            dbs = cast(Database, app.state.database)
            async with dbs.engine.connect() as conn, conn.begin() as transaction:
                dbs.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                await seed(dbs, configured)
                async with dbs.sessions.begin() as db:
                    for market in ("US", "IN"):
                        await news_worker.seed_fixture(db, configured, market)
                        await disclosure_worker.seed_fixture(db, configured, market)

                async def send(
                    browser: httpx.AsyncClient,
                    path: str,
                    body: object = None,
                    method: str = "POST",
                ) -> httpx.Response:
                    token = (await browser.get("/api/v1/auth/context")).json()["csrf"]
                    return await browser.request(
                        method,
                        "/api/v1" + path,
                        json=body,
                        headers={
                            "Origin": ORIGIN,
                            "X-FinFetch-CSRF": token,
                            "Idempotency-Key": str(uuid4()),
                        },
                    )

                assert (await client.get("/api/v1/library")).status_code == 401
                email = address()
                for browser, user in ((client, email), (stranger, address())):
                    assert (
                        await send(
                            browser,
                            "/auth/register",
                            {
                                "email": user,
                                "name": "Library fixture",
                                "password": PASSWORD,
                            },
                        )
                    ).status_code == 202
                    link = (
                        await send(browser, "/auth/fixture/message?purpose=verify")
                    ).json()["link"]
                    assert (
                        await send(
                            browser, "/auth/verify", {"token": link.split("#token=")[1]}
                        )
                    ).status_code == 200
                    assert (
                        await send(
                            browser,
                            "/auth/login",
                            {"email": user, "password": PASSWORD},
                        )
                    ).status_code == 200

                assert (
                    await client.post(
                        "/api/v1/library/notes",
                        json={"title": "blocked", "content": ""},
                    )
                ).status_code == 403
                note = (
                    await send(
                        client,
                        "/library/notes",
                        {"title": "Thesis", "content": "plain <script> margin"},
                    )
                ).json()
                assert note["content"] == "plain <script> margin"
                note_path = f"/library/note/{note['id']}"
                assert (await stranger.get("/api/v1" + note_path)).status_code == 404
                assert (
                    await send(stranger, note_path, method="DELETE")
                ).status_code == 404
                assert (
                    await send(
                        stranger,
                        f"/library/notes/{note['id']}",
                        {"title": "new", "content": "new"},
                        "PUT",
                    )
                ).status_code == 404
                assert (
                    await send(
                        client,
                        f"/library/notes/{note['id']}",
                        {"title": "Margin thesis", "content": "updated plain text"},
                        "PUT",
                    )
                ).status_code == 200

                screen_spec = {
                    "market": "IN",
                    "exchange": None,
                    "filters": [{"field": "net_margin", "op": "gte", "value": "0.1"}],
                    "sort": {"field": "company", "direction": "asc"},
                }
                screen = (
                    await send(
                        client,
                        "/research/saved-screens",
                        {"title": "India margin", "spec": screen_spec},
                    )
                ).json()
                compare = (
                    await send(
                        client,
                        "/research/saved-comparisons",
                        {
                            "title": "Peers",
                            "spec": {
                                "listings": [US[0], IN[0]],
                                "period": "annual",
                                "metrics": ["revenue"],
                                "performance": False,
                            },
                        },
                    )
                ).json()
                assert (
                    await client.get(f"/api/v1/library/screener/{screen['id']}")
                ).json()["screen"]["filters"] == screen_spec["filters"]
                assert (
                    await client.get(f"/api/v1/library/comparison/{compare['id']}")
                ).json()["comparison"]["metrics"] == ["revenue"]
                assert (
                    await send(
                        client,
                        f"/library/screener/{screen['id']}",
                        {"title": "Renamed India"},
                        "PATCH",
                    )
                ).status_code == 204
                assert (
                    await send(
                        stranger,
                        f"/library/comparison/{compare['id']}",
                        {"title": "stolen"},
                        "PATCH",
                    )
                ).status_code == 404

                headline = (await client.get("/api/v1/news?market=IN")).json()["items"][
                    0
                ]
                assert (
                    await client.get("/api/v1/reports?market=US&days=31")
                ).status_code == 422
                report = (await client.get("/api/v1/reports?market=US&days=30")).json()[
                    "items"
                ][0]
                assert (
                    await send(client, f"/news/{headline['id']}/bookmark", method="PUT")
                ).status_code == 204
                for _ in range(2):
                    assert (
                        await send(
                            client,
                            f"/library/report-bookmarks/{report['id']}",
                            method="PUT",
                        )
                    ).status_code == 204
                assert (
                    await client.get("/api/v1/library/report-bookmarks")
                ).json() == [report["id"]]
                assert (
                    await stranger.get("/api/v1/library/report-bookmarks")
                ).json() == []
                assert (
                    await send(
                        client, f"/library/report-bookmarks/{uuid4()}", method="PUT"
                    )
                ).status_code == 404

                chat = (await send(client, "/conversations")).json()
                run = (
                    await send(
                        client,
                        f"/conversations/{chat['id']}/messages",
                        {"content": "What is compound interest?"},
                    )
                ).json()
                assert (
                    await client.get(f"/api/v1/ai/runs/{run['id']}/stream")
                ).status_code == 200
                saved = await send(client, f"/ai/runs/{run['id']}/save")
                assert saved.status_code == 200, saved.text
                response = (
                    await client.get(f"/api/v1/library/response/{run['id']}")
                ).json()
                assert (
                    response["conversation_id"] == chat["id"]
                    and response["response_id"] == run["response_id"]
                )
                assert response["metadata"] == ["Local AI preview"]
                app.state.config = configured.model_copy(update={"ai_fixtures": False})
                try:
                    withheld = (
                        await client.get(f"/api/v1/library/response/{run['id']}")
                    ).json()
                    assert not withheld["available"] and withheld["response_id"] is None
                finally:
                    app.state.config = configured
                assert (
                    await send(
                        client,
                        f"/library/response/{run['id']}",
                        {"title": "Interest notes"},
                        "PATCH",
                    )
                ).status_code == 204

                first = (await client.get("/api/v1/library?limit=3&sort=title")).json()
                assert first["total"] == 7 and len(first["items"]) == 3
                assert first["counts"]["file"] == 0
                assert all(
                    count == 1
                    for kind, count in first["counts"].items()
                    if kind != "file"
                )
                second = (
                    await client.get(
                        "/api/v1/library",
                        params={
                            "sort": "title",
                            "cursor": first["next_cursor"],
                            "limit": 25,
                        },
                    )
                ).json()
                assert len(second["items"]) == 4 and second["next_cursor"] is None
                assert (
                    len(
                        {
                            (row["kind"], row["id"])
                            for row in first["items"] + second["items"]
                        }
                    )
                    == 7
                )
                assert (await client.get("/api/v1/library?q=updated+plain")).json()[
                    "total"
                ] == 1
                assert (await stranger.get("/api/v1/library")).json()["total"] == 0
                assert (
                    await client.get("/api/v1/library?cursor=bogus")
                ).status_code == 422

                async with dbs.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id.in_(
                                [
                                    news_source("IN").scope.dataset_id,
                                    disclosure_source("US", "reports").scope.dataset_id,
                                    dataset_id("IN"),
                                ]
                            ),
                            DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                        )
                        .values(revoked_at=await database_time(db))
                    )
                for kind, id_ in (
                    ("news", headline["id"]),
                    ("report", report["id"]),
                    ("screener", screen["id"]),
                    ("comparison", compare["id"]),
                ):
                    item = (await client.get(f"/api/v1/library/{kind}/{id_}")).json()
                    assert (
                        not item["available"]
                        and not item["source_url"]
                        and not item["screen"]
                        and not item["comparison"]
                        and item["markets"] == []
                    )
                assert (
                    await client.get("/api/v1/library", params={"q": report["title"]})
                ).json()["total"] == 0
                assert (
                    await send(
                        client,
                        f"/library/report-bookmarks/{report['id']}",
                        method="PUT",
                    )
                ).status_code == 404
                # Source retention may remove the metadata entirely. The owned opaque
                # reference is still visible as unavailable, and can be removed.
                async with dbs.sessions.begin() as db:
                    await db.execute(
                        delete(NewsItem).where(NewsItem.id == UUID(headline["id"]))
                    )
                    await db.execute(
                        delete(ReportMetadata).where(
                            ReportMetadata.id == UUID(report["id"])
                        )
                    )
                for kind, original in (("news", headline), ("report", report)):
                    retained = await client.get(
                        f"/api/v1/library/{kind}/{original['id']}"
                    )
                    assert (
                        retained.status_code == 200 and not retained.json()["available"]
                    )
                assert (
                    await send(
                        client, f"/library/news/{headline['id']}", method="DELETE"
                    )
                ).status_code == 204
                assert (
                    await send(
                        client, f"/library/response/{run['id']}", method="DELETE"
                    )
                ).status_code == 204
                assert (
                    await client.get(f"/api/v1/conversations/{chat['id']}")
                ).status_code == 200
                assert (
                    await client.get(f"/api/v1/library/response/{run['id']}")
                ).status_code == 404
                assert (
                    await send(client, f"/library/chat/{chat['id']}", method="DELETE")
                ).status_code == 204

                async with dbs.sessions.begin() as db:
                    account = await db.scalar(
                        select(Account).where(Account.email == email)
                    )
                    assert account is not None
                    owner_id = account.id
                    await queue_deletion(db, account)
                assert (await purge_accounts(dbs)).purged >= 1
                async with dbs.sessions.begin() as db:
                    assert await db.get(Account, owner_id) is None
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(ResearchNote)
                            .where(ResearchNote.owner_id == owner_id)
                        )
                        == 0
                    )
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(ReportBookmark)
                            .where(ReportBookmark.owner_id == owner_id)
                        )
                        == 0
                    )
                await transaction.rollback()

    asyncio.run(scenario())
