"""Provision an administrator out of band on an isolated development database."""

import argparse
import asyncio
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError

from finfetch.admin.access import enabled
from finfetch.admin.accounts import grant_local_role
from finfetch.db import Database
from finfetch.identity.service import IdentityError
from finfetch.settings import Settings


async def provision(settings: Settings, target: UUID, *, grant: bool) -> bool:
    if not enabled(settings):
        raise IdentityError(
            404, "admin_unavailable", "Local administration is disabled."
        )
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise IdentityError(
                503, "not_ready", "Apply migrations to the isolated database first."
            )
        async with database.sessions.begin() as db:
            return await grant_local_role(db, target, uuid4().hex, grant=grant)
    finally:
        await database.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("grant", "revoke"))
    parser.add_argument("account_id", type=UUID)
    args = parser.parse_args()
    try:
        changed = asyncio.run(
            provision(Settings.load(), args.account_id, grant=args.action == "grant")
        )
    except (IdentityError, SQLAlchemyError, OSError, ValueError):
        raise SystemExit(
            "Role update failed. Verify local admin settings, schema and account status."
        ) from None
    print("Role updated. Sign in again." if changed else "Role already set.")


if __name__ == "__main__":
    main()
