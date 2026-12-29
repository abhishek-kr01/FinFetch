import asyncio
import os
import ssl
from datetime import datetime
from typing import Any
from uuid import UUID

import certifi
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from asyncpg import PostgresError  # type: ignore[import-untyped]
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import URL, Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from finfetch.settings import BACKEND_ROOT

CONNECT_TIMEOUT = 7
READINESS_ATTEMPT_TIMEOUT = 8
READINESS_RETRY_DELAY = 0.25


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "pk": "pk_%(table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class Job(Base):
    """Durable records for account cleanup and market ingestion."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="attempts"),
        CheckConstraint("manual_retries BETWEEN 0 AND 1", name="manual_retries"),
        CheckConstraint(
            "state IN ('pending', 'running', 'succeeded', 'failed')", name="state"
        ),
        Index("ix_jobs_state_run_at", "state", "run_at"),
        Index("ix_jobs_kind_state_lease", "kind", "state", "lease_until"),
        UniqueConstraint("admin_ref", name="uq_jobs_admin_ref"),
    )

    job_key: Mapped[str] = mapped_column(Text, primary_key=True)
    admin_ref: Mapped[UUID] = mapped_column(server_default=func.gen_random_uuid())
    kind: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    payload_version: Mapped[int] = mapped_column(server_default="1")
    state: Mapped[str] = mapped_column(String(16), server_default="pending")
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[UUID | None]
    failure_code: Mapped[str | None] = mapped_column(String(40))
    attempts: Mapped[int] = mapped_column(server_default="0")
    manual_retries: Mapped[int] = mapped_column(server_default="0")


def migration_heads(connection: Connection) -> set[str]:
    return set(MigrationContext.configure(connection).get_current_heads())


def database_connect_args(url: URL) -> dict[str, float | ssl.SSLContext]:
    args: dict[str, float | ssl.SSLContext] = {"timeout": CONNECT_TIMEOUT}
    if url.query.get("ssl") == "verify-full":
        args["ssl"] = ssl.create_default_context(
            cafile=os.environ.get("PGSSLROOTCERT") or certifi.where()
        )
    return args


class Database:
    def __init__(self, url: URL) -> None:
        self.engine = create_async_engine(
            url,
            hide_parameters=True,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=0,
            pool_timeout=2,
            connect_args=database_connect_args(url),
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.expected_heads = set(
            ScriptDirectory(str(BACKEND_ROOT / "migrations")).get_heads()
        )

    async def ready(self) -> bool:
        for attempt in range(2):
            try:
                async with (
                    asyncio.timeout(READINESS_ATTEMPT_TIMEOUT),
                    self.engine.connect() as connection,
                ):
                    return (
                        await connection.run_sync(migration_heads)
                        == self.expected_heads
                    )
            except (OSError, PostgresError, SQLAlchemyError):
                if attempt == 0:
                    await asyncio.sleep(READINESS_RETRY_DELAY)
        return False

    async def close(self) -> None:
        await self.engine.dispose()
