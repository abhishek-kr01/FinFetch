import hmac
from datetime import datetime, timedelta
from ipaddress import IPv6Address, ip_address
from typing import cast
from uuid import UUID

from fastapi import Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.db import Database, Job
from finfetch.identity.contracts import Profile, Purpose, Theme
from finfetch.identity.fixtures import Fixtures
from finfetch.identity.models import (
    PURGE_KIND,
    Account,
    AccountRate,
    AccountToken,
    Identity,
    Session,
)
from finfetch.identity.security import (
    csrf_token,
    digest,
    now,
    read_cookie,
    set_cookie,
    token,
)
from finfetch.settings import Settings

PROVIDER = "google-fixture"
GOOGLE_PROVIDER = "google"
MAX_AGE = timedelta(days=30)
IDLE = timedelta(days=7)


class IdentityError(Exception):
    def __init__(
        self, status: int, code: str, message: str, retry: int | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.retry = retry


def config(request: Request) -> Settings:
    return cast(Settings, request.app.state.config)


def database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def fixtures(request: Request) -> Fixtures:
    fixture = cast(Fixtures | None, request.app.state.account_fixtures)
    if fixture is None or not fixture_peer(request):
        raise IdentityError(
            503, "accounts_unavailable", "Account services are unavailable."
        )
    return fixture


def account_services_enabled(request: Request) -> bool:
    if config(request).auth_fixtures:
        return fixture_peer(request)
    return (
        request.app.state.account_mailer is not None
        or request.app.state.google_oauth is not None
    )


def require_account_services(
    request: Request, email: str | None = None, *, email_auth: bool = False
) -> None:
    if not account_services_enabled(request) or (
        email_auth
        and not config(request).auth_fixtures
        and not config(request).auth_email_enabled
    ):
        raise IdentityError(
            503, "accounts_unavailable", "Account services are unavailable."
        )
    if email is None:
        return
    settings = config(request)
    if (settings.auth_fixtures and not email.endswith("@example.test")) or (
        settings.auth_email_enabled
        and settings.auth_email_test_recipient
        and email != settings.auth_email_test_recipient
    ):
        raise IdentityError(422, "validation_error", "Use the configured test email.")


def fixture_peer(request: Request) -> bool:
    if request.client is None:
        return False
    try:
        address = ip_address(request.client.host)
    except ValueError:
        return False
    if isinstance(address, IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_loopback


def protect(request: Request) -> str:
    browser = read_cookie(request, "browser")
    supplied = request.headers.get("x-finfetch-csrf", "")
    if (
        request.headers.get("origin") != config(request).app_origin.rstrip("/")
        or not browser
        or len(supplied) != 64
        or not supplied.isascii()
        or not hmac.compare_digest(
            supplied, csrf_token(browser, read_cookie(request, "session"))
        )
    ):
        raise IdentityError(
            403, "request_not_allowed", "Refresh the page and try again."
        )
    return browser


async def throttle(
    request: Request, action: str, identity: str, maximum: int = 6
) -> None:
    key = cast(bytes, request.app.state.rate_key)
    at = now()
    # Use the peer derived by the ASGI server. The app never parses forwarding headers.
    peer = request.client.host if request.client else "unknown"
    allowed = True
    async with database(request).sessions.begin() as db:
        await db.execute(delete(AccountRate).where(AccountRate.expires_at <= at))
        for scope, value, limit in (
            ("peer", peer, 36),
            ("identity", identity, maximum),
        ):
            rate_key = hmac.digest(
                key, f"{action}:{scope}:{value}".encode(), "sha256"
            ).hex()
            statement = insert(AccountRate).values(
                key=rate_key, attempts=1, expires_at=at + timedelta(minutes=5)
            )
            result = await db.execute(
                statement.on_conflict_do_update(
                    index_elements=[AccountRate.key],
                    set_={"attempts": AccountRate.attempts + 1},
                    where=AccountRate.attempts < limit,
                ).returning(AccountRate.attempts)
            )
            if result.scalar_one_or_none() is None:
                allowed = False
                break
    if not allowed:
        raise IdentityError(
            429, "rate_limited", "Too many attempts. Try again later.", 300
        )


async def browser_session(
    request: Request, db: AsyncSession, *, lock: bool = False
) -> tuple[Account, Session] | None:
    raw = read_cookie(request, "session")
    if raw is None:
        return None
    at = now()
    query = (
        select(Account, Session)
        .join(Session, Session.account_id == Account.id)
        .where(
            Session.digest == digest(raw),
            Session.revoked_at.is_(None),
            Session.expires_at > at,
            Session.seen_at > at - IDLE,
            Account.deleting_at.is_(None),
        )
    )
    if lock:
        # Serialize session mutations and account lifecycle checks.
        query = query.with_for_update(of=Account)
    row = (await db.execute(query)).one_or_none()
    if row is None:
        return None
    account, session = row
    if lock:
        await db.refresh(session)
        at = now()
        if (
            session.revoked_at is not None
            or account.deleting_at is not None
            or session.expires_at <= at
            or session.seen_at <= at - IDLE
        ):
            return None
    return account, session


async def require_session(
    request: Request, db: AsyncSession, *, verified: bool = True, lock: bool = False
) -> tuple[Account, Session]:
    result = await browser_session(request, db, lock=lock)
    if result is None:
        raise IdentityError(401, "sign_in_required", "Sign in to continue.")
    if verified and result[0].verified_at is None:
        raise IdentityError(403, "verify_required", "Verify your email to continue.")
    if result[1].seen_at < now() - timedelta(minutes=15):
        result[1].seen_at = now()
    return result


async def profile(db: AsyncSession, account: Account) -> Profile:
    linked = await db.scalar(
        select(Identity.id).where(
            Identity.account_id == account.id,
            Identity.provider.in_((PROVIDER, GOOGLE_PROVIDER)),
        )
    )
    return Profile(
        name=account.name,
        email=account.email,
        verified=account.verified_at is not None,
        has_password=account.password_hash is not None,
        google_linked=linked is not None,
        welcome_pending=account.verified_at is not None and account.welcomed_at is None,
        theme=cast(Theme, account.theme),
        email_alerts=account.email_alerts,
    )


async def issue_session(
    request: Request, db: AsyncSession, response: Response, account: Account
) -> None:
    previous = read_cookie(request, "session")
    if previous:
        await db.execute(
            update(Session)
            .where(Session.digest == digest(previous), Session.revoked_at.is_(None))
            .values(revoked_at=now())
        )
    raw = token()
    at = now()
    db.add(
        Session(
            account_id=account.id,
            digest=digest(raw),
            created_at=at,
            seen_at=at,
            expires_at=at + MAX_AGE,
        )
    )
    set_cookie(request, response, "session", raw, int(MAX_AGE.total_seconds()))


async def revoke_sessions(db: AsyncSession, account_id: UUID) -> None:
    await db.execute(
        update(Session)
        .where(Session.account_id == account_id, Session.revoked_at.is_(None))
        .values(revoked_at=now())
    )


async def issue_link(
    db: AsyncSession,
    account: Account,
    purpose: Purpose,
) -> tuple[str, datetime]:
    expiry = now() + (
        timedelta(hours=24) if purpose == "verify" else timedelta(minutes=30)
    )
    await db.execute(
        delete(AccountToken).where(
            AccountToken.account_id == account.id,
            AccountToken.purpose == purpose,
        )
    )
    raw = token()
    db.add(
        AccountToken(
            account_id=account.id,
            purpose=purpose,
            digest=digest(raw),
            expires_at=expiry,
        )
    )
    return raw, expiry


async def consume_link(db: AsyncSession, raw: str, purpose: Purpose) -> Account:
    filters = (
        AccountToken.digest == digest(raw),
        AccountToken.purpose == purpose,
        AccountToken.expires_at > now(),
    )
    account_id = await db.scalar(select(AccountToken.account_id).where(*filters))
    account = await db.scalar(
        select(Account).where(Account.id == account_id).with_for_update()
    )
    if (
        account is None
        or account.deleting_at is not None
        or (purpose == "verify" and account.verified_at)
    ):
        raise invalid_link()
    consumed = await db.scalar(
        delete(AccountToken)
        .where(*filters, AccountToken.expires_at > now())
        .returning(AccountToken.id)
    )
    if consumed is None:
        raise invalid_link()
    return account


def invalid_link() -> IdentityError:
    return IdentityError(
        400, "invalid_link", "This link is invalid, expired, or already used."
    )


async def queue_deletion(db: AsyncSession, account: Account) -> None:
    account.deleting_at = now()
    await revoke_sessions(db, account.id)
    await db.execute(delete(AccountToken).where(AccountToken.account_id == account.id))
    db.add(
        Job(
            job_key=f"account-purge:{account.id}",
            kind=PURGE_KIND,
            payload={"account_id": str(account.id)},
        )
    )
