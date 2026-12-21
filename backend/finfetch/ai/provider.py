"""Local educational fixtures and an isolated, explicitly gated native SDK probe."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from google import genai
from google.genai import types
from sqlalchemy.dialects.postgresql import insert

from finfetch.ai.contracts import fixture_context
from finfetch.ai.models import Usage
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
                "Live prices, company analysis, web search and attachments are unavailable here."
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


async def synthetic_probe(settings: Settings, database: Database) -> str:
    """Owner-only local experiment; no browser-supplied prompt or context can enter."""
    if (
        not settings.gemini_probe_enabled
        or settings.app_env not in ("local", "test")
        or settings.database.host not in ("localhost", "127.0.0.1", "::1")
        or min(settings.gemini_verified_rpm, settings.gemini_verified_rpd) < 1
        or settings.gemini_verified_tpm < PROBE_RESERVED_INPUT_TOKENS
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
        # A single call over a rolling 24 hours is deliberately below any confirmed
        # positive RPM/RPD, including across Pacific midnight or a process restart.
        if row.day_requests and at < row.day_start + timedelta(days=1):
            raise ValueError("Synthetic probe budget is exhausted.")
        row.minute_start = row.day_start = at
        row.minute_requests = row.day_requests = 1
        row.minute_tokens = row.day_tokens = PROBE_RESERVED_INPUT_TOKENS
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


async def probe() -> None:
    settings = Settings.load()
    database = Database(settings.database)
    try:
        if not await database.ready():
            raise ValueError("V2 database schema is unavailable.")
        result = await synthetic_probe(settings, database)
        print("Synthetic probe returned an educational response:", "25%" in result)
    finally:
        await database.close()


if __name__ == "__main__":
    try:
        asyncio.run(probe())
    except Exception as exc:
        # No prompt, credential, upstream response or provider exception text in logs.
        print("Gemini probe unavailable:", type(exc).__name__)
        raise SystemExit(1) from None
