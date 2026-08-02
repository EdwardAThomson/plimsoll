"""The operator's window on a run that has a process but not yet a loop.

`cli.cmd_run` runs SURVEY, INTERPRET, PLAN, the freeze and the first commit in
the foreground and only then forks. On the delegate path that is minutes: run
r_bf597934b31e spent eight of them between launch and detach. For every one of
those minutes `plimsoll progress` printed

    NO LOOP — the run never recorded an ending and no process is behind it.
    It was interrupted rather than finished.

at a run that was alive and mid-INTERPRET, because `.plimsoll/run.pid` was
written only by `detached.start` and `loop_liveness` returned "no pid" as *not
alive*. Two defects in one: a missing record, and a probe with two answers
where the world has three.

Driven from `cli.main(argv)` on both sides — the run that is in its preamble
and the report that describes it — because the tests that existed supplied
their own callers, and the caller is where this went wrong.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plimsoll import cli, detached
from plimsoll import plan as plan_mod
from plimsoll.db import open_db
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.progress import render_progress

RUN_ID = "r_fgwindow0001"
NOW = 1_753_747_200
FROZEN_AT = datetime(2026, 8, 2, 0, 0, 0, tzinfo=UTC)
PROMPT = "Build one text artifact, out1.txt, stating it was built."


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


def _script() -> list:
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        tool_call_response([("emit_checklist", _checklist_call())]),
    ]


class _FixedDatetime:
    @staticmethod
    def now(tz=None):  # noqa: ARG004 - signature match, value fixed
        return FROZEN_AT


@pytest.fixture
def cli_run(monkeypatch, capsys):
    """Drive `plimsoll run`, and render `plimsoll progress` from inside PLAN.

    The report is taken at the moment the live run was misreported: the run
    row exists, INTERPRET has written its goal back, the checklist has not
    frozen, and nothing has been forked. Rendered through `cli.main` rather
    than through `render_progress`, so the pid file, the argv and the exit
    code are all the ones an operator gets.
    """
    monkeypatch.setattr(cli, "datetime", _FixedDatetime)
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: float(NOW)))
    monkeypatch.setattr(cli, "run_loop", lambda *a, **k: "goal_verified")

    seen: dict[str, str] = {}
    real_plan = plan_mod.plan_until_accepted

    def spying_plan(*args, **kwargs):
        root = str(kwargs["root"])
        seen["code"] = cli.main(["progress", root])
        seen["report"] = capsys.readouterr().out
        seen["pid_file"] = detached.recorded_pid(root)
        return real_plan(*args, **kwargs)

    monkeypatch.setattr(cli, "plan_until_accepted", spying_plan)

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


def test_a_run_in_its_foreground_preamble_is_not_called_dead(tmp_path, cli_run):
    """The defect, from the front door, at the moment it was observed live."""
    code, seen = cli_run(tmp_path / "project")

    assert code == 0
    assert seen["code"] == 0
    report = seen["report"]
    assert "NO LOOP" not in report
    assert "interrupted rather than finished" not in report
    assert "foreground preamble" in report
    assert f"pid {os.getpid()}" in report


def test_the_preamble_report_says_which_stages_have_landed(tmp_path, cli_run):
    """Not merely "not dead": the report had nothing to say about this window.

    Items, attempts and receipts are the report's whole substance and during
    the preamble there are none of any, so the operator was shown an empty run
    under an alarm. Each stage below is a fact already in the state — the run
    row, INTERPRET's goal, PLAN's own `plan.frozen` event — never an estimate
    of how far through a stage in flight has got.
    """
    _, seen = cli_run(tmp_path / "project")
    report = seen["report"]

    assert "PREAMBLE" in report
    assert "survey, and the run row: recorded" in report
    assert "interpret: goal recorded, closed run" in report
    assert "plan: no checklist frozen yet" in report


def test_the_foreground_records_its_own_pid_while_it_holds_the_run(
    tmp_path, cli_run
):
    """`run.pid` used to mean "a loop was forked"; it now means what it says."""
    _, seen = cli_run(tmp_path / "project")
    assert seen["pid_file"] == os.getpid()


def test_the_foreground_pid_is_cleared_when_that_process_leaves(tmp_path, cli_run):
    """The inverted bug, refused: a record that outlives its process reads DEAD.

    An attached run, a refused PLAN and a crash in the preamble all end with
    this process gone and the run not ended. If the file survived, the next
    `progress` would probe a pid nobody is behind and print DEAD at a run that
    simply stopped — the same lie with its sign flipped.
    """
    root = tmp_path / "project"
    cli_run(root)
    assert detached.recorded_pid(str(root)) is None


def test_detaching_leaves_the_child_s_pid_alone(tmp_path, cli_run, monkeypatch):
    """The clear is conditional, and this is the condition.

    `detached.start` overwrites the record with the child's pid, and the child
    *is* the run. A parent that cleared unconditionally on its way out would
    put the report straight back where it started, for every detached run.
    """
    child_pid = 4_000_001
    monkeypatch.setattr(cli.detached, "start", lambda root, **kw: (
        detached.record_pid(root, child_pid)
    ))
    monkeypatch.setattr(cli, "_watch", lambda *a, **k: None)

    root = tmp_path / "project"
    code, _ = cli_run(root, "--detach")

    assert code == 0
    assert detached.recorded_pid(str(root)) == child_pid


# --- the probe itself, and the control ---------------------------------------


def _run_row(conn: sqlite3.Connection, run_id: str = RUN_ID) -> sqlite3.Row:
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES (?, 'p', 'closed', '', 'create', 'faux', 'faux-1', ?)",
        (run_id, NOW - 600),
    )
    return cur.execute("SELECT * FROM run WHERE id = ?", (run_id,)).fetchone()


@pytest.fixture
def preamble_db(tmp_path):
    """A run row, no loop event, no pid: the state a preamble is actually in."""
    conn = open_db(tmp_path)
    with conn:
        _run_row(conn)
    yield conn, tmp_path
    conn.close()


def test_an_unrecorded_pid_is_unknown_rather_than_absent(preamble_db):
    """Three answers, not two. `None` is the one that was missing.

    Absence of evidence rendered as evidence of absence is the failure SPEC.md
    §7 names, and collapsing "nothing recorded a pid" into "not alive" is that
    failure inside the function written to prevent it.
    """
    from plimsoll.progress import loop_liveness

    conn, root = preamble_db
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM run").fetchone()
    alive, description = loop_liveness(row, str(root), NOW, started=False)

    assert alive is None
    assert "unknown" in description
    report = render_progress(conn, now=NOW, git_root=str(root))
    assert "NO LOOP" not in report


def test_preamble_progress_still_reports_a_dead_loop_control(preamble_db):
    """The control: NO LOOP must still fire where it is true.

    A fix that stopped the banner appearing at all would also stop it lying —
    by making it useless. A recorded pid that is gone, with no ending on the
    run, is the state it was written for, and it is unchanged.
    """
    conn, root = preamble_db
    dead = 4_000_002
    while True:
        try:
            os.kill(dead, 0)
        except OSError:
            break
        dead += 1
    # Written through `pid_path` rather than `record_pid`, so this control is
    # runnable against the code before the fix as well as after it: what it
    # pins is a behaviour that must not have moved.
    detached.pid_path(root).write_text(f"{dead}\n", encoding="utf-8")

    report = render_progress(conn, now=NOW, git_root=str(root))
    assert "NO LOOP" in report
    assert "DEAD" in report
    assert f"pid {dead}" in report
