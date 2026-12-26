from fastapi import APIRouter, FastAPI, Request
from starlette.responses import JSONResponse

from finfetch.calculators import (
    CagrInput,
    CalculationRangeError,
    CalculatorResult,
    CompoundInput,
    ReturnInput,
    SipInput,
    cagr,
    compound_interest,
    investment_return,
    sip,
)
from finfetch.http import problem

router = APIRouter(prefix="/calculators", tags=["calculators"])


def range_error(request: Request, exc: Exception) -> JSONResponse:
    return problem(
        422,
        request.state.request_id,
        "calculation_range",
        "The result is outside the supported range. Adjust the values or term.",
    )


def register_calculators(app: FastAPI) -> None:
    app.add_exception_handler(CalculationRangeError, range_error)
    app.include_router(router, prefix="/api/v1")


@router.post("/compound")
async def compound_endpoint(body: CompoundInput) -> CalculatorResult:
    return compound_interest(body)


@router.post("/cagr")
async def cagr_endpoint(body: CagrInput) -> CalculatorResult:
    return cagr(body)


@router.post("/sip")
async def sip_endpoint(body: SipInput) -> CalculatorResult:
    return sip(body)


@router.post("/return")
async def return_endpoint(body: ReturnInput) -> CalculatorResult:
    return investment_return(body)
