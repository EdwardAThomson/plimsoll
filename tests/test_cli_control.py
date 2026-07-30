"""`harness pause` / `stop` / `resume` — the operator's hands on a live run.

`lifecycle` has had `request_pause`, `request_stop` and `resume` since #16,
and `run_loop` polls the control file between steps. None of it was reachable:
`harness` exposed only `run` and `progress`, so pausing meant hand-writing
`.harness/control` and resuming meant reconstructing a
`python -m build_harness.detached` invocation with the right `--run-id`,
`--executor` and `--model`. A capability that exists and cannot be invoked is
not a capability, and this is the third entry-point gap in a module whose
internals were fully tested.

The last test here is the one that matters: it starts a real detached loop,
pauses it, and resumes it, and asserts the run survives the round trip.
"""

from __future__ import annotations

import subprocess
import time

import pytest

from build_harness import detached, lifecycle
from build_harness.cli import main
from build_harness.db import open_db

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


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
    (root / ".harness").mkdir(parents=True, exist_ok=True)
    (root / ".harness" / "run.pid").write_text(f"{proc.pid}\n", encoding="utf-8")
    return proc.pid


def _dead_pid(root) -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    (root / ".harness").mkdir(parents=True, exist_ok=True)
    (root / ".harness" / "run.pid").write_text(f"{proc.pid}\n", encoding="utf-8")
    return proc.pid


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
    from build_harness.events import events_path

    root = tmp_path / "run"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    _mk_run(root)

    def wait_for_exit():
        deadline = time.time() + 30
        while detached.loop_alive(root) and time.time() < deadline:
            time.sleep(0.2)
        assert not detached.loop_alive(root), "child did not exit within 30s"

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
    wait_for_exit()

    # The distinguishing property of pause: the run is still open. A stop
    # would have set ended_at here, and nothing could resume it.
    assert ended_at() is None, "a paused run must stay open"
    assert lifecycle.read_control(root) is None, "the loop consumes the verb"

    # The lock must have been released by the exited child, or resume cannot
    # reacquire it and `AlreadyRunning` would surface as a spurious refusal.
    assert main(["resume", str(root)]) == 0
    wait_for_exit()
    assert ended_at() is not None, "the resumed loop ran to the end"

    # Both runs wrote to the same stream, and it is still gap-free: the
    # resumed child continued the run rather than starting a parallel one.
    from build_harness.events import read_events

    events = read_events(events_path(root))
    seqs = [e["seq"] for e in events if e["run_id"] == RUN_ID]
    assert seqs == sorted(seqs)
    assert len(seqs) == len(set(seqs)), "a second loop would duplicate seq"
