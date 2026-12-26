"""Single default-off authorization boundary for local admin operations."""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.identity.service import (
    IdentityError,
    config,
    database,
    fixtures,
    protect,
    require_session,
)
from finfetch.market.maintenance import local
from finfetch.settings import Settings


def enabled(settings: Settings) -> bool:
    return settings.admin_fixtures and settings.auth_fixtures and local(settings)


def require_enabled(request: Request) -> None:
    if not enabled(config(request)):
        raise IdentityError(404, "admin_unavailable", "Administration is unavailable.")
    fixtures(request)


async def operator(request: Request) -> AsyncIterator[tuple[AsyncSession, UUID]]:
    require_enabled(request)
    write = request.method != "GET"
    if write:
        protect(request)
    try:
        async with database(request).sessions.begin() as db:
            if write:
                await db.execute(text("SET LOCAL lock_timeout = '2s'"))
            account, _ = await require_session(request, db, lock=True)
            if account.role != "ADMIN":
                raise IdentityError(
                    403, "admin_required", "Administrator access is required."
                )
            yield db, account.id
    except DBAPIError as exc:
        if write and getattr(exc.orig, "sqlstate", None) in ("55P03", "40P01"):
            raise IdentityError(
                409, "admin_resource_busy", "Resource is in use. Refresh and try again."
            ) from None
        raise


Operator = Annotated[tuple[AsyncSession, UUID], Depends(operator, scope="function")]
