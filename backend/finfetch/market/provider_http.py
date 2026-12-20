import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

import httpx

REQUEST_TIMEOUT = 10
MAX_JSON_BYTES = 2_000_000


class ProviderError(Exception):
    def __init__(
        self,
        code: str,
        *,
        retryable: bool = False,
        retry_after: timedelta | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after


def retry_after_delay(value: str, now: datetime) -> timedelta | None:
    value = value.strip()
    if value.isascii() and value.isdecimal():
        seconds = int(value) if len(value) <= 10 else 604_801
        delay = timedelta(seconds=seconds)
    else:
        try:
            retry_at = parsedate_to_datetime(value)
            delay = retry_at.replace(tzinfo=retry_at.tzinfo or UTC) - now
        except (TypeError, ValueError, OverflowError):
            return None
    if delay > timedelta(days=7):
        raise ProviderError("retry_after_outside_limit")
    return max(delay, timedelta(seconds=1))


async def read_json(client: httpx.AsyncClient, path: str) -> bytes:
    return await read_payload(client, path, ("application/json",), MAX_JSON_BYTES)


async def read_payload(
    client: httpx.AsyncClient, path: str, content_types: tuple[str, ...], max_bytes: int
) -> bytes:
    # Callers own the client, host and fixed endpoint paths. Never follow redirects.
    if not path.startswith("/") or path.startswith("//"):
        raise ProviderError("unapproved_endpoint")
    try:
        async with (
            asyncio.timeout(REQUEST_TIMEOUT),
            client.stream("GET", path, follow_redirects=False) as response,
        ):
            status = response.status_code
            if status != 200:
                if status in (429, 503):
                    wait = retry_after_delay(
                        response.headers.get("Retry-After", ""), datetime.now(UTC)
                    )
                    raise ProviderError(
                        "provider_throttled"
                        if status == 429
                        else "provider_unavailable",
                        retryable=True,
                        retry_after=wait,
                    )
                if status in (408, 500, 502, 504):
                    raise ProviderError("provider_unavailable", retryable=True)
                if status in (401, 403):
                    raise ProviderError("provider_access_denied")
                raise ProviderError("unexpected_http_status")
            if (
                response.headers.get("Content-Type", "")
                .split(";", 1)[0]
                .strip()
                .lower()
                not in content_types
            ):
                raise ProviderError("invalid_response")
            payload = bytearray()
            async for chunk in response.aiter_bytes():
                if len(payload) + len(chunk) > max_bytes:
                    raise ProviderError("response_too_large")
                payload.extend(chunk)
            return bytes(payload)
    except (TimeoutError, httpx.TimeoutException):
        raise ProviderError("provider_timeout", retryable=True) from None
    except httpx.TransportError:
        raise ProviderError("provider_connection", retryable=True) from None
    except httpx.DecodingError:
        raise ProviderError("invalid_response") from None
