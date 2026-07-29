"""Item 5 verify: a tool call round-trips through history; Usage is populated."""

from __future__ import annotations

import pytest

from build_harness.faux_backend import (
    FauxBackend,
    FauxScriptExhausted,
    text_response,
    tool_call_response,
)
from build_harness.turn import Response, ToolCall, Turn, Usage

READ_FILE_TOOL = {
    "name": "read_file",
    "description": "Read a file",
    "parameters": {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
}


def make_turn(script: list) -> tuple[Turn, FauxBackend]:
    backend = FauxBackend(script=script)
    turn = Turn(backend=backend, model="faux-1", tools=[READ_FILE_TOOL])
    turn.messages.append({"role": "system", "content": "You are a build harness."})
    turn.add_user("Read pyproject.toml and summarize it.")
    return turn, backend


def test_tool_call_round_trips_through_history() -> None:
    turn, backend = make_turn(
        [
            tool_call_response([("read_file", {"path": "pyproject.toml"})]),
            text_response("done"),
        ]
    )

    first = turn.send()
    assert first.finish_reason == "tool_calls"
    assert len(first.tool_calls) == 1
    call = first.tool_calls[0]
    assert call.name == "read_file"
    assert call.arguments == {"path": "pyproject.toml"}

    turn.add_tool_result(call.id, "[project]\nname = 'build-harness'")
    second = turn.send()
    assert second.finish_reason == "stop"
    assert second.text == "done"

    # The backend's recorded second call must have seen the full loop in
    # history — assistant tool_calls message and the tool result — not just
    # return values passed around outside `messages`.
    second_call_messages = backend.calls[1]["messages"]
    assistant_msgs = [m for m in second_call_messages if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert assistant_msgs[0]["tool_calls"] == [
        {"id": call.id, "name": "read_file", "arguments": {"path": "pyproject.toml"}}
    ]
    tool_msgs = [m for m in second_call_messages if m["role"] == "tool"]
    assert tool_msgs == [
        {
            "role": "tool",
            "tool_call_id": call.id,
            "content": "[project]\nname = 'build-harness'",
        }
    ]


def test_usage_populated_on_every_send() -> None:
    turn, _ = make_turn(
        [
            tool_call_response(
                [("read_file", {"path": "a"})],
                prompt_tokens=100,
                completion_tokens=20,
                cost_usd=0.003,
            ),
            text_response("done", prompt_tokens=150, completion_tokens=5, cost_usd=0.004),
        ]
    )

    first = turn.send()
    turn.add_tool_result(first.tool_calls[0].id, "contents")
    second = turn.send()

    assert first.usage == Usage(
        prompt_tokens=100, completion_tokens=20, cost_usd=0.003, model="faux-1"
    )
    assert second.usage == Usage(
        prompt_tokens=150, completion_tokens=5, cost_usd=0.004, model="faux-1"
    )
    assert turn.usages == [first.usage, second.usage]
    assert sum(u.cost_usd for u in turn.usages) == pytest.approx(0.007)


def test_history_ordering_preserved() -> None:
    turn, backend = make_turn([text_response("hi")])
    turn.send()

    roles = [m["role"] for m in turn.messages]
    assert roles == ["system", "user", "assistant"]
    # The backend saw exactly the pre-send history.
    assert [m["role"] for m in backend.calls[0]["messages"]] == ["system", "user"]
    assert backend.calls[0]["tools"] == [READ_FILE_TOOL]


def test_responses_are_canonical_types() -> None:
    turn, _ = make_turn([tool_call_response([("read_file", {"path": "x"})])])
    response = turn.send()

    assert type(response) is Response
    assert type(response.usage) is Usage
    assert all(type(c) is ToolCall for c in response.tool_calls)


def test_script_exhaustion_propagates() -> None:
    turn, _ = make_turn([text_response("only one")])
    turn.send()
    with pytest.raises(FauxScriptExhausted):
        turn.send()
