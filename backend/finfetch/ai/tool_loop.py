"""Bounded manual tool loop over the official Gemini SDK's native parts."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from hashlib import sha256
from typing import Protocol, cast

from google.genai import types
from pydantic import TypeAdapter, ValidationError

from finfetch.ai.research_context import ResearchContext
from finfetch.ai.research_tools import Result, ToolUnavailable

MAX_CALLS = 6
MAX_TURNS = 3
MAX_EXCHANGE_BYTES = 8192
TOOL_NAMES = {
    "market": "search_instruments",
    "search": "search_instruments",
    "quote": "get_quote",
    "chart": "get_candles",
    "company": "get_financials",
    "financials": "get_financials",
    "metric": "get_metrics",
    "comparison": "compare_companies",
    "screener": "screen_stocks",
    "watchlist": "get_watchlist",
    "news": "get_news",
    "reports": "get_reports",
    "events": "get_events",
    "compound": "calculate",
    "cagr": "calculate",
    "sip": "calculate",
    "return": "calculate",
}
context_type: TypeAdapter[ResearchContext] = TypeAdapter(ResearchContext)


class ToolLimit(Exception):
    pass


class Turn(Protocol):
    async def __call__(self, history: list[types.Content], /) -> types.Content: ...


@dataclass(frozen=True)
class Outcome:
    context: ResearchContext
    result: Result


def display(result: Result) -> str:
    lines = list(result.lines)
    if result.sources:
        # Keep the text compact. Full citation components belong to M6D.
        published = sorted(
            {value.published_at.date().isoformat() for value in result.sources}
        )
        lines.append(
            f"Source: FinFetch synthetic dataset · Published {', '.join(published[:4])}."
        )
    body = "\n".join(lines)
    if len(body.encode()) > 4096:
        raise ToolLimit
    return body


def proof(result: Result) -> str:
    payload = {
        "context": result.context.model_dump(mode="json"),
        "lines": result.lines,
        "sources": [item.model_dump(mode="json") for item in result.sources],
        "status": result.status,
        "choices": [choice.model_dump(mode="json") for choice in result.choices],
    }
    return sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()


def presentation_proof(result: Result) -> str | None:
    if result.presentation is None:
        return None
    return sha256(result.presentation.model_dump_json().encode()).hexdigest()


def declaration(name: str) -> types.FunctionDeclaration:
    # Each declaration exposes only the relevant context variants. The
    # server validates the full input again before invoking a service.
    schema = context_type.json_schema()
    refs = schema["discriminator"]["mapping"]
    choices = list(
        dict.fromkeys(ref for kind, ref in refs.items() if TOOL_NAMES[kind] == name)
    )
    definitions: dict[str, object] = {}

    def include(node: object) -> None:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                key = ref.rsplit("/", 1)[1]
                if key not in definitions:
                    definitions[key] = schema["$defs"][key]
                    include(definitions[key])
            for value in node.values():
                include(value)
        elif isinstance(node, list):
            for value in node:
                include(value)

    variants = [{"$ref": ref} for ref in choices]
    include(variants)
    return types.FunctionDeclaration(
        name=name,
        description="Resolve a read-only FinFetch research request. Arguments are untrusted until FinFetch validates them.",
        parameters_json_schema={
            "type": "object",
            "properties": {"context": {"anyOf": variants}},
            "required": ["context"],
            "$defs": definitions,
        },
    )


def native_config(names: set[str]) -> types.GenerateContentConfig:
    if not names or not names.issubset(TOOL_NAMES.values()):
        raise ValueError("Unknown tool declaration.")
    return types.GenerateContentConfig(
        max_output_tokens=1024,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        tools=[
            types.Tool(
                function_declarations=[declaration(name) for name in sorted(names)]
            )
        ],
    )


async def drive(
    turn: Turn,
    execute: Callable[[ResearchContext], Awaitable[Result]],
    authorized: ResearchContext,
    *,
    before_turn: Callable[[], Awaitable[None]],
) -> tuple[Outcome, ...]:
    """Only the current validated intent can be executed, even if the model asks otherwise."""
    name = TOOL_NAMES[authorized.kind]
    allowed = authorized.model_dump(mode="json")
    history: list[types.Content] = []
    outcomes: list[Outcome] = []
    seen: set[str] = set()
    fulfilled = False
    count = 0
    for index in range(MAX_TURNS):
        await before_turn()
        model = await turn(history.copy())
        if model.role != "model":
            raise ToolLimit
        calls = [
            part.function_call
            for part in model.parts or []
            if part.function_call is not None
        ]
        if not calls:
            return tuple(outcomes)
        count += len(calls)
        if count > MAX_CALLS or index == MAX_TURNS - 1:
            raise ToolLimit
        encoded = model.model_dump_json(exclude_none=True)
        if len(encoded.encode()) > MAX_EXCHANGE_BYTES:
            raise ToolLimit
        # Preserve the exact model turn, including thought signatures.
        history.append(model)
        responses = []
        for call in calls:
            payload: dict[str, object] = {"status": "unavailable"}
            call_id = call.id
            unique = call_id is None or (len(call_id) <= 128 and call_id not in seen)
            if call_id and len(call_id) <= 128:
                seen.add(call_id)
            if (
                unique
                and not fulfilled
                and call.name == name
                and not call.will_continue
                and not call.partial_args
            ):
                try:
                    if not call.args or set(call.args) != {"context"}:
                        raise ToolUnavailable
                    candidate = context_type.validate_python(call.args["context"])
                    if candidate.model_dump(mode="json") != allowed:
                        raise ToolUnavailable
                    fulfilled = True
                    result = await execute(candidate)
                    payload = {"status": result.status, "result": display(result)}
                    outcomes.append(Outcome(candidate, result))
                except (ValidationError, ToolUnavailable):
                    pass
            responses.append(
                types.Part(
                    function_response=types.FunctionResponse(
                        id=call_id if call_id and len(call_id) <= 128 else None,
                        name=name if call.name == name else "unavailable",
                        response=payload,
                    )
                )
            )
        history.append(types.Content(role="user", parts=responses))
        if (
            sum(
                len(item.model_dump_json(exclude_none=True).encode())
                for item in history
            )
            > MAX_EXCHANGE_BYTES
        ):
            raise ToolLimit
    raise ToolLimit


def fixture_turn(ctx: ResearchContext) -> Turn:
    args = cast(dict[str, object], {"context": ctx.model_dump(mode="json")})

    async def turn(history: list[types.Content]) -> types.Content:
        if history:
            return types.Content(role="model", parts=[types.Part(text="Done.")])
        return types.Content(
            role="model",
            parts=[
                types.Part(
                    function_call=types.FunctionCall(
                        id="fixture-call",
                        name=TOOL_NAMES[ctx.kind],
                        args=args,
                    )
                )
            ],
        )

    return turn
