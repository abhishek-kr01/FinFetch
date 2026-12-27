import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse

from finfetch.admin.routes import router as admin
from finfetch.ai.routes import router as ai
from finfetch.api.calculator_routes import register_calculators
from finfetch.api.routes import api, root_health
from finfetch.db import Database
from finfetch.http import RequestMetadata, problem, register_errors
from finfetch.identity.fixtures import Fixtures
from finfetch.identity.google import GoogleOAuth
from finfetch.identity.mail import ResendMail
from finfetch.identity.routes import router as identity
from finfetch.identity.security import Passwords
from finfetch.identity.service import IdentityError
from finfetch.library.routes import router as library
from finfetch.market.alert_routes import router as alerts
from finfetch.market.disclosure_routes import router as disclosures
from finfetch.market.news_routes import router as news
from finfetch.market.research_routes import router as research
from finfetch.market.watchlist_routes import router as watchlist
from finfetch.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        try:
            settings = Settings.load()
        except ValidationError as exc:
            fields = ", ".join(
                sorted({str(error["loc"][0]) for error in exc.errors() if error["loc"]})
            )
            raise RuntimeError(
                f"Invalid FinFetch V2 configuration ({fields or 'app settings'})."
            ) from None
    config = settings

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(format="%(levelname)s %(name)s %(message)s")
        logging.getLogger("finfetch").setLevel(config.log_level)
        app.state.database = Database(config.database)
        app.state.config = config
        app.state.account_fixtures = Fixtures() if config.auth_fixtures else None
        mailer = None
        if config.auth_email_enabled:
            assert config.resend_api_key and config.email_from
            mailer = ResendMail(
                config.app_origin,
                config.email_from,
                config.resend_api_key.get_secret_value(),
                config.auth_email_daily_limit,
            )
        app.state.account_mailer = mailer
        google = None
        if config.google_oauth_enabled:
            assert config.google_client_secret
            google = GoogleOAuth(
                config.google_client_id,
                config.google_client_secret.get_secret_value(),
                config.google_redirect_uri,
            )
        app.state.google_oauth = google
        app.state.passwords = (
            Passwords() if config.auth_fixtures or mailer or google else None
        )
        app.state.rate_key = (
            config.auth_rate_key.get_secret_value().encode()
            if (mailer or google) and config.auth_rate_key
            else secrets.token_bytes(32)
        )
        try:
            yield
        finally:
            if mailer:
                await mailer.close()
            if google:
                await google.close()
            await app.state.database.close()

    app = FastAPI(title="FinFetch API", version="0.1.0", debug=False, lifespan=lifespan)
    register_errors(app)

    @app.exception_handler(IdentityError)
    async def identity_error(request: Request, exc: IdentityError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry)} if exc.retry is not None else None
        return problem(
            exc.status, request.state.request_id, exc.code, exc.message, headers=headers
        )

    app.add_middleware(RequestMetadata)
    app.include_router(api)
    app.include_router(identity, prefix="/api/v1")
    app.include_router(research, prefix="/api/v1")
    app.include_router(watchlist, prefix="/api/v1")
    app.include_router(news, prefix="/api/v1")
    app.include_router(disclosures, prefix="/api/v1")
    app.include_router(alerts, prefix="/api/v1")
    app.include_router(ai, prefix="/api/v1")
    app.include_router(library, prefix="/api/v1")
    app.include_router(admin, prefix="/api/v1", include_in_schema=False)
    register_calculators(app)
    app.include_router(root_health, include_in_schema=False)
    return app
