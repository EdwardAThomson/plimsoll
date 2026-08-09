"""OpenRouter route smoke: one real call, one tool call, one reported charge.

The route is stdlib-only (`urllib`) and was built and tested entirely against
recorded fixtures, with the socket layer replaced by something that raises
(``tests/test_backend_routes.py``). What no fixture can establish is that
OpenRouter's live reply has the shape those fixtures were written to, so this
is the discharge, and it is the operator's to run: it costs money.

Three assertions, the three things the route depends on:

1. the reply carries a real ``tool_calls`` entry, so this route's
   ``native_tool_calls=True`` declaration is true and INTERPRET/PLAN reach it
   without the JSON-object-over-text fallback;
2. token counts are non-zero;
3. ``usage.cost`` is present, so a metered route reports the charge it applied
   rather than leaving `plimsoll` to guess at a price table it has no business
   holding for a reseller.

A missing (3) is a **failure**, unlike the Codex smoke's usage warning, and the
asymmetry is the point: this route is metered and SPEC.md §5's dollar ceiling
is the only thing bounding it. A metered route that reports no cost has a
ceiling that can never trip, which is the control that silently does not exist.

Exit codes: 0 pass, 2 preconditions unmet (no key - nothing asserted), 1 fail.
Run via ``scripts/smoke_openrouter.sh``.
"""

from __future__ import annotations

import os
import sys

TOOL = [
    {
        "name": "get_time",
        "description": "Get the current time in a given IANA timezone. Call "
        "this whenever the user asks what time it is.",
        "input_schema": {
            "type": "object",
            "properties": {
                "timezone": {
                    "type": "string",
                    "description": "IANA timezone name, e.g. UTC or Europe/London",
                }
            },
            "required": ["timezone"],
        },
    }
]


def main() -> int:
    from plimsoll.openrouter_backend import DEFAULT_MODEL, KEY_ENV, OpenRouterBackend
    from plimsoll.turn import Turn

    if not os.environ.get(KEY_ENV):
        print(
            f"smoke_openrouter: no {KEY_ENV} in the environment - nothing"
            " asserted.\n"
            f"Discharge with: {KEY_ENV}=<key> scripts/smoke_openrouter.sh"
        )
        return 2

    model = os.environ.get("SMOKE_OPENROUTER_MODEL", DEFAULT_MODEL)
    backend = OpenRouterBackend(model=model)
    turn = Turn(backend=backend, model=model, tools=TOOL)
    turn.add_user("What time is it in UTC right now? Use the get_time tool.")
    try:
        response = turn.send()
    except Exception as exc:  # noqa: BLE001 - a smoke reports, it doesn't crash
        print(f"smoke_openrouter: FAIL - call raised {type(exc).__name__}: {exc}")
        return 1

    problems: list[str] = []
    if len(response.tool_calls) < 1:
        problems.append(
            f"expected >=1 tool_call, got {len(response.tool_calls)}"
            f" (finish_reason={response.finish_reason!r},"
            f" text={response.text[:200]!r}). This route declares"
            " native_tool_calls=True; if that is false for this model, the"
            " declaration in plimsoll/routes.py is wrong"
        )
    if response.usage.prompt_tokens <= 0 or response.usage.completion_tokens <= 0:
        problems.append(
            "expected nonzero token counts, got"
            f" prompt={response.usage.prompt_tokens}"
            f" completion={response.usage.completion_tokens}"
        )
    if response.usage.cost_usd is None:
        problems.append(
            "no cost reported. This route is metered, so SPEC.md §5's dollar"
            " ceiling is its only bound; a NULL here means the ceiling can"
            " never trip. Check that the request still sends"
            ' {"usage": {"include": true}} and that the reply carries usage.cost'
        )
    if problems:
        for problem in problems:
            print(f"smoke_openrouter: FAIL - {problem}")
        return 1

    print(
        f"smoke_openrouter: PASS - tool call from {response.usage.model};"
        f" usage prompt={response.usage.prompt_tokens}"
        f" completion={response.usage.completion_tokens}"
        f" cost_usd={response.usage.cost_usd:.6f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
