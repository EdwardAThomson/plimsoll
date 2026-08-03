"""A run ends for a reason that is true. ROADMAP.md item 3.

Three defects that were one defect:

- `run.end_reason` admitted two values, so an open run that ended because its
  frontier stopped growing recorded `goal_verified` while nothing had executed
  a single acceptance criterion. The honest reason rode in the `run.ended`
  payload, where no reader of the run row would meet it.
- `interpret.acceptance` reached `SPEC.md` and no executor. INTERPRET has
  always produced a runnable command per criterion and validated that at least
  one exists; nothing anywhere ran them. The largest instance left in the tree
  of LATER.md's "The failure mode of this codebase is unreachable machinery".
- `interpret.completed` was registered in SCHEMA.md §3 and emitted by nothing.

The fix connects them: INTERPRET emits `interpret.completed` carrying the
criteria, `interpret.run_acceptance` executes them at the point the run would
otherwise end, and `lifecycle.goal_verdict` turns the result into the
`end_reason` (schema v21 widens the CHECK to three values).

Every test that matters here starts at `cli.main(["run", ...])`, not at
`run_acceptance`. A unit test over the executor is precisely what this
codebase already had twelve times over: a mechanism that is correct, covered
and reached by nothing. The question these tests answer is what invokes it.

`-k "acceptance and control"` reaches the negative controls: every class name
carries "Acceptance", and each control names itself.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path

import pytest

from plimsoll import cli, interpret as interpret_mod, lifecycle, verify as verify_mod
from plimsoll.db import (
    END_REASONS,
    EVENT_TYPES,
    SCHEMA_VERSION,
    _MIGRATIONS,
    db_path,
    open_db,
)
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response

NOW = 1_753_747_200
RUN_ID = "r_end000000001"

# The criterion the scripted run really does satisfy: item 1 writes out1.txt.
MET = {"criterion": "the artifact exists", "command": "test -f out1.txt"}
# The criterion it does not. Nothing in the checklist writes out2.txt, so every
# item still ticks and the goal is still not met, which is the whole point:
# an ending judged on the checklist alone cannot tell these two runs apart.
UNMET = {"criterion": "the second artifact exists", "command": "test -f out2.txt"}


def _spec_call(acceptance: list[dict], mode: str = "closed") -> dict:
    return {
        "goal": "One text artifact exists: out1.txt.",
        "mode": mode,
        "mode_reason": "the end state is one enumerable file",
        "acceptance": acceptance,
        "scope": ["one text file at the project root"],
        "out_of_scope": ["anything beyond that file"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


def _checklist_call(mode: str = "closed") -> dict:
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


def _item_script() -> list:
    """PREPARE (note), EXECUTE (write + note), COMMIT (summary)."""
    return [
        text_response("plan: write out1.txt"),
        tool_call_response(
            [("write_file", {"path": "out1.txt", "content": "built 1\n"})]
        ),
        text_response("wrote out1.txt"),
        text_response("summary: out1.txt added"),
    ]


def _script(acceptance: list[dict], mode: str = "closed") -> list:
    return [
        tool_call_response([("emit_spec", _spec_call(acceptance, mode))]),
        tool_call_response([("emit_checklist", _checklist_call(mode))]),
        *_item_script(),
        # Run-end DOC AUDIT, over the one commit.
        tool_call_response([("emit_audit", {"findings": []})]),
    ]


@pytest.fixture
def drive(tmp_path, monkeypatch):
    """`plimsoll run` from argv, with the network replaced and nothing else.

    The loop is real, the queue is real, the git repository is real, the
    verify envelope is real and the ending is real. Only the backend is
    scripted, which is what `tests/test_e2e_closed.py` does and for the same
    reason: everything this file is about lives between argv and the run row.
    """

    def _drive(acceptance: list[dict], *, mode: str = "closed", run_id: str = RUN_ID):
        backend = FauxBackend(script=_script(acceptance, mode))
        monkeypatch.setattr(
            "plimsoll.live_backend.LiveBackend", lambda **kw: backend
        )
        root = tmp_path / "project"
        root.mkdir(parents=True, exist_ok=True)
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                "Build one text artifact, out1.txt, stating it was built.",
                "--executor",
                "loop",
                "--run-id",
                run_id,
            ]
        )
        return code, root, backend

    return _drive


def _run_row(root, run_id: str = RUN_ID) -> tuple:
    conn = open_db(root)
    try:
        return conn.execute(
            "SELECT ended_at, end_reason FROM run WHERE id = ?", (run_id,)
        ).fetchone()
    finally:
        conn.close()


def _events(root, type_: str) -> list[dict]:
    return [e for e in read_events(events_path(root)) if e["type"] == type_]


# --- the ending -------------------------------------------------------------


class TestAcceptanceDecidesTheEnding:
    """The load-bearing pair: one run that met its goal and one that did not.

    The two differ in one field of one scripted tool call. Every item ticks in
    both, the queue empties in both, and before this change both recorded
    `goal_verified` on the run row.
    """

    def test_a_closed_run_whose_acceptance_fails_ends_goal_unverified(self, drive):
        code, root, _ = drive([MET, UNMET])

        ended_at, end_reason = _run_row(root)
        assert end_reason == "goal_unverified"
        assert ended_at is not None, "the run is over; it must say so"
        # Non-zero from the front door: `cli` returns 0 only for goal_verified,
        # so an unverified goal is visible to whatever ran the command.
        assert code == 1

    def test_the_criteria_really_executed_and_the_stream_says_what_they_did(
        self, drive
    ):
        """One `acceptance.ran` per criterion, and the ending names the loser.

        The counts are the assertion that matters: a summary that merely said
        "not verified" would be the payload-only honesty this replaces.
        """
        _, root, _ = drive([MET, UNMET])

        ran = _events(root, "acceptance.ran")
        assert [e["data"]["command"] for e in ran] == [
            "test -f out1.txt",
            "test -f out2.txt",
        ]
        assert [e["data"]["exit_code"] for e in ran] == [0, 1]
        assert all(e["data"]["ran"] for e in ran)
        # Both criteria attempted, not just the first failure: an operator
        # deciding what to do next wants the whole picture.
        assert all(e["item_id"] is None for e in ran), "the goal is nobody's item"

        (ended,) = _events(root, "run.ended")
        acceptance = ended["data"]["acceptance"]
        assert acceptance["criteria"] == 2
        assert acceptance["passed"] == 1
        assert acceptance["verified"] is False
        assert [f["criterion"] for f in acceptance["failed"]] == [UNMET["criterion"]]
        assert acceptance["unrunnable"] == []

    def test_control_a_closed_run_whose_acceptance_passes_still_ends_goal_verified(
        self, drive
    ):
        """The control, through the same machinery, differing in one criterion.

        What must not break: the ending every healthy run has always had. An
        executor that failed the run whenever it ran at all would pass every
        assertion in the test above and land here.
        """
        code, root, _ = drive([MET])

        assert code == 0
        ended_at, end_reason = _run_row(root)
        assert (end_reason, ended_at is not None) == ("goal_verified", True)
        (ended,) = _events(root, "run.ended")
        assert ended["data"]["acceptance"]["verified"] is True
        assert ended["data"]["acceptance"]["failed"] == []
        (ran,) = _events(root, "acceptance.ran")
        assert ran["data"]["exit_code"] == 0

    def test_an_open_run_that_stops_growing_no_longer_asserts_the_goal(self, drive):
        """ROADMAP.md item 3's first bullet, end to end.

        The frontier declines to grow (no findings, so nothing to grow from),
        the queue is empty, and every item has ticked. That is the exact state
        that used to record `goal_verified`, with `growth` in the payload as
        the only hint that nothing had verified anything. Now the criteria
        decide, and both keys are present: `growth` says why the frontier
        stopped, `acceptance` says what the goal's own checks did.
        """
        code, root, _ = drive([MET, UNMET], mode="open")

        assert code == 1
        assert _run_row(root)[1] == "goal_unverified"
        (ended,) = _events(root, "run.ended")
        assert ended["data"]["growth"]["declined"]
        assert ended["data"]["acceptance"]["verified"] is False

    def test_control_an_open_run_whose_acceptance_passes_ends_goal_verified(
        self, drive
    ):
        """The other half of the control: capped growth is not itself a defeat.

        An open run that stopped growing and whose goal does verify has earned
        `goal_verified`, and now earns it rather than asserting it.
        """
        code, root, _ = drive([MET], mode="open")

        assert code == 0
        assert _run_row(root)[1] == "goal_verified"


class TestTheOperatorIsToldWhichAcceptanceCriterionFailed:
    def test_the_failing_criterion_is_named_at_the_terminal(self, drive, capsys):
        """A status word alone would be an instrument that reports no cause.

        The run row and the stream both carry this and neither is in front of
        the operator when the command returns.
        """
        drive([MET, UNMET])

        out = capsys.readouterr().out
        assert "run ended: goal_unverified" in out
        assert "1 of 2 acceptance criteria passed" in out
        assert UNMET["criterion"] in out
        assert UNMET["command"] in out

    def test_control_a_verified_run_says_nothing_about_criteria(
        self, drive, capsys
    ):
        """The control: a healthy ending must not grow a report nobody needs.

        A run that verified has nothing to explain, and printing the criteria
        every time is how a signal stops being read.
        """
        drive([MET])

        out = capsys.readouterr().out
        assert "run ended: goal_verified" in out
        assert "acceptance criteria passed" not in out


class TestAcceptanceIsShellNotModel:
    def test_the_ending_calls_no_backend(self, drive):
        """Cost, confirmed from `interpret.acceptance`'s actual shape.

        A criterion carries a `command`, and the tool schema calls it a
        "runnable check". So the ending is subprocesses, not sessions: the
        script here holds exactly the preamble, the item and the audit, and
        `FauxBackend` raises on the call after its last response. Two criteria
        executed without exhausting it is the assertion.
        """
        acceptance = [MET, UNMET]
        _, _, backend = drive(acceptance)

        assert len(backend.calls) == len(_script(acceptance))

    def test_run_acceptance_is_not_even_given_a_backend(self):
        """The structural half of the same claim: there is no seam to call.

        Asserted on the signature because a future edit that wanted a model
        call would have to add the parameter, and that is the moment to argue
        about cost rather than a later one.
        """
        import inspect

        params = inspect.signature(interpret_mod.run_acceptance).parameters
        assert "backend" not in params
        assert "model" not in params


class TestAcceptanceThatCannotRunAtAll:
    """The r_d8fd827fa511 lesson, applied to the criteria.

    That run froze seven verify commands using bash process substitution, ran
    them under dash, and parked three items whose work was correct. Acceptance
    criteria are shell too, and they are judged at the one moment a run has no
    remaining opportunity to be told it was the harness's fault.

    So the same two mechanisms answer here: `verify.shell_for_run` for which
    binary, and the fifth freeze judgement's `<shell> -n` for whether it parses.
    """

    UNPARSEABLE = 'echo "unterminated'

    def test_a_criterion_that_will_not_parse_never_reaches_the_spec(
        self, tmp_path, drive
    ):
        """Caught at INTERPRET, where noticing is free.

        The criterion becomes an acknowledged gap, exactly as one that carries
        no command at all does, and the surviving criterion still decides the
        run. Leaving it in `## Acceptance` would mean an ending judged on a
        check that could never execute.
        """
        code, root, _ = drive([MET, {"criterion": "bad", "command": self.UNPARSEABLE}])

        assert code == 0
        spec = (root / "SPEC.md").read_text(encoding="utf-8")
        assert self.UNPARSEABLE not in spec
        assert "test -f out1.txt" in spec
        assumptions = (root / "ASSUMPTIONS.md").read_text(encoding="utf-8")
        assert "does not parse" in assumptions
        # It was diverted, not silently dropped: one criterion still ran.
        assert len(_events(root, "acceptance.ran")) == 1

    def test_a_recorded_criterion_that_cannot_run_is_unrunnable_not_failed(
        self, tmp_path
    ):
        """And at the ending, for the criteria the check above cannot reach.

        A run frozen where bash existed and finished where it does not, or a
        shell whose `-n` probe failed open at INTERPRET, arrives here with a
        command that will not parse. Recording that as a failed criterion would
        point an operator at their own work for a defect in ours, which is the
        instrument-that-lies shape this project has now shipped five times.
        """
        root = tmp_path / "state"
        conn = open_db(root)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                    " model, started_at, verify_shell) VALUES (?, 'p', 'closed',"
                    " 'g', 'create', 'faux', 'faux-1', ?, '/bin/sh')",
                    (RUN_ID, NOW),
                )
            _record_criteria(
                conn,
                root,
                [
                    {"criterion": "parses", "command": "true"},
                    {"criterion": "does not", "command": self.UNPARSEABLE},
                ],
            )
            verdict = interpret_mod.run_acceptance(
                conn, events_path(root), RUN_ID, root, now=NOW
            )
        finally:
            conn.close()

        assert verdict.known and not verdict.verified
        summary = verdict.summary()
        assert summary["failed"] == [], "nothing failed; one thing never ran"
        assert [u["criterion"] for u in summary["unrunnable"]] == ["does not"]
        assert summary["unrunnable"][0]["complaint"], "the shell's own words"
        # And the stream keeps them apart too, not only the summary.
        ran = _events(root, "acceptance.ran")
        assert [e["data"]["ran"] for e in ran] == [True, False]
        assert ran[1]["data"]["exit_code"] is None

    def test_control_a_criterion_that_parses_is_judged_on_its_exit_code(
        self, tmp_path
    ):
        """The control: the parse check must not swallow ordinary failures.

        A check that treated every non-zero criterion as unrunnable would make
        `goal_unverified` unreadable, since the operator could no longer tell
        a goal that is not met from a harness that could not ask.
        """
        root = tmp_path / "state"
        conn = open_db(root)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                    " model, started_at, verify_shell) VALUES (?, 'p', 'closed',"
                    " 'g', 'create', 'faux', 'faux-1', ?, '/bin/sh')",
                    (RUN_ID, NOW),
                )
            _record_criteria(conn, root, [{"criterion": "met", "command": "false"}])
            verdict = interpret_mod.run_acceptance(
                conn, events_path(root), RUN_ID, root, now=NOW
            )
        finally:
            conn.close()

        summary = verdict.summary()
        assert summary["unrunnable"] == []
        assert [f["exit_code"] for f in summary["failed"]] == [1]


def _record_criteria(conn: sqlite3.Connection, root, acceptance: list[dict]) -> None:
    """What INTERPRET writes, without a model turn: the criteria, in the stream."""
    from plimsoll.events import append_event

    append_event(
        conn,
        events_path(root),
        RUN_ID,
        "interpret.completed",
        data={
            "mode": "closed",
            "disposition": "create",
            "acceptance_count": len(acceptance),
            "acceptance": acceptance,
            "gaps": 0,
            "shell": "/bin/sh",
        },
    )


# --- what must not break ----------------------------------------------------


class TestWhatAcceptanceMustNotChange:
    def test_control_an_operator_stop_still_ends_operator_stopped(
        self, tmp_path, drive
    ):
        """A stop is not a verdict on the goal, so no criterion is executed.

        The operator asked for the run to end; answering with `goal_unverified`
        would be the same class of untruth pointed the other way, and running
        the criteria at all would charge the operator's stop for a check they
        did not ask for.
        """
        _, root, _ = drive([MET])
        conn = open_db(root)
        try:
            # A second run in the same root, stopped before it claims anything.
            with conn:
                conn.execute(
                    "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                    " model, started_at) VALUES ('r_stop00000001', 'p', 'closed',"
                    " 'g', 'create', 'faux', 'faux-1', ?)",
                    (NOW,),
                )
            _record_criteria_for(conn, root, "r_stop00000001", [UNMET])
            lifecycle.request_stop(root)
            status = lifecycle.run_loop(
                conn,
                events_path(root),
                "r_stop00000001",
                FauxBackend(script=[tool_call_response([("emit_audit", {"findings": []})])]),
                root,
                now=NOW,
                control_root=root,
            )
            end_reason = conn.execute(
                "SELECT end_reason FROM run WHERE id = 'r_stop00000001'"
            ).fetchone()[0]
            ran = [
                e
                for e in read_events(events_path(root))
                if e["type"] == "acceptance.ran" and e["run_id"] == "r_stop00000001"
            ]
        finally:
            conn.close()

        assert status == "stopped"
        assert end_reason == "operator_stopped"
        assert ran == [], "a stop executes nothing; it is not a claim about the goal"

    def test_control_a_run_with_no_recorded_criteria_keeps_its_closed_ending(
        self, tmp_path
    ):
        """Every run frozen before v21, and every queue built without INTERPRET.

        A closed run is done "when every item ticks" (SPEC.md §1), and one that
        recorded no criteria has met exactly that definition. Calling it
        unverified would be a verdict on a check that was never written, and it
        would recategorise every historical run in the process.
        """
        verdict = interpret_mod.AcceptanceVerdict(results=(), shell="/bin/sh")

        assert not verdict.known
        assert lifecycle.goal_verdict("closed", verdict) == "goal_verified"
        # An open run is done "when the goal verifies, or you stop it", and
        # running out of frontier is neither.
        assert lifecycle.goal_verdict("open", verdict) == "goal_unverified"


def _record_criteria_for(
    conn: sqlite3.Connection, root, run_id: str, acceptance: list[dict]
) -> None:
    from plimsoll.events import append_event

    append_event(
        conn,
        events_path(root),
        run_id,
        "interpret.completed",
        data={
            "mode": "closed",
            "disposition": "create",
            "acceptance_count": len(acceptance),
            "acceptance": acceptance,
            "gaps": 0,
            "shell": "/bin/sh",
        },
    )


# --- interpret.completed ----------------------------------------------------


class TestInterpretCompletedCarriesTheAcceptance:
    """The third defect: a registered type nothing wrote.

    Emitted rather than deregistered, and emitted with the criteria on it,
    because that is what turns it from a decoration into the record the ending
    reads. Removing the registration would have closed the discrepancy between
    SCHEMA.md and the code and left the run with nowhere to keep the criteria
    that does not involve reparsing a markdown file an `adopt` run never
    writes.
    """

    def test_the_event_is_emitted_with_the_fields_schema_md_registers(self, drive):
        _, root, _ = drive([MET, UNMET])

        (event,) = _events(root, "interpret.completed")
        assert event["data"]["mode"] == "closed"
        assert event["data"]["disposition"] == "create"
        assert event["data"]["acceptance_count"] == 2

    def test_the_criteria_survive_on_the_event_and_are_read_back_from_it(
        self, drive
    ):
        """The read-back is the mechanism, so it is asserted as one.

        `recorded_acceptance` is what the ending calls, and it must return what
        INTERPRET emitted, command for command.
        """
        _, root, _ = drive([MET, UNMET])
        conn = open_db(root)
        try:
            entries = interpret_mod.recorded_acceptance(conn, RUN_ID)
        finally:
            conn.close()

        assert [(e.criterion, e.command) for e in entries] == [
            (MET["criterion"], MET["command"]),
            (UNMET["criterion"], UNMET["command"]),
        ]

    def test_the_stream_stays_gap_free_with_the_new_first_event(self, drive):
        """`read_events` raises on a seq gap, so reading it is half the test.

        INTERPRET now writes the first event of a run, ahead of `run.started`,
        which is a place nothing had ever written before.
        """
        _, root, _ = drive([MET])

        events = read_events(events_path(root))
        assert [e["seq"] for e in events] == list(range(len(events)))
        assert events[0]["type"] == "interpret.completed"


# --- the schema -------------------------------------------------------------


class TestTheSchemaAdmitsTheAcceptanceEnding:
    def test_the_registry_and_the_check_carry_the_new_values(self):
        assert "acceptance.ran" in EVENT_TYPES
        assert END_REASONS == ("goal_verified", "goal_unverified", "operator_stopped")
        assert SCHEMA_VERSION >= 21

    def test_a_v20_database_is_migrated_and_keeps_every_row(self, tmp_path):
        """The rebuild, against a database that really does reject the value.

        `run` is the first table rebuilt here that a freeze trigger reads
        (`trg_item_frozen_no_insert_closed` fires on `item` and consults
        `run.mode`), so this asserts three things a lost migration would
        break: the rows survive, the new value is accepted, and the freeze is
        still a freeze afterwards.
        """
        path = db_path(tmp_path)
        path.parent.mkdir(parents=True)
        conn = sqlite3.connect(path)
        for version in range(1, 21):
            conn.executescript(_MIGRATIONS[version])
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at, verify_shell) VALUES (?, 'p', 'closed', 'g', 'create',"
            " 'faux', 'faux-1', 0, '/bin/bash')",
            (RUN_ID,),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " frozen, created_at) VALUES ('i_end00000001', ?, 0, 's', 'build',"
            " 'agent', 'done', 1, 0)",
            (RUN_ID,),
        )
        with pytest.raises(sqlite3.IntegrityError):  # the old CHECK really rejects it
            conn.execute(
                "UPDATE run SET end_reason = 'goal_unverified' WHERE id = ?",
                (RUN_ID,),
            )
        conn.execute("PRAGMA user_version = 20")
        conn.commit()
        conn.close()

        conn = open_db(tmp_path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
            row = conn.execute(
                "SELECT prompt, verify_shell FROM run WHERE id = ?", (RUN_ID,)
            ).fetchone()
            assert row == ("p", "/bin/bash"), "the pre-existing row survived"
            conn.execute(
                "UPDATE run SET ended_at = 1, end_reason = 'goal_unverified'"
                " WHERE id = ?",
                (RUN_ID,),
            )
            # The child row's foreign key still points somewhere, and
            # enforcement is back on after the rebuild.
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                    " state, created_at) VALUES ('i_end00000002', 'r_nosuchrun00',"
                    " 1, 's', 'build', 'agent', 'ready', 0)"
                )
            # The freeze trigger reads `run`, and the table it reads was
            # dropped and rebuilt underneath it.
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                    " state, created_at) VALUES ('i_end00000003', ?, 2, 's',"
                    " 'build', 'agent', 'ready', 0)",
                    (RUN_ID,),
                )
        finally:
            conn.close()

    def test_control_the_two_old_reasons_are_still_the_only_other_ones(
        self, tmp_path
    ):
        """Widening a closed list must not open it.

        The CHECK is generated from `db.END_REASONS`, so this is really a test
        that the generation still happens: a rebuild that dropped the
        constraint would leave every value legal and every row plausible,
        which is the failure the constraint exists to prevent.
        """
        conn = open_db(tmp_path)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                    " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                    " 'faux', 'faux-1', 0)",
                    (RUN_ID,),
                )
            for reason in END_REASONS:
                conn.execute(
                    "UPDATE run SET end_reason = ? WHERE id = ?", (reason, RUN_ID)
                )
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "UPDATE run SET end_reason = 'ran_out_of_patience' WHERE id = ?",
                    (RUN_ID,),
                )
        finally:
            conn.close()
