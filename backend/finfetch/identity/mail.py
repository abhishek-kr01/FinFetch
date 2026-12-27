"""Bounded post-commit delivery for account verification and recovery."""

import asyncio
import logging
from datetime import timedelta

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from finfetch.db import Database
from finfetch.identity.contracts import Purpose
from finfetch.identity.models import AccountRate
from finfetch.identity.security import digest, now

logger = logging.getLogger(__name__)


class ResendMail:
    def __init__(
        self, origin: str, sender: str, api_key: str, daily_limit: int
    ) -> None:
        self.origin = origin.rstrip("/")
        self.sender = sender
        self.daily_limit = daily_limit
        self.client = httpx.AsyncClient(
            base_url="https://api.resend.com",
            headers={"Authorization": f"Bearer {api_key}"},
            follow_redirects=False,
            timeout=4.0,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def deliver(
        self, database: Database, recipient: str, purpose: Purpose, raw: str
    ) -> None:
        # Reserve one shared, durable send attempt before contacting Resend.
        at = now()
        expires = (at + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        statement = insert(AccountRate).values(
            key=digest(f"account-email:{at.date()}"), attempts=1, expires_at=expires
        )
        try:
            async with database.sessions.begin() as db:
                allowed = await db.scalar(
                    statement.on_conflict_do_update(
                        index_elements=[AccountRate.key],
                        set_={"attempts": AccountRate.attempts + 1},
                        where=AccountRate.attempts < self.daily_limit,
                    ).returning(AccountRate.attempts)
                )
        except SQLAlchemyError:
            logger.warning("event=account_email_unavailable reason=budget_storage")
            return
        if allowed is None:
            logger.info("event=account_email_unavailable reason=daily_limit")
            return

        subject = (
            "Verify your FinFetch email"
            if purpose == "verify"
            else "Reset your FinFetch password"
        )
        link = f"{self.origin}/account/{purpose}#token={raw}"
        try:
            async with (
                asyncio.timeout(5),
                self.client.stream(
                    "POST",
                    "/emails",
                    headers={"Idempotency-Key": f"account-{purpose}-{digest(raw)}"},
                    json={
                        "from": self.sender,
                        "to": [recipient],
                        "subject": subject,
                        "text": f"{subject}\n\n{link}\n\nIf you did not request this, ignore this email.",
                    },
                ) as response,
            ):
                status = response.status_code
        except (httpx.RequestError, TimeoutError):
            logger.warning("event=account_email_unavailable reason=transport")
            return
        if not 200 <= status < 300:
            logger.warning("event=account_email_unavailable status=%d", status)
