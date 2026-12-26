import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from finfetch.db import Database, Job
from finfetch.main import create_app
from finfetch.market import financial_tables as tables
from finfetch.market.contracts import Operation
from finfetch.market.models import DatasetRight, ProviderBudget
from finfetch.market.provider_http import ProviderError
from finfetch.market.sec_pilot import (
    ISSUERS,
    KIND,
    PROVIDER,
    SCOPE,
    IssuerCheck,
    observations,
)
from finfetch.market.sec_probe import SEC_ORIGIN
from finfetch.market.sec_worker import enqueue, job_key, run_one
from finfetch.market.service import (
    SEC_CAPABILITY,
    SEC_FEED,
    CatalogUnavailable,
    require_catalog_right,
)
from finfetch.settings import Settings

ISSUER = ISSUERS[18230]
URL = f"/api/v1/research/sec/issuers/{ISSUER.cik}/fundamentals"
LOCAL = "http://127.0.0.1:3100"


@asynccontextmanager
async def isolated_sessions(database: Database) -> AsyncIterator[None]:
    original = database.sessions
    async with (
        database.engine.connect() as connection,
        connection.begin() as transaction,
    ):
        database.sessions = async_sessionmaker(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield
        finally:
            database.sessions = original
            await transaction.rollback()


def response(issuer: IssuerCheck, path: str, fault: str = "") -> httpx.Response:
    filing_date = "2026-02-13" if issuer == ISSUER else "2026-02-25"
    row = {
        "accessionNumber": [issuer.accession],
        "filingDate": [filing_date],
        "reportDate": [issuer.ends.isoformat()],
        "form": ["10-K"],
        "primaryDocument": [issuer.document],
        "acceptanceDateTime": [f"{filing_date}T17:00:00Z"],
    }
    if path.startswith("/submissions/"):
        if fault == "amended":
            for column in row.values():
                column.append(column[0])
            row["accessionNumber"][-1] = "0000018230-26-000010"
            row["form"][-1] = "10-K/A"
        return httpx.Response(200, json={"cik": issuer.cik, "filings": {"recent": row}})
    field = next(item for item in issuer.fields if path.endswith(f"/{item.tag}.json"))
    fact = {
        "end": issuer.ends.isoformat(),
        "filed": filing_date,
        "form": "10-K",
        "accn": issuer.accession,
        "val": field.usd_millions * 1_000_000,
    }
    if not field.instant:
        fact["start"] = issuer.starts.isoformat()
    entries = [fact]
    if fault == "conflict":
        entries.append({**fact, "val": field.usd_millions * 1_000_000 + 1})
    if fault == "wrong_period":
        entries = [{**fact, "start": "2024-01-01"}]
    if fault == "wrong_accession":
        entries = [{**fact, "accn": "0000018230-26-000010"}]
    return httpx.Response(
        200,
        json={
            "taxonomy": "us-gaap",
            "tag": field.tag,
            "cik": issuer.cik if fault != "wrong_cik" else 123,
            "units": {"USD" if fault != "wrong_unit" else "INR": entries},
        },
    )


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        ("amended", "unreviewed_amendment"),
        ("conflict", "unverified_value"),
        ("wrong_unit", "unverified_value"),
        ("wrong_period", "unverified_value"),
        ("wrong_accession", "unverified_value"),
        ("wrong_cik", "unverified_concept"),
    ],
)
def test_sec_adapter_fails_closed(fault: str, code: str) -> None:
    async def fetch(path: str) -> bytes:
        return response(ISSUER, path, fault).content

    with pytest.raises(ProviderError, match=f"^{code}$"):
        asyncio.run(observations(ISSUER, fetch))


def test_sec_adapter_annual_and_instant_exact_units() -> None:
    issuer = ISSUERS[1045810]

    async def fetch(path: str) -> bytes:
        return response(issuer, path).content

    filing, facts = asyncio.run(observations(issuer, fetch))
    assert filing.source_ref == issuer.source
    assert filing.sec_accepted_at < filing.published_at
    assert [(fact.period_start, fact.value) for fact in facts] == [
        (None, Decimal(206_803_000_000)),
        (issuer.starts, Decimal(215_938_000_000)),
        (issuer.starts, Decimal(120_067_000_000)),
        (issuer.starts, Decimal(102_718_000_000)),
    ]


@pytest.mark.parametrize(
    ("enabled", "peer", "headers", "path"),
    [
        (False, "127.0.0.1", {}, URL),
        (True, "192.0.2.10", {}, URL),
        (True, "127.0.0.1", {"X-Forwarded-For": "127.0.0.1"}, URL),
        (True, "127.0.0.1", {"Origin": "https://other.example"}, URL),
        (True, "127.0.0.1", {}, "/api/v1/research/sec/issuers/1067491/fundamentals"),
    ],
)
def test_sec_route_requires_opt_in_approved_issuer_and_direct_loopback(
    enabled: bool, peer: str, headers: dict[str, str], path: str
) -> None:
    async def scenario() -> None:
        settings = Settings(
            app_env="test",
            app_origin=LOCAL,
            database_url=SecretStr("postgresql+asyncpg://demo@127.0.0.1:1/unused"),
            sec_fundamentals_pilot=enabled,
        )
        app = create_app(settings)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, client=(peer, 4444)),
                base_url=LOCAL,
            ) as client,
        ):
            assert (await client.get(path, headers=headers)).status_code == 404

    asyncio.run(scenario())


@pytest.mark.integration
def test_sec_job_read_revalidate_conflict_and_revoke() -> None:
    url = os.environ.get("FINFETCH_DATABASE_URL")
    if not url or os.environ.get("FINFETCH_APP_ENV") != "test":
        pytest.skip("requires isolated PostgreSQL")
    settings = Settings(
        app_env="test",
        app_origin=LOCAL,
        database_url=SecretStr(url),
        sec_fundamentals_pilot=True,
    )

    async def scenario() -> None:
        app = create_app(settings)
        calls = []
        fault = ""

        def handler(req: httpx.Request) -> httpx.Response:
            calls.append(req.url.path)
            return response(ISSUER, req.url.path, fault)

        async with (
            app.router.lifespan_context(app),
            isolated_sessions(app.state.database),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=LOCAL
            ) as client,
            httpx.AsyncClient(
                transport=httpx.MockTransport(handler), base_url=SEC_ORIGIN
            ) as sec,
        ):
            database: Database = app.state.database
            async with database.sessions.begin() as db:
                assert await enqueue(db, settings, ISSUER.cik)
                assert not await enqueue(db, settings, ISSUER.cik)
                for operation in set(Operation) - {
                    Operation.FETCH,
                    Operation.STORE,
                    Operation.PRIVATE_DISPLAY,
                }:
                    with pytest.raises(CatalogUnavailable):
                        await require_catalog_right(
                            db,
                            settings,
                            SCOPE,
                            operation,
                            capability=SEC_CAPABILITY,
                            feed_scope=SEC_FEED,
                        )
            assert await run_one(database, settings, sec) == "succeeded"
            assert await run_one(database, settings, sec) == "idle"
            assert len(calls) == 2

            res = await client.get(URL)
            assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
            body = res.json()
            assert body["data_mode"] == "real" and body["reason"] is None
            assert body["filing_date"] == "2026-02-13"
            assert body["source_tags"] == {"assets": "Assets"}
            fact = body["facts"][0]
            assert Decimal(fact["value"]) == Decimal(98_585_000_000)
            assert fact["source"]["source_ref"] == ISSUER.source
            assert (
                fact["source"]["feed_scope"] == SEC_FEED
                and fact["source"]["revision"] == 1
            )
            assert (
                await client.get(URL, params={"as_of": "2026-02-14T04:59:59Z"})
            ).json()["facts"] == []
            assert (
                await client.get(URL, params={"as_of": "2026-02-14T05:00:00Z"})
            ).json()["facts"]
            assert (
                await client.get("/api/v1/instruments?market=US")
            ).status_code == 404

            async with database.sessions.begin() as db:
                # Advance refresh eligibility without changing the machine or database clock.
                for table in (tables.filings, tables.facts):
                    await db.execute(
                        update(table)
                        .where(table.c.dataset_id == SCOPE.dataset_id)
                        .values(
                            retrieved_at=datetime.now(UTC) - timedelta(hours=25),
                        )
                    )
                prior_day = datetime.now(UTC).date() - timedelta(days=1)
                await db.execute(
                    update(Job)
                    .where(Job.kind == KIND)
                    .values(job_key=job_key(ISSUER.cik, prior_day))
                )
            assert (await client.get(URL)).json()["reason"] == "verification_expired"
            async with database.sessions.begin() as db:
                assert await enqueue(db, settings, ISSUER.cik)
            assert await run_one(database, settings, sec) == "succeeded"
            replay = (await client.get(URL)).json()["facts"][0]
            assert replay["source"]["id"] == fact["source"]["id"]
            assert replay["source"]["published_at"] == fact["source"]["published_at"]
            assert replay["source"]["revalidated_at"] > replay["source"]["retrieved_at"]

            async with database.sessions.begin() as db:
                await db.execute(
                    update(Job)
                    .where(Job.job_key == job_key(ISSUER.cik, datetime.now(UTC).date()))
                    .values(job_key=job_key(ISSUER.cik, prior_day - timedelta(days=1)))
                )
                assert await enqueue(db, settings, ISSUER.cik)
            fault = "amended"
            assert await run_one(database, settings, sec) == "failed"
            assert (await client.get(URL)).json()["reason"] == "review_required"
            async with database.sessions.begin() as db:
                assert (
                    await db.scalar(
                        select(ProviderBudget.day_used).where(
                            ProviderBudget.provider_key == PROVIDER
                        )
                    )
                    == 5
                )
                await db.execute(
                    update(DatasetRight)
                    .where(
                        DatasetRight.dataset_id == SCOPE.dataset_id,
                        DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                    )
                    .values(revoked_at=datetime.now(UTC))
                )
            revoked = (await client.get(URL)).json()
            assert revoked["reason"] == "rights_unavailable" and not revoked["facts"]
            async with database.sessions.begin() as db:
                await db.execute(
                    update(DatasetRight)
                    .where(
                        DatasetRight.dataset_id == SCOPE.dataset_id,
                        DatasetRight.operation == Operation.STORE.value,
                    )
                    .values(revoked_at=datetime.now(UTC))
                )
                with pytest.raises(CatalogUnavailable):
                    await enqueue(db, settings, ISSUER.cik)

    asyncio.run(scenario())
