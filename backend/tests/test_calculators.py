from decimal import ROUND_HALF_EVEN, Decimal

import pytest
from fastapi.testclient import TestClient
from test_foundation import local_settings

from finfetch.main import create_app


@pytest.mark.parametrize(
    ("kind", "inputs", "expected", "breakdown"),
    [
        (
            "compound",
            {
                "principal": "1000",
                "rate_percent": "5",
                "years": 2,
                "frequency": "annual",
            },
            "1102.50",
            ["1000.00", "102.50"],
        ),
        (
            "compound",
            {
                "principal": "10000",
                "rate_percent": "8",
                "years": 5,
                "frequency": "monthly",
            },
            "14898.46",
            ["10000.00", "4898.46"],
        ),
        (
            "compound",
            {
                "principal": "100",
                "rate_percent": "-100",
                "years": 1,
                "frequency": "annual",
            },
            "0.00",
            ["100.00", "-100.00"],
        ),
        (
            "cagr",
            {"starting_value": "100", "ending_value": "121", "years": "2"},
            "10.00",
            [],
        ),
        (
            "cagr",
            {"starting_value": "100", "ending_value": "81", "years": "2"},
            "-10.00",
            [],
        ),
        (
            "cagr",
            {"starting_value": "100", "ending_value": "0", "years": "0.5"},
            "-100.00",
            [],
        ),
        (
            "sip",
            {"contribution": "100", "rate_percent": "6", "months": 12},
            "1233.56",
            ["1200.00", "33.56"],
        ),
        (
            "sip",
            {"contribution": "100", "rate_percent": "0", "months": 12},
            "1200.00",
            ["1200.00", "0.00"],
        ),
        (
            "sip",
            {"contribution": "100", "rate_percent": "-12", "months": 2},
            "199.00",
            ["200.00", "-1.00"],
        ),
        (
            "return",
            {
                "initial_cost": "5000",
                "ending_value": "4200",
                "income": "150",
                "fees": "50",
            },
            "-700.00",
            ["-14.00"],
        ),
        (
            "return",
            {"initial_cost": "0.01", "ending_value": "0.02"},
            "0.01",
            ["100.00"],
        ),
    ],
)
def test_stateless_calculator_results(
    kind: str, inputs: dict[str, str | int], expected: str, breakdown: list[str]
) -> None:
    # The test application cannot connect to PostgreSQL.
    currency = "INR" if kind == "sip" else "USD"
    with TestClient(create_app(local_settings())) as client:
        response = client.post(
            f"/api/v1/calculators/{kind}", json={"currency": currency, **inputs}
        )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    payload = response.json()
    assert (payload["kind"], payload["currency"], payload["formula_version"]) == (
        kind,
        currency,
        "1.0.0",
    )
    figures = [payload["primary"], *payload["breakdown"]]
    assert all(isinstance(row["value"], str) for row in figures)
    assert [
        format(
            Decimal(row["value"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN),
            "f",
        )
        for row in figures
    ] == [expected, *breakdown]
    assert payload["assumptions"]


@pytest.mark.parametrize(
    "changes",
    [
        {"currency": "EUR"},
        {"contribution": "0"},
        {"contribution": "12.345"},
        {"contribution": "1000000000000"},
        {"contribution": "1e5"},
        {"contribution": 100.01},
        {"rate_percent": "NaN"},
        {"rate_percent": "-100.0001"},
        {"rate_percent": "100.0001"},
        {"months": False},
        {"months": 1.5},
        {"months": 1201},
        {"owner_id": "private-input-marker"},
    ],
)
def test_calculator_rejects_invalid_inputs_without_echo(
    changes: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    with TestClient(create_app(local_settings())) as client:
        response = client.post(
            "/api/v1/calculators/sip",
            json={
                "currency": "USD",
                "contribution": "100",
                "rate_percent": "6",
                "months": 12,
                **changes,
            },
        )
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert "private-input-marker" not in response.text + caplog.text


def test_calculator_range_and_unsupported_kind() -> None:
    with TestClient(create_app(local_settings())) as client:
        response = client.post(
            "/api/v1/calculators/cagr",
            json={
                "currency": "USD",
                "starting_value": "0.01",
                "ending_value": "999999999999",
                "years": "0.01",
            },
        )
        assert response.status_code == 422
        assert response.json()["code"] == "calculation_range"
        assert client.post("/api/v1/calculators/xirr", json={}).status_code == 404
