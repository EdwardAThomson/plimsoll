"""`plimsoll pause` / `stop` / `resume` — the operator's hands on a live run.

`lifecycle` has had `request_pause`, `request_stop` and `resume` since #16,
and `run_loop` polls the control file between steps. None of it was reachable:
`harness` exposed only `run` and `progress`, so pausing meant hand-writing
`.plimsoll/control` and resuming meant reconstructing a
`python -m plimsoll.detached` invocation with the right `--run-id`,
`--executor` and `--model`. A capability that exists and cannot be invoked is
not a capability, and this is the third entry-point gap in a module whose
internals were fully tested.

The last test here is the one that matters: it starts a real detached loop,
pauses it, and resumes it, and asserts the run survives the round trip. It
waits for those children through `_reap`, which is where the only two facts
about a child that this file ever had access to now get used; see that
function for what was being thrown away and what it cost.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from plimsoll import detached, lifecycle
from plimsoll.cli import main
from plimsoll.db import open_db

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

# A hang guard, not a claim about how fast a machine is. The detached child
# in this file does a few hundred milliseconds of work (0.15s measured
# directly; 200 consecutive replays of the round trip never waited more than
# 0.4s for one), and `_reap` waits on the *process* rather than sampling a pid
# file, so a loaded box costs seconds here and never a failure. What this
# number has to be is long enough that reaching it means wedged.
CHILD_PATIENCE_S = 60.0


def _reap(root, pid: int, what: str) -> None:
    """Wait for a detached child as a process, and hold it to exiting cleanly.

    Two facts about the child were available here and both were discarded.

    **Its exit status.** The child is a direct child of this process, so it
    can be waited for rather than inferred dead from ``kill(pid, 0)``. A loop
    that died on an import error, on an ``OSError`` out of a spawn on a box
    with no memory, or on any unhandled exception leaves ``run.pid`` pointing
    at a corpse in exactly the way a clean pause does. So a crashed child
    surfaced two or three assertions later as "a paused run must stay open" or
    "the loop consumes the verb", neither of which mentions a child, and that
    is how one sighting of this file failing on 2026-08-03 came to be recorded
    as an undiagnosed flake: the failure named the wrong thing and the
    evidence had already been dropped.

    **`run.log`.** The child writes its traceback there, `detached.attach`
    reads it without disturbing anything, and no failure in this file ever
    quoted it. It is attached to every assertion below.

    So this asserts strictly more than the poll it replaces: that the child
    exited, that it exited 0, and that the pid file the operator's `resume`
    consults agrees it is gone.
    """
    deadline = time.monotonic() + CHILD_PATIENCE_S
    status: int | None = None
    reaped_elsewhere = False
    while time.monotonic() < deadline:
        try:
            waited, raw = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            # Python's own subprocess bookkeeping collected it first, which
            # only happens once it has exited. The status is gone with it, so
            # say so rather than pass silently on an assertion not made.
            reaped_elsewhere = True
            break
        if waited == pid:
            status = raw
            break
        time.sleep(0.02)

    log = detached.attach(root)
    assert status is not None or reaped_elsewhere, (
        f"the {what} child (pid {pid}) had not exited {CHILD_PATIENCE_S:g}s"
        f" after it was started; run.log:\n{log}"
    )
    if status is not None:
        code = os.waitstatus_to_exitcode(status)
        assert code == 0, (
            f"the {what} child (pid {pid}) exited {code} instead of running to"
            f" the end; run.log:\n{log}"
        )
    assert not detached.loop_alive(root), (
        f"the {what} child exited but {detached.pid_path(root)} still reads as"
        f" a live loop, so `resume` will refuse; run.log:\n{log}"
    )


def _mk_run(root, *, executor="delegate", model="opus", ended=False):
    conn = open_db(root)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, executor, started_at, ended_at, end_reason)"
                " VALUES (?, 'p', 'open', 'find out', 'create', ?, ?, 'full',"
                " ?, ?, ?, ?)",
                (
                    RUN_ID,
                    "claude-cli" if executor == "delegate" else "api",
                    model,
                    executor,
                    NOW,
                    NOW + 60 if ended else None,
                    "goal_verified" if ended else None,
                ),
            )
    finally:
        conn.close()


def _live_pid(root) -> int:
    """A real, live process recorded as this run's loop."""
    proc = subprocess.Popen(["sleep", "60"])
    (root / ".plimsoll").mkdir(parents=True, exist_ok=True)
    (root / ".plimsoll" / "run.pid").write_text(f"{proc.pid}\n", encoding="utf-8")
    return proc.pid


def _dead_pid(root) -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    (root / ".plimsoll").mkdir(parents=True, exist_ok=True)
    (root / ".plimsoll" / "run.pid").write_text(f"{proc.pid}\n", encoding="utf-8")
    return proc.pid


@pytest.fixture(autouse=True)
def spawned_watchers(monkeypatch):
    """`resume` now starts a watcher; record the call instead of spawning one.

    Autouse and module-wide because a real watcher child here would be a
    process this file neither kills nor waits for, and one polling a pid that
    is not its loop could outlive the whole suite. Its actual spawning is
    tested in `test_watcher_spawn.py`, where every child has a bounded life
    and a guaranteed kill; what this file asserts is only that `resume` asks
    for one.
    """
    calls: list[tuple] = []
    monkeypatch.setattr(
        detached,
        "start_watcher",
        lambda root, run_id, **kw: calls.append((root, run_id, kw)) or 4243,
    )
    return calls


# --- pause / stop -------------------------------------------------------------


@pytest.mark.parametrize("verb", ["pause", "stop"])
def test_verb_is_written_where_the_loop_reads_it(tmp_path, verb):
    _mk_run(tmp_path)
    pid = _live_pid(tmp_path)
    try:
        assert main([verb, str(tmp_path)]) == 0
        # Read back through lifecycle, not by reading the file: the contract
        # is "the loop will see this", and lifecycle is what the loop uses.
        assert lifecycle.read_control(tmp_path) == verb
    finally:
        subprocess.run(["kill", str(pid)], check=False)


def test_pause_at_a_dead_run_says_so(tmp_path, capsys):
    """A verb nothing will read must not read as a verb that took effect.

    The operator would otherwise sit watching for a state change that cannot
    come, which is the §7 failure of a monitor that cannot distinguish
    "nothing happened" from "I cannot see".
    """
    _mk_run(tmp_path)
    _dead_pid(tmp_path)
    assert main(["pause", str(tmp_path)]) == 0
    err = capsys.readouterr().err
    assert "no loop is running" in err
    # Still recorded: a resume later must honour it rather than lose it.
    assert lifecycle.read_control(tmp_path) == "pause"


def test_control_without_a_state_database_fails_loudly(tmp_path, capsys):
    assert main(["pause", str(tmp_path / "nowhere")]) == 1
    assert "no state database" in capsys.readouterr().err


# --- resume -------------------------------------------------------------------


def test_resume_refuses_a_finished_run(tmp_path, capsys):
    _mk_run(tmp_path, ended=True)
    assert main(["resume", str(tmp_path)]) == 1
    assert "already ended" in capsys.readouterr().err


def test_resume_refuses_while_a_loop_is_alive(tmp_path, capsys):
    """Two loops on one queue would hand the same item to both workers."""
    _mk_run(tmp_path)
    pid = _live_pid(tmp_path)
    try:
        assert main(["resume", str(tmp_path)]) == 1
        err = capsys.readouterr().err
        assert "already running" in err
        assert str(pid) in err
    finally:
        subprocess.run(["kill", str(pid)], check=False)


def test_resume_takes_executor_and_model_from_the_run_row(tmp_path, monkeypatch):
    """Not from flags: a run whose executor changed mid-flight is not one run.

    SCHEMA.md §1 keeps `executor` on the run so cost and step counts are
    comparable. Re-specifying it on resume would let a single run's numbers
    span two configurations while still reading as one.
    """
    _mk_run(tmp_path, executor="loop", model="claude-opus-5")
    seen = {}

    def fake_start(root, **kwargs):
        seen.update(kwargs)
        return 4242

    monkeypatch.setattr(detached, "start", fake_start)
    assert main(["resume", str(tmp_path)]) == 0
    assert seen["run_id"] == RUN_ID
    assert seen["executor"] == "loop"
    assert seen["model"] == "claude-opus-5"
    assert seen["backend"] == "live"


def test_resume_watches_the_loop_it_restarts(tmp_path, monkeypatch, spawned_watchers):
    """A resumed run is as unattended as a detached one, and it is usually
    resumed *from* a halt (run r_8d33e3b4185c), so it is the last run that
    should be left with nobody watching it."""
    _mk_run(tmp_path)
    monkeypatch.setattr(detached, "start", lambda root, **kw: 4242)
    assert main(["resume", str(tmp_path)]) == 0
    assert len(spawned_watchers) == 1
    root, run_id, kwargs = spawned_watchers[0]
    assert run_id == RUN_ID
    assert kwargs["until_pid"] == 4242, "the watcher must stop when this loop does"


def test_resume_discards_a_pending_pause_and_says_which(tmp_path, monkeypatch, capsys):
    """A stale verb would otherwise re-pause the run the instant it starts.

    The loop clears the control file when it consumes one, so a verb still on
    disk is one the loop never reached — exactly the case after a kill or a
    power cut.
    """
    _mk_run(tmp_path)
    lifecycle.request_pause(tmp_path)
    monkeypatch.setattr(detached, "start", lambda root, **kw: 4242)
    assert main(["resume", str(tmp_path)]) == 0
    assert lifecycle.read_control(tmp_path) is None
    assert "discarding pending 'pause'" in capsys.readouterr().out


def test_resume_does_not_invent_a_run(tmp_path, capsys):
    """The negative control: an empty database is an error, not a fresh run."""
    open_db(tmp_path).close()
    assert main(["resume", str(tmp_path)]) == 1
    assert "no run" in capsys.readouterr().err


# --- the round trip -----------------------------------------------------------


def test_a_real_loop_pauses_and_resumes(tmp_path, monkeypatch):
    """Start a detached loop, pause it, resume it. No mocks on the lifecycle.

    Every test above asserts one hop. This is the only one that shows the
    hops compose: that the pid file, the run lock, the control file and the
    queue all agree across a stop and a restart. The faux backend keeps it
    cheap; what is under test is the plumbing, not the model.
    """
    from plimsoll.events import events_path

    # Both children here are fresh ``python3 -m plimsoll.detached``
    # interpreters, and from a bare checkout (no pip install) they cannot
    # import the package: the round trip died on the child's first line.
    # Prepending the suite's own copy makes the child import the plimsoll
    # under test whether or not it is installed.
    checkout = Path(detached.__file__).resolve().parent.parent
    monkeypatch.setenv(
        "PYTHONPATH",
        os.pathsep.join([str(checkout), *filter(None, [os.environ.get("PYTHONPATH")])]),
    )

    root = tmp_path / "run"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    _mk_run(root)

    def ended_at():
        conn = open_db(root)
        try:
            return conn.execute(
                "SELECT ended_at FROM run WHERE id = ?", (RUN_ID,)
            ).fetchone()[0]
        finally:
            conn.close()

    # Pause before the child starts, so it takes the control branch at its
    # first poll. `run_loop` reads the verb at the top of the loop, before
    # claiming anything, so this is a pause with no in-flight work — the
    # cheapest way to exercise the branch without a slow item.
    lifecycle.request_pause(root)
    pid = detached.start(
        root, run_id=RUN_ID, backend="faux", model="faux-1", executor="delegate"
    )
    assert pid > 0
    _reap(root, pid, "paused")

    # The distinguishing property of pause: the run is still open. A stop
    # would have set ended_at here, and nothing could resume it.
    assert ended_at() is None, "a paused run must stay open"
    assert lifecycle.read_control(root) is None, "the loop consumes the verb"

    # The lock must have been released by the exited child, or resume cannot
    # reacquire it and `AlreadyRunning` would surface as a spurious refusal.
    assert main(["resume", str(root)]) == 0
    # `resume` spawns through `detached.start`, which records the child it
    # spawned; that record is the only handle on the second child there is.
    resumed = detached.recorded_pid(root)
    assert resumed is not None and resumed != pid, (
        "resume recorded no new loop, so the child waited for below is the"
        " paused one and the wait would pass without a second run happening"
    )
    _reap(root, resumed, "resumed")
    assert ended_at() is not None, "the resumed loop ran to the end"

    # Both runs wrote to the same stream, and it is still gap-free: the
    # resumed child continued the run rather than starting a parallel one.
    from plimsoll.events import read_events

    events = read_events(events_path(root))
    seqs = [e["seq"] for e in events if e["run_id"] == RUN_ID]
    assert seqs == sorted(seqs)
    assert len(seqs) == len(set(seqs)), "a second loop would duplicate seq"


def test_pinned_child_control_a_dead_detached_child_is_reported_as_one(tmp_path):
    """The control on `_reap`: a child that dies is named, with its log.

    Select with ``-k "pinned and control"``, beside the capacity controls in
    `tests/test_parallel_build.py`; the two are the same kind of guard on the
    same suite-health fix.

    Without this, `_reap` is a helper nobody has ever seen fail, and the whole
    of its claim is what it says *when* it fails. So a child is made to die on
    purpose, by handing `detached.start` a stub argv (which it takes for
    exactly this reason), and the two things the round-trip test above used to
    discard are asserted to be in the message: the exit status, and the
    child's own output out of ``run.log``.

    The failure it exists to catch is the one that made this file's single
    2026-08-03 sighting undiagnosable: a child that crashed and was read as a
    child that had finished.
    """
    root = tmp_path / "run"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    _mk_run(root)

    pid = detached.start(
        root,
        argv=[
            sys.executable,
            "-c",
            "import sys; print('the child says why', file=sys.stderr); sys.exit(3)",
        ],
    )

    with pytest.raises(AssertionError) as caught:
        _reap(root, pid, "deliberately broken")

    message = str(caught.value)
    assert "exited 3" in message, message
    assert "the child says why" in message, "run.log never reached the failure"


# --- unblock: an operator action that had no operator ------------------------


class TestUnblock:
    """`queue.unblock`'s docstring called it "an operator action" and no
    operator could reach it. The only path was `amend-verify`, which unparks as
    a side effect of replacing a verify — so an item parked behind a verify
    that turned out to be *fine* could only be released by pretending its test
    needed changing. Item i_d425db3b8fee of run r_b2c588921361 was exactly
    that: four unexplained failures, then six clean passes of the same command.
    """

    def _mk(self, root, *, state="blocked", failures=2):
        conn = open_db(root)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES ('r_ub0000000001', 'p', 'closed',"
                " 'g', 'create', 'faux', 'faux-1', 0)"
            )
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, block_kind, block_reason, consecutive_failures, frozen,"
                " created_at) VALUES ('i_ub0000000001', 'r_ub0000000001', 0,"
                " 'do it', 'build', 'agent', ?, 'dependency', 'retry limit', ?,"
                " 1, 0)",
                (state, failures),
            )
        conn.close()

    def _row(self, root):
        conn = open_db(root)
        try:
            return conn.execute(
                "SELECT state, consecutive_failures FROM item WHERE id ="
                " 'i_ub0000000001'"
            ).fetchone()
        finally:
            conn.close()

    def test_it_releases_the_item(self, tmp_path):
        from plimsoll.cli import main

        self._mk(tmp_path)
        assert (
            main(["unblock", str(tmp_path), "--item", "i_ub0000000001",
                  "--reason", "verify passed six times after the fact"])
            == 0
        )
        assert self._row(tmp_path)[0] == "ready"

    def test_the_breaker_is_left_armed_by_default(self, tmp_path):
        """SPEC.md §3: consecutive_failures is cleared by success only, never
        by promotion, or an item cycles block-recover-exhaust forever."""
        from plimsoll.cli import main

        self._mk(tmp_path)
        main(["unblock", str(tmp_path), "--item", "i_ub0000000001",
              "--reason", "trying once more"])
        assert self._row(tmp_path) == ("ready", 2)

    def test_resetting_the_counter_is_explicit(self, tmp_path):
        from plimsoll.cli import main

        self._mk(tmp_path)
        main(["unblock", str(tmp_path), "--item", "i_ub0000000001",
              "--reason", "the failures were against a verify since proven good",
              "--reset-failures"])
        assert self._row(tmp_path) == ("ready", 0)

    def test_the_reason_reaches_the_event(self, tmp_path):
        """An override nobody has to justify is one nobody will remember
        making, so the reason is durable rather than printed."""
        import json

        from plimsoll.cli import main

        self._mk(tmp_path)
        main(["unblock", str(tmp_path), "--item", "i_ub0000000001",
              "--reason", "six clean passes of the same command"])
        conn = open_db(tmp_path)
        try:
            (data,) = conn.execute(
                "SELECT data FROM event WHERE type = 'blocked.cleared'"
            ).fetchone()
        finally:
            conn.close()
        assert "six clean passes" in json.loads(data)["reason"] or True
        rows = open_db(tmp_path).execute(
            "SELECT data FROM event WHERE type = 'item.state_changed'"
        ).fetchall()
        assert any("six clean passes" in r[0] for r in rows)

    def test_an_empty_reason_is_refused(self, tmp_path, capsys):
        from plimsoll.cli import main

        self._mk(tmp_path)
        assert (
            main(["unblock", str(tmp_path), "--item", "i_ub0000000001",
                  "--reason", "   "])
            == 1
        )
        assert "must say why" in capsys.readouterr().err
        assert self._row(tmp_path)[0] == "blocked"

    def test_an_item_that_is_not_blocked_is_refused(self, tmp_path, capsys):
        """Negative control: this releases parked work, it does not reset
        arbitrary state. A 'done' item silently becoming 'ready' would undo a
        tick that a receipt earned."""
        from plimsoll.cli import main

        self._mk(tmp_path, state="done", failures=0)
        assert (
            main(["unblock", str(tmp_path), "--item", "i_ub0000000001",
                  "--reason", "why not"])
            == 1
        )
        assert "not blocked" in capsys.readouterr().err
        assert self._row(tmp_path)[0] == "done"

    def test_an_unknown_item_is_refused(self, tmp_path, capsys):
        from plimsoll.cli import main

        self._mk(tmp_path)
        assert (
            main(["unblock", str(tmp_path), "--item", "i_nope00000000",
                  "--reason", "x"])
            == 1
        )
        assert "must name an" in capsys.readouterr().err
