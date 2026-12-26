"""Local educational fixtures and an isolated, explicitly gated native SDK probe."""

import argparse
import asyncio
import io
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from google import genai
from google.genai import types
from sqlalchemy.dialects.postgresql import insert

from finfetch.ai import research_tools, tool_loop
from finfetch.ai.contracts import fixture_context
from finfetch.ai.models import Usage
from finfetch.ai.research_context import CalculatorContext, ResearchContext
from finfetch.calculators import CagrInput
from finfetch.db import Database
from finfetch.market.contracts import MarketCode
from finfetch.settings import Settings


class FixtureProvider:
    async def stream(
        self,
        history: list[tuple[str, str]],
        summary: str,
        context_market: MarketCode | None,
    ) -> AsyncIterator[str]:
        current = history[-1][1].lower()
        earlier = " ".join(
            content.lower() for role, content in history[:-1] if role == "user"
        )
        topic = current
        if len(current.split()) < 8 and any(
            word in current for word in ("it", "that", "about", "compare")
        ):
            topic += " " + earlier + " " + summary.lower()
        if any(
            word in topic for word in ("p/e", "price-to-earnings", "price to earnings")
        ):
            answer = (
                "The price-to-earnings (P/E) ratio compares share price with earnings per share. "
                "Synthetic example: a sample share priced at 100 with annual earnings of 5 per share has a P/E of 20x. "
                "Compare companies with similar accounting and business characteristics, and consider the quality of earnings."
            )
        elif "revenue" in topic or "profit" in topic:
            answer = (
                "Revenue is the income from selling goods or services before expenses. "
                "Profit is what remains after the applicable expenses are deducted. "
                "Gross, operating and net profit measure different stages of profitability."
            )
        elif "compound interest" in topic:
            answer = (
                "Compound interest is interest calculated on principal and accumulated interest. "
                "The result depends on the rate, time and compounding frequency. "
                "Use the FinFetch compound interest calculator to explore a hypothetical example."
            )
        elif any(
            word in topic
            for word in ("financial statement", "balance sheet", "cash flow")
        ):
            answer = (
                "Start with the income statement to understand revenue, costs and profit. "
                "The balance sheet shows assets, liabilities and equity at a point in time. "
                "The cash flow statement explains cash movements during the period."
            )
        else:
            answer = (
                "This local educational preview cannot answer that question with verified financial evidence. "
                "Try a starter question about revenue, financial statements, compound interest or P/E. "
                "Live prices and web search are unavailable in this preview."
            )
        if context_market:
            reference = fixture_context(context_market)
            answer += f" Attached context: {reference.label} ({reference.symbol}, {reference.exchange}, {reference.currency}), a synthetic listing. Company-specific figures are unavailable."
        # Small, deterministic chunks exercise the same streaming and cancellation lifecycle.
        for offset in range(0, len(answer), 48):
            await asyncio.sleep(0.11)
            yield answer[offset : offset + 48]


PROBE_INPUT = "For a fictional example only, revenue changes from 100 to 125. State the percentage growth."
PROBE_RESERVED_INPUT_TOKENS = 512


def client_for(settings: Settings) -> genai.Client:
    if (
        not settings.gemini_api_key
        or not settings.gemini_api_key.get_secret_value().strip()
    ):
        raise ValueError("Dedicated Gemini credential is unavailable.")
    return genai.Client(
        api_key=settings.gemini_api_key.get_secret_value(),
        vertexai=False,
        http_options=types.HttpOptions(
            base_url="https://generativelanguage.googleapis.com",
            api_version="v1beta",
            timeout=25_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


async def reserve_probe(
    settings: Settings, database: Database, requests: int, tokens: int
) -> None:
    if (
        not settings.gemini_probe_enabled
        or settings.app_env not in ("local", "test")
        or settings.database.host not in ("localhost", "127.0.0.1", "::1")
        or settings.database.query
        or min(settings.gemini_verified_rpm, settings.gemini_verified_rpd) < requests
        or settings.gemini_verified_tpm < tokens
    ):
        raise ValueError(
            "Gemini probe requires owner-verified unbilled project quotas."
        )
    at = datetime.now(UTC)
    async with database.sessions.begin() as db:
        await db.execute(
            insert(Usage)
            .values(
                scope="gemini_probe",
                owner_id=None,
                minute_start=at,
                day_start=at,
                minute_requests=0,
                day_requests=0,
                minute_tokens=0,
                day_tokens=0,
            )
            .on_conflict_do_nothing(index_elements=[Usage.scope])
        )
        row = await db.get(Usage, "gemini_probe", with_for_update=True)
        assert row is not None
        # Reserve the whole probe conservatively across process restarts.
        if row.day_requests and at < row.day_start + timedelta(days=1):
            raise ValueError("Synthetic probe budget is exhausted.")
        row.minute_start = row.day_start = at
        row.minute_requests = row.day_requests = requests
        row.minute_tokens = row.day_tokens = tokens


async def synthetic_probe(settings: Settings, database: Database) -> str:
    """Owner-only experiment with fixed, non-sensitive input."""
    await reserve_probe(settings, database, 1, PROBE_RESERVED_INPUT_TOKENS)
    async with asyncio.timeout(30), client_for(settings).aio as client:
        result = ""
        chunks = await client.models.generate_content_stream(
            model=settings.gemini_model,
            contents=PROBE_INPUT,
            config=types.GenerateContentConfig(
                max_output_tokens=256,
                temperature=0,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            ),
        )
        async for chunk in chunks:
            result += chunk.text or ""
            if len(result.encode("utf-8")) > 2048:
                raise ValueError("Synthetic response exceeded the probe limit.")
        return result


async def financial_probe(settings: Settings, database: Database) -> bool:
    """Two native turns for one invented calculation, with no access to user data."""
    await reserve_probe(settings, database, 2, 16_384)
    ctx = CalculatorContext(
        kind="cagr",
        inputs=CagrInput.model_validate(
            {
                "currency": "USD",
                "starting_value": "100",
                "ending_value": "125",
                "years": "1",
            }
        ),
    )
    # Only the fixed context above can reach the read-only dispatcher.
    initial = types.Content(
        role="user",
        parts=[
            types.Part(
                text=(
                    "Use the calculate function once with this exact hypothetical context: "
                    + json.dumps(ctx.model_dump(mode="json"))
                    + ". Then finish the response without requesting another function."
                )
            )
        ],
    )
    used = 0
    async with asyncio.timeout(35), client_for(settings).aio as client:

        async def before_turn() -> None:
            nonlocal used
            if used >= 2:
                raise tool_loop.ToolLimit
            used += 1

        async def turn(history: list[types.Content]) -> types.Content:
            config = tool_loop.native_config({"calculate"})
            contents = [initial, *history]
            if (
                sum(
                    len(item.model_dump_json(exclude_none=True).encode())
                    for item in contents
                )
                + len(config.model_dump_json(exclude_none=True).encode())
                > 8192
            ):
                raise tool_loop.ToolLimit
            response = await client.models.generate_content(
                model=settings.gemini_model, contents=contents, config=config
            )
            if not response.candidates or response.candidates[0].content is None:
                raise tool_loop.ToolLimit
            return response.candidates[0].content

        async def calculate(context: ResearchContext) -> research_tools.Result:
            if not isinstance(context, CalculatorContext):
                raise research_tools.ToolUnavailable
            return research_tools.hypotheticals(context)

        outcomes = await tool_loop.drive(turn, calculate, ctx, before_turn=before_turn)
        return bool(
            outcomes and used == 2 and "25%" in tool_loop.display(outcomes[0].result)
        )


async def multimodal_probe(settings: Settings, database: Database) -> bool:
    """One fixed synthetic request. No user file or conversation can reach it."""
    from PIL import Image
    from pypdf import PdfWriter

    from finfetch.ai import attachment_parser, attachments

    await reserve_probe(settings, database, 1, 8192)
    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(pdf)
    image = io.BytesIO()
    Image.new("RGB", (48, 48), "red").save(image, format="PNG")
    results = [
        attachment_parser.parse(pdf.getvalue(), "pdf", {"page_from": 1, "page_to": 1}),
        attachment_parser.parse(image.getvalue(), "png", {}),
        attachment_parser.parse(
            b"12.10\n0.20\n", "csv", {"sheet": "CSV", "cell_range": "A1:A2"}
        ),
    ]
    parts = [attachments.native_part(result) for result in results]
    parts.append(
        types.Part.from_text(
            text="For these fictional fixtures only, return JSON with the PDF page count as pages, the image color as color, and the sum of the two values as total."
        )
    )
    content = types.Content(role="user", parts=parts)
    if len(content.model_dump_json(exclude_none=True).encode()) > 8192:
        raise ValueError("Synthetic probe input exceeds its limit.")
    async with asyncio.timeout(30), client_for(settings).aio as client:
        response = await client.models.generate_content(
            model=settings.gemini_model,
            contents=[content],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                max_output_tokens=256,
                temperature=0,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            ),
        )
        answer = response.text or ""
        if len(answer.encode()) > 1024:
            return False
        value = json.loads(answer)
        return (
            isinstance(value, dict)
            and value.get("pages") == 1
            and str(value.get("color", "")).lower() == "red"
            and str(value.get("total")) in ("12.3", "12.30")
        )


async def probe(*, tools: bool = False, multimodal: bool = False) -> None:
    settings = Settings.load()
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise ValueError("V2 database schema is unavailable.")
        passed = (
            await multimodal_probe(settings, database)
            if multimodal
            else await financial_probe(settings, database)
            if tools
            else "25%" in await synthetic_probe(settings, database)
        )
        print("Synthetic probe returned the expected result:", passed)
    finally:
        await database.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--financial-tools", action="store_true")
    group.add_argument("--multimodal", action="store_true")
    args = parser.parse_args()
    try:
        asyncio.run(probe(tools=args.financial_tools, multimodal=args.multimodal))
    except Exception as exc:
        # No prompt, credential, upstream response or provider exception text in logs.
        print("Gemini probe unavailable:", type(exc).__name__)
        raise SystemExit(1) from None
