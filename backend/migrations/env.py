import asyncio
from logging import getLogger

from alembic import context
from pydantic import ValidationError
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from finfetch.admin import models as _admin_models  # noqa: F401
from finfetch.ai import models as _ai_models  # noqa: F401
from finfetch.db import Base, database_connect_args
from finfetch.identity import models as _identity_models  # noqa: F401
from finfetch.library import models as _library_models  # noqa: F401
from finfetch.market import financial_tables as _financial_tables  # noqa: F401
from finfetch.market import models as _market_models  # noqa: F401
from finfetch.settings import Settings


def migrate(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online(settings: Settings) -> None:
    url = settings.database
    engine = create_async_engine(
        url,
        poolclass=pool.NullPool,
        hide_parameters=True,
        connect_args=database_connect_args(url),
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


try:
    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True
        )
        with context.begin_transaction():
            context.run_migrations()
    else:
        asyncio.run(run_online(Settings.load()))
except ValidationError:
    raise RuntimeError("Invalid FinFetch V2 database configuration.") from None
except Exception as exc:
    getLogger("finfetch").error(
        "event=migration_failed error_type=%s", type(exc).__name__
    )
    raise RuntimeError(
        "FinFetch V2 migration failed. Check the configured database and migration state."
    ) from None
