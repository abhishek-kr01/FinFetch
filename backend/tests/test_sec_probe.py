import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import ValidationError

from finfetch.market.provider_http import ProviderError, read_json, retry_after_delay
from finfetch.market.sec_probe import SEC_ORIGIN, SecEdgarProbe, SecProbeSettings, main


def test_probe_validates_expected_issuer_and_counts_only() -> None:
    paths = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "data.sec.gov"
        paths.append(request.url.path)
        payload: dict[str, object]
        if request.url.path.startswith("/submissions/"):
            payload = {
                "cik": "0001045810",
                "filings": {
                    "recent": {
                        "accessionNumber": ["0001045810-26-000021"],
                        "filingDate": ["2026-02-25"],
                    }
                },
            }
        else:
            payload = {
                "cik": 1045810,
                "taxonomy": "us-gaap",
                "tag": "Assets",
                "units": {
                    "USD": [
                        {
                            "end": "2026-01-25",
                            "val": 123,
                            "accn": "0001045810-26-000021",
                        },
                    ]
                },
            }
        return httpx.Response(200, json=payload)

    async def verify() -> None:
        async with httpx.AsyncClient(
            base_url=SEC_ORIGIN, transport=httpx.MockTransport(respond)
        ) as client:
            assert await SecEdgarProbe(client).audit(1045810) == (1, 1)

    asyncio.run(verify())
    assert paths == [
        "/submissions/CIK0001045810.json",
        "/api/xbrl/companyconcept/CIK0001045810/us-gaap/Assets.json",
    ]


@pytest.mark.parametrize(
    "status,content_type,headers,expected,retryable",
    [
        (403, "text/html", {}, "provider_access_denied", False),
        (429, "text/html", {"Retry-After": "35"}, "provider_throttled", True),
        (503, "text/html", {}, "provider_unavailable", True),
        (
            302,
            "text/html",
            {"Location": "https://example.test"},
            "unexpected_http_status",
            False,
        ),
        (200, "text/html", {}, "invalid_response", False),
    ],
)
def test_http_failures_are_redacted_and_redirects_unfollowed(
    status: int,
    content_type: str,
    headers: dict[str, str],
    expected: str,
    retryable: bool,
) -> None:
    attempts = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.url.host == "data.sec.gov"
        return httpx.Response(
            status,
            headers={"Content-Type": content_type, **headers},
            text="untrusted provider reply",
        )

    async def verify() -> None:
        async with httpx.AsyncClient(
            base_url=SEC_ORIGIN,
            transport=httpx.MockTransport(respond),
            follow_redirects=True,
        ) as client:
            with pytest.raises(ProviderError) as error:
                await read_json(client, "/probe")
            assert str(error.value) == expected
            assert error.value.retryable is retryable
            if status == 429:
                assert error.value.retry_after == timedelta(seconds=35)

    asyncio.run(verify())
    assert attempts == 1


def test_retry_after_date_and_bad_value() -> None:
    now = datetime(2026, 12, 12, 20, 12, 0, tzinfo=UTC)
    assert retry_after_delay("Sat, 12 Dec 2026 20:13:00 GMT", now) == timedelta(
        minutes=1
    )
    assert retry_after_delay("", now) is None
    with pytest.raises(ProviderError, match="retry_after_outside_limit"):
        retry_after_delay("99999999999999999999999999", now)


def test_probe_requires_explicit_authorization_and_valid_contact(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit, match="2"):
        main([])
    monkeypatch.setenv("FINFETCH_SEC_CONTACT_EMAIL", "")
    assert main(["--live"]) == 1
    monkeypatch.setenv("FINFETCH_SEC_CONTACT_EMAIL", "ops@example.test")
    with pytest.raises(ValidationError) as error:
        SecProbeSettings()
    assert "ops@example.test" not in str(error.value)
    assert main(["--live"]) == 1
    assert "ops@example.test" not in capsys.readouterr().out
