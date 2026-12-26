import asyncio
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from finfetch.db import Database, Job
from finfetch.identity.models import (
    PURGE_KIND,
    Account,
    AccountToken,
    Identity,
    Session,
)
from finfetch.identity.purge import purge_accounts
from finfetch.identity.security import digest, now, token
from finfetch.identity.service import queue_deletion
from finfetch.market.models import SavedComparisonRecord, SavedScreenRecord
from finfetch.settings import Settings


@pytest.mark.integration
def test_purge_respects_tombstones_and_cleans_owned_records() -> None:
    if os.getenv("FINFETCH_APP_ENV") != "test" or not os.getenv(
        "FINFETCH_DATABASE_URL"
    ):
        pytest.skip("requires the isolated test PostgreSQL database")

    async def verify() -> None:
        db = Database(Settings.load().database)
        try:
            doomed, active, absent = uuid4(), uuid4(), uuid4()
            due = now() - timedelta(days=365)
            async with db.sessions.begin() as session:
                account = Account(
                    id=doomed, email=f"{doomed}@example.test", name="Fixture"
                )
                session.add_all(
                    [
                        account,
                        Account(
                            id=active, email=f"{active}@example.test", name="Fixture"
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Identity(
                            account_id=doomed,
                            provider="google-fixture",
                            subject=digest(token()),
                        ),
                        Session(
                            account_id=doomed,
                            digest=digest(token()),
                            created_at=due,
                            seen_at=due,
                            expires_at=now(),
                        ),
                        SavedScreenRecord(
                            owner_id=doomed,
                            title="Synthetic annual screen",
                            spec={"market": "US"},
                        ),
                        SavedComparisonRecord(
                            owner_id=doomed,
                            title="Synthetic comparison",
                            spec={"listings": []},
                        ),
                    ]
                )
                await session.flush()
                await queue_deletion(session, account)
                await session.flush()
                session.add(
                    AccountToken(
                        account_id=doomed,
                        purpose="verify",
                        digest=digest(token()),
                        expires_at=now(),
                    )
                )
                job = await session.get(Job, f"account-purge:{doomed}")
                assert job
                job.run_at = due
                session.add_all(
                    [
                        Job(
                            job_key=f"account-purge:{active}",
                            kind=PURGE_KIND,
                            payload={"account_id": str(active)},
                            run_at=due,
                        ),
                        Job(
                            job_key=f"account-purge:{absent}",
                            kind=PURGE_KIND,
                            payload={"account_id": str(absent)},
                            run_at=due,
                        ),
                        Job(
                            job_key=f"future:{doomed}",
                            kind=PURGE_KIND,
                            payload={},
                            run_at=now() + timedelta(days=1),
                        ),
                        Job(
                            job_key=f"other:{doomed}",
                            kind="other",
                            payload={},
                            run_at=due,
                        ),
                    ]
                )
            async with db.sessions.begin() as lock:
                await lock.get(Job, f"account-purge:{doomed}", with_for_update=True)
                result = await purge_accounts(db, 2)
                assert (result.purged, result.already_absent, result.invalid) == (
                    0,
                    1,
                    1,
                )
                assert await lock.get(Account, doomed) is not None
            result = await purge_accounts(db, 1)
            assert (result.purged, result.already_absent, result.invalid) == (1, 0, 0)
            async with db.sessions() as session:
                assert await session.get(Account, doomed) is None
                assert await session.get(Account, active) is not None
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(SavedScreenRecord)
                        .where(SavedScreenRecord.owner_id == doomed)
                    )
                    == 0
                )
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(SavedComparisonRecord)
                        .where(SavedComparisonRecord.owner_id == doomed)
                    )
                    == 0
                )
                for model in (Identity, Session, AccountToken):
                    found = await session.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.account_id == doomed)
                    )
                    assert found == 0
                assert await session.get(Job, f"account-purge:{doomed}") is None
                assert await session.get(Job, f"account-purge:{absent}") is None
                failed = await session.get(Job, f"account-purge:{active}")
                assert failed and failed.state == "failed" and failed.payload == {}
                for key in (f"future:{doomed}", f"other:{doomed}"):
                    untouched = await session.get(Job, key)
                    assert untouched and untouched.state == "pending"
        finally:
            await db.close()

    asyncio.run(verify())
