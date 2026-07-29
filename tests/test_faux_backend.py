import pytest

from build_harness.faux_backend import (
    FauxBackend,
    FauxScriptExhausted,
    text_response,
    tool_call_response,
)

MESSAGES = [{"role": "user", "content": "hello"}]
TOOLS = [{"name": "read_file", "parameters": {"type": "object"}}]


def test_text_response_round_trip():
    backend = FauxBackend(script=[text_response("hi there")])
    response = backend.complete(MESSAGES)
    assert response.text == "hi there"
    assert response.finish_reason == "stop"
    assert response.tool_calls == ()
    assert response.usage.prompt_tokens == 10
    assert response.usage.completion_tokens == 5
    assert response.usage.model == "faux-1"


def test_tool_call_response_round_trip():
    backend = FauxBackend(
        script=[tool_call_response([("read_file", {"path": "a.txt"})])]
    )
    response = backend.complete(MESSAGES, tools=TOOLS)
    assert response.finish_reason == "tool_calls"
    assert len(response.tool_calls) == 1
    call = response.tool_calls[0]
    assert call.id == "faux-call-0"
    assert call.name == "read_file"
    assert call.arguments == {"path": "a.txt"}


def test_responses_come_back_in_script_order():
    script = [
        text_response("first"),
        tool_call_response([("run", {"cmd": "ls"})]),
        text_response("third"),
    ]
    backend = FauxBackend(script=script)
    replies = [backend.complete(MESSAGES) for _ in script]
    assert [r.text for r in replies] == ["first", "", "third"]
    assert [r.finish_reason for r in replies] == ["stop", "tool_calls", "stop"]


def test_determinism_same_script_same_sequence():
    def make_script():
        return [
            text_response("plan"),
            tool_call_response([("write_file", {"path": "x", "content": "y"})]),
            text_response("done"),
        ]

    first = FauxBackend(script=make_script())
    second = FauxBackend(script=make_script())
    for _ in range(3):
        assert first.complete(MESSAGES, tools=TOOLS) == second.complete(MESSAGES, tools=TOOLS)


def test_tool_call_response_rejects_empty_calls():
    with pytest.raises(ValueError):
        tool_call_response([])


def test_exhaustion_raises_loudly():
    backend = FauxBackend(script=[text_response("only one")])
    backend.complete(MESSAGES)
    with pytest.raises(FauxScriptExhausted):
        backend.complete(MESSAGES)


def test_calls_record_messages_and_tools():
    backend = FauxBackend(script=[text_response("a"), text_response("b")])
    backend.complete(MESSAGES, tools=TOOLS)
    followup = MESSAGES + [{"role": "assistant", "content": "a"}]
    backend.complete(followup)
    assert backend.calls == [
        {"messages": MESSAGES, "tools": TOOLS},
        {"messages": followup, "tools": None},
    ]
