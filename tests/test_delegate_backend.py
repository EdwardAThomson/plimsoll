"""`DelegateBackend`: structured output over a text channel, and its failures.

This module had no tests. It is the only thing that lets the delegate path
start a run at all — INTERPRET and PLAN both validate a tool call — and a
real launch died in it with `reply carried no JSON object` and no artifact
saying why: the reply was discarded by the raise. A refusal, a prose wrapper
and a reply truncated mid-object all produced that same traceback.

So the 1b-9 rule the loop's step path already held now holds here too: an
extraction that yields nothing is an error, requery once naming the form,
then fail with the raw on record.
"""

from __future__ import annotations

import json

import pytest

from build_harness.delegate_backend import (
    _REQUERY,
    DelegateBackend,
    DelegateBackendError,
)

TOOL = {
    "name": "emit_checklist",
    "description": "the run checklist",
    "input_schema": {"type": "object", "properties": {"items": {"type": "array"}}},
}
MESSAGES = [{"role": "user", "content": "plan this"}]
ARGS = {"items": [{"statement": "do the thing"}]}


def _report(result, **extra):
    """A `claude -p --output-format json` report with the fields we read."""
    return {
        "result": result,
        "usage": {"input_tokens": 100, "output_tokens": 20},
        "total_cost_usd": 0.01,
        "modelUsage": {"claude-opus-5": {"outputTokens": 20}},
        **extra,
    }


def _backend(tmp_path, replies):
    """A backend whose CLI call is replaced by a canned list of reports."""
    calls = []
    backend = DelegateBackend(model="opus", cwd=tmp_path)

    def fake_ask(prompt):
        calls.append(prompt)
        return replies[len(calls) - 1]

    backend._ask = fake_ask  # type: ignore[method-assign]
    return backend, calls


def test_clean_json_first_time_does_not_requery(tmp_path):
    backend, calls = _backend(tmp_path, [_report(json.dumps(ARGS))])
    response = backend.complete(MESSAGES, [TOOL])
    assert len(calls) == 1
    assert _REQUERY not in calls[0]
    assert response.tool_calls[0].arguments == ARGS
    assert response.usage.completion_tokens == 20


def test_prose_reply_requeries_once_and_recovers(tmp_path):
    """The failure the launch hit, with the second reply usable."""
    backend, calls = _backend(
        tmp_path,
        [
            _report("Here is the checklist you asked for:\n\n(then nothing)"),
            _report(json.dumps(ARGS)),
        ],
    )
    response = backend.complete(MESSAGES, [TOOL])
    assert len(calls) == 2
    assert response.tool_calls[0].arguments == ARGS
    # The requery names the form; it does not merely repeat the original ask.
    assert _REQUERY in calls[1]
    assert "could not be parsed" in calls[1]
    # Both calls' tokens are reported — the first was spent whatever the reply
    # was worth, and swallowing it would understate the run (§12).
    assert response.usage.completion_tokens == 40
    assert response.usage.prompt_tokens == 200
    assert response.usage.cost_usd == pytest.approx(0.02)


def test_two_bad_replies_raise_with_both_on_record(tmp_path):
    backend, calls = _backend(
        tmp_path,
        [
            _report("I can't do that.", subtype="success", is_error=False),
            _report('{"items": [{"statement": "cut off mid-obj', subtype="error_max_tokens"),
        ],
    )
    with pytest.raises(DelegateBackendError) as caught:
        backend.complete(MESSAGES, [TOOL])

    recorded = tmp_path / ".harness" / "delegate-raw-emit_checklist.txt"
    assert recorded.exists()
    body = recorded.read_text()
    # Both replies, and the CLI's own verdict on how each turn ended — a reply
    # cut off by a limit and a reply that was prose are indistinguishable in
    # `result` alone, which is the whole reason `subtype` is recorded.
    assert "I can't do that." in body
    assert "cut off mid-obj" in body
    assert "error_max_tokens" in body
    # The message has to be actionable without reading the file first.
    message = str(caught.value)
    assert "emit_checklist" in message
    assert str(recorded) in message
    assert len(calls) == 2


def test_a_fence_is_still_accepted_without_requery(tmp_path):
    """Extraction's existing fallbacks must not regress into a paid requery."""
    fenced = f"```json\n{json.dumps(ARGS)}\n```"
    backend, calls = _backend(tmp_path, [_report(fenced)])
    response = backend.complete(MESSAGES, [TOOL])
    assert len(calls) == 1
    assert response.tool_calls[0].arguments == ARGS


def test_empty_reply_is_a_failure_not_an_empty_checklist(tmp_path):
    """The negative control on 1b-9's rule: nothing extracted is never a pass.

    An empty object would validate against a permissive schema and freeze a
    zero-item checklist, which is the silent version of this bug.
    """
    backend, _ = _backend(tmp_path, [_report(""), _report("   ")])
    with pytest.raises(DelegateBackendError):
        backend.complete(MESSAGES, [TOOL])
