"""PLAN's turn is recorded against the model the run actually chose.

`cmd_run` resolves `--model` once and hands it to everything it starts: the
backend, the executor, the run row, INTERPRET, the loop. It did not hand it to
`plan_until_accepted`, which takes `model: str = "faux-1"` and passes it
through to `plan`, so PLAN's `Turn` recorded `faux-1` on every live run — for
the single most consequential model call the harness makes, the one that
decides what the run will do at all.

Two things this was *not*, both established by the tests below rather than
assumed, because the size of a defect is part of the report:

- The **cost is untouched.** `Turn` does not select a model; the backend does
  (`LiveBackend(model=model)`), and it is the backend that prices its own
  reply. `PlanResult.usage.model` and `usage.cost_usd` both come off the
  response, so the metering has always been truthful.
- Nothing in `plan()` reads `Turn.model` back, so the wrong value was, today,
  visible nowhere at all. That is what let it survive: not a wrong number in a
  report, but a fact recorded wrongly at a seam no consumer has reached yet —
  `loop.run_step` is the one that does read `turn.model` (its `transport.retry`
  events and its failover), so the preamble was one caller away from making it
  matter.

INTERPRET was checked for the same defect and does not have it: `cmd_run`
passes `model=model` there. It is asserted here anyway, since the two calls sit
eleven lines apart and the thing that went wrong is a caller forgetting one.

Driven through `cli.main(argv)` rather than `plan()` directly, for the reason
`test_replan_on_refusal.py` gives at length: a value plumbed correctly by
everything except the front door is the failure being fixed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plimsoll import cli
from plimsoll import interpret as interpret_mod
from plimsoll import plan as plan_mod
from plimsoll.db import open_db
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.turn import Turn

RUN_ID = "r_model0000001"
NOW = 1_753_747_200
FROZEN_AT = datetime(2026, 8, 2, 0, 0, 0, tzinfo=UTC)
PROMPT = "Build one text artifact, out1.txt, stating it was built."

# Neither of these is `cli.DEFAULT_LOOP_MODEL`, so an assertion that passed by
# agreeing with a default would fail here.
LIVE_MODEL = "claude-opus-4-8"
OTHER_MODEL = "claude-haiku-4-5"


def _spec_call() -> dict:
    return {
        "goal": "One text artifact exists: out1.txt.",
        "mode": "closed",
        "mode_reason": "the end state is one enumerable file",
        "acceptance": [
            {"criterion": "the artifact exists", "command": "test -f out1.txt"}
        ],
        "scope": ["one text file at the project root"],
        "out_of_scope": ["anything beyond that file"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


def _checklist_call() -> dict:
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


# The backend's own reply, deliberately unlike anything the Turn is told: this
# is what proves the cost and the served model come off the response rather
# than off `Turn.model`.
BACKEND_REPORTED_MODEL = "served-by-the-backend"
BACKEND_REPORTED_COST = 0.4242


def _script() -> list:
    return [
        tool_call_response(
            [("emit_spec", _spec_call())],
            model=BACKEND_REPORTED_MODEL,
            cost_usd=BACKEND_REPORTED_COST,
        ),
        tool_call_response(
            [("emit_checklist", _checklist_call())],
            model=BACKEND_REPORTED_MODEL,
            cost_usd=BACKEND_REPORTED_COST,
        ),
    ]


class _FixedDatetime:
    @staticmethod
    def now(tz=None):  # noqa: ARG004 - signature match, value fixed
        return FROZEN_AT


@pytest.fixture
def cli_run(monkeypatch):
    """Drive `plimsoll run`, recording the model every preamble `Turn` is built with.

    The spy wraps the constructor rather than the class, so a real `Turn` still
    does the work: what is under test is the argument, and a stub that never
    completed a turn would pass whatever the caller sent it.
    """
    monkeypatch.setattr(cli, "datetime", _FixedDatetime)
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: float(NOW)))
    monkeypatch.setattr(cli, "run_loop", lambda *a, **k: "goal_verified")

    seen: dict[str, list[str]] = {"interpret": [], "plan": []}

    def _spy(module, stage):
        def make(**kwargs):
            seen[stage].append(kwargs["model"])
            return Turn(**kwargs)

        monkeypatch.setattr(module, "Turn", make)

    _spy(interpret_mod, "interpret")
    _spy(plan_mod, "plan")

    def run(root, *extra):
        backend = FauxBackend(script=_script())
        monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
        root.mkdir(parents=True, exist_ok=True)
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                PROMPT,
                "--executor",
                "loop",
                "--run-id",
                RUN_ID,
                *extra,
            ]
        )
        return code, seen

    return run


def _run_row_model(root) -> str:
    conn = open_db(root)
    try:
        (model,) = conn.execute(
            "SELECT model FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
    finally:
        conn.close()
    return model


def test_plan_records_the_run_s_model_not_the_faux_default(tmp_path, cli_run):
    """The defect, from the front door.

    `faux-1` asserted absent by name as well: this was one missing keyword
    silently taking a default, and a positive check alone would pass again if
    the default were ever reintroduced under another name.
    """
    root = tmp_path / "project"
    code, seen = cli_run(root, "--model", LIVE_MODEL)

    assert code == 0
    assert seen["plan"] == [LIVE_MODEL]
    assert "faux-1" not in seen["plan"]


def test_interpret_was_never_wrong_and_stays_right(tmp_path, cli_run):
    """The other preamble model call, checked rather than assumed.

    `cmd_run` has always passed `model=` here. Asserted because the two calls
    are eleven lines apart and the defect was a caller forgetting one of them.
    """
    root = tmp_path / "project"
    _, seen = cli_run(root, "--model", LIVE_MODEL)

    assert seen["interpret"] == [LIVE_MODEL]


def test_every_preamble_turn_agrees_with_the_run_row(tmp_path, cli_run):
    """Stated as a property, so a third preamble call cannot be forgotten too.

    The run row is the recorded answer to "which model ran this"; a turn that
    disagrees with it makes the row a claim rather than a record. Asserted
    against the row rather than the flag so it also covers the defaulted case.
    """
    root = tmp_path / "project"
    _, seen = cli_run(root, "--model", LIVE_MODEL)

    recorded = _run_row_model(root)
    assert recorded == LIVE_MODEL
    turns = seen["interpret"] + seen["plan"]
    assert turns, "the preamble made at least one model call"
    assert set(turns) == {recorded}


def test_a_different_flag_moves_plan_s_recorded_model_control(tmp_path, cli_run):
    """The control: the same assertion, negated, through the same machinery.

    A fix that hardcoded a model, or a spy reading the wrong thing, would leave
    the test above green while the flag did nothing. Here the flag names a
    different model and the recorded value must follow it and must *not* be the
    one the other tests assert.
    """
    root = tmp_path / "project"
    code, seen = cli_run(root, "--model", OTHER_MODEL)

    assert code == 0
    assert seen["plan"] == [OTHER_MODEL]
    assert LIVE_MODEL not in seen["plan"]
    assert _run_row_model(root) == OTHER_MODEL


def test_the_recorded_cost_was_never_affected_only_the_name(tmp_path):
    """The scope of the defect: the metering was truthful throughout.

    `Turn` does not select a model — the backend is constructed with one and
    prices its own reply — so `usage.model` and `usage.cost_usd` come off the
    response and never off `Turn.model`. Driven with a deliberately wrong
    `model=`: the usage must still report what the backend said, which is what
    makes "the ledger was wrong" the one claim about this defect that does not
    hold.
    """
    root = tmp_path / "project"
    root.mkdir()
    conn = open_db(root)
    try:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, ?, 'closed', 'g', 'create', 'api', ?, ?)",
            (RUN_ID, PROMPT, LIVE_MODEL, NOW),
        )
        conn.commit()
        backend = FauxBackend(script=_script())
        interp = interpret_mod.interpret(
            PROMPT,
            [],
            backend,
            conn,
            run_id=RUN_ID,
            root=root,
            generated_at="2026-08-02T00:00:00Z",
            recorded_at=NOW,
            model="a-model-nobody-selected",
        )
        result = plan_mod.plan(
            PROMPT,
            interp,
            backend,
            conn,
            run_id=RUN_ID,
            root=root,
            generated_at="2026-08-02T00:00:00Z",
            created_at=NOW,
            model="a-model-nobody-selected",
        )
    finally:
        conn.close()

    for usage in (interp.usage, result.usage):
        assert usage.model == BACKEND_REPORTED_MODEL
        assert usage.cost_usd == BACKEND_REPORTED_COST
        assert usage.model != "a-model-nobody-selected"
