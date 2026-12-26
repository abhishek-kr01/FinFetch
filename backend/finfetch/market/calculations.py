from collections.abc import Sequence
from decimal import ROUND_HALF_EVEN, Decimal, DecimalException, localcontext
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel

type Formula = Literal[
    "price_change",
    "return",
    "cagr",
    "net_margin",
    "sma",
    "ema",
    "rsi",
    "macd",
    "bollinger_lower",
    "bollinger_upper",
]
FORMULA_VERSION = "1.0.0"


class Calculation(BaseModel):
    formula: Formula
    formula_version: str = FORMULA_VERSION
    unit: Literal["currency", "percent", "ratio", "index"]
    value: Decimal | None = None
    reason: str | None = None


def price_math(
    formula: Literal["price_change", "return", "cagr"],
    first: Decimal | None,
    last: Decimal | None,
    years: Decimal | None = None,
) -> Calculation:
    unit: Literal["percent", "ratio"] = (
        "percent" if formula == "price_change" else "ratio"
    )
    if first is None or last is None:
        return Calculation(formula=formula, unit=unit, reason="missing_input")
    if not first.is_finite() or not last.is_finite() or first <= 0 or last <= 0:
        return Calculation(
            formula=formula, unit=unit, reason="nonpositive_or_invalid_price"
        )
    if formula == "cagr" and (years is None or not years.is_finite() or years <= 0):
        return Calculation(formula=formula, unit=unit, reason="invalid_duration")
    try:
        with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
            if formula == "price_change":
                result = (last - first) / first * 100
            elif formula == "cagr" and years is not None:
                result = (last / first) ** (Decimal(1) / years) - 1
            else:
                result = last / first - 1
    except DecimalException:
        return Calculation(formula=formula, unit=unit, reason="out_of_range")
    return Calculation(formula=formula, unit=unit, value=result)


def net_margin(profit: Decimal | None, revenue: Decimal | None) -> Calculation:
    if profit is None or revenue is None:
        return Calculation(formula="net_margin", unit="ratio", reason="missing_input")
    if not profit.is_finite() or not revenue.is_finite() or revenue <= 0:
        return Calculation(
            formula="net_margin", unit="ratio", reason="invalid_revenue_or_profit"
        )
    with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
        value = profit / revenue
    return Calculation(formula="net_margin", unit="ratio", value=value)


def mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def exp_averages(values: Sequence[Decimal], window: int) -> list[Decimal]:
    averages = [mean(values[:window])]
    weight = Decimal(2) / (window + 1)
    for value in values[window:]:
        averages.append(averages[-1] + weight * (value - averages[-1]))
    return averages


def indicators(closes: Sequence[Decimal | None]) -> tuple[Calculation, ...]:
    """Calculate the last point from a single contiguous, compatible close series."""
    windows: tuple[tuple[Formula, int], ...] = (
        ("sma", 20),
        ("ema", 20),
        ("rsi", 15),
        ("macd", 26),
        ("bollinger_lower", 20),
        ("bollinger_upper", 20),
    )
    if any(value is None or not value.is_finite() or value <= 0 for value in closes):
        return tuple(
            Calculation(
                formula=name,
                unit="index" if name == "rsi" else "currency",
                reason="incomplete_series",
            )
            for name, _ in windows
        )
    points = [value for value in closes if value is not None]
    results: dict[Formula, Decimal] = {}
    with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
        if len(points) >= 20:
            recent = points[-20:]
            center = mean(recent)
            distance = 2 * mean([(value - center) ** 2 for value in recent]).sqrt()
            results["sma"] = center
            results["ema"] = exp_averages(points, 20)[-1]
            results["bollinger_lower"] = center - distance
            results["bollinger_upper"] = center + distance
        if len(points) >= 15:
            changes = [after - before for before, after in pairwise(points)]
            zero = Decimal(0)
            gains = mean([max(change, zero) for change in changes[:14]])
            losses = mean([max(-change, zero) for change in changes[:14]])
            for change in changes[14:]:
                gains = (13 * gains + max(change, zero)) / 14
                losses = (13 * losses + max(-change, zero)) / 14
            results["rsi"] = (
                100 * gains / (gains + losses) if gains + losses else Decimal(50)
            )
        if len(points) >= 26:
            results["macd"] = (
                exp_averages(points, 12)[-1] - exp_averages(points, 26)[-1]
            )
    return tuple(
        Calculation(
            formula=name,
            unit="index" if name == "rsi" else "currency",
            value=results.get(name),
            reason="insufficient_history" if len(points) < limit else None,
        )
        for name, limit in windows
    )
