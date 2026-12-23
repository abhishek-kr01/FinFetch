import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from test_ai import client_for
from test_comparison import settings as settings
from test_identity import ORIGIN, address, csrf, login, send, verified_account

from finfetch.admin.access import enabled
from finfetch.admin.cleanup import run_one as run_cleanup
from finfetch.admin.models import AuditEvent, FeedbackEntry
from finfetch.admin.provision import provision
from finfetch.admin.recovery import CLEANUP_KIND, provider_ref
from finfetch.ai.models import Attachment, Conversation
from finfetch.db import Database, Job
from finfetch.identity.models import PURGE_KIND, Account
from finfetch.identity.service import IdentityError, queue_deletion
from finfetch.main import create_app
from finfetch.market.budget import locked_budget, reserve_request
from finfetch.market.contracts import CatalogScope, Operation
from finfetch.market.fixtures import SyntheticCatalog, dataset_id
from finfetch.market.ingestion import (
    KIND,
    SYNTHETIC_LIMITS,
    CatalogRequest,
    claim,
    database_time,
    enqueue,
    owned_job,
    prepare_request,
    release,
)
from finfetch.market.models import Dataset, DatasetRight, Provider, ProviderBudget
from finfetch.market.service import CatalogUnavailable, require_catalog_right
from finfetch.market.worker import seed_synthetic_catalog
from finfetch.settings import Settings

API = "/api/v1"
ADMIN = API + "/admin"


@asynccontextmanager
async def session(settings: Settings) -> AsyncIterator[AsyncSession]:
    db = Database(settings.database)
    try:
        async with db.sessions.begin() as transaction:
            yield transaction
    finally:
        await db.close()


async def ids_for(settings: Settings, *emails: str) -> dict[str, UUID]:
    async with session(settings) as db:
        return dict(
            (
                await db.execute(
                    select(Account.email, Account.id).where(Account.email.in_(emails))
                )
            ).all()
        )


def test_admin_default_and_hosted_gates() -> None:
    local = Settings.model_validate(
        {
            "database_url": "postgresql+asyncpg://localhost:1/scratch",
            "auth_fixtures": True,
        }
    )
    assert not enabled(local)
    assert not enabled(
        local.model_copy(update={"auth_fixtures": False, "admin_fixtures": True})
    )
    assert not enabled(
        local.model_copy(update={"admin_fixtures": True, "app_env": "staging"})
    )
    for database in (
        "postgresql+asyncpg://db.example.test/scratch",
        "postgresql+asyncpg://localhost/scratch?ssl=require",
    ):
        assert not enabled(
            Settings.model_validate(
                {
                    "database_url": database,
                    "auth_fixtures": True,
                    "admin_fixtures": True,
                }
            )
        )
    with client_for(local) as client:
        assert client.get(ADMIN + "/access").status_code == 404
    isolated = local.model_copy(update={"admin_fixtures": True})
    with TestClient(
        create_app(isolated), base_url=ORIGIN, client=("192.0.2.1", 50000)
    ) as client:
        assert client.get(ADMIN + "/access").status_code == 503
        assert "/api/v1/admin/access" not in client.get("/openapi.json").json()["paths"]
    with pytest.raises(IdentityError, match="admin_unavailable"):
        asyncio.run(provision(local, uuid4(), grant=True))


@pytest.mark.integration
def test_admin_role_sessions_privacy_and_audit(settings: Settings) -> None:
    local = settings.model_copy(update={"admin_fixtures": True})
    operator_email, user_email = address(), address()
    with client_for(local) as operator, client_for(local) as user:
        for path in ("/access", "/overview", "/accounts", "/data", "/jobs"):
            assert operator.get(ADMIN + path).status_code == 401
        verified_account(operator, operator_email)
        verified_account(user, user_email)
        ids = asyncio.run(ids_for(local, operator_email, user_email))
        actor, target = ids[operator_email], ids[user_email]
        target_path = f"/admin/accounts/{target}/revoke-sessions"
        assert (
            operator.get(ADMIN + "/access", headers={"X-Role": "ADMIN"}).status_code
            == 403
        )
        assert (
            send(user, target_path, {"reason": "session_security"}).status_code == 403
        )
        assert asyncio.run(provision(local, actor, grant=True))
        assert operator.get(ADMIN + "/access").status_code == 401
        assert login(operator, operator_email).status_code == 200
        access = operator.get(ADMIN + "/access")
        assert access.json() == {"allowed": True}
        assert access.headers["cache-control"] == "no-store"
        context = operator.get(API + "/auth/context").json()
        assert "role" not in context["account"]
        assert operator.get(ADMIN + "/accounts?limit=26").status_code == 422
        assert (
            operator.get(ADMIN + "/accounts", params={"q": user_email}).json()["total"]
            == 0
        )
        display_email = user_email[:1] + "***@example.test"
        masked = operator.get(ADMIN + "/accounts", params={"q": display_email}).json()
        assert target in [UUID(item["id"]) for item in masked["items"]]
        detail = operator.get(f"{ADMIN}/accounts/{target}").json()
        assert detail["active_sessions"] >= 1
        assert detail["email"] == display_email
        assert user_email not in str(detail)
        assert "password_hash" not in detail and "digest" not in detail
        assert (
            operator.post(
                API + target_path, json={"reason": "session_security"}
            ).status_code
            == 403
        )
        assert send(operator, target_path, {"reason": "free text"}).status_code == 422
        assert (
            send(
                operator,
                f"/admin/accounts/{actor}/revoke-sessions",
                {"reason": "session_security"},
            ).status_code
            == 409
        )
        result = send(operator, target_path, {"reason": "session_security"})
        assert result.status_code == 200 and result.json()["revoked"] >= 1
        assert send(operator, target_path, {"reason": "session_security"}).json() == {
            "revoked": 0
        }
        assert user.get(API + "/auth/context").json()["account"] is None
        assert operator.get(f"{ADMIN}/accounts/{target}").json()["active_sessions"] == 0

        async def verify_audit() -> None:
            async with session(local) as db:
                events = (
                    await db.scalars(
                        select(AuditEvent).where(AuditEvent.actor_id == actor)
                    )
                ).all()
                assert len(events) == 1
                record = events[0]
                assert (record.target_id, record.action, record.reason) == (
                    target,
                    "revoke_sessions",
                    "session_security",
                )
                assert record.request_id == result.headers["X-Request-ID"]
                assert record.created_at.tzinfo is not None
                account = await db.get(Account, actor)
                assert account is not None
                account.verified_at = None

        asyncio.run(verify_audit())
        assert operator.get(ADMIN + "/overview").json()["code"] == "verify_required"

        async def mark_deleting() -> None:
            async with session(local) as db:
                await db.execute(
                    update(Account)
                    .where(Account.id == actor)
                    .values(
                        verified_at=datetime.now(UTC),
                        deleting_at=datetime.now(UTC),
                    )
                )

        asyncio.run(mark_deleting())
        assert operator.get(ADMIN + "/overview").status_code == 401
        with pytest.raises(IdentityError, match="account_ineligible"):
            asyncio.run(provision(local, actor, grant=False))


@pytest.mark.integration
def test_admin_rights_jobs_and_feedback(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = settings.model_copy(update={"admin_fixtures": True})
    email = address()
    selected = dataset_id("US")
    other = dataset_id("IN")
    job_key = f"fixture-private-{uuid4()}"
    at = datetime.now(UTC)

    async def seed() -> tuple[bool, list[UUID]]:
        async with session(local) as db:
            new_provider = await db.get(Provider, SyntheticCatalog.key) is None
            new_datasets = [
                id_ for id_ in (selected, other) if await db.get(Dataset, id_) is None
            ]
            await seed_synthetic_catalog(db)
            db.add(
                Job(
                    job_key=job_key,
                    kind=PURGE_KIND,
                    state="running",
                    attempts=2,
                    run_at=at + timedelta(minutes=3),
                    lease_until=at - timedelta(minutes=1),
                    failure_code="non-projected-private-failure",
                    payload={"fixture": "non-projected-private-payload"},
                )
            )
            return new_provider, new_datasets

    async def change_right(revoked: bool) -> None:
        async with session(local) as db:
            await db.execute(
                update(DatasetRight)
                .where(
                    DatasetRight.dataset_id == selected,
                    DatasetRight.operation == Operation.PRIVATE_DISPLAY.value,
                )
                .values(revoked_at=func.clock_timestamp() if revoked else None)
            )

    async def assert_disabled() -> None:
        async with session(local) as db:
            with pytest.raises(CatalogUnavailable):
                await require_catalog_right(
                    db, local, CatalogScope(selected, "US"), Operation.FETCH
                )
            assert (
                await require_catalog_right(
                    db, local, CatalogScope(other, "IN"), Operation.FETCH
                )
            ).version == 1

    async def restore() -> None:
        await change_right(False)
        async with session(local) as db:
            await db.execute(
                update(Dataset).where(Dataset.id == selected).values(enabled=True)
            )
            await db.execute(delete(Job).where(Job.job_key == job_key))
            if new_datasets:
                await db.execute(
                    delete(DatasetRight).where(
                        DatasetRight.dataset_id.in_(new_datasets)
                    )
                )
                await db.execute(delete(Dataset).where(Dataset.id.in_(new_datasets)))
            if new_provider:
                await db.execute(
                    delete(Provider).where(Provider.key == SyntheticCatalog.key)
                )

    new_provider, new_datasets = asyncio.run(seed())
    try:
        with client_for(local) as client:
            verified_account(client, email)
            assert (
                send(
                    client,
                    "/feedback",
                    {"category": "research", "message": "non-projected text"},
                ).status_code
                == 422
            )
            for _ in range(5):
                assert (
                    send(client, "/feedback", {"category": "research"}).status_code
                    == 204
                )
            assert send(client, "/feedback", {"category": "other"}).status_code == 429
            actor = asyncio.run(ids_for(local, email))[email]
            assert asyncio.run(provision(local, actor, grant=True))
            assert login(client, email).status_code == 200
            assert client.get(ADMIN + "/overview").json()["ready"]
            overview = client.get(ADMIN + "/overview").json()
            assert overview["feedback"]
            assert all(
                set(row) == {"category", "created_at"} for row in overview["feedback"]
            )
            assert all(
                set(row) == {"action", "target_kind", "reason", "created_at"}
                for row in overview["audit"]
            )
            assert email not in str(overview)
            jobs = client.get(ADMIN + "/jobs?state=running&limit=1").json()
            item = jobs["items"][0]
            assert UUID(item.pop("id"))
            assert item == {
                "kind": PURGE_KIND,
                "state": "running",
                "attempts": 2,
                "next_at": None,
                "lease_expired": True,
                "reason": "Other recorded failure",
                "manual_retries": 0,
                "can_retry": False,
            }
            assert job_key not in str(jobs) and "non-projected-private" not in str(jobs)

            def row() -> dict[str, object]:
                result = client.get(ADMIN + "/data?limit=25")
                assert result.status_code == 200
                return next(
                    item
                    for item in result.json()["datasets"]
                    if item["id"] == str(selected)
                )

            path = f"/admin/datasets/{selected}"
            off = {"enabled": False, "previous": True, "reason": "data_quality"}
            on = {"enabled": True, "previous": False, "reason": "rights_reviewed"}
            assert row()["rights_verified"]

            def unavailable_audit(*args: object) -> None:
                raise IdentityError(503, "audit_unavailable", "Audit unavailable.")

            with monkeypatch.context() as patch:
                patch.setattr("finfetch.admin.data.record", unavailable_audit)
                assert send(client, path, off, "PATCH").status_code == 503
            assert row()["configured"]
            assert send(client, path, off, "PATCH").status_code == 204
            assert send(client, path, off, "PATCH").status_code == 204
            asyncio.run(assert_disabled())
            assert row()["status"] == "disabled"
            asyncio.run(change_right(True))
            assert row()["status"] == "gated"
            assert send(client, path, on, "PATCH").status_code == 409
            asyncio.run(change_right(False))
            assert (
                send(
                    client, path, {**on, "reason": "data_quality"}, "PATCH"
                ).status_code
                == 422
            )
            assert send(client, path, on, "PATCH").status_code == 204
            assert (
                send(client, f"/admin/datasets/{uuid4()}", on, "PATCH").status_code
                == 404
            )
            assert (
                client.patch(
                    API + path, content="x" * 32_769, headers=csrf(client)
                ).status_code
                == 413
            )
            assert row()["configured"]

            async def verify_audit() -> None:
                async with session(local) as db:
                    actions = (
                        await db.scalars(
                            select(AuditEvent.action)
                            .where(
                                AuditEvent.actor_id == actor,
                                AuditEvent.target_id == selected,
                            )
                            .order_by(AuditEvent.created_at)
                        )
                    ).all()
                    assert actions == ["disable_dataset", "enable_dataset"]
                    assert await db.scalar(
                        select(FeedbackEntry.id)
                        .where(FeedbackEntry.owner_id == actor)
                        .limit(1)
                    )

            asyncio.run(verify_audit())
            assert asyncio.run(provision(local, actor, grant=False))
            assert client.get(ADMIN + "/jobs").status_code == 401
            assert login(client, email).status_code == 200
            assert client.get(ADMIN + "/jobs").status_code == 403
    finally:
        asyncio.run(restore())


@pytest.mark.integration
def test_provider_recovery_and_lease_retry(settings: Settings) -> None:
    local = settings.model_copy(update={"admin_fixtures": True})
    key = SyntheticCatalog.key
    path = f"/admin/providers/{key}"
    request = CatalogRequest(
        dataset_id=dataset_id("US"),
        market="US",
        start=datetime.now(UTC).date(),
        through=datetime.now(UTC).date(),
    )
    unknown = "fixture-permanent-" + uuid4().hex
    ready = datetime.now(UTC) + timedelta(minutes=5)

    async def seed() -> tuple[bool, list[UUID], UUID, UUID]:
        async with session(local) as db:
            new_provider = await db.get(Provider, key) is None
            new_datasets = [
                id_
                for id_ in (dataset_id("US"), dataset_id("IN"))
                if await db.get(Dataset, id_) is None
            ]
            await seed_synthetic_catalog(db)
            assert await enqueue(db, local, request)
            job = await db.get(Job, request.job_key)
            assert job
            job.state, job.attempts, job.failure_code = "failed", 5, "provider_timeout"
            job.lease_token = uuid4()
            other = Job(
                job_key=unknown,
                kind=KIND,
                payload={},
                state="failed",
                failure_code="invalid_catalog",
            )
            db.add(other)
            await db.flush()
            return new_provider, new_datasets, job.admin_ref, other.admin_ref

    new_provider, new_datasets, retry_ref, permanent_ref = asyncio.run(seed())

    async def set_cooldown() -> None:
        async with session(local) as db:
            budget = await locked_budget(db, key, await database_time(db))
            budget.day_used = 2
            budget.blocked_until = ready

    async def relax_for_simulated_next_window() -> None:
        async with session(local) as db:
            job = await db.get(Job, request.job_key)
            assert job and job.run_at == ready and job.attempts == 0
            assert job.lease_token is None and job.manual_retries == 1
            budget = await db.get(ProviderBudget, key)
            assert budget and budget.day_used == 2 and budget.blocked_until == ready
            budget.blocked_until = None
            job.run_at = await database_time(db)
        dbs = Database(local.database)
        try:
            lease = await claim(dbs, key, job_key=request.job_key)
            assert lease
            async with dbs.sessions.begin() as db:
                assert isinstance(
                    await prepare_request(
                        db, local, lease, SyntheticCatalog(), SYNTHETIC_LIMITS
                    ),
                    tuple,
                )
                job = await owned_job(db, lease)
                assert job
                release(job, "succeeded")
        finally:
            await dbs.close()

    async def revoke_rights(revoke: bool) -> None:
        async with session(local) as db:
            await db.execute(
                update(DatasetRight)
                .where(
                    DatasetRight.dataset_id.in_([dataset_id("US"), dataset_id("IN")]),
                    DatasetRight.operation == Operation.FETCH.value,
                )
                .values(revoked_at=func.clock_timestamp() if revoke else None)
            )

    async def restore() -> None:
        await revoke_rights(False)
        async with session(local) as db:
            await db.execute(
                delete(Job).where(Job.job_key.in_((request.job_key, unknown)))
            )
            budget = await db.get(ProviderBudget, key)
            if budget:
                await db.delete(budget)
            if new_datasets:
                await db.execute(
                    delete(DatasetRight).where(
                        DatasetRight.dataset_id.in_(new_datasets)
                    )
                )
                await db.execute(delete(Dataset).where(Dataset.id.in_(new_datasets)))
            provider = await db.get(Provider, key)
            if new_provider and provider:
                await db.delete(provider)
            elif provider:
                provider.enabled = True

    def change(enabled: bool, previous: bool) -> dict[str, object]:
        return {
            "enabled": enabled,
            "previous": previous,
            "reason": "rights_reviewed" if enabled else "provider_outage",
        }

    email = address()
    try:
        with client_for(local) as client:
            verified_account(client, email)
            assert send(client, path, change(False, True), "PATCH").status_code == 403
            actor = asyncio.run(ids_for(local, email))[email]
            assert asyncio.run(provision(local, actor, grant=True))
            assert login(client, email).status_code == 200
            assert client.patch(API + path, json=change(False, True)).status_code == 403

            async def check_busy_provider() -> None:
                async with session(local) as db:
                    provider = await db.get(Provider, key, with_for_update=True)
                    assert provider and provider.enabled
                    denied = await asyncio.to_thread(
                        send, client, path, change(False, True), "PATCH"
                    )
                    assert denied.status_code == 409
                    assert denied.json()["code"] == "admin_resource_busy"

            asyncio.run(check_busy_provider())
            assert send(client, path, change(False, True), "PATCH").status_code == 204
            assert send(client, path, change(False, True), "PATCH").status_code == 204
            retry_path = f"/admin/jobs/{retry_ref}/retry"
            retry_body = {"attempts": 5, "reason": "recovery_review"}
            assert send(client, retry_path, retry_body).json()["code"] == "job_gated"
            asyncio.run(revoke_rights(True))
            assert (
                send(client, path, change(True, False), "PATCH").json()["code"]
                == "provider_gated"
            )
            asyncio.run(revoke_rights(False))
            assert send(client, path, change(True, False), "PATCH").status_code == 204
            assert (
                send(
                    client,
                    f"/admin/jobs/{permanent_ref}/retry",
                    {**retry_body, "attempts": 0},
                ).status_code
                == 409
            )
            assert (
                send(client, retry_path, {**retry_body, "attempts": 4}).status_code
                == 409
            )
            asyncio.run(set_cooldown())
            quota = {
                "minute": 2,
                "day": 3,
                "previous_minute": None,
                "previous_day": None,
                "reason": "quota_review",
            }
            assert (
                send(client, path + "/quota", {**quota, "day": 51}, "PATCH").json()[
                    "code"
                ]
                == "quota_exceeds_limit"
            )
            assert send(client, path + "/quota", quota, "PATCH").status_code == 204
            assert (
                send(client, path + "/quota", {**quota, "day": 5}, "PATCH").json()[
                    "code"
                ]
                == "quota_changed"
            )
            view = next(
                provider["budget"]
                for provider in client.get(ADMIN + "/data?limit=25").json()["providers"]
                if provider["key"] == key
            )
            assert (view["day_used"], view["day_limit"], view["day_override"]) == (
                2,
                3,
                3,
            )
            assert send(client, retry_path, retry_body).json() == {"queued": True}
            assert send(client, retry_path, retry_body).json() == {"queued": False}
            asyncio.run(relax_for_simulated_next_window())

            async def check() -> None:
                async with session(local) as db:
                    at = await database_time(db)
                    assert (
                        await reserve_request(
                            db, key, SYNTHETIC_LIMITS, at, backfill=False
                        )
                        is not None
                    )
                    matches = (
                        await db.scalars(
                            select(AuditEvent)
                            .where(
                                AuditEvent.actor_id == actor,
                                AuditEvent.target_id.in_(
                                    (retry_ref, provider_ref(key))
                                ),
                            )
                            .order_by(AuditEvent.created_at)
                        )
                    ).all()
                    assert [row.action for row in matches] == [
                        "suspend_provider",
                        "resume_provider",
                        "change_quota",
                        "retry_job",
                    ]
                    assert matches[2].change["day"] == 3
                    job = await db.get(Job, request.job_key)
                    assert job and job.state == "succeeded" and job.attempts == 1
                    job.state = "pending"
                    provider = await db.get(Provider, key)
                    assert provider
                    provider.enabled = False
                dbs = Database(local.database)
                try:
                    assert await claim(dbs, key, job_key=request.job_key) is None
                finally:
                    await dbs.close()

            asyncio.run(check())
    finally:
        asyncio.run(restore())


@pytest.mark.integration
def test_scheduled_cleanup_is_bounded_and_idempotent(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = settings.model_copy(update={"admin_fixtures": True})
    email = address()
    at = datetime.now(UTC)
    active, deleting, conversation = uuid4(), uuid4(), uuid4()
    expired, fresh, saved = uuid4(), uuid4(), uuid4()

    async def seed() -> None:
        async with session(local) as db:
            removed = Account(
                id=deleting, name="Fixture purge", email=address(), verified_at=at
            )
            db.add_all(
                [
                    Account(
                        id=active,
                        name="Fixture active",
                        email=address(),
                        verified_at=at,
                    ),
                    removed,
                ]
            )
            await db.flush()
            await queue_deletion(db, removed)
            db.add(
                Conversation(
                    id=conversation,
                    owner_id=active,
                    title="Synthetic retention",
                    created_at=at,
                    updated_at=at,
                )
            )
            await db.flush()
            for id_, scope, expires in (
                (expired, "chat", at - timedelta(hours=3)),
                (fresh, "chat", at + timedelta(hours=3)),
                (saved, "library", None),
            ):
                db.add(
                    Attachment(
                        id=id_,
                        owner_id=active,
                        conversation_id=conversation if scope == "chat" else None,
                        filename="Fixture.txt",
                        format="txt",
                        content=b"test",
                        size_bytes=4,
                        details={},
                        scope=scope,
                        expires_at=expires,
                        saved_at=at if scope == "library" else None,
                    )
                )

    async def worker() -> None:
        database = Database(local.database)
        try:
            # A partial failure after account purge is safe to resume.
            async def transient(*_: object) -> int:
                raise OSError("fixture-only")

            with monkeypatch.context() as patch:
                patch.setattr("finfetch.admin.cleanup.attachment_cleanup", transient)
                assert await run_cleanup(database, local) == "retry"
            async with database.sessions.begin() as db:
                assert await db.get(Account, deleting) is None
                assert await db.get(Attachment, expired) is not None
                job = await db.scalar(select(Job).where(Job.kind == CLEANUP_KIND))
                assert (
                    job
                    and job.state == "pending"
                    and job.failure_code == "cleanup_retry"
                )
                job.run_at = await database_time(db)
            assert await run_cleanup(database, local) == "succeeded"
            assert await run_cleanup(database, local) == "idle"
            async with database.sessions.begin() as db:
                assert await db.get(Attachment, expired) is None
                assert await db.get(Attachment, fresh) is not None
                assert await db.get(Attachment, saved) is not None
                assert await db.get(Account, active) is not None
                assert (
                    await db.scalar(
                        select(func.count())
                        .select_from(Job)
                        .where(Job.kind == CLEANUP_KIND)
                    )
                    == 1
                )
        finally:
            await database.close()

    asyncio.run(seed())
    try:
        with client_for(local) as client:
            payload = {"reason": "retention_cleanup"}
            assert client.post(ADMIN + "/cleanup", json=payload).status_code == 403
            verified_account(client, email)
            assert send(client, "/admin/cleanup", payload).status_code == 403
            actor = asyncio.run(ids_for(local, email))[email]
            assert asyncio.run(provision(local, actor, grant=True))
            assert login(client, email).status_code == 200
            assert send(client, "/admin/cleanup", payload).json() == {"queued": True}
            assert send(client, "/admin/cleanup", payload).json() == {"queued": False}
            asyncio.run(worker())
            assert send(client, "/admin/cleanup", payload).json() == {"queued": False}
    finally:

        async def restore() -> None:
            async with session(local) as db:
                await db.execute(delete(Job).where(Job.kind == CLEANUP_KIND))
                await db.execute(
                    delete(Account).where(Account.id.in_((active, deleting)))
                )

        asyncio.run(restore())
