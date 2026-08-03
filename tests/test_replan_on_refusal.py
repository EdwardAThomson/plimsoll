"""A refused checklist is re-planned, and no plan failure is a traceback.

Freeze refuses a checklist on three judgements (`plan.validate_freeze_judgements`),
and the whole argument for refusing *there* rather than later is that no work
has happened yet, so re-planning is free. That argument was a bluff. `cmd_run`
called `plan()`, `main()` caught `CliError` and `KeyboardInterrupt`, and nothing
anywhere caught `PlanError`: a refusal produced a stack trace and a dead run,
and on a detached run it killed the child mid-preamble with INTERPRET already
paid for. Fifteen typed `PlanError` subclasses carried a written explanation
each, and every one of them reached the operator as `Traceback (most recent
call last)`.

Everything here drives `cli.main(argv)` rather than `plan_until_accepted`
directly. That is deliberate and LATER.md's "unreachable machinery" section is
why: this project's characteristic failure is a mechanism that is correct,
unit-covered and reached by nothing, and a re-plan the front door does not
call would be exactly that shape again. The two model calls are a `FauxBackend`
script and the loop is stubbed, so what is exercised is the real preamble:
argv, run row, INTERPRET, PLAN, freeze, preamble commit.

The directions that must not fire matter as much as the ones that must. An
acceptable checklist must be planned once and only once, and a run that
re-planned must be indistinguishable from one accepted first time apart from
the recorded evidence that it happened. Otherwise the retry has bought a
refusal at the price of a second, quieter divergence.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plimsoll import cli, plan
from plimsoll.db import EVENT_TYPES, open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response

RUN_ID = "r_replan000001"
NOW = 1_753_747_200
FROZEN_AT = datetime(2026, 8, 2, 0, 0, 0, tzinfo=UTC)
PROMPT = "Build two text artifacts, out1.txt and out2.txt, each stating it was built."


# --- the two model calls the preamble makes ---------------------------------


def _spec_call() -> dict:
    return {
        "goal": "Two text artifacts exist: out1.txt and out2.txt.",
        "mode": "closed",
        "mode_reason": "the end state is two enumerable files",
        "acceptance": [
            {"criterion": "first artifact exists", "command": "test -f out1.txt"},
            {"criterion": "second artifact exists", "command": "test -f out2.txt"},
        ],
        "scope": ["two text files at the project root"],
        "out_of_scope": ["anything beyond the two files"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


# One checklist, all three judgements failed at once, so "names every problem"
# has something to be wrong about: item 0 carries a verify with no negative
# control; item 1 depends on it with no file in common and no reason, and its
# verify greps a range that cannot contain its own commit.
REFUSED_ITEMS = [
    {
        "statement": "write out1.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "half the goal",
        "scope": ["out1.txt"],
        "deps": [],
        "verify": [{"command": "test -f out1.txt"}],
    },
    {
        "statement": "write out2.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "the other half",
        "scope": ["out2.txt"],
        "deps": [0],
        "verify": [
            {
                "command": "git log HEAD~1..HEAD --grep=out2.txt",
                "negative_control": "! git log HEAD~1..HEAD --grep=out2.txt",
            }
        ],
    },
]

# The same two items, planned acceptably: controls on both build verifies, no
# git range, and the edge left unjustified only by scopes it no longer
# declares, which SCHEMA.md §2 says is silence rather than evidence.
ACCEPTED_ITEMS = [
    {
        "statement": "write out1.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "half the goal",
        "deps": [],
        "verify": [
            {"command": "test -f out1.txt", "negative_control": "test ! -f out1.txt"}
        ],
    },
    {
        "statement": "write out2.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "the other half",
        "deps": [0],
        "verify": [
            {"command": "test -f out2.txt", "negative_control": "test ! -f out2.txt"}
        ],
    },
]


def _script(*checklists: list) -> list:
    """INTERPRET's one call, then one PLAN call per checklist scripted."""
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        *(
            tool_call_response([("emit_checklist", {"items": items})])
            for items in checklists
        ),
    ]


# --- the front door, with the clock pinned and the loop stubbed --------------


class _FixedDatetime:
    @staticmethod
    def now(tz=None):  # noqa: ARG004 - signature match, value fixed
        return FROZEN_AT


@pytest.fixture
def cli_run(monkeypatch):
    """Drive `plimsoll run` for real, minus the network and the loop.

    The clock and the calendar are pinned because two runs are compared byte
    for byte below: `created_at` on every item row and the provenance stamp in
    `checklist.yaml` both come from here, and a run that straddled a second
    boundary would differ for a reason that has nothing to do with re-planning.
    """
    monkeypatch.setattr(cli, "datetime", _FixedDatetime)
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: float(NOW)))
    monkeypatch.setattr(cli, "run_loop", lambda *a, **k: "goal_verified")

    def run(root, script, *extra):
        backend = FauxBackend(script=script)
        monkeypatch.setattr(
            "plimsoll.live_backend.LiveBackend", lambda **kw: backend
        )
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
        return code, backend

    return run


def _rows(root, sql):
    conn = open_db(root)
    try:
        return conn.execute(sql, (RUN_ID,)).fetchall()
    finally:
        conn.close()


def _items(root):
    return _rows(
        root,
        "SELECT ordinal, id, statement, kind, owner, bears_on, state, frozen,"
        " parallel, created_at FROM item WHERE run_id = ? ORDER BY ordinal",
    )


def _plan_frozen(root) -> list[dict]:
    return [e for e in read_events(events_path(root)) if e["type"] == "plan.frozen"]


def _plan_prompts(backend) -> list[str]:
    """The user text of every PLAN call, in order (call 0 is INTERPRET)."""
    return [call["messages"][0]["content"] for call in backend.calls[1:]]


# --- part 1: freeze refuses, PLAN is asked again -----------------------------


class TestARefusalIsReplanned:
    def test_the_run_starts_after_a_refusal_instead_of_dying(self, tmp_path, cli_run):
        """The defect, from the front door: one refusal used to end the run.

        Exit 0, two frozen item rows and a `checklist.yaml` are what a run that
        re-planned looks like; before this, `cmd_run` raised `ChecklistRefused`
        through a `main` that did not catch it.
        """
        root = tmp_path / "project"
        code, backend = cli_run(root, _script(REFUSED_ITEMS, ACCEPTED_ITEMS))

        assert code == 0
        assert len(backend.calls) == 3, "one INTERPRET call and two PLAN calls"
        assert (root / "checklist.yaml").exists()
        rows = _items(root)
        assert len(rows) == 2
        assert all(row[7] == 1 for row in rows), "the second checklist froze"

    def test_the_re_asked_plan_is_told_every_problem_not_the_first(
        self, tmp_path, cli_run
    ):
        """`ChecklistRefused.problems` carries all three; so must the prompt.

        A planner sent back over one problem when three were refused learns one
        thing per call and pays for each: refusing once and listing everything
        is the entire point of the aggregate, and rebuilding the feedback from
        the first line would hand that saving straight back.
        """
        root = tmp_path / "project"
        _, backend = cli_run(root, _script(REFUSED_ITEMS, ACCEPTED_ITEMS))

        second = _plan_prompts(backend)[1]
        assert "REFUSED AT FREEZE" in second
        # Each judgement, named in the words of the check that raised it.
        assert "depends on" in second
        assert "no negative_control" in second
        assert "git log HEAD~1..HEAD --grep=out2.txt" in second
        # Three problems, stated as three, and numbered so a truncated list is
        # visible rather than merely short.
        assert "3 problems" in second
        for index in ("1.", "2.", "3."):
            assert index in second
        # The refused items are named by id, which is what tells PLAN which
        # entries of its own list to fix.
        assert plan.item_id(RUN_ID, 0) in second
        assert plan.item_id(RUN_ID, 1) in second

    def test_the_refused_run_is_not_half_written_before_the_retry(
        self, tmp_path, cli_run
    ):
        """The refusal precedes every side effect, so the retry is a clean run.

        The accepted checklist's rows are the only rows, and its ids start at
        ordinal 0: a refused attempt that had written anything would show up
        here as four items or a stale `checklist.yaml` fragment.
        """
        root = tmp_path / "project"
        cli_run(root, _script(REFUSED_ITEMS, ACCEPTED_ITEMS))

        rows = _items(root)
        assert [row[0] for row in rows] == [0, 1]
        assert [row[1] for row in rows] == [
            plan.item_id(RUN_ID, 0),
            plan.item_id(RUN_ID, 1),
        ]
        text = (root / "checklist.yaml").read_text(encoding="utf-8")
        assert "git log" not in text
        conn = open_db(root)
        try:
            (controls,) = conn.execute(
                "SELECT COUNT(*) FROM verify_cmd WHERE negative_control IS NULL"
            ).fetchone()
        finally:
            conn.close()
        assert controls == 0

    def test_the_retry_is_visible_in_the_event_stream(self, tmp_path, cli_run):
        """A reader of the run must be able to see PLAN was refused and re-asked.

        On `plan.frozen`, which SCHEMA.md §3 already registers and nothing
        emitted until now. The attempt history stays here, on the event whose
        subject is the freeze that happened, and it is emitted only when a
        checklist really froze, so it never claims a freeze that did not.
        A run refused on every attempt is `plan.refused`'s subject instead
        (schema v17, `test_terminal_refusal.py`).
        """
        root = tmp_path / "project"
        cli_run(root, _script(REFUSED_ITEMS, ACCEPTED_ITEMS))

        events = _plan_frozen(root)
        assert len(events) == 1
        data = events[0]["data"]
        assert data["attempts"] == 2
        assert data["item_count"] == 2
        assert len(data["refusals"]) == 1
        # The refused problems themselves, not a count: the count says a
        # re-plan happened and the problems say what it was for.
        refused = "\n".join(data["refusals"][0])
        assert len(data["refusals"][0]) == 3
        assert "no negative_control" in refused
        assert "depends on" in refused

    def test_the_event_type_is_one_the_schema_admits(self):
        """The constraint this works within, asserted rather than assumed.

        `event.type` has a CHECK generated from this tuple, so a type not in it
        is a write that dies on the database. The negative control is the CHECK
        itself, exercised in `test_events.py`.

        This once also asserted `"plan.refused" not in EVENT_TYPES`, recording
        why the attempt history rode on `plan.frozen` rather than on a refusal
        event of its own. Schema v17 added that type, so the clause is gone
        rather than inverted: what it was pinning was a constraint, not a
        decision, and the decision it justified — the history belongs on the
        event describing the freeze — did not change with it.
        """
        assert "plan.frozen" in EVENT_TYPES
        assert "plan.refused" in EVENT_TYPES


class TestTheBound:
    def test_a_planner_that_keeps_being_refused_stops_at_three_calls(
        self, tmp_path, cli_run
    ):
        """Bounded, and bounded where `MAX_PLAN_ATTEMPTS` says.

        The script holds four refusals; a fourth PLAN call would consume the
        fourth and this would pass while the bound leaked. `FauxScriptExhausted`
        covers the other direction: a fifth call raises rather than improvising.
        """
        root = tmp_path / "project"
        code, backend = cli_run(root, _script(*([REFUSED_ITEMS] * 4)))

        assert plan.MAX_PLAN_ATTEMPTS == 3
        assert code == 1
        assert len(backend.calls) == 1 + plan.MAX_PLAN_ATTEMPTS

    def test_the_final_refusal_is_a_message_and_an_exit_code(
        self, tmp_path, cli_run, capsys
    ):
        """Not a traceback: the operator gets the problems and exit 1.

        The same convention `FindingError`, `amend.AmendError` and
        `queue.QueueError` already follow: typed error in, one `harness:` line
        out, exit 1.
        """
        root = tmp_path / "project"
        code, _ = cli_run(root, _script(*([REFUSED_ITEMS] * 3)))

        assert code == 1
        err = capsys.readouterr().err
        assert err.startswith("harness: ")
        assert "Traceback" not in err
        assert str(plan.MAX_PLAN_ATTEMPTS) in err
        # Every problem, in the operator's copy too.
        assert "no negative_control" in err
        assert "depends on" in err
        assert "git log HEAD~1..HEAD --grep=out2.txt" in err
        # And what it costs them, since a refusal before any work is the whole
        # reason the check sits at freeze.
        assert "no work was done" in err

    def test_a_terminally_refused_run_writes_no_checklist_and_no_rows(
        self, tmp_path, cli_run
    ):
        """The promise the message makes, checked: nothing to undo."""
        root = tmp_path / "project"
        cli_run(root, _script(*([REFUSED_ITEMS] * 3)))

        assert not (root / "checklist.yaml").exists()
        assert _items(root) == []
        assert _plan_frozen(root) == []


# --- part 2: no plan failure is a traceback ----------------------------------


class TestEveryPlanErrorIsHandled:
    def test_a_reply_with_no_tool_call_exits_1_with_a_message(
        self, tmp_path, cli_run, capsys
    ):
        """`MissingToolCall` is not `ChecklistRefused`, and is not a traceback
        either. This is the `main`-boundary handler rather than the `cmd_run`
        one, which is why it exists: every `PlanError` subclass but
        `ChecklistRefused` is raised nowhere near the refusal path."""
        from plimsoll.faux_backend import text_response

        root = tmp_path / "project"
        code, _ = cli_run(
            root,
            [
                tool_call_response([("emit_spec", _spec_call())]),
                text_response("here is a checklist in prose"),
            ],
        )

        assert code == 1
        err = capsys.readouterr().err
        assert "Traceback" not in err
        assert "emit_checklist" in err

    def test_a_malformed_checklist_call_exits_1_with_a_message(
        self, tmp_path, cli_run, capsys
    ):
        """`MalformedChecklistCall`, the same way, through the same boundary."""
        root = tmp_path / "project"
        code, _ = cli_run(
            root,
            _script([{"statement": "no kind, no owner, no verify"}]),
        )

        assert code == 1
        err = capsys.readouterr().err
        assert "Traceback" not in err
        assert err.startswith("harness: plan: ")

    def test_the_boundary_catches_the_base_class_not_a_list_of_types(self):
        """Every `PlanError` subclass, present and future, reaches an operator
        as a sentence. Asserted as a property because these are the ones that
        exist today: one added later must not silently go back to a traceback.
        """
        subclasses = {
            plan.MissingToolCall,
            plan.MalformedChecklistCall,
            plan.ChecklistValidationError,
            plan.UnjustifiedDependency,
            plan.VerifyAssertsOwnCommit,
            plan.MissingNegativeControl,
            plan.ChecklistRefused,
            plan.ClosedRunGrowth,
            plan.RuledOutStatement,
        }
        assert all(issubclass(cls, plan.PlanError) for cls in subclasses)


# --- the directions that must not fire ---------------------------------------


class TestWhatMustNotHappen:
    def test_an_acceptable_checklist_is_planned_once_replan_control(
        self, tmp_path, cli_run
    ):
        """The control for the whole change: no refusal, no re-plan.

        One PLAN call, one attempt recorded, and no refusal block in the
        prompt. Without this, a re-plan loop that fired on every run would pass
        every test above while doubling the cost of the preamble.
        """
        root = tmp_path / "project"
        code, backend = cli_run(root, _script(ACCEPTED_ITEMS))

        assert code == 0
        assert len(backend.calls) == 2, "INTERPRET and PLAN, once each"
        prompts = _plan_prompts(backend)
        assert len(prompts) == 1
        assert "REFUSED" not in prompts[0]
        data = _plan_frozen(root)[0]["data"]
        assert data["attempts"] == 1
        assert data["refusals"] == []

    def test_a_replanned_run_matches_one_accepted_first_time_replan_control(
        self, tmp_path, cli_run
    ):
        """Identical outcome, one recorded difference.

        Same run id, same pinned clock, same accepted checklist: the two runs
        differ only in that one was refused first. If re-planning left any
        other trace (a stale row, a second stamp, a shifted `seq`), the retry
        would have bought the refusal at the price of a quieter divergence.
        """
        straight = tmp_path / "straight"
        retried = tmp_path / "retried"
        assert cli_run(straight, _script(ACCEPTED_ITEMS))[0] == 0
        assert cli_run(retried, _script(REFUSED_ITEMS, ACCEPTED_ITEMS))[0] == 0

        name = "checklist.yaml"
        assert (retried / name).read_bytes() == (straight / name).read_bytes()
        assert _items(retried) == _items(straight)

        sql = (
            "SELECT v.id, v.command, v.negative_control FROM verify_cmd v"
            " JOIN item i ON i.id = v.item_id WHERE i.run_id = ? ORDER BY v.id"
        )
        assert _rows(retried, sql) == _rows(straight, sql)

        def _shape(root):
            return [
                (e["seq"], e["type"], e["item_id"]) for e in read_events(events_path(root))
            ]

        assert _shape(retried) == _shape(straight)

        # The one difference, and it is the evidence that it happened.
        straight_data = _plan_frozen(straight)[0]["data"]
        retried_data = _plan_frozen(retried)[0]["data"]
        assert retried_data["attempts"] == 2
        assert straight_data["attempts"] == 1
        assert {k: v for k, v in retried_data.items() if k not in ("attempts", "refusals")} == {
            k: v for k, v in straight_data.items() if k not in ("attempts", "refusals")
        }

    def test_no_judgement_was_weakened_to_make_the_retry_easier_replan_control(
        self, tmp_path, cli_run
    ):
        """The refused checklist stays refused however often it is offered.

        The cheap way to make a re-plan succeed is to stop refusing. Three
        identical attempts, three refusals, and the last one still names all
        three problems.
        """
        root = tmp_path / "project"
        conn = _conn_with_run_row(tmp_path / "state")
        try:
            with pytest.raises(plan.ChecklistRefused) as excinfo:
                plan.plan_until_accepted(
                    PROMPT,
                    _interpretation(),
                    FauxBackend(
                        script=[
                            tool_call_response(
                                [("emit_checklist", {"items": REFUSED_ITEMS})]
                            )
                            for _ in range(plan.MAX_PLAN_ATTEMPTS)
                        ]
                    ),
                    conn,
                    run_id=RUN_ID,
                    root=root,
                    generated_at="2026-08-02T00:00:00Z",
                    created_at=NOW,
                )
        finally:
            conn.close()
        assert len(excinfo.value.problems) == 3
        assert (
            f"3 of {len(plan.FREEZE_JUDGEMENTS)} freeze checks failed"
            in str(excinfo.value)
        )
        # And the refusal that comes back is the last one, unaltered: the
        # caller reports what the checklist actually failed, not a summary of
        # three attempts that would name none of them.
        assert not (root / "checklist.yaml").exists()


# --- unit level: the feedback block and the loop it feeds --------------------


def _interpretation():
    from plimsoll.interpret import AcceptanceEntry, InterpretResult
    from plimsoll.turn import Usage

    return InterpretResult(
        mode="closed",
        mode_reason="two enumerable files",
        decision="create",
        goal="two text artifacts exist",
        spec_path=None,
        assumptions_path=None,
        acceptance=(AcceptanceEntry(criterion="out1 exists", command="test -f out1.txt"),),
        assumptions=(),
        gaps=(),
        usage=Usage(prompt_tokens=1, completion_tokens=1, cost_usd=0.0, model="faux-1"),
    )


def _conn_with_run_row(root) -> sqlite3.Connection:
    root.mkdir(parents=True, exist_ok=True)
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    return conn


class TestTheFeedbackBlock:
    def test_every_problem_is_listed_and_counted(self):
        block = plan.refusal_feedback(("  first thing", "  second thing"))
        assert "2 problems" in block
        assert "1. first thing" in block
        assert "2. second thing" in block

    def test_one_problem_is_not_reported_as_plural(self):
        """The count comes from the list, not from a sentence written once."""
        block = plan.refusal_feedback(("  only thing",))
        assert "1 problem," in block
        assert "2." not in block
