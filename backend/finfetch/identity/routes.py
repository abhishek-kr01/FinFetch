from datetime import timedelta
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from finfetch.api.contracts import Problem
from finfetch.identity.contracts import (
    BrowserContext,
    ChangePassword,
    CheckEmail,
    DeleteAccount,
    DeletionResult,
    EmailInput,
    FixtureMessage,
    Login,
    OAuthAuthorize,
    OAuthCallback,
    OAuthCancel,
    OAuthCode,
    OAuthResult,
    OAuthStart,
    OAuthState,
    Profile,
    ProfileUpdate,
    Purpose,
    Register,
    Reset,
    SessionInfo,
    VerificationResult,
    Verify,
)
from finfetch.identity.models import Account, AccountToken, Identity, Session
from finfetch.identity.security import (
    Passwords,
    clear_session,
    csrf_token,
    now,
    read_cookie,
    set_cookie,
    token,
)
from finfetch.identity.service import (
    IDLE,
    PROVIDER,
    IdentityError,
    browser_session,
    config,
    consume_link,
    database,
    fixture_peer,
    fixtures,
    invalid_link,
    issue_link,
    issue_session,
    profile,
    protect,
    queue_deletion,
    require_session,
    revoke_sessions,
    throttle,
)

router = APIRouter(
    tags=["accounts"],
    responses={
        status: {"model": Problem}
        for status in (400, 401, 403, 404, 409, 422, 429, 503)
    },
)


def passwords(request: Request) -> Passwords:
    return cast(Passwords, request.app.state.passwords)


def invalid_credentials() -> IdentityError:
    return IdentityError(401, "invalid_credentials", "Email or password didn't match.")


@router.get("/auth/context")
async def context(request: Request, response: Response) -> BrowserContext:
    if not config(request).auth_fixtures or not fixture_peer(request):
        return BrowserContext(fixtures=False, csrf="", account=None)
    browser = read_cookie(request, "browser")
    if browser is None:
        browser = token()
        set_cookie(request, response, "browser", browser, 30 * 86400)
    account = None
    session_scope = None
    async with database(request).sessions.begin() as db:
        pair = await browser_session(request, db)
        if pair:
            user, session = pair
            if session.seen_at < now() - timedelta(minutes=15):
                session.seen_at = now()
            account = await profile(db, user)
            session_scope = session.id
    return BrowserContext(
        fixtures=True,
        csrf=csrf_token(browser, read_cookie(request, "session")),
        account=account,
        session_scope=session_scope,
    )


@router.post("/auth/register", status_code=202, response_model=CheckEmail)
async def register(request: Request, body: Register) -> dict[str, str]:
    transport = fixtures(request)
    browser = protect(request)
    await throttle(request, "register", body.email, 3)
    encoded = await passwords(request).hash(body.password)
    delivery = None
    async with database(request).sessions.begin() as db:
        user = await db.scalar(
            insert(Account)
            .values(
                email=body.email,
                name=body.name,
                password_hash=encoded,
            )
            .on_conflict_do_nothing(index_elements=[Account.email])
            .returning(Account)
        )
        if user:
            delivery = await issue_link(db, user, "verify")
    if delivery:
        transport.deliver(browser, "verify", *delivery)
    return {"status": "check_email"}


@router.post("/auth/login")
async def login(request: Request, response: Response, body: Login) -> Profile:
    fixtures(request)
    protect(request)
    await throttle(request, "login", body.email)
    async with database(request).sessions.begin() as db:
        # Account locking prevents signing in with a hash replaced by a concurrent reset.
        user = await db.scalar(
            select(Account).where(Account.email == body.email).with_for_update()
        )
        encoded = user.password_hash if user and user.deleting_at is None else None
        if not await passwords(request).verify(encoded, body.password) or user is None:
            raise invalid_credentials()
        await issue_session(request, db, response, user)
        return await profile(db, user)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, response: Response) -> None:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        result = await browser_session(request, db, lock=True)
        if result:
            result[1].revoked_at = now()
    clear_session(request, response)


@router.post("/auth/logout-all", status_code=204)
async def logout_all(request: Request, response: Response) -> None:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        user, _ = await require_session(request, db, verified=False, lock=True)
        await revoke_sessions(db, user.id)
    clear_session(request, response)


async def request_link(
    request: Request, body: EmailInput, purpose: Purpose
) -> dict[str, str]:
    transport = fixtures(request)
    browser = protect(request)
    await throttle(request, purpose + "_send", body.email, 3)
    delivery = None
    async with database(request).sessions.begin() as db:
        user = await db.scalar(
            select(Account)
            .where(Account.email == body.email, Account.deleting_at.is_(None))
            .with_for_update()
        )
        if user and (
            user.verified_at is None
            if purpose == "verify"
            else user.verified_at is not None and user.password_hash is not None
        ):
            delivery = await issue_link(db, user, purpose)
    if delivery:
        transport.deliver(browser, purpose, *delivery)
    return {"status": "check_email"}


@router.post("/auth/resend-verification", status_code=202, response_model=CheckEmail)
async def resend(request: Request, body: EmailInput) -> dict[str, str]:
    return await request_link(request, body, "verify")


@router.post("/auth/forgot", status_code=202, response_model=CheckEmail)
async def forgot(request: Request, body: EmailInput) -> dict[str, str]:
    return await request_link(request, body, "reset")


@router.post("/auth/verify", response_model=VerificationResult)
async def verify(request: Request, response: Response, body: Verify) -> dict[str, bool]:
    fixtures(request)
    browser = protect(request)
    await throttle(request, "verify_consume", browser, 12)
    async with database(request).sessions.begin() as db:
        viewer = await browser_session(request, db)
        user = await consume_link(db, body.token, "verify")
        user.verified_at = now()
        same_account = viewer is not None and viewer[0].id == user.id
        await revoke_sessions(db, user.id)
        if same_account:
            await issue_session(request, db, response, user)
    return {"signed_in": same_account}


@router.post("/auth/reset", status_code=204)
async def reset(request: Request, response: Response, body: Reset) -> None:
    fixtures(request)
    browser = protect(request)
    await throttle(request, "reset_consume", browser, 10)
    async with database(request).sessions.begin() as db:
        viewer = await browser_session(request, db)
        user = await consume_link(db, body.token, "reset")
        if user.password_hash is None or user.verified_at is None:
            raise invalid_link()
        user.password_hash = await passwords(request).hash(body.password)
        await db.execute(
            delete(AccountToken).where(
                AccountToken.account_id == user.id, AccountToken.purpose == "reset"
            )
        )
        await revoke_sessions(db, user.id)
        if viewer and viewer[0].id == user.id:
            clear_session(request, response)


@router.post("/auth/fixture/message", response_model=FixtureMessage)
async def fixture_message(request: Request, purpose: Purpose) -> dict[str, str | None]:
    transport = fixtures(request)
    return {"link": transport.link(protect(request), purpose)}


@router.get("/me")
async def me(request: Request) -> Profile:
    fixtures(request)
    async with database(request).sessions.begin() as db:
        user, _ = await require_session(request, db)
        return await profile(db, user)


@router.patch("/me")
async def update_me(request: Request, body: ProfileUpdate) -> Profile:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        user, _ = await require_session(request, db, lock=True)
        user.name = body.name
        user.theme = body.theme
        user.email_alerts = body.email_alerts
        return await profile(db, user)


@router.post("/me/welcome", status_code=204)
async def dismiss_welcome(request: Request) -> None:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        user, _ = await require_session(request, db, lock=True)
        user.welcomed_at = now()


@router.post("/me/password", status_code=204)
async def change_password(
    request: Request, response: Response, body: ChangePassword
) -> None:
    fixtures(request)
    browser = protect(request)
    await throttle(request, "change_password", browser)
    async with database(request).sessions.begin() as db:
        user, _ = await require_session(request, db, lock=True)
        if not await passwords(request).verify(
            user.password_hash, body.current_password
        ):
            raise IdentityError(
                400, "wrong_password", "Your current password didn't match."
            )
        user.password_hash = await passwords(request).hash(body.password)
        await db.execute(
            delete(AccountToken).where(
                AccountToken.account_id == user.id, AccountToken.purpose == "reset"
            )
        )
        await revoke_sessions(db, user.id)
        await issue_session(request, db, response, user)


@router.get("/me/sessions")
async def sessions(request: Request) -> list[SessionInfo]:
    fixtures(request)
    at = now()
    async with database(request).sessions.begin() as db:
        user, current = await require_session(request, db)
        records = await db.scalars(
            select(Session)
            .where(
                Session.account_id == user.id,
                Session.revoked_at.is_(None),
                Session.expires_at > at,
                Session.seen_at > at - IDLE,
            )
            .order_by(Session.seen_at.desc())
        )
        return [
            SessionInfo(
                id=item.id,
                last_active=item.seen_at.isoformat(),
                current=item.id == current.id,
            )
            for item in records
        ]


@router.delete("/me/sessions/{session_id}", status_code=204)
async def revoke(request: Request, response: Response, session_id: UUID) -> None:
    fixtures(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        user, current = await require_session(request, db, lock=True)
        item = await db.scalar(
            select(Session).where(
                Session.account_id == user.id,
                Session.id == session_id,
                Session.revoked_at.is_(None),
            )
        )
        if item is None:
            raise IdentityError(404, "session_not_found", "Session not found.")
        item.revoked_at = now()
        if item.id == current.id:
            clear_session(request, response)


@router.delete("/me", status_code=202, response_model=DeletionResult)
async def delete_me(
    request: Request, response: Response, body: DeleteAccount
) -> dict[str, str]:
    fixtures(request)
    browser = protect(request)
    await throttle(request, "delete_account", browser)
    async with database(request).sessions.begin() as db:
        user, session = await require_session(request, db, lock=True)
        if user.password_hash is not None:
            valid = await passwords(request).verify(
                user.password_hash, body.password or ""
            )
        else:
            valid = (
                session.deletion_reauth_at is not None
                and session.deletion_reauth_at > now() - timedelta(minutes=5)
            )
        if not valid:
            raise IdentityError(
                403,
                "reauth_required",
                "Confirm your identity before deleting the account.",
            )
        await queue_deletion(db, user)
    clear_session(request, response)
    return {"status": "cleanup_pending"}


@router.post("/auth/google/start", response_model=OAuthState)
async def oauth_start(request: Request, body: OAuthStart) -> dict[str, str]:
    transport = fixtures(request)
    browser = protect(request)
    await throttle(request, "google_start", browser, 12)
    session_id = None
    if body.intent != "sign-in":
        async with database(request).sessions.begin() as db:
            user, session = await require_session(request, db)
            if body.intent == "link" and not await passwords(request).verify(
                user.password_hash, body.password or ""
            ):
                raise IdentityError(
                    403,
                    "reauth_required",
                    "Enter your current password to link Google.",
                )
            session_id = session.id
    return {"state": transport.start(browser, body.intent, session_id)}


@router.post("/auth/google/fixture/authorize", response_model=OAuthCode)
async def oauth_authorize(request: Request, body: OAuthAuthorize) -> dict[str, str]:
    grant = fixtures(request).authorize(protect(request), body.state, body.email)
    if grant is None:
        raise invalid_oauth()
    return {"code": grant}


@router.post("/auth/google/fixture/cancel", status_code=204)
async def oauth_cancel(request: Request, body: OAuthCancel) -> None:
    fixtures(request).cancel(protect(request), body.state)


def invalid_oauth() -> IdentityError:
    return IdentityError(
        400, "oauth_invalid", "Google sign-in was interrupted or expired. Try again."
    )


@router.post("/auth/google/callback", response_model=OAuthResult)
async def oauth_callback(
    request: Request, response: Response, body: OAuthCallback
) -> dict[str, str]:
    result = fixtures(request).consume(protect(request), body.state, body.code)
    if result is None:
        raise invalid_oauth()
    flow, claims = result
    async with database(request).sessions.begin() as db:
        identity = await db.scalar(
            select(Identity).where(
                Identity.provider == PROVIDER, Identity.subject == claims.subject
            )
        )
        if flow.intent != "sign-in":
            user, session = await require_session(request, db, lock=True)
            if session.id != flow.session_id:
                raise invalid_oauth()
            if flow.intent == "delete":
                if identity is None or identity.account_id != user.id:
                    raise IdentityError(
                        403,
                        "reauth_required",
                        "Use the Google test account linked to FinFetch.",
                    )
                session.deletion_reauth_at = now()
                return {"status": "delete_confirm"}
            if user.email != claims.email or (
                identity and identity.account_id != user.id
            ):
                raise IdentityError(
                    409,
                    "oauth_collision",
                    "Choose the Google test email matching this account.",
                )
            if identity is None:
                linked = await db.scalar(
                    insert(Identity)
                    .values(
                        account_id=user.id, provider=PROVIDER, subject=claims.subject
                    )
                    .on_conflict_do_nothing()
                    .returning(Identity.id)
                )
                if linked is None:
                    raise IdentityError(
                        409,
                        "oauth_collision",
                        "This sign-in method could not be linked.",
                    )
            return {"status": "linked"}

        candidate: Account | None
        if identity:
            candidate = await db.scalar(
                select(Account)
                .where(Account.id == identity.account_id, Account.deleting_at.is_(None))
                .with_for_update()
            )
        else:
            candidate = await db.scalar(
                insert(Account)
                .values(
                    email=claims.email,
                    name=claims.email.split("@", 1)[0],
                    verified_at=now(),
                )
                .on_conflict_do_nothing(index_elements=[Account.email])
                .returning(Account)
            )
            if candidate is None:
                raise IdentityError(
                    409,
                    "oauth_collision",
                    "Sign in with your existing method, then link Google in Settings.",
                )
            db.add(
                Identity(
                    account_id=candidate.id, provider=PROVIDER, subject=claims.subject
                )
            )
        if candidate is None:
            raise invalid_oauth()
        await issue_session(request, db, response, candidate)
    return {"status": "signed_in"}
