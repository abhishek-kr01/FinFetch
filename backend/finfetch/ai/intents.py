"""Conservative offline intent selection for the approved synthetic preview."""

import re
from decimal import Decimal

from finfetch.ai.research_context import ResearchContext, SearchContext
from finfetch.market.screen_contracts import Predicate, ScreenSpec


def previous_year(prompt: str) -> bool:
    return prompt.strip().casefold().rstrip("?") in (
        "what about last year",
        "show last year",
        "what about the previous year",
    )


def screen_proposal(prompt: str) -> ScreenSpec | None:
    match = re.fullmatch(
        r"(?:show|find) (us|indian|india) (?:companies|stocks) with (?:net (?:profit )?margin) (?:of )?"
        r"(at least|at most) (-?[0-9]{1,5}(?:\.[0-9]{1,6})?)\s*%[.?!]?",
        prompt.strip().casefold(),
    )
    if not match:
        return None
    market, comparison, amount = match.groups()
    return ScreenSpec(
        market="US" if market == "us" else "IN",
        filters=[
            Predicate(
                field="net_margin",
                op="gte" if comparison == "at least" else "lte",
                value=format(Decimal(amount).scaleb(-2), "f"),
            )
        ],
    )


def search_context(prompt: str) -> SearchContext | None:
    match = re.fullmatch(
        r"(?:find|search for) (?:the listing |listing )?([a-z0-9&.\-]{1,20}) in (us|in|india)[.?!]?",
        prompt.strip(),
        re.IGNORECASE | re.ASCII,
    )
    if match is None:
        return None
    ticker, market = match.groups()
    return SearchContext(
        kind="search",
        market="US" if market.upper() == "US" else "IN",
        query=ticker,
    )


def asks_live(prompt: str, context: ResearchContext | None) -> bool:
    if context is None:
        return False
    return context.kind in ("chart", "quote", "company", "metric", "market") and bool(
        re.search(
            r"\b(?:live|real[- ]time|right now|current price|today(?:'s)? (?:price|quote))\b",
            prompt,
            re.IGNORECASE,
        )
    )
