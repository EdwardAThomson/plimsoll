"""The `Backend` seam's contract, and the three routes added on top of it.

Four controls, named so ``-k "backend and control"`` selects them:

1. A route with no native tool calling still produces a *validated* `ToolCall`,
   and a reply the tool's schema refuses is refused rather than half-parsed.
   Before `plimsoll/structured.py` this held only because every call site
   happened to validate every field, which was a precondition nothing stated;
   the two schema tests below fail against that behaviour.
2. The ceiling-unit check refuses the wrong unit for each new route, the way it
   already refuses USD on `claude-cli`. This is what stops a metered route
   running with a ceiling that can never trip.
3. The model actually used is recorded and readable, per step, so two runs are
   comparable.
4. No route reaches the network from this suite. Asserted, not merely avoided:
   the socket layer is replaced with something that raises, and the routes are
   exercised through it.
"""

from __future__ import annotations

import json
import socket
import subprocess
import urllib.error
import urllib.request

import pytest

from plimsoll import bounds, routes, safety, step_tools, structured, tiering
from plimsoll.codex_backend import codex_argv, parse_events
from plimsoll.delegate_backend import DelegateBackend, DelegateBackendError
from plimsoll.openrouter_backend import OpenRouterBackend, OpenRouterError
from plimsoll.turn import AuthFailure, ContextOverflow, RateLimited, TransientBackendError

# A tool with a `required` list, which is what the guard reads. Shaped like
# `interpret.EMIT_SPEC_TOOL`; the real one has eleven fields, and two is enough to
# show a reply satisfying one of them and not the other.
TOOL = {
    "name": "emit_spec",
    "description": "the run spec",
    "input_schema": {
        "type": "object",
        "required": ["goal", "mode"],
        "properties": {
            "goal": {"type": "string"},
            "mode": {"type": "string"},
            "items": {"type": "array"},
        },
    },
}
MESSAGES = [{"role": "user", "content": "interpret this"}]
GOOD = {"goal": "build the thing", "mode": "closed"}


def _claude_report(result: str) -> dict:
    return {
        "result": result,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "total_cost_usd": 0.01,
        "modelUsage": {"claude-opus-5": {"outputTokens": 5}},
    }


def _delegate(tmp_path, replies):
    backend = DelegateBackend(model="opus", cwd=tmp_path)
    calls: list[str] = []

    def fake_ask(prompt: str) -> dict:
        calls.append(prompt)
        return replies[len(calls) - 1]

    backend._ask = fake_ask  # type: ignore[method-assign]
    return backend, calls


# --- control 1: a synthesized tool call is validated ------------------------


def test_backend_control_synthesis_refuses_a_reply_the_schema_does_not_admit(tmp_path):
    """A JSON object missing a required field is refused, not handed on.

    Fails against the pre-guard behaviour, which extracted any dict at all and
    built a `ToolCall` from it: `emit_spec` would have received
    ``{"goal": ...}`` with no `mode` and the refusal would have depended on the
    call site remembering to look.
    """
    missing_mode = json.dumps({"goal": "build the thing"})
    backend, calls = _delegate(
        tmp_path, [_claude_report(missing_mode), _claude_report(missing_mode)]
    )
    with pytest.raises(DelegateBackendError) as caught:
        backend.complete(MESSAGES, [TOOL])
    # Requeried once, naming what was wrong rather than only repeating the form.
    assert len(calls) == 2
    assert "required field 'mode' is missing" in calls[1]
    assert "mode" in str(caught.value)


def test_backend_control_synthesis_refuses_a_field_of_the_wrong_type(tmp_path):
    """Present but mistyped is refused too: a half-parsed call is still one."""
    wrong_type = json.dumps({"goal": "x", "mode": "closed", "items": "not a list"})
    backend, calls = _delegate(
        tmp_path, [_claude_report(wrong_type), _claude_report(wrong_type)]
    )
    with pytest.raises(DelegateBackendError):
        backend.complete(MESSAGES, [TOOL])
    assert "'items' is str, not array" in calls[1]


def test_backend_control_an_empty_object_is_not_a_valid_call(tmp_path):
    """The silent version of the bug: `{}` parses and satisfies nothing.

    A permissive schema would have accepted it and frozen an empty checklist.
    """
    backend, _ = _delegate(tmp_path, [_claude_report("{}"), _claude_report("{}")])
    with pytest.raises(DelegateBackendError):
        backend.complete(MESSAGES, [TOOL])


def test_a_valid_reply_still_passes_first_time(tmp_path):
    """The negative control on the guard: it must not cost a paid requery."""
    backend, calls = _delegate(tmp_path, [_claude_report(json.dumps(GOOD))])
    response = backend.complete(MESSAGES, [TOOL])
    assert len(calls) == 1
    assert response.tool_calls[0].name == "emit_spec"
    assert response.tool_calls[0].arguments == GOOD


def test_the_guard_lives_in_the_seam_not_in_the_call_sites():
    """`structured.synthesize` is the only way to build a ToolCall from text.

    The whole point of moving the check: a call site added tomorrow inherits
    it. Asserted on the function rather than on a caller, because a caller-side
    assertion is exactly what could not be relied on.
    """
    with pytest.raises(structured.MalformedStructuredReply):
        structured.synthesize(TOOL, '{"goal": "x"}', call_id="c")
    call = structured.synthesize(TOOL, json.dumps(GOOD), call_id="c")
    assert call.arguments == GOOD


def test_a_null_required_field_is_as_absent_as_a_missing_one():
    with pytest.raises(structured.MalformedStructuredReply) as caught:
        structured.validate_arguments(TOOL, {"goal": "x", "mode": None})
    assert "'mode' is null" in str(caught.value)


def test_an_unimplemented_schema_keyword_is_not_a_refusal():
    """A schema using more of JSON Schema than the checker knows still passes.

    Refusing there would turn an unimplemented feature into a refused run.
    """
    tool = {
        "name": "t",
        "input_schema": {
            "type": "object",
            "required": ["a"],
            "properties": {"a": {"pattern": "^x", "minLength": 4}},
        },
    }
    structured.validate_arguments(tool, {"a": "no"})


# --- control 2: the ceiling unit refuses the wrong unit per route -----------


@pytest.mark.parametrize(
    ("route_id", "wrong", "right"),
    [
        ("claude-cli", "usd", "hours"),
        ("codex-cli", "usd", "hours"),
        ("api", "hours", "usd"),
        ("openrouter", "hours", "usd"),
        ("openrouter", "iterations", "usd"),
    ],
)
def test_backend_control_ceiling_unit_refuses_the_wrong_unit_per_route(
    route_id, wrong, right
):
    """SPEC.md §5: a ceiling in the unit a route does not charge in measures
    nothing, and is the control that silently does not exist."""
    with pytest.raises(bounds.CeilingUnitMismatch):
        bounds.check_ceiling_unit(wrong, route_id)
    bounds.check_ceiling_unit(right, route_id)


def test_backend_control_a_new_subscription_route_cannot_miss_the_ceiling_set():
    """Every declared subscription route is in `SUBSCRIPTION_BACKENDS`.

    The failure this stops: adding a CLI route and forgetting the hardcoded
    set, which hands it a dollar cap it can never sanely trip.
    """
    for route in routes.ROUTES.values():
        assert bounds.is_metered(route.id) is route.metered
        if not route.metered:
            assert route.id in bounds.SUBSCRIPTION_BACKENDS
        assert bounds.ceiling_units_for(route.id) == route.ceiling_units


def test_an_unknown_backend_id_still_fails_closed_on_spend():
    """Negative control: the registry did not make unknown ids unmetered."""
    assert bounds.is_metered("something-nobody-declared") is True
    assert bounds.ceiling_units_for("something-nobody-declared") == ("usd",)


# --- control 3: the model used is recorded and readable ---------------------


def test_backend_control_the_model_used_is_recorded_per_step(tmp_path):
    """`step.model` names the step, what was asked for, and what answered."""
    from plimsoll import db, events
    from plimsoll.attempt import ItemAttempt
    from plimsoll.step import StepResult
    from plimsoll.turn import Usage

    conn = db.open_db(tmp_path)
    path = events.events_path(tmp_path)
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES ('r_x', 'p', 'closed', '', 'create', 'api',"
        " 'claude-opus-5', 0)"
    )
    conn.commit()
    att = ItemAttempt(
        conn=conn,
        path=path,
        run_id="r_x",
        item_id="i_x",
        attempt="a_x",
        root=tmp_path,
        model="claude-opus-5",
        claim_id="c",
        ceiling=bounds.ItemCeiling(backend="api", cost_usd=None, wall_clock_s=10**9),
        started_at=0,
        beat_now=lambda: 0,
    )
    att._record_step_model(
        StepResult(
            text="",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(
                Usage(
                    prompt_tokens=7,
                    completion_tokens=3,
                    cost_usd=0.5,
                    model="claude-haiku-4-5",
                ),
            ),
            step="COMMIT",
            model_requested="claude-haiku-4-5",
        )
    )
    rows = conn.execute(
        "SELECT data FROM event WHERE run_id = 'r_x' AND type = 'step.model'"
    ).fetchall()
    assert len(rows) == 1
    data = json.loads(rows[0][0])
    assert data["step"] == "COMMIT"
    assert data["model_requested"] == "claude-haiku-4-5"
    assert data["model_served"] == "claude-haiku-4-5"
    assert data["cost_usd"] == 0.5
    conn.close()


def test_a_step_that_reported_no_model_records_null_not_the_request(tmp_path):
    """Negative control on the intent/observation split: no backfill.

    A version that filled `model_served` in from intent would pass every
    positive test above and erase the one signal a substitution produces.
    """
    from plimsoll import db, events
    from plimsoll.attempt import ItemAttempt
    from plimsoll.step import StepResult

    conn = db.open_db(tmp_path)
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES ('r_y', 'p', 'closed', '', 'create', 'claude-cli',"
        " 'opus', 0)"
    )
    conn.commit()
    att = ItemAttempt(
        conn=conn,
        path=events.events_path(tmp_path),
        run_id="r_y",
        item_id="i_y",
        attempt="a_y",
        root=tmp_path,
        model="opus",
        claim_id="c",
        ceiling=bounds.ItemCeiling(
            backend="claude-cli", cost_usd=None, wall_clock_s=10**9
        ),
        started_at=0,
        beat_now=lambda: 0,
    )
    att._record_step_model(
        StepResult(
            text="",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(),
            step="PREPARE",
        )
    )
    (data,) = conn.execute(
        "SELECT data FROM event WHERE type = 'step.model'"
    ).fetchone()
    parsed = json.loads(data)
    assert parsed["model_served"] is None
    assert parsed["model_requested"] == "opus"
    assert parsed["cost_usd"] is None
    conn.close()


def test_backend_control_the_route_and_tier_reach_the_operators_screen():
    """A column nothing renders is machinery nobody can reach (LATER.md).

    `progress` is where an operator looks, so the route, the model and the tier
    policy have to appear there or two runs are only comparable by opening the
    database.
    """
    from plimsoll.progress import route_line

    row = {
        "backend": "openrouter",
        "executor": "loop",
        "model": "anthropic/claude-sonnet-4.5",
        "model_tiers": '{"COMMIT": "anthropic/claude-haiku-4.5"}',
    }
    line = route_line(row)
    assert "openrouter" in line
    assert "anthropic/claude-sonnet-4.5" in line
    assert "COMMIT on anthropic/claude-haiku-4.5" in line
    # A row from before v26, and a row a caller assembled, must not crash it.
    assert "unknown" in route_line({})
    assert "tiered" not in route_line(
        {"backend": "api", "executor": "loop", "model": "m"}
    )


def test_the_tier_reaches_the_transport_and_not_only_the_record():
    """A tier that changed `Turn.model` alone would be a lie in the stream.

    `Turn.model` is carried for the record; the backend holds the model it
    sends. This asserts the executor rebinds the backend.
    """
    from plimsoll.executor import LoopExecutor
    from plimsoll.faux_backend import FauxBackend, text_response

    backend = FauxBackend(script=[text_response("done")], model="claude-opus-5")
    executor = LoopExecutor(
        backend=backend,
        model="claude-opus-5",
        step_models={"COMMIT": "claude-haiku-4-5"},
    )
    assert executor.model_for("COMMIT") == "claude-haiku-4-5"
    assert executor.model_for("EXECUTE") == "claude-opus-5"
    rebound = backend.with_model("claude-haiku-4-5")
    assert rebound.model == "claude-haiku-4-5"
    # The script and the call log are shared, so a tiered run does not restart
    # the script every time the tier changes.
    assert rebound.script is backend.script
    assert rebound.calls is backend.calls


def test_backend_control_a_backend_that_cannot_change_model_refuses_a_tier():
    """Silently running the wrong model is the failure; a raise is the fix."""
    from plimsoll.turn import ModelTierUnsupported, backend_for_model

    class Fixed:
        model = "only-this"

        def complete(self, messages, tools=None):  # pragma: no cover - never called
            raise AssertionError

    fixed = Fixed()
    assert backend_for_model(fixed, None) is fixed
    assert backend_for_model(fixed, "only-this") is fixed
    with pytest.raises(ModelTierUnsupported):
        backend_for_model(fixed, "something-else")


# --- what is not for sale ---------------------------------------------------


@pytest.mark.parametrize("call", ["EXECUTE", "INTERPRET", "PLAN", "GROWTH"])
def test_backend_control_a_proof_authoring_call_cannot_be_tiered(call):
    """A cheaper model deciding what counts as proof buys a cheaper lie."""
    with pytest.raises(tiering.UntierableCall) as caught:
        tiering.parse_step_model_args([f"{call}=claude-haiku-4-5"])
    assert call in str(caught.value)


def test_the_two_tierable_steps_are_accepted():
    assert tiering.parse_step_model_args(
        ["PREPARE=claude-haiku-4-5", "commit=claude-sonnet-5"]
    ) == {"PREPARE": "claude-haiku-4-5", "COMMIT": "claude-sonnet-5"}


def test_no_tiering_serializes_as_null_not_an_empty_object():
    """A run with no policy and a run with an empty one are different runs."""
    assert tiering.ModelPlan(base="m").to_json() is None
    assert tiering.ModelPlan(base="m", steps={"COMMIT": "c"}).to_json() == (
        '{"COMMIT": "c"}'
    )


def test_a_hand_edited_row_cannot_tier_a_call_the_cli_refuses():
    plan = tiering.ModelPlan.from_json(
        "base", '{"PLAN": "cheap", "COMMIT": "also-cheap"}'
    )
    assert plan.as_mapping() == {"COMMIT": "also-cheap"}
    assert plan.for_step("PLAN") == "base"


def test_a_damaged_tier_column_reads_as_no_policy():
    assert tiering.ModelPlan.from_json("base", "not json").as_mapping() == {}


# --- control 4: no route reaches the network --------------------------------


@pytest.fixture
def no_network(monkeypatch):
    """Make the socket layer raise, so a route that dialled out would fail.

    Asserted rather than avoided. Every route below is exercised *through* this
    fixture, so a fixture that stopped intercepting (a changed opener seam, a
    subprocess replaced by an HTTP call) surfaces here as an error rather than
    as a bill.
    """
    def refuse(*args, **kwargs):
        raise AssertionError("a test reached the network")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    return refuse


def _openrouter_body(**overrides) -> bytes:
    """A recorded-shape chat completion reply."""
    payload = {
        "id": "gen-1",
        "model": "anthropic/claude-sonnet-4.5",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "emit_spec",
                                "arguments": json.dumps(GOOD),
                            },
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 40, "cost": 0.0031},
    }
    payload.update(overrides)
    return json.dumps(payload).encode()


def test_backend_control_openrouter_never_reaches_the_network_in_tests(no_network):
    """The metered HTTP route, driven entirely through its opener seam."""
    seen: list[urllib.request.Request] = []

    def opener(request, timeout):
        seen.append(request)
        return _openrouter_body()

    backend = OpenRouterBackend(api_key="k", opener=opener)
    response = backend.complete(MESSAGES, [TOOL])
    assert len(seen) == 1
    body = json.loads(seen[0].data)
    # stdlib only: the request is built by hand, so its shape is asserted here.
    assert seen[0].get_header("Authorization") == "Bearer k"
    assert body["tools"][0]["function"]["name"] == "emit_spec"
    assert body["tools"][0]["function"]["parameters"] == TOOL["input_schema"]
    assert body["usage"] == {"include": True}
    assert response.finish_reason == "tool_calls"
    assert response.tool_calls[0].arguments == GOOD
    assert response.usage.cost_usd == pytest.approx(0.0031)
    assert response.usage.unpriced_model is False


def test_backend_control_the_cli_routes_never_reach_the_network_in_tests(
    no_network, tmp_path, monkeypatch
):
    """Both delegate routes, driven through a subprocess that is a fake."""
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("not reached in this test")

    monkeypatch.setattr(subprocess, "run", fake_run)
    backend, _ = _delegate(tmp_path, [_claude_report(json.dumps(GOOD))])
    assert backend.complete(MESSAGES, [TOOL]).tool_calls[0].arguments == GOOD
    # The Codex route's argv is built without running anything.
    argv = codex_argv(
        "codex",
        model="gpt-5.1-codex",
        cwd=tmp_path,
        last_message_path=tmp_path / "last.txt",
    )
    assert argv[:2] == ["codex", "exec"]
    assert calls == []


def test_an_openrouter_reply_with_no_cost_is_unmetered_not_free(no_network):
    """1b-15: a metering backend that reported no charge says so."""
    body = json.loads(_openrouter_body())
    body["usage"].pop("cost")
    backend = OpenRouterBackend(
        api_key="k", opener=lambda r, t: json.dumps(body).encode()
    )
    usage = backend.complete(MESSAGES, [TOOL]).usage
    assert usage.cost_usd is None
    assert usage.unpriced_model is True


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, AuthFailure),
        (403, AuthFailure),
        (429, RateLimited),
        (413, ContextOverflow),
        (500, TransientBackendError),
        (503, TransientBackendError),
        (402, OpenRouterError),
    ],
)
def test_openrouter_errors_land_on_the_response_ladder(no_network, status, expected):
    """§4's ladder can only fire if the adapter classifies (§14)."""

    def opener(request, timeout):
        raise urllib.error.HTTPError(
            "https://x", status, "boom", {}, None  # type: ignore[arg-type]
        )

    backend = OpenRouterBackend(api_key="k", opener=opener)
    with pytest.raises(expected):
        backend.complete(MESSAGES, None)


def test_an_openrouter_error_body_at_status_200_is_still_a_failure(no_network):
    """Some providers report upstream failures in the body, not the status."""
    body = json.dumps({"error": {"code": 429, "message": "rate limited"}}).encode()
    backend = OpenRouterBackend(api_key="k", opener=lambda r, t: body)
    with pytest.raises(RateLimited):
        backend.complete(MESSAGES, None)


def test_an_unparseable_tool_call_is_refused_not_emptied(no_network):
    """An `emit_checklist` with no arguments would freeze a zero-item checklist."""
    body = json.loads(_openrouter_body())
    body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{oops"
    backend = OpenRouterBackend(
        api_key="k", opener=lambda r, t: json.dumps(body).encode()
    )
    with pytest.raises(OpenRouterError):
        backend.complete(MESSAGES, [TOOL])


def test_a_missing_openrouter_key_is_an_auth_failure_not_a_crash(
    no_network, monkeypatch
):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(AuthFailure):
        OpenRouterBackend(opener=lambda r, t: b"{}").complete(MESSAGES, None)


def test_the_seam_types_never_leak_openai_shapes(no_network):
    """A caller holds `turn.py`'s types on both sides of this route."""
    from plimsoll.openrouter_backend import to_openai_messages

    history = [
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "c1", "name": "t", "arguments": {"a": 1}}],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "ok"},
    ]
    converted = to_openai_messages(history)
    # Arguments cross as a JSON *string* here, not an object.
    assert converted[1]["tool_calls"][0]["function"]["arguments"] == '{"a": 1}'
    assert converted[2] == {"role": "tool", "tool_call_id": "c1", "content": "ok"}


# --- the Codex route --------------------------------------------------------


def test_codex_argv_matches_the_installed_cli_help():
    """Every flag this route emits is one ``codex exec --help`` documents.

    Skipped where Codex is not installed, because the assertion is about *that*
    binary. Reading help is local and costs nothing; it is the one probe this
    route can make without spending a token.
    """
    try:
        proc = subprocess.run(
            ["codex", "exec", "--help"], capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        pytest.skip("codex is not installed on this machine")
    if proc.returncode != 0:
        pytest.skip("codex exec --help did not succeed")
    help_text = proc.stdout
    argv = codex_argv(
        "codex",
        model="gpt-5.1-codex",
        cwd="/tmp",
        last_message_path="/tmp/x",
        session_id="s",
        output_schema_path="/tmp/s.json",
    )
    for flag in [a for a in argv if a.startswith("--")]:
        assert flag in help_text, f"{flag} is not in `codex exec --help`"
    # The two positional facts the argv depends on.
    assert "resume" in help_text
    assert "read-only, workspace-write, danger-full-access" in help_text
    # The prompt arrives on stdin, and the argv says so with `-` rather than
    # relying on an inference only the non-resume subcommand documents.
    assert argv[-1] == "-"
    assert "is used, read from stdin" in help_text or "read from stdin" in help_text


def test_backend_control_codex_commit_step_gets_no_write_sandbox():
    """The one statement `STEP_TOOLS` makes that crosses into any delegate.

    COMMIT declares no tools, runs in the run root after the receipt gate has
    passed, and a session that could still mutate that tree would invalidate
    the verify it reports on. Read off the table, so adding a tool to COMMIT
    stops this restricting it.
    """
    assert step_tools.codex_sandbox_for("COMMIT") == "read-only"
    assert step_tools.codex_sandbox_for("EXECUTE") == "workspace-write"
    assert step_tools.codex_sandbox_for("PREPARE") == "workspace-write"


def test_codex_argv_resumes_within_an_attempt_and_never_across_one():
    fresh = codex_argv("codex", model="m", cwd="/w", last_message_path="/w/l")
    resumed = codex_argv(
        "codex", model="m", cwd="/w", last_message_path="/w/l", session_id="sess-1"
    )
    assert "resume" not in fresh
    assert resumed[1:4] == ["exec", "resume", "sess-1"]


def test_codex_event_stream_yields_usage_and_the_session_id():
    stream = "\n".join(
        [
            json.dumps({"type": "thread.started", "thread_id": "th_1"}),
            "not json at all",
            json.dumps({"type": "turn.started"}),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": "did it"},
                }
            ),
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": 100,
                        "cached_input_tokens": 20,
                        "output_tokens": 7,
                    },
                }
            ),
        ]
    )
    run = parse_events(stream)
    assert run.session_id == "th_1"
    assert run.usage.input_tokens == 100
    assert run.text == "did it"
    assert run.failed is None


def test_an_unknown_codex_event_vocabulary_degrades_rather_than_failing():
    """The step's text comes from `--output-last-message`, not from this."""
    run = parse_events(json.dumps({"type": "something.new", "payload": 1}))
    assert run.usage is None
    assert run.session_id is None
    assert run.failed is None


def test_a_codex_turn_failure_at_exit_zero_is_not_a_successful_step():
    run = parse_events(
        json.dumps({"type": "turn.failed", "error": {"message": "model refused"}})
    )
    assert run.failed == "model refused"


def test_a_codex_step_reports_null_cost_because_it_is_a_subscription():
    """SCHEMA.md: NULL is honest on a subscription; 0.0 is a lie."""
    from plimsoll.codex_backend import CodexUsage, _usage

    usage = _usage(
        __import__("plimsoll.codex_backend", fromlist=["CodexRun"]).CodexRun(
            text="t",
            session_id=None,
            usage=CodexUsage(
                input_tokens=10, cached_input_tokens=5, output_tokens=2
            ),
            failed=None,
        ),
        "gpt-5.1-codex",
    )
    assert usage.cost_usd is None
    assert usage.unpriced_model is False
    assert usage.prompt_tokens == 15


def test_backend_control_a_delegate_route_cannot_see_a_metered_key():
    """`safety.delegate_env` strips every metered credential, not only two.

    A CLI on a subscription that can see a metered key may bill the key, and
    the run row would say `codex-cli`, a subscription id, so `bounds` gives it
    a wall-clock ceiling and no dollar cap at all, over a run charging a card.
    """
    env = safety.delegate_env(
        {
            "ANTHROPIC_API_KEY": "a",
            "CLAUDE_API_KEY": "b",
            "OPENAI_API_KEY": "c",
            "OPENROUTER_API_KEY": "d",
            "SSH_AUTH_SOCK": "/tmp/agent",
            "PATH": "/usr/bin",
        }
    )
    assert "OPENAI_API_KEY" not in env
    assert "OPENROUTER_API_KEY" not in env
    assert "ANTHROPIC_API_KEY" not in env
    assert "SSH_AUTH_SOCK" not in env
    assert env["PATH"] == "/usr/bin"


# --- the registry itself ----------------------------------------------------


def test_every_route_declares_the_four_facts_the_harness_asks_for():
    for route in routes.ROUTES.values():
        assert route.executor_kind in ("loop", "delegate")
        assert isinstance(route.native_tool_calls, bool)
        assert isinstance(route.metered, bool)
        assert route.default_model
        assert route.description


def test_route_selection_prefers_a_credential_it_actually_has():
    """The concrete bug the registry fixes: OPENROUTER_API_KEY used to select
    the loop executor, which then built an *Anthropic* backend."""
    assert routes.select({"OPENROUTER_API_KEY": "k"}).id == "openrouter"
    assert routes.select({"ANTHROPIC_API_KEY": "k"}).id == "api"
    assert routes.select({"ANTHROPIC_API_KEY": "k", "OPENROUTER_API_KEY": "k"}).id == "api"
    assert routes.select({}).id == "claude-cli"
    assert routes.select({"ANTHROPIC_API_KEY": ""}).id == "claude-cli"


def test_an_untiered_loop_route_still_builds_no_executor_of_its_own():
    """Byte-identity with the pre-seam path is preserved where nothing asked
    for anything new."""
    assert routes.build_executor(routes.ROUTES["api"], model="m") is None
    tiered = routes.build_executor(
        routes.ROUTES["api"], model="m", step_models={"COMMIT": "c"}, backend=object()
    )
    assert tiered is not None
    assert tiered.step_models == {"COMMIT": "c"}


class TestTheFrontDoor:
    """`plimsoll run` driven from argv, minus the network and the loop.

    Everything above is a unit. This project's characteristic failure is a
    mechanism that is correct, covered and reached by nothing (LATER.md,
    "unreachable machinery"), so the route and the tier are asserted from the
    command line an operator actually types, not from the functions underneath.
    """

    PROMPT = "Build one text artifact, out1.txt, stating it was built."

    def _spec_call(self) -> dict:
        return {
            "goal": "One text artifact exists: out1.txt.",
            "mode": "closed",
            "mode_reason": "the end state is one enumerable file",
            "acceptance": [
                {"criterion": "the artifact exists", "command": "test -f out1.txt"}
            ],
            "scope": ["one text file at the project root"],
            "out_of_scope": ["anything beyond that file"],
            "environment": [
                {"fact": "posix shell available", "probe": "sh -c 'exit 0'"}
            ],
            "assumptions": [],
        }

    def _checklist_call(self) -> dict:
        return {
            "items": [
                {
                    "statement": "write out1.txt",
                    "kind": "build",
                    "owner": "agent",
                    "bears_on": "the whole goal",
                    "deps": [],
                    "verify": [
                        {
                            "command": "test -f out1.txt",
                            "negative_control": "test ! -f out1.txt",
                        }
                    ],
                }
            ]
        }

    def _drive(self, tmp_path, monkeypatch, capsys, run_id, extra):
        from plimsoll import cli
        from plimsoll.faux_backend import FauxBackend, tool_call_response

        monkeypatch.setattr(cli, "run_loop", lambda *a, **k: "goal_verified")
        backend = FauxBackend(
            script=[
                tool_call_response([("emit_spec", self._spec_call())]),
                tool_call_response([("emit_checklist", self._checklist_call())]),
            ],
            model="anthropic/claude-sonnet-4.5",
        )
        monkeypatch.setattr(
            "plimsoll.openrouter_backend.OpenRouterBackend", lambda **kw: backend
        )
        root = tmp_path / "project"
        root.mkdir(parents=True, exist_ok=True)
        code = cli.main(
            ["run", str(root), "--prompt", self.PROMPT, "--run-id", run_id, *extra]
        )
        return code, root, capsys.readouterr().out

    def test_backend_control_the_route_and_the_tier_land_on_the_run_row(
        self, no_network, tmp_path, monkeypatch, capsys
    ):
        """The whole point of recording them: two runs stay comparable."""
        from plimsoll.db import open_db

        run_id = "r_routefront1"
        code, root, out = self._drive(
            tmp_path,
            monkeypatch,
            capsys,
            run_id,
            [
                "--route",
                "openrouter",
                "--step-model",
                "COMMIT=anthropic/claude-haiku-4.5",
            ],
        )
        assert code == 0
        conn = open_db(root)
        try:
            backend_id, model, tiers, executor = conn.execute(
                "SELECT backend, model, model_tiers, executor FROM run WHERE id = ?",
                (run_id,),
            ).fetchone()
        finally:
            conn.close()
        assert backend_id == "openrouter"
        assert model == "anthropic/claude-sonnet-4.5"
        assert json.loads(tiers) == {"COMMIT": "anthropic/claude-haiku-4.5"}
        # OpenRouter is a loop route: the harness owns the tool loop.
        assert executor == "loop"
        # And the operator is told, at the moment they launch.
        assert "route=openrouter" in out
        assert "COMMIT:anthropic/claude-haiku-4.5" in out

    def test_backend_control_a_usd_ceiling_on_a_cli_route_is_refused_from_argv(
        self, no_network, tmp_path, monkeypatch, capsys
    ):
        """Refused before the directory, the repo or the database exists."""
        from plimsoll import cli

        root = tmp_path / "nothing-here"
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                self.PROMPT,
                "--route",
                "codex-cli",
                "--ceiling-unit",
                "usd",
                "--ceiling-value",
                "50",
            ]
        )
        assert code != 0
        assert not root.exists()
        assert "charges in" in capsys.readouterr().err

    def test_backend_control_an_untierable_step_is_refused_from_argv(
        self, no_network, tmp_path, capsys
    ):
        from plimsoll import cli

        root = tmp_path / "nothing-here-either"
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                self.PROMPT,
                "--step-model",
                "PLAN=cheap-model",
            ]
        )
        assert code != 0
        assert not root.exists()
        assert "counts as proof" in capsys.readouterr().err

    def test_a_route_and_an_executor_that_disagree_are_refused(
        self, no_network, tmp_path, capsys
    ):
        from plimsoll import cli

        root = tmp_path / "still-nothing"
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                self.PROMPT,
                "--route",
                "codex-cli",
                "--executor",
                "loop",
            ]
        )
        assert code != 0
        assert not root.exists()
        assert "Drop one" in capsys.readouterr().err


def test_backend_control_a_report_only_read_never_stops_a_resume():
    """`cmd_resume` reports four things about the regime; none may crash it.

    A row from a database predating a column, and a row a test assembled to
    drive one function, both turn up here: `test_commit_integrity` and
    `test_resume_parallel` build a `run` table with four columns. Reading the
    new `backend` and `model_tiers` off such a row directly raised `KeyError`
    and made a resumable run unresumable, which is a *report* breaking the
    thing it reports on.
    """
    import sqlite3 as _sqlite3

    from plimsoll.cli import _recorded_field

    conn = _sqlite3.connect(":memory:")
    conn.row_factory = _sqlite3.Row
    conn.execute("CREATE TABLE run (id TEXT, model TEXT)")
    conn.execute("INSERT INTO run VALUES ('r_1', 'opus')")
    row = conn.execute("SELECT * FROM run").fetchone()
    assert _recorded_field(row, "backend", "unknown") == "unknown"
    assert _recorded_field(row, "model_tiers") is None
    assert _recorded_field(row, "model") == "opus"
    conn.close()


def test_the_detached_child_resolves_its_route_most_specific_source_first():
    """`--route`, then the run row, then `--executor`, then the environment.

    The row beats `--executor` deliberately: `cmd_resume` passes `--executor
    loop` alongside the row, and `loop` maps onto `api`, so ranking the flag
    higher would move an OpenRouter run onto Anthropic at its first resume and
    change what its numbers mean halfway through.
    """
    from plimsoll.detached import _resolve_route

    assert _resolve_route("codex-cli", "api", "loop").id == "codex-cli"
    assert _resolve_route(None, "openrouter", "loop").id == "openrouter"
    assert _resolve_route(None, None, "delegate").id == "claude-cli"
    assert _resolve_route(None, "an-id-nobody-declared", "loop").id == "api"


def test_the_codex_route_is_a_delegate_not_a_third_executor_kind():
    """`run.executor`'s CHECK admits two values; a second CLI needs no third."""
    assert routes.ROUTES["codex-cli"].executor_kind == "delegate"
    assert routes.ROUTES["codex-cli"].native_tool_calls is False
    assert routes.ROUTES["openrouter"].native_tool_calls is True
