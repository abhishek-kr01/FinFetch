import asyncio
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from pydantic import SecretStr, ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_comparison import settings as settings
from test_identity import ORIGIN, address, csrf, send, verified_account

from finfetch.ai import provider, service
from finfetch.ai.contracts import Ask
from finfetch.ai.models import Conversation, Message, Run, Usage
from finfetch.db import Database
from finfetch.identity.models import Account
from finfetch.identity.purge import purge_accounts
from finfetch.identity.service import queue_deletion
from finfetch.main import create_app
from finfetch.market.contracts import MarketCode
from finfetch.settings import Settings


def test_ai_gate_and_input_validation() -> None:
    for payload in (
        {"content": " "},
        {"content": "x" * 2001},
        {"content": "😀" * 1800},
        {"content": "Question", "context_market": "XX"},
        {"content": "Question", "attachments": ["private"]},
        {"content": "Question", "owner_id": str(uuid4())},
        {"content": "Question", "model": "other"},
        {"content": "one\x00two"},
    ):
        with pytest.raises(ValidationError):
            Ask.model_validate(payload)
    for override in (
        {"ai_fixtures": True, "auth_fixtures": False},
        {
            "app_env": "production",
            "app_origin": "https://finfetch.example",
            "ai_fixtures": True,
        },
        {"gemini_probe_enabled": True, "auth_fixtures": True, "gemini_api_key": None},
        {"gemini_model": "another-model"},
    ):
        with pytest.raises(ValidationError):
            Settings.model_validate(
                {"database_url": "postgresql+asyncpg://localhost/unused", **override}
            )


def test_local_fixture_context_and_bounded_history() -> None:
    at = datetime.now(UTC)
    root = uuid4()
    row = None
    messages = []
    for index in range(18):
        row = Message(
            id=uuid4(),
            conversation_id=root,
            position=index + 1,
            role="user" if index % 2 == 0 else "assistant",
            content="x" * 2000,
            parent_id=row.id if row else None,
            created_at=at,
        )
        messages.append(row)
    assert row is not None
    bounded, summary = service.input_history(messages, row.id)
    assert len(bounded) < 12
    assert (
        sum(len(text.encode()) + 32 for _, text in bounded)
        <= service.MAX_INPUT_BYTES - 512
    )
    assert len(summary) <= 120

    async def scenario() -> None:
        output = "".join(
            [
                chunk
                async for chunk in provider.FixtureProvider().stream(
                    [
                        ("user", "What is the P/E ratio?"),
                        ("assistant", "Synthetic explanation"),
                        ("user", "What about that?"),
                    ],
                    "",
                    "IN",
                )
            ]
        )
        assert (
            "20x" in output
            and "Synthetic Monsoon Textiles" in output
            and "INR" in output
        )
        missing = "".join(
            [
                chunk
                async for chunk in provider.FixtureProvider().stream(
                    [("user", "What is today's price?")], "", None
                )
            ]
        )
        assert "cannot answer" in missing

    asyncio.run(scenario())


def request_run(
    client: TestClient, path: str, body: object = None, key: str | None = None
) -> Response:
    return cast(
        Response,
        client.post(
            "/api/v1" + path,
            json=body,
            headers={**csrf(client), "Idempotency-Key": key or str(uuid4())},
        ),
    )


def client_for(settings: Settings) -> TestClient:
    return TestClient(
        create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 50000)
    )


@pytest.mark.integration
def test_conversation_ownership_idempotency_lineage_and_purge(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = datetime.now(UTC)
    monkeypatch.setattr("finfetch.ai.routes.now", lambda: at)
    local = settings.model_copy(update={"ai_fixtures": True})
    owner_email = address()
    with client_for(local) as owner, client_for(local) as stranger:
        assert owner.get("/api/v1/conversations").status_code == 401
        verified_account(owner, owner_email)
        verified_account(stranger, address())
        assert owner.get("/api/v1/ai/status").json()["mode"] == "fixture"
        assert owner.get("/api/v1/capabilities").json()["ai"] is False
        assert (
            owner.post("/api/v1/conversations", headers={"Origin": ORIGIN}).status_code
            == 403
        )
        conversation = send(owner, "/conversations")
        assert conversation.status_code == 201
        cid = conversation.json()["id"]
        path = f"/conversations/{cid}"
        assert (
            send(owner, path, {"title": "Financial concepts"}, "PATCH").status_code
            == 200
        )
        assert stranger.get("/api/v1" + path).status_code == 404
        assert send(stranger, path, {"title": "Other"}, "PATCH").status_code == 404
        assert send(stranger, path, method="DELETE").status_code == 404
        key = str(uuid4())
        body = {"content": "What is the P/E ratio?", "context_market": "US"}
        oversized = owner.post(
            "/api/v1" + path + "/messages",
            content=b'{"content":"' + b"x" * 33_000 + b'"}',
            headers={
                **csrf(owner),
                "Content-Type": "application/json",
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert oversized.status_code == 413
        started = request_run(owner, path + "/messages", body, key)
        assert started.status_code == 202
        run = started.json()
        assert request_run(owner, path + "/messages", body, key).json() == run
        assert (
            request_run(
                owner, path + "/messages", {"content": "Different"}, key
            ).status_code
            == 409
        )
        assert request_run(owner, path + "/messages", body).status_code == 409
        rid = run["id"]
        stream = f"/api/v1/ai/runs/{rid}/stream"
        assert stranger.get(stream).status_code == 404
        assert send(stranger, f"/ai/runs/{rid}/cancel").status_code == 404
        result = owner.get(stream)
        assert (
            result.status_code == 200 and result.headers["cache-control"] == "no-store"
        )
        assert "event: text_delta" in result.text and "event: completed" in result.text
        assert "Synthetic Maple Grid" in result.text
        replay = owner.get(stream)
        assert (
            "event: completed" in replay.text and "event: text_delta" not in replay.text
        )
        detail = owner.get("/api/v1" + path).json()
        first, answer = detail["messages"]
        assert (
            first["context"]["market"] == "US" and answer["run"]["state"] == "completed"
        )
        assert (
            owner.get("/api/v1" + path + "?limit=1").json()["next_before"]
            == answer["id"]
        )
        earlier = owner.get(
            "/api/v1" + path,
            params={"before": answer["id"], "branch": answer["id"], "limit": 1},
        ).json()
        assert earlier["messages"][0]["id"] == first["id"]
        edited = request_run(
            owner,
            f"{path}/messages/{first['id']}/edit",
            {"content": "Explain revenue and profit", "context_market": "IN"},
        ).json()
        assert (
            "event: completed"
            in owner.get(f"/api/v1/ai/runs/{edited['id']}/stream").text
        )
        detail = owner.get("/api/v1" + path).json()
        assert detail["messages"][0]["replaces_id"] == first["id"]
        assert detail["messages"][0]["context"]["market"] == "IN"
        original = owner.get("/api/v1" + path, params={"branch": answer["id"]}).json()
        assert original["messages"][0]["id"] == first["id"]
        regenerated = request_run(
            owner, f"{path}/messages/{edited['response_id']}/regenerate"
        ).json()
        assert (
            owner.get(f"/api/v1/ai/runs/{regenerated['id']}/stream").status_code == 200
        )
        assert (
            owner.get("/api/v1" + path).json()["messages"][-1]["replaces_id"]
            == edited["response_id"]
        )
        assert (
            request_run(owner, path + "/messages", {"content": "More"}).status_code
            == 202
        )
        final = owner.get("/api/v1/ai/status").json()["active_run"]
        assert (
            send(owner, f"/ai/runs/{final['id']}/cancel").json()["state"] == "cancelled"
        )
        assert (
            request_run(
                owner, path + "/messages", {"content": "Over quota"}
            ).status_code
            == 429
        )
        assert send(owner, path, method="DELETE").status_code == 204
        fresh = send(owner, "/conversations").json()
        assert (
            request_run(
                owner, f"/conversations/{fresh['id']}/messages", body
            ).status_code
            == 429
        )
        assert stranger.get("/api/v1/conversations").json() == []

    async def purge() -> None:
        database = Database(settings.database)
        try:
            async with database.sessions.begin() as db:
                account = await db.scalar(
                    select(Account).where(Account.email == owner_email)
                )
                assert account
                aid = account.id
                await queue_deletion(db, account)
            assert (await purge_accounts(database)).purged >= 1
            async with database.sessions.begin() as db:
                assert await db.get(Account, aid) is None
                assert (
                    await db.scalar(
                        select(Conversation.id).where(Conversation.owner_id == aid)
                    )
                    is None
                )
                assert (
                    await db.scalar(select(Run.id).where(Run.owner_id == aid)) is None
                )
                assert await db.get(Usage, str(aid)) is None
                assert await db.get(Conversation, UUID(fresh["id"])) is None
        finally:
            await database.close()

    asyncio.run(purge())


@pytest.mark.integration
def test_default_off_and_concurrent_starts(settings: Settings) -> None:
    with client_for(settings.model_copy(update={"ai_fixtures": False})) as disabled:
        verified_account(disabled, address())
        assert disabled.get("/api/v1/ai/status").json()["mode"] == "off"
        assert send(disabled, "/conversations").status_code == 503
        assert disabled.get("/api/v1/conversations").json() == []
    email = address()
    with client_for(settings.model_copy(update={"ai_fixtures": True})) as browser:
        verified_account(browser, email)
        cid = send(browser, "/conversations").json()["id"]
        path = f"/conversations/{cid}/messages"
        headers = csrf(browser)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    browser.post,
                    "/api/v1" + path,
                    json={"content": f"Question {number}"},
                    headers={**headers, "Idempotency-Key": str(uuid4())},
                )
                for number in range(2)
            ]
            responses = [future.result(timeout=10) for future in futures]
        assert sorted(response.status_code for response in responses) == [202, 409]
        rid = next(
            response.json()["id"]
            for response in responses
            if response.status_code == 202
        )

    async def purge_active() -> None:
        database = Database(settings.database)
        try:
            async with database.sessions.begin() as db:
                account = await db.scalar(select(Account).where(Account.email == email))
                assert account
                await queue_deletion(db, account)
            assert (await purge_accounts(database)).purged >= 1
            async with database.sessions.begin() as db:
                assert await db.get(Run, UUID(rid)) is None
                assert await db.get(Conversation, UUID(cid)) is None
                assert (
                    await db.scalar(
                        select(Message.id).where(Message.conversation_id == UUID(cid))
                    )
                    is None
                )
        finally:
            await database.close()

    asyncio.run(purge_active())


@pytest.mark.integration
def test_stream_cancellation_reconnect_failure_and_lease(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting = Event()
    release = Event()

    async def slow(
        self: provider.FixtureProvider,
        history: list[tuple[str, str]],
        summary: str,
        context_market: MarketCode | None,
    ) -> AsyncIterator[str]:
        yield "first partial"
        waiting.set()
        await asyncio.to_thread(release.wait, 8)
        yield "should not append"

    monkeypatch.setattr(provider.FixtureProvider, "stream", slow)
    local = settings.model_copy(update={"ai_fixtures": True})
    with client_for(local) as browser:
        verified_account(browser, address())
        cid = send(browser, "/conversations").json()["id"]
        path = f"/conversations/{cid}"
        initial = request_run(
            browser, path + "/messages", {"content": "Question"}
        ).json()
        rid = initial["id"]
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(browser.get, f"/api/v1/ai/runs/{rid}/stream")
            try:
                assert waiting.wait(8)
                snapshot = browser.get(f"/api/v1/ai/runs/{rid}/stream")
                assert (
                    "event: snapshot" in snapshot.text
                    and "first partial" in snapshot.text
                )
                cancelled = send(browser, f"/ai/runs/{rid}/cancel").json()
                assert (
                    cancelled["state"] == "cancelled"
                    and cancelled["content"] == "first partial"
                )
            finally:
                release.set()
            assert "event: cancelled" in pending.result(timeout=8).text
        assert (
            browser.get(f"/api/v1/ai/runs/{rid}").json()["content"] == "first partial"
        )

        async def broken(
            self: provider.FixtureProvider,
            history: list[tuple[str, str]],
            summary: str,
            context_market: MarketCode | None,
        ) -> AsyncIterator[str]:
            yield "partial"
            raise ValueError("private diagnostic text")

        monkeypatch.setattr(provider.FixtureProvider, "stream", broken)
        retry = request_run(
            browser, f"{path}/messages/{initial['response_id']}/regenerate"
        ).json()
        failed = browser.get(f"/api/v1/ai/runs/{retry['id']}/stream")
        assert (
            "event: failed" in failed.text
            and "private diagnostic text" not in failed.text
        )
        assert (
            browser.get(f"/api/v1/ai/runs/{retry['id']}").json()["content"] == "partial"
        )

        queued = request_run(
            browser, path + "/messages", {"content": "Interrupted"}
        ).json()

        async def expire() -> None:
            database = Database(settings.database)
            try:
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(Run)
                        .where(Run.id == UUID(queued["id"]))
                        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
                    )
            finally:
                await database.close()

        asyncio.run(expire())
        assert (
            browser.get(f"/api/v1/ai/runs/{queued['id']}").json()["failure_code"]
            == "interrupted"
        )
        assert (
            request_run(
                browser, path + "/messages", {"content": "New request"}
            ).status_code
            == 202
        )


@pytest.mark.integration
def test_provider_gated_and_sdk_transport_mock(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        database = Database(settings.database)
        try:
            with pytest.raises(ValueError):
                await provider.synthetic_probe(settings, database)
            configured = settings.model_copy(
                update={
                    "gemini_probe_enabled": True,
                    "gemini_api_key": SecretStr("test-only"),
                    "gemini_verified_rpm": 1,
                    "gemini_verified_rpd": 1,
                    "gemini_verified_tpm": 512,
                }
            )
            # Construction uses the actual SDK and explicit model configuration. No network call.
            sdk = provider.client_for(configured)
            sdk.close()
            calls = 0

            class FakeChunk:
                text = "25%"

            class FakeModels:
                async def generate_content_stream(
                    self, **kwargs: object
                ) -> AsyncIterator[FakeChunk]:
                    nonlocal calls
                    calls += 1
                    assert kwargs["contents"] == provider.PROBE_INPUT
                    assert kwargs["model"] == "gemini-3.1-flash-lite"

                    async def chunks() -> AsyncIterator[FakeChunk]:
                        yield FakeChunk()

                    return chunks()

            class FakeAsync:
                models = FakeModels()

                async def __aenter__(self) -> "FakeAsync":
                    return self

                async def __aexit__(self, *_: object) -> None:
                    pass

            class FakeClient:
                aio = FakeAsync()

            monkeypatch.setattr(provider, "client_for", lambda _: FakeClient())
            async with (
                database.engine.connect() as connection,
                connection.begin() as transaction,
            ):
                database.sessions = async_sessionmaker(
                    connection,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                assert await provider.synthetic_probe(configured, database) == "25%"
                with pytest.raises(ValueError, match="budget"):
                    await provider.synthetic_probe(configured, database)
                assert calls == 1
                await transaction.rollback()
        finally:
            await database.close()

    asyncio.run(scenario())
