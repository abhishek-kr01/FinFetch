import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import ValidationError

from finfetch.api.routes import api, root_health
from finfetch.db import Database
from finfetch.http import RequestMetadata, register_errors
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
        try:
            yield
        finally:
            await app.state.database.close()

    app = FastAPI(title="FinFetch API", version="0.1.0", debug=False, lifespan=lifespan)
    register_errors(app)
    app.add_middleware(RequestMetadata)
    app.include_router(api)
    app.include_router(root_health, include_in_schema=False)
    return app
