"""``progress`` renderings (core-plan #15) against fixture databases.

Closed mode shows done/total, current/next item and cost per shipped item;
open mode shows established/ruled-out findings, the frontier with ``bears_on``
and an *unknown* distance. The mandated negative: an open rendering never
prints a completion percentage or a done/total fraction. Assertions stay on
substrings/regexes, not golden output — renderings will evolve.
"""

from __future__ import annotations

import re
import sqlite3

import pytest

from plimsoll.db import open_db
from plimsoll.progress import main, render_progress

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

FRACTION = re.compile(r"\d+\s*/\s*\d+")
PERCENTAGE = re.compile(r"\d+\s*%")


def _mk_run(conn: sqlite3.Connection, *, mode: str, goal: str, run_id: str = RUN_ID):
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES (?, 'p', ?, ?, 'create', 'faux', 'faux-1', ?)",
        (run_id, mode, goal, NOW - 7200),
    )


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    ordinal: int,
    *,
    state: str = "pending",
    run_id: str = RUN_ID,
    **cols,
):
    base = {
        "id": iid,
        "run_id": run_id,
        "ordinal": ordinal,
        "statement": f"do {iid}",
        "kind": "build",
        "owner": "agent",
        "state": state,
        "consecutive_failures": 0,
        "frozen": 0,
        "created_at": NOW - 7200,
    }
    base.update(cols)
    names = ", ".join(base)
    conn.execute(
        f"INSERT INTO item ({names}) VALUES ({', '.join('?' * len(base))})",
        tuple(base.values()),
    )


def _mk_attempt(
    conn: sqlite3.Connection,
    aid: str,
    iid: str,
    *,
    seq: int = 1,
    started_at: int = NOW - 3600,
    cost_usd: float | None = None,
    transport_retries: int = 0,
):
    conn.execute(
        "INSERT INTO attempt (id, item_id, seq, started_at, ended_at, outcome,"
        " cost_usd, wall_ms, transport_retries)"
        " VALUES (?, ?, ?, ?, ?, 'ok', ?, 1000, ?)",
        (aid, iid, seq, started_at, started_at + 60, cost_usd, transport_retries),
    )


def _mk_receipt(conn: sqlite3.Connection, iid: str, aid: str, *, exit_code: int = 0):
    conn.execute(
        "INSERT INTO verify_cmd (id, item_id, command) VALUES (?, ?, 'pytest -q')",
        (f"v_{iid}", iid),
    )
    conn.execute(
        "INSERT INTO receipt (id, item_id, verify_cmd_id, attempt_id, command,"
        " exit_code, duration_ms, output_sha256, tree_sha, ran_at)"
        " VALUES (?, ?, ?, ?, 'pytest -q', ?, 500, 'deadbeef', 'cafe', ?)",
        (f"rc_{iid}", iid, f"v_{iid}", aid, exit_code, NOW - 600),
    )


def _mk_finding(
    conn: sqlite3.Connection,
    fid: str,
    *,
    status: str,
    claim: str,
    obtained_by: str = "route",
    obstruction: str | None = None,
    recorded_at: int = NOW - 3600,
):
    conn.execute(
        "INSERT INTO finding (id, run_id, status, claim, evidence, obtained_by,"
        " obstruction, recorded_at) VALUES (?, ?, ?, ?, 'the evidence', ?, ?, ?)",
        (fid, RUN_ID, status, claim, obtained_by, obstruction, recorded_at),
    )


@pytest.fixture
def closed_db(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        _mk_run(conn, mode="closed", goal="ship the widget")
        _mk_item(conn, "i_1", 1, state="done")
        _mk_item(conn, "i_2", 2, state="done")
        _mk_item(
            conn,
            "i_3",
            3,
            state="running",
            claim_id="c_1",
            heartbeat_at=NOW - 30,
        )
        _mk_item(conn, "i_4", 4, state="ready")
        _mk_item(conn, "i_5", 5, state="pending")
        _mk_attempt(conn, "a_1", "i_1", started_at=NOW - 3600, cost_usd=0.10)
        _mk_attempt(conn, "a_2", "i_2", started_at=NOW - 2400, cost_usd=0.30)
        _mk_attempt(conn, "a_3", "i_3", started_at=NOW - 1200, cost_usd=None)
        _mk_receipt(conn, "i_2", "a_2", exit_code=0)
    yield conn
    conn.close()


@pytest.fixture
def open_db_fixture(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        _mk_run(conn, mode="open", goal="find why the bridge resonates")
        _mk_item(conn, "i_1", 1, state="done")
        _mk_item(conn, "i_2", 2, state="ready", bears_on="tests the damper hypothesis")
        _mk_item(
            conn,
            "i_3",
            3,
            state="blocked",
            block_kind="sticky",
            block_reason="needs wind-tunnel time",
        )
        _mk_finding(
            conn,
            "f_1",
            status="established",
            claim="the two modes are coupled",
            obtained_by="pytest tests/test_modes.py",
            recorded_at=NOW - 3600,
        )
        _mk_finding(
            conn,
            "f_2",
            status="ruled_out",
            claim="wind alone drives it",
            obstruction="reproduced in still air",
            recorded_at=NOW - 3000,
        )
        _mk_attempt(conn, "a_1", "i_1", started_at=NOW - 7000, cost_usd=0.50)
        _mk_attempt(conn, "a_2", "i_2", started_at=NOW - 1800, cost_usd=0.25)
    yield conn
    conn.close()


class TestClosedRendering:
    def test_done_total_current_next(self, closed_db):
        out = render_progress(closed_db, now=NOW)
        assert "(closed run)" in out
        assert "ship the widget" in out
        assert "2/5" in out
        assert "current: #3 do i_3 (running)" in out
        assert "next: #4 do i_4" in out

    def test_cost_series_and_cost_per_shipped_item(self, closed_db):
        out = render_progress(closed_db, now=NOW)
        # Series in start order; the open (NULL-cost) attempt is unmetered.
        assert "iteration costs: $0.1000, $0.3000, unmetered" in out
        # Two shipped items cost $0.40 total.
        assert "cost per shipped item: $0.2000" in out

    def test_last_verification(self, closed_db):
        out = render_progress(closed_db, now=NOW)
        assert "last verification: exit 0" in out
        assert "pytest -q" in out

    def test_no_last_commit_line_without_git_root(self, closed_db):
        out = render_progress(closed_db, now=NOW, git_root=None)
        assert "last commit" not in out

    def test_shipped_item_without_attempts_is_unavailable_not_zero(self, tmp_path):
        conn = open_db(tmp_path)
        with conn:
            _mk_run(conn, mode="closed", goal="g")
            _mk_item(conn, "i_1", 1, state="done")
        out = render_progress(conn, now=NOW)
        assert "cost per shipped item: metered cost unavailable (no attempts)" in out
        assert "$0.0000" not in out
        conn.close()

    def test_null_cost_shipped_item_is_unavailable_not_zero(self, tmp_path):
        conn = open_db(tmp_path)
        with conn:
            _mk_run(conn, mode="closed", goal="g")
            _mk_item(conn, "i_1", 1, state="done")
            _mk_attempt(conn, "a_1", "i_1", cost_usd=None)
        out = render_progress(conn, now=NOW)
        assert "cost per shipped item: metered cost unavailable" in out
        assert "$0.0000" not in out
        conn.close()


class TestOpenRendering:
    def test_goal_verbatim_and_findings(self, open_db_fixture):
        # --full: this asserts the whole ledger, which is what --full is for.
        # The compact default is covered by TestCompactRendering below.
        out = render_progress(open_db_fixture, now=NOW, full=True)
        assert "(open run)" in out
        assert "find why the bridge resonates" in out
        assert "the two modes are coupled" in out
        assert "obtained by: pytest tests/test_modes.py" in out
        assert "wind alone drives it" in out
        assert "obstruction: reproduced in still air" in out

    def test_frontier_with_bears_on(self, open_db_fixture):
        out = render_progress(open_db_fixture, now=NOW, full=True)
        assert "#2 do i_2 (ready)" in out
        assert "bears on goal: tests the damper hypothesis" in out
        assert "#3 do i_3 (blocked)" in out
        # The done item is not frontier.
        assert "#1 do i_1" not in out

    def test_distance_unknown_and_windows(self, open_db_fixture):
        out = render_progress(open_db_fixture, now=NOW)
        assert "DISTANCE TO GOAL  unknown" in out
        # Last established at NOW-3600 with injected now=NOW.
        assert "last result 1h 0m ago" in out
        # Only a_2 started after the last established finding.
        assert "since last established: $0.2500" in out

    def test_never_prints_completion_percentage(self, open_db_fixture):
        out = render_progress(open_db_fixture, now=NOW)
        assert not FRACTION.search(out), out
        assert not PERCENTAGE.search(out), out

    def test_no_findings_never_fabricates_a_window(self, tmp_path):
        conn = open_db(tmp_path)
        with conn:
            _mk_run(conn, mode="open", goal="g")
            _mk_item(conn, "i_1", 1, state="ready")
        out = render_progress(conn, now=NOW)
        assert "established: nothing yet" in out
        assert "nothing established yet" in out
        assert "since last established: never" in out
        assert "DISTANCE TO GOAL  unknown" in out
        assert not FRACTION.search(out), out
        assert not PERCENTAGE.search(out), out
        conn.close()


class TestCommand:
    def test_missing_db_fails_loudly(self, tmp_path, capsys):
        assert main([str(tmp_path / "nowhere")]) == 1
        err = capsys.readouterr().err
        assert "progress: FAIL" in err
        assert "no state database" in err

    def test_empty_db_fails_loudly(self, tmp_path, capsys):
        open_db(tmp_path).close()
        assert main([str(tmp_path)]) == 1
        err = capsys.readouterr().err
        assert "progress: FAIL" in err
        assert "no run" in err

    def test_renders_latest_run_to_stdout(self, tmp_path, capsys):
        conn = open_db(tmp_path)
        with conn:
            _mk_run(conn, mode="closed", goal="ship it")
            _mk_item(conn, "i_1", 1, state="done")
        conn.close()
        assert main([str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "ship it" in out
        assert "1/1" in out

    def test_usage_error(self, capsys):
        assert main([]) == 1
        assert "usage:" in capsys.readouterr().err


# --- loop liveness ------------------------------------------------------------
#
# Every line above this point is read out of SQLite, and SQLite records what
# the loop last *wrote*. A power cut proved what that costs: the report kept
# describing a run whose process was gone, down to `current: #0 … (running)`.
# "The loop wrote 'running'" and "the loop is running" are different claims.


def _detach(root, pid: int) -> None:
    """Write the pid file `start` writes, without starting anything."""
    harness = root / ".plimsoll"
    harness.mkdir(parents=True, exist_ok=True)
    (harness / "run.pid").write_text(f"{pid}\n", encoding="utf-8")


def _dead_pid() -> int:
    """A pid that has certainly exited: a child we spawned and reaped."""
    import subprocess

    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


def _beat(root, at: float, seq: int = 0) -> None:
    """One `loop.heartbeat` line at a chosen time.

    Written directly rather than through `append_event`, which stamps its own
    `ts` — the age of the beat is the variable under test here.
    """
    import json
    import os
    from datetime import UTC, datetime

    from plimsoll.events import events_path

    envelope = {
        "ts": datetime.fromtimestamp(at, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_id": RUN_ID,
        "seq": seq,
        "type": "loop.heartbeat",
        "item_id": None,
        "data": {"pid": os.getpid()},
    }
    path = events_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(envelope, separators=(",", ":")) + "\n")


@pytest.fixture
def running_run(tmp_path):
    """A closed run whose item #0 is recorded `running`."""
    conn = open_db(tmp_path)
    with conn:
        _mk_run(conn, mode="closed", goal="ship it")
        # A `running` item must carry a claim (db.py enforces it): the
        # invariant that makes "running" mean a worker holds this item.
        _mk_item(conn, "i_0", 0, state="running", claim_id="c_0",
                 heartbeat_at=NOW - 60)
        _mk_item(conn, "i_1", 1, state="pending")
    yield conn, tmp_path
    conn.close()


def test_dead_loop_is_reported_dead_not_running(running_run):
    """The regression: a gone process must not render as a working run."""
    conn, root = running_run
    _detach(root, _dead_pid())
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "DEAD" in out
    assert "recorded no ending" in out


def test_dead_loop_marks_the_running_item_stale(running_run):
    """`current: … (running)` is the line an operator actually reads."""
    conn, root = running_run
    _detach(root, _dead_pid())
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "stale: no loop is running" in out
    # The bare word must not stand unqualified anywhere in the report.
    assert "(running)" not in out


def test_live_loop_reports_running_with_its_pid(running_run):
    """The negative control: a live loop must not be called dead.

    A liveness check that always said DEAD would also stop the report lying
    about dead runs — by making it lie about live ones instead. `os.getpid()`
    is the one pid guaranteed alive while this test runs.
    """
    import os

    conn, root = running_run
    _detach(root, os.getpid())
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "DEAD" not in out
    assert f"pid {os.getpid()}" in out
    assert "stale" not in out
    assert "(running)" in out


def test_live_pid_with_an_old_heartbeat_reads_as_hung(running_run):
    """Alive and stuck is a third state, distinct from dead and from working."""
    import os

    from plimsoll.progress import HEARTBEAT_TTL_S

    conn, root = running_run
    _detach(root, os.getpid())
    _beat(root, NOW - HEARTBEAT_TTL_S - 60)
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "HUNG" in out
    assert "DEAD" not in out


def test_fresh_heartbeat_reads_as_running(running_run):
    """The negative control on the TTL: a recent beat is not stale."""
    import os

    conn, root = running_run
    _detach(root, os.getpid())
    _beat(root, NOW - 5)
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "HUNG" not in out
    assert "last heartbeat" in out


def _set_executor(conn: sqlite3.Connection, kind: str) -> None:
    """Make the run a `loop` or a `delegate` run (SCHEMA.md §1 `run.executor`)."""
    with conn:
        conn.execute("UPDATE run SET executor = ? WHERE id = ?", (kind, RUN_ID))


def test_a_long_delegate_step_is_not_hung(running_run):
    """The false positive this pair of constants exists to fix.

    A delegate step is a whole `claude -p` session and the loop only beats
    between steps, so a gap that would be alarming on the loop executor is an
    item being worked on here. Observed live: pid 49603 reported HUNG on a
    5m-old heartbeat while the run was working normally.
    """
    import os

    from plimsoll.progress import HEARTBEAT_TTL_S

    conn, root = running_run
    _set_executor(conn, "delegate")
    _detach(root, os.getpid())
    _beat(root, NOW - HEARTBEAT_TTL_S - 60)
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "HUNG" not in out
    assert "last heartbeat" in out


def test_a_delegate_past_its_own_step_timeout_still_reads_as_hung(running_run):
    """The negative control on the raised budget: it must still fire.

    A gap longer than the delegate's own step timeout is not a long step:
    nothing in the harness would let a healthy one get there, so this is the
    hang no other check reports.
    """
    import os

    from plimsoll.progress import DELEGATE_HEARTBEAT_TTL_S

    conn, root = running_run
    _set_executor(conn, "delegate")
    _detach(root, os.getpid())
    _beat(root, NOW - DELEGATE_HEARTBEAT_TTL_S - 60)
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "HUNG" in out
    assert "DEAD" not in out
    assert "delegate executor" in out


def test_delegate_budget_outlasts_the_delegate_step_timeout():
    """The budget is derived from the executor's own "wedged" line, not guessed.

    If someone raises `DELEGATE_STEP_TIMEOUT_S`, a monitor that kept the old
    number would call every long step hung; this is what catches that.
    """
    from plimsoll.executor import DELEGATE_STEP_TIMEOUT_S
    from plimsoll.progress import DELEGATE_HEARTBEAT_TTL_S

    assert DELEGATE_HEARTBEAT_TTL_S > DELEGATE_STEP_TIMEOUT_S


def test_a_hung_loop_executor_is_still_caught_at_the_shorter_budget(running_run):
    """The two budgets are not one budget: the loop path keeps the tighter one."""
    import os

    from plimsoll.progress import DELEGATE_HEARTBEAT_TTL_S, HEARTBEAT_TTL_S

    conn, root = running_run
    _set_executor(conn, "loop")
    _detach(root, os.getpid())
    # A gap the delegate would call healthy, on the executor that beats
    # between steps of its own tool loop.
    _beat(root, NOW - DELEGATE_HEARTBEAT_TTL_S + 600)
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "HUNG" in out
    assert "loop executor" in out
    assert HEARTBEAT_TTL_S < DELEGATE_HEARTBEAT_TTL_S


def test_a_run_row_without_an_executor_takes_the_tighter_budget(running_run):
    """Absent evidence takes the loud side, the same rule §7 applies elsewhere.

    A row from a database predating the `executor` column has no such key.
    The monitor must neither crash on it nor quietly grant it an hour of
    silence.
    """
    from plimsoll.progress import HEARTBEAT_TTL_S, heartbeat_ttl, run_executor

    conn, _ = running_run
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    row = cur.execute("SELECT id, mode FROM run").fetchone()
    assert run_executor(row) == "loop"
    assert heartbeat_ttl(row) == HEARTBEAT_TTL_S


def test_no_pid_file_is_unknown_not_running(running_run):
    """The power-cut case: died before detaching, so nothing was recorded.

    Absence of evidence must render as absence of evidence — the same rule
    §7 already applies to an unreachable database.
    """
    conn, root = running_run
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "unknown" in out
    assert "no pid recorded" in out
    assert "DEAD" not in out


def test_ended_run_with_a_dead_pid_is_not_alarming(running_run):
    """A run that finished and stopped is the normal case, not a fault."""
    conn, root = running_run
    with conn:
        conn.execute(
            "UPDATE run SET ended_at = ?, end_reason = 'goal_verified' WHERE id = ?",
            (NOW - 10, RUN_ID),
        )
    _detach(root, _dead_pid())
    out = render_progress(conn, now=NOW, git_root=str(root))
    assert "DEAD" not in out
    assert "run ended" in out


def test_no_root_omits_the_liveness_line_rather_than_guessing(running_run):
    """Nothing to probe means say nothing, exactly as with the commit line."""
    conn, _ = running_run
    out = render_progress(conn, now=NOW)
    assert "loop:" not in out
    assert "DEAD" not in out


def test_open_mode_frontier_marks_stale_states_too(tmp_path):
    """The open rendering reads the same states and needs the same honesty."""
    conn = open_db(tmp_path)
    try:
        with conn:
            _mk_run(conn, mode="open", goal="find out")
            _mk_item(conn, "i_0", 0, state="running", bears_on="the question",
                     claim_id="c_0", heartbeat_at=NOW - 60)
        _detach(tmp_path, _dead_pid())
        out = render_progress(conn, now=NOW, git_root=str(tmp_path))
        assert "stale: no loop is running" in out
        assert "DEAD" in out
    finally:
        conn.close()


class TestCompactRendering:
    """The default view: what changed, not the whole ledger.

    An INTERPRET-written goal is a solid paragraph, identical on every check,
    and a long-running open run accumulates dozens of findings whose evidence
    fields hold pasted command output. Printed in full on every look, the two
    things that actually move — the finding count and the frontier — end up
    off the top of the terminal. This is a reading of the same data, not a
    different set of facts: nothing here is an estimate, and there is still no
    percentage anywhere.
    """

    def test_the_goal_is_clipped_but_says_so(self, open_db_fixture):
        long_goal = "find why the bridge resonates and how far " * 20
        with open_db_fixture:
            open_db_fixture.execute(
                "UPDATE run SET goal = ?", (long_goal,)
            )
        out = render_progress(open_db_fixture, now=NOW)
        assert "--full shows all" in out
        assert all(len(line) < 100 for line in out.split("\n"))

    def test_a_short_goal_is_not_clipped(self, open_db_fixture):
        """Negative control: the marker must mean something. Most goals are
        short enough to print whole, and a permanent '…' would train the
        operator to ignore it."""
        out = render_progress(open_db_fixture, now=NOW)
        assert "find why the bridge resonates" in out
        assert "clipped" not in out

    def test_findings_show_claims_without_their_evidence(self, open_db_fixture):
        out = render_progress(open_db_fixture, now=NOW)
        assert "the two modes are coupled" in out
        assert "obtained by:" not in out
        assert "evidence:" not in out

    def test_the_counts_are_reported(self, open_db_fixture):
        """The number is the thing you check on a run you are waiting for."""
        out = render_progress(open_db_fixture, now=NOW)
        assert "1 established" in out
        assert "1 ruled out" in out
        assert "FRONTIER  (2 not yet finished)" in out
        # The reference point that was missing: a count against a total.
        assert "1 of 3 checklist items done" in out

    def test_full_restores_everything(self, open_db_fixture):
        out = render_progress(open_db_fixture, now=NOW, full=True)
        assert "obtained by: pytest tests/test_modes.py" in out
        assert "bears on goal: tests the damper hypothesis" in out

    def test_the_alarms_survive_the_compact_view(self, open_db_fixture, tmp_path):
        """The one thing that must never be summarised away."""
        from plimsoll.events import append_event, events_path

        # The table write is what these assertions read, but append_event
        # writes the file too: ":memory:" here left a literal `:memory:/`
        # directory in the checkout, so the root must be a real one.
        path = events_path(tmp_path)
        append_event(
            open_db_fixture,
            path,
            RUN_ID,
            "stall.detected",
            data={"window": 3, "items_since_result": 9, "tried": []},
        )
        out = render_progress(open_db_fixture, now=NOW)
        assert out.startswith("STALLED")


class TestMemoryContradictions:
    """``memory.contradicted`` (schema v22) used to render nowhere. LATER.md,
    2026-08-04: ``progress._alarms`` is the site, same shape as the two
    alarms above."""

    def _fire(self, conn, root, **data):
        from plimsoll.events import append_event, events_path

        # The table write is what the renderer reads, but append_event writes
        # the file too, so the root must be a real directory (":memory:" here
        # left a literal `:memory:/` directory in the checkout).
        append_event(conn, events_path(root), RUN_ID, "memory.contradicted", data=data)

    def test_a_contradiction_is_reported(self, open_db_fixture, tmp_path):
        self._fire(open_db_fixture, tmp_path, probe="docker", was=None, now="Docker version 24.0.5")
        out = render_progress(open_db_fixture, now=NOW)
        assert "CONTRADICTED" in out
        assert "docker: absent → Docker version 24.0.5" in out

    def test_no_contradiction_is_silent(self, open_db_fixture):
        """Negative control: an alarm that fires on every run is wallpaper."""
        out = render_progress(open_db_fixture, now=NOW)
        assert "CONTRADICTED" not in out

    def test_every_probe_is_listed_not_only_the_latest(self, open_db_fixture, tmp_path):
        """Unlike a stall or an exhausted queue, there is no single 'current'
        contradiction: two different probes changing are two separate facts,
        neither superseding the other."""
        self._fire(open_db_fixture, tmp_path, probe="docker", was=None, now="present")
        self._fire(open_db_fixture, tmp_path, probe="cargo", was="1.70.0", now="1.75.0")
        out = render_progress(open_db_fixture, now=NOW)
        assert "2 probe(s)" in out
        assert "docker: absent → present" in out
        assert "cargo: 1.70.0 → 1.75.0" in out

    def test_survives_a_finished_run(self, running_run):
        """A closed run's plan having been built on a fact that later changed
        is still true after the run stops, unlike a stall or exhaustion."""
        conn, root = running_run
        self._fire(conn, root, probe="node", was="present", now=None)
        with conn:
            conn.execute(
                "UPDATE run SET ended_at = ?, end_reason = 'goal_verified'"
                " WHERE id = ?",
                (NOW - 10, RUN_ID),
            )
        out = render_progress(conn, now=NOW, git_root=str(root))
        assert "CONTRADICTED" in out
        assert "node: present → absent" in out


class TestTransportRetries:
    """SPEC §4: count transport retries apart, and surface them apart.

    The column has always been written faithfully and never read back, which
    left the two runs §4 exists to tell apart looking identical in `progress`:
    one slow because the transport keeps backing off, one slow because it is
    stuck. Both renderings need it, because closed and open are separate code
    paths, and neither may present the number as item failures: a transport
    retry is precisely the thing that does *not* consume an item attempt.
    """

    def test_transport_retries_render_in_the_closed_report(self, tmp_path):
        conn = open_db(tmp_path)
        with conn:
            _mk_run(conn, mode="closed", goal="ship the widget")
            _mk_item(conn, "i_1", 1, state="done")
            _mk_item(conn, "i_2", 2, state="ready")
            _mk_attempt(conn, "a_1", "i_1", cost_usd=0.10, transport_retries=2)
            _mk_attempt(conn, "a_2", "i_2", cost_usd=0.20, transport_retries=1)
        out = render_progress(conn, now=NOW)
        assert "transport retries: 3 across 2 attempts" in out
        # Labelled as what they are, and never as item failures.
        assert "never item attempts" in out
        assert "failure" not in out.lower()
        # Surfaced *separately*, not folded into the cost series.
        assert "iteration costs: $0.1000, $0.2000" in out
        conn.close()

    def test_transport_retries_render_in_the_open_report(self, tmp_path):
        conn = open_db(tmp_path)
        with conn:
            _mk_run(conn, mode="open", goal="find why the bridge resonates")
            _mk_item(conn, "i_1", 1, state="ready")
            _mk_attempt(conn, "a_1", "i_1", cost_usd=0.10, transport_retries=4)
        out = render_progress(conn, now=NOW)
        assert "TRANSPORT RETRIES  4 across 1 attempt" in out
        assert "never item attempts" in out
        assert "failure" not in out.lower()
        # The open rendering still invents no denominator: "4 across 1
        # attempt" is a count of two things, not one over the other.
        assert not FRACTION.search(out), out
        assert not PERCENTAGE.search(out), out
        conn.close()

    def test_no_transport_retry_line_renders_in_a_closed_run_without_retries(
        self, closed_db
    ):
        """Negative control: the line must mean something when it appears.

        This fixture's attempts were never retried, and it is the same fixture
        that proves the cost lines above. A line reading "0" on every healthy
        run is wallpaper, and an operator trained to skip it will skip it on
        the run where it finally says something.
        """
        out = render_progress(closed_db, now=NOW)
        assert "transport retries" not in out.lower()
        assert "backoffs survived" not in out

    def test_no_transport_retry_line_renders_in_an_open_run_without_retries(
        self, open_db_fixture
    ):
        """The same negative control on the other code path."""
        out = render_progress(open_db_fixture, now=NOW, full=True)
        assert "transport retries" not in out.lower()
        assert "backoffs survived" not in out
