import asyncio
import json
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_comparison import US, seed
from test_comparison import settings as settings
from test_identity import ORIGIN, PASSWORD, address

from finfetch.db import Database
from finfetch.main import create_app
from finfetch.market.contracts import Operation
from finfetch.market.disclosure_sources import (
    FED,
    RBI,
    fixture_events,
    fixture_source,
    parse_calendar,
    parse_reports,
)
from finfetch.market.disclosure_worker import seed_fixture, store
from finfetch.market.ingestion import database_time
from finfetch.market.models import DatasetRight, ReportMetadata, ScheduledEvent
from finfetch.market.provider_http import ProviderError
from finfetch.market.research import Research
from finfetch.settings import Settings

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)


def test_sec_report_metadata() -> None:
    recent = {
        "accessionNumber": ["0000320193-26-000026", "0000320193-26-000027"],
        "form": ["10-K", "10-K/A"],
        "reportDate": ["2026-09-26"] * 2,
        "filingDate": ["2026-10-30", "2026-11-03"],
        "acceptanceDateTime": ["2026-10-30T20:00:00Z", ""],
        "primaryDocument": ["aapl-20260926.htm", "amendment.htm"],
    }

    def payload() -> bytes:
        return json.dumps({"cik": 320193, "filings": {"recent": recent}}).encode()

    rows = parse_reports(payload(), 320193, NOW)
    assert rows[0].amended and rows[0].accepted_at is None
    assert rows[1].period_end == date(2026, 9, 26) and rows[1].filing_date == date(
        2026, 10, 30
    )
    assert rows[1].accepted_at == datetime(2026, 10, 30, 20, tzinfo=UTC)
    assert (
        rows[1].original_url
        == "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm"
    )
    recent["primaryDocument"][0] = "../private.htm"
    with pytest.raises(ProviderError):
        parse_reports(payload(), 320193, NOW)
    recent["primaryDocument"][0] = "aapl.htm"
    recent["reportDate"][0] = "2026-12-31"
    with pytest.raises(ProviderError):
        parse_reports(payload(), 320193, NOW)


def test_calendar_precision_and_review_hold() -> None:
    fed = parse_calendar(
        b"<h4>2027 FOMC Meetings</h4><div>January</div><div>26-27</div>", FED
    )[0]
    assert fed.status == "tentative" and fed.starts_at is None
    assert fed.starts_on == date(2027, 1, 26) and fed.ends_on == date(2027, 1, 27)
    assert fed.zone == "America/New_York"
    rbi = parse_calendar(
        b"<td>February 3, 4 and 5, 2027</td><p>2025-2026/2306</p>", RBI
    )[0]
    assert rbi.zone == "Asia/Kolkata" and rbi.publication_date == date(2026, 3, 23)
    assert rbi.starts_at is None
    with pytest.raises(ProviderError):
        parse_calendar(
            b"<h4>2027 FOMC Meetings</h4><div>January</div><div>27-28</div>", FED
        )


@pytest.mark.integration
def test_disclosures_market_rights_and_revisions(settings: Settings) -> None:
    async def scenario() -> None:
        app = create_app(settings)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as client,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as other,
        ):
            database: Database = app.state.database
            async with database.engine.connect() as conn, conn.begin() as transaction:
                database.sessions = async_sessionmaker(
                    conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                await seed(database, settings)
                async with database.sessions.begin() as db:
                    for market in ("US", "IN"):
                        await seed_fixture(db, settings, market)
                        await seed_fixture(db, settings, market)
                    now = await database_time(db)
                    today = await Research(db, settings, "US", now).trading_day(now)
                    source = fixture_source("US", "events")
                    changed = replace(
                        fixture_events("US", today)[0],
                        starts_on=today + timedelta(days=5),
                        ends_on=today + timedelta(days=5),
                        starts_at=datetime.combine(
                            today + timedelta(days=5), time(18), tzinfo=UTC
                        ),
                        status="changed",
                    )
                    await store(db, settings, source, [changed], 1)
                    assert (
                        len(
                            list(
                                await db.scalars(
                                    select(ScheduledEvent).where(
                                        ScheduledEvent.dataset_id
                                        == source.scope.dataset_id
                                    )
                                )
                            )
                        )
                        == 5
                    )
                    assert len(list(await db.scalars(select(ReportMetadata)))) == 8
                us = (
                    await client.get(
                        "/api/v1/reports",
                        params={"market": "US", "limit": 2},
                    )
                ).json()
                assert us["next_cursor"] and len(us["items"]) == 2
                more = (
                    await client.get(
                        "/api/v1/reports",
                        params={"market": "US", "cursor": us["next_cursor"]},
                    )
                ).json()
                reports = us["items"] + more["items"]
                assert len({row["id"] for row in reports}) == 4
                assert all(
                    row["market"] == "US"
                    and row["mode"] == "synthetic"
                    and row["original_url"] is None
                    for row in reports
                )
                assert any(row["amended"] for row in reports)
                events = (
                    await client.get("/api/v1/events", params={"market": "US"})
                ).json()["items"]
                assert len(events) == 4
                earnings = next(row for row in events if row["kind"] == "earnings")
                assert (
                    earnings["revision"] == 2
                    and earnings["starts_on"] == changed.starts_on.isoformat()
                )
                assert (
                    earnings["status"] == "changed"
                    and earnings["starts_at"] is not None
                )
                assert (
                    next(row for row in events if row["kind"] == "economic")[
                        "starts_at"
                    ]
                    is None
                )
                india = (
                    await client.get("/api/v1/events", params={"market": "IN"})
                ).json()["items"]
                assert len(india) == 4 and all(
                    row["zone"] == "Asia/Kolkata" for row in india
                )
                assert (
                    await client.get(
                        "/api/v1/events",
                        params={"market": "IN", "watchlist_id": str(uuid4())},
                    )
                ).status_code == 401

                async def send(
                    browser: httpx.AsyncClient, path: str, body: object = None
                ) -> httpx.Response:
                    csrf = (await browser.get("/api/v1/auth/context")).json()["csrf"]
                    return await browser.post(
                        path,
                        json=body,
                        headers={"Origin": ORIGIN, "X-FinFetch-CSRF": csrf},
                    )

                for browser in (client, other):
                    email = address()
                    assert (
                        await send(
                            browser,
                            "/api/v1/auth/register",
                            {
                                "email": email,
                                "name": "Disclosure fixture",
                                "password": PASSWORD,
                            },
                        )
                    ).status_code == 202
                    link = (
                        await send(
                            browser, "/api/v1/auth/fixture/message?purpose=verify"
                        )
                    ).json()["link"]
                    assert (
                        await send(
                            browser,
                            "/api/v1/auth/verify",
                            {"token": link.split("#token=")[1]},
                        )
                    ).status_code == 200
                    assert (
                        await send(
                            browser,
                            "/api/v1/auth/login",
                            {"email": email, "password": PASSWORD},
                        )
                    ).status_code == 200
                watch = (
                    await send(
                        client, "/api/v1/watchlists", {"name": "Disclosure fixture"}
                    )
                ).json()["id"]
                assert (
                    await send(client, f"/api/v1/watchlists/{watch}/items", US[0])
                ).status_code == 200
                params = {"market": "US", "watchlist_id": watch}
                owned_events = (
                    await client.get("/api/v1/events", params=params)
                ).json()["items"]
                assert {row["kind"] for row in owned_events} == {
                    "earnings",
                    "dividend",
                    "corporate_action",
                }
                assert (
                    await other.get("/api/v1/events", params=params)
                ).status_code == 404
                assert (
                    await other.get("/api/v1/reports", params=params)
                ).status_code == 404
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(DatasetRight)
                        .where(
                            DatasetRight.dataset_id == source.scope.dataset_id,
                            DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                        )
                        .values(revoked_at=await database_time(db))
                    )
                denied = (
                    await client.get("/api/v1/events", params={"market": "US"})
                ).json()
                assert denied["coverage_unavailable"] and denied["items"] == []
                await transaction.rollback()

    asyncio.run(scenario())
