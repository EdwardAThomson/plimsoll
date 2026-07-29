"""Live backend smoke (core-plan item 6): one real call, tool call + usage.

Exit-code contract (core-plan): 0 pass, 2 preconditions unmet (no API key —
nothing asserted), 1 fail. Run via ``scripts/smoke_live.sh``.
"""

from __future__ import annotations

import sys


def main() -> int:
    from llm_backends._env import anthropic_api_key

    if anthropic_api_key() is None:
        print(
            "smoke_live: no ANTHROPIC_API_KEY (or legacy CLAUDE_API_KEY) in the "
            "environment - nothing asserted.\n"
            "Discharge with: ANTHROPIC_API_KEY=<key> scripts/smoke_live.sh"
        )
        return 2

    from build_harness.live_backend import LiveBackend
    from build_harness.turn import Turn

    tools = [
        {
            "name": "get_time",
            "description": "Get the current time in a given IANA timezone. "
            "Call this whenever the user asks what time it is.",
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
    backend = LiveBackend()
    turn = Turn(backend=backend, model=backend.model, tools=tools)
    turn.add_user("What time is it in UTC right now? Use the get_time tool.")
    try:
        response = turn.send()
    except Exception as exc:  # noqa: BLE001 - a smoke reports, it doesn't crash
        print(f"smoke_live: FAIL - live call raised {type(exc).__name__}: {exc}")
        return 1

    problems: list[str] = []
    if len(response.tool_calls) < 1:
        problems.append(
            f"expected >=1 tool_call, got {len(response.tool_calls)} "
            f"(finish_reason={response.finish_reason!r}, text={response.text!r})"
        )
    if response.usage.prompt_tokens <= 0 or response.usage.completion_tokens <= 0:
        problems.append(
            f"expected nonzero token counts, got prompt={response.usage.prompt_tokens} "
            f"completion={response.usage.completion_tokens}"
        )
    if problems:
        for p in problems:
            print(f"smoke_live: FAIL - {p}")
        return 1

    call = response.tool_calls[0]
    # None means the model missed the price table (1b-15) — say so, never $0.
    cost = "unmetered" if response.usage.cost_usd is None else f"{response.usage.cost_usd:.6f}"
    print(
        f"smoke_live: PASS - {call.name}({call.arguments}) via {response.usage.model}; "
        f"usage prompt={response.usage.prompt_tokens} "
        f"completion={response.usage.completion_tokens} "
        f"cost_usd={cost}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
