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
from finfetch.admin.models import AuditEvent, FeedbackEntry
from finfetch.admin.provision import provision
from finfetch.db import Database, Job
from finfetch.identity.models import PURGE_KIND, Account
from finfetch.identity.service import IdentityError
from finfetch.main import create_app
from finfetch.market.contracts import CatalogScope, Operation
from finfetch.market.fixtures import SyntheticCatalog, dataset_id
from finfetch.market.models import Dataset, DatasetRight, Provider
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
            assert jobs["items"][0] == {
                "kind": PURGE_KIND,
                "state": "running",
                "attempts": 2,
                "next_at": None,
                "lease_expired": True,
                "reason": "Other recorded failure",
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
