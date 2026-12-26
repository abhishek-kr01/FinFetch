import asyncio
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request, Response


def now() -> datetime:
    return datetime.now(UTC)


def token() -> str:
    return secrets.token_urlsafe(32)


def valid_token(value: str | None) -> str | None:
    return value if value and re.fullmatch(r"[A-Za-z0-9_-]{43}", value) else None


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_token(browser: str, session: str | None) -> str:
    return hmac.digest(browser.encode(), (session or "guest").encode(), "sha256").hex()


def secure(request: Request) -> bool:
    return bool(request.app.state.config.app_origin.startswith("https://"))


def cookie_name(request: Request, key: str) -> str:
    return ("__Host-" if secure(request) else "") + "finfetch_" + key


def read_cookie(request: Request, key: str) -> str | None:
    return valid_token(request.cookies.get(cookie_name(request, key)))


def set_cookie(
    request: Request, response: Response, key: str, value: str, age: int
) -> None:
    response.set_cookie(
        cookie_name(request, key),
        value,
        max_age=age,
        path="/",
        httponly=True,
        secure=secure(request),
        samesite="lax",
    )


def clear_session(request: Request, response: Response) -> None:
    set_cookie(request, response, "session", "", 0)


class Passwords:
    def __init__(self) -> None:
        self.hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
        self.dummy = self.hasher.hash(token())
        self.slots = asyncio.Semaphore(4)

    async def hash(self, value: str) -> str:
        async with self.slots:
            return await asyncio.to_thread(self.hasher.hash, value)

    async def verify(self, encoded: str | None, value: str) -> bool:
        async with self.slots:
            try:
                matched = await asyncio.to_thread(
                    self.hasher.verify, encoded or self.dummy, value
                )
            except (VerificationError, InvalidHashError):
                return False
        return encoded is not None and matched
