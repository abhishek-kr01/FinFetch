from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.admin.models import AuditEvent
from finfetch.identity.models import Account, Session
from finfetch.identity.security import now
from finfetch.identity.service import IDLE, IdentityError, revoke_sessions


class AccountRow(BaseModel):
    id: UUID
    name: str
    email: str
    role: Literal["USER", "ADMIN"]
    status: Literal["verified", "unverified", "pending_deletion"]


class AccountsPage(BaseModel):
    items: list[AccountRow]
    total: int


class AccountDetail(AccountRow):
    active_sessions: int
    last_sign_in: datetime | None
    can_revoke: bool


def record(
    db: AsyncSession,
    actor: UUID | None,
    action: str,
    kind: str,
    target: UUID,
    reason: str,
    request_id: str,
    change: dict[str, int | bool | None] | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_id=actor,
            action=action,
            target_kind=kind,
            target_id=target,
            reason=reason,
            change=change or {},
            request_id=request_id,
            created_at=now(),
        )
    )


def masked(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}" if name and domain else "Unavailable"


def row(account: Account) -> AccountRow:
    return AccountRow(
        id=account.id,
        name=account.name,
        email=masked(account.email),
        role="ADMIN" if account.role == "ADMIN" else "USER",
        status="pending_deletion"
        if account.deleting_at
        else "verified"
        if account.verified_at
        else "unverified",
    )


async def list_accounts(
    db: AsyncSession, query: str, offset: int, limit: int
) -> AccountsPage:
    # Match only the displayed masked address. Full private addresses cannot be probed.
    shown_email = func.concat(
        func.left(func.split_part(Account.email, "@", 1), 1),
        "***@",
        func.split_part(Account.email, "@", 2),
    )
    statement = select(Account).where(
        or_(
            Account.name.icontains(query, autoescape=True),
            shown_email.icontains(query, autoescape=True),
        )
    )
    total = await db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    accounts = await db.scalars(
        statement.order_by(func.lower(Account.name), Account.id)
        .offset(offset)
        .limit(limit)
    )
    return AccountsPage(items=[row(account) for account in accounts], total=total)


def active_sessions(account: UUID, at: datetime) -> Select[int]:
    return select(func.count(Session.id)).where(
        Session.account_id == account,
        Session.revoked_at.is_(None),
        Session.expires_at > at,
        Session.seen_at > at - IDLE,
    )


async def details(db: AsyncSession, id_: UUID) -> AccountDetail:
    account = await db.get(Account, id_)
    if account is None:
        raise IdentityError(404, "account_not_found", "Account unavailable.")
    count = await db.scalar(active_sessions(id_, now())) or 0
    last = await db.scalar(
        select(func.max(Session.created_at)).where(Session.account_id == id_)
    )
    return AccountDetail(
        **row(account).model_dump(),
        active_sessions=count,
        last_sign_in=last,
        can_revoke=account.role == "USER" and account.deleting_at is None and count > 0,
    )


async def revoke(
    db: AsyncSession, actor: UUID, target: UUID, reason: str, request_id: str
) -> int:
    # Only ordinary accounts can be locked as targets, avoiding admin-to-admin lock cycles.
    account = await db.scalar(
        select(Account)
        .where(
            Account.id == target, Account.role == "USER", Account.deleting_at.is_(None)
        )
        .with_for_update()
    )
    if account is None:
        raise IdentityError(
            409,
            "account_ineligible",
            "This account is ineligible for session revocation.",
        )
    count = await db.scalar(active_sessions(target, now())) or 0
    if count:
        await revoke_sessions(db, target)
        record(db, actor, "revoke_sessions", "account", target, reason, request_id)
    return count


async def grant_local_role(
    db: AsyncSession, target: UUID, request_id: str, *, grant: bool
) -> bool:
    account = await db.get(Account, target, with_for_update=True)
    if (
        account is None
        or account.verified_at is None
        or account.deleting_at is not None
    ):
        raise IdentityError(
            409, "account_ineligible", "Choose a verified active local account."
        )
    role = "ADMIN" if grant else "USER"
    if account.role == role:
        return False
    account.role = role
    await revoke_sessions(db, target)
    record(
        db,
        None,
        "grant_admin" if grant else "revoke_admin",
        "account",
        target,
        "local_operator",
        request_id,
    )
    return True
