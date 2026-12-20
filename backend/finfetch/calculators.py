"""Deterministic calculations for user-entered values."""

import re
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer

type Currency = Literal["USD", "INR"]
type Kind = Literal["compound", "cagr", "sip", "return"]
type Unit = Literal["money", "percent"]

_INPUT_DECIMAL = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,4})?")
_OUTPUT_LIMIT = Decimal("1e24")


def decimal_input(value: object) -> Decimal:
    if not isinstance(value, str) or not _INPUT_DECIMAL.fullmatch(value):
        raise ValueError("Enter a decimal number within the supported precision.")
    return Decimal(value)


type InputDecimal = Annotated[
    Decimal, BeforeValidator(decimal_input, json_schema_input_type=str)
]
type Amount = Annotated[InputDecimal, Field(ge=0, decimal_places=2)]
type PositiveAmount = Annotated[Amount, Field(gt=0)]
type AnnualRate = Annotated[InputDecimal, Field(ge=-100, le=100)]
type Years = Annotated[InputDecimal, Field(ge=Decimal("0.01"), le=100)]
type OutputDecimal = Annotated[
    Decimal, PlainSerializer(lambda value: format(value, "f"), return_type=str)
]


class CalculatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Currency


class CompoundInput(CalculatorInput):
    principal: PositiveAmount
    rate_percent: AnnualRate
    years: Annotated[int, Field(strict=True, ge=1, le=100)]
    frequency: Literal["monthly", "annual"]


class CagrInput(CalculatorInput):
    starting_value: PositiveAmount
    ending_value: Amount
    years: Years


class SipInput(CalculatorInput):
    contribution: PositiveAmount
    rate_percent: AnnualRate
    months: Annotated[int, Field(strict=True, ge=1, le=1200)]


class ReturnInput(CalculatorInput):
    initial_cost: PositiveAmount
    ending_value: Amount
    income: Amount = Decimal(0)
    fees: Amount = Decimal(0)


class ResultValue(BaseModel):
    label: str
    value: OutputDecimal
    unit: Unit


class CalculatorResult(BaseModel):
    kind: Kind
    currency: Currency
    formula_version: Literal["1.0.0"] = "1.0.0"
    primary: ResultValue
    breakdown: list[ResultValue]
    explanation: str
    assumptions: str


class CalculationRangeError(ValueError):
    pass


def figure(label: str, value: Decimal, unit: Unit = "money") -> ResultValue:
    if not value.is_finite() or value.copy_abs() >= _OUTPUT_LIMIT:
        raise CalculationRangeError
    return ResultValue(label=label, value=value, unit=unit)


def compound_interest(inputs: CompoundInput) -> CalculatorResult:
    periods = 12 if inputs.frequency == "monthly" else 1
    with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
        periodic_rate = inputs.rate_percent / (100 * periods)
        balance = inputs.principal * (1 + periodic_rate) ** (inputs.years * periods)
        interest = balance - inputs.principal
    return CalculatorResult(
        kind="compound",
        currency=inputs.currency,
        primary=figure("Projected ending balance", balance),
        breakdown=[
            figure("Starting amount", inputs.principal),
            figure("Projected interest", interest),
        ],
        explanation=f"The balance compounds {inputs.frequency} for {inputs.years} years.",
        assumptions="Assumes a constant nominal rate with no extra deposits, withdrawals, taxes or fees.",
    )


def cagr(inputs: CagrInput) -> CalculatorResult:
    with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
        ratio = inputs.ending_value / inputs.starting_value
        annualized = (ratio ** (1 / inputs.years) - 1) * 100
    return CalculatorResult(
        kind="cagr",
        currency=inputs.currency,
        primary=figure("Annualized growth", annualized, "percent"),
        breakdown=[],
        explanation="The steady annual rate that connects the starting and ending values over the term.",
        assumptions="Uses one currency and assumes no additional cash flows.",
    )


def sip(inputs: SipInput) -> CalculatorResult:
    with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
        periodic_rate = inputs.rate_percent / 1200
        contributed = inputs.contribution * inputs.months
        balance = contributed
        if periodic_rate != 0:
            balance = (
                inputs.contribution
                * ((1 + periodic_rate) ** inputs.months - 1)
                / periodic_rate
            )
        gain = balance - contributed
    return CalculatorResult(
        kind="sip",
        currency=inputs.currency,
        primary=figure("Projected balance", balance),
        breakdown=[
            figure("Contributed", contributed),
            figure("Projected gain or loss", gain),
        ],
        explanation=f"Projects the balance after {inputs.months} monthly contributions.",
        assumptions="Deposits are made at month-end. The monthly rate is the nominal annual rate divided by 12. Taxes and fees are excluded.",
    )


def investment_return(inputs: ReturnInput) -> CalculatorResult:
    with localcontext(prec=42, rounding=ROUND_HALF_EVEN):
        gain = inputs.ending_value + inputs.income - inputs.fees - inputs.initial_cost
        total = gain / inputs.initial_cost * 100
    return CalculatorResult(
        kind="return",
        currency=inputs.currency,
        primary=figure("Net gain or loss", gain),
        breakdown=[figure("Total return", total, "percent")],
        explanation="Measures the gain or loss across the entire holding period.",
        assumptions="Ending value excludes the separately entered cash income and fees. The percentage is a simple return.",
    )
