"""Detached operation (core-plan #16b): start / lock / heartbeat / attach.

The verify contract: ``start`` returns before the run ends; the run survives
its parent process exiting (SIGHUP to the parent leaves the child alive); a
second ``start`` against a locked worktree is refused; and a killed loop
leaves a stale heartbeat the watcher reports rather than reads as quiet.

Stub-child tests use a plain sleeper argv so the detachment mechanics are
exercised in isolation; the end-to-end test drives the real
``python -m plimsoll.detached`` entry over a faux script. Every spawned
process is SIGKILLed in a finally — a detached straggler outliving the test
run is exactly the hazard this module exists to manage.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from plimsoll import detached
from plimsoll.db import open_db
from plimsoll.events import CorruptStream, append_event, events_path, read_events
from plimsoll.faux_backend import FauxBackend
from plimsoll.lifecycle import run_loop

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]


def _kill(pid: int) -> None:
    """SIGKILL and (when it is our direct child) reap — never leak a sleeper."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, 0)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _wait_until(predicate, *, timeout_s: float = 30.0, interval_s: float = 0.05):
    """Bounded deadline poll — never a bare sleep as an assertion."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval_s)
    return None


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _insert_run(conn, *, started_at=NOW):
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (RUN_ID, started_at),
        )


def _insert_item(conn, iid, *, ordinal=0, verify=()):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}_{index}", iid, command),
            )
        conn.execute("UPDATE item SET frozen = 1")


# --- start: immediate return and detachment ---------------------------------


class TestStart:
    def test_start_returns_before_run_ends(self, tmp_path):
        pid = detached.start(tmp_path, SLEEPER)
        try:
            # start returned while the child (a 120s sleeper) is still alive:
            # it did not wait for the run.
            assert _alive(pid)
            recorded = int(detached.pid_path(tmp_path).read_text().strip())
            assert recorded == pid
        finally:
            _kill(pid)

    def test_run_survives_parent_sighup(self, tmp_path):
        """The verify's literal assertion: SIGHUP to the parent leaves the
        child alive. An intermediate process starts the run, reports the pid,
        then SIGHUPs itself — the detached grandchild must not go with it.

        The intermediate resets SIGHUP to SIG_DFL before signalling itself,
        and that line is the whole test's correctness. A SIG_IGN disposition
        is inherited across fork *and* exec, so whatever this suite is run
        under is inherited by every process it spawns. Run from an ordinary
        shell that is nothing; run from a detached harness loop — which is
        started under `nohup`, i.e. with SIGHUP ignored — the intermediate
        inherits the ignore, survives the signal it sends itself, exits 0, and
        the assertion below fails on a system that is behaving perfectly.

        That is not hypothetical. It parked item i_d425db3b8fee of run
        r_b2c588921361 four times on 2026-08-01, and cost two wrong diagnoses
        (load, then a busy-spin in test_events) before receipts started
        capturing verify output and the failure could simply be read. It could
        never be reproduced by hand because reproducing it by hand means being
        a detached run.

        What the test means to assert is that the grandchild outlives its
        parent's death. Whether *this* process happens to ignore SIGHUP is not
        part of that claim, so it is pinned rather than inherited.
        """
        sleeper_src = SLEEPER[2]
        code = (
            "import os, signal, sys\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from plimsoll import detached\n"
            f"pid = detached.start({str(tmp_path)!r},"
            f" [sys.executable, '-c', {sleeper_src!r}])\n"
            "print(pid, flush=True)\n"
            "signal.signal(signal.SIGHUP, signal.SIG_DFL)\n"
            "os.kill(os.getpid(), signal.SIGHUP)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True
        )
        assert proc.returncode == -signal.SIGHUP, proc.stderr
        pid = int(proc.stdout.strip())
        try:
            # The intermediate parent is dead (returncode above); the
            # detached run it started is not.
            assert _alive(pid)
        finally:
            _kill(pid)

    def test_second_start_refused_until_holder_dies(self, tmp_path):
        pid = detached.start(tmp_path, SLEEPER)
        try:
            with pytest.raises(detached.AlreadyRunning):
                detached.start(tmp_path, SLEEPER)
            # the refused start spawned nothing: pid record is unchanged.
            assert int(detached.pid_path(tmp_path).read_text().strip()) == pid
        finally:
            _kill(pid)
        # SIGKILL released the lock with the process — no manual cleanup, the
        # next start simply succeeds.
        def try_start():
            try:
                return detached.start(tmp_path, SLEEPER)
            except detached.AlreadyRunning:
                return None
        pid2 = _wait_until(try_start, timeout_s=10.0)
        assert pid2 is not None
        _kill(pid2)

    def test_default_argv_needs_run_id(self, tmp_path):
        with pytest.raises(ValueError, match="run_id"):
            detached.start(tmp_path)


# --- heartbeat staleness: dead reads as dead, never as quiet ----------------


class TestHeartbeat:
    def test_stale_vs_fresh_vs_missing(self, tmp_path):
        conn = open_db(tmp_path)
        _insert_run(conn)
        path = events_path(tmp_path)
        append_event(conn, path, RUN_ID, "loop.heartbeat", data={"pid": 12345})
        conn.close()

        ts, pid = detached.last_heartbeat(path, RUN_ID)
        assert pid == 12345
        t0 = int(datetime.fromisoformat(ts).timestamp())
        # inside the TTL the loop is working; past it the loop is DEAD — a
        # killed loop must be reported, not read as quiet.
        assert detached.heartbeat_status(path, RUN_ID, now=t0 + 10, ttl_s=60) == "fresh"
        assert detached.heartbeat_status(path, RUN_ID, now=t0 + 61, ttl_s=60) == "stale"
        # a run that never beat is a distinct condition from one that stopped.
        assert (
            detached.heartbeat_status(path, "r_never0000000", now=t0, ttl_s=60)
            == "missing"
        )

    def test_loop_alive_probes_recorded_pid(self, tmp_path):
        assert detached.loop_alive(tmp_path) is False  # no pid file
        # a dead recorded pid: spawn-and-reap guarantees this pid is gone.
        proc = subprocess.Popen([sys.executable, "-c", ""])
        proc.wait()
        detached.pid_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        detached.pid_path(tmp_path).write_text(f"{proc.pid}\n")
        assert detached.loop_alive(tmp_path) is False
        detached.pid_path(tmp_path).write_text(f"{os.getpid()}\n")
        assert detached.loop_alive(tmp_path) is True

    def test_run_loop_beats_at_startup_and_boundaries(self, tmp_path):
        """In-process run: the stream carries this process's own heartbeats,
        at startup and at every item boundary / step poll."""
        root = tmp_path / "repo"
        root.mkdir()
        _git(root, "init", "-q")
        _git(root, "config", "user.name", "detached-test")
        _git(root, "config", "user.email", "detached-test@example.invalid")
        _git(root, "config", "commit.gpgsign", "false")
        (root / "README.md").write_text("hello\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "initial")

        state = tmp_path / "state"
        conn = open_db(state)
        _insert_run(conn)
        _insert_item(conn, "i_aaaaaaaaaaaa", verify=("test -f out1.txt",))
        path = events_path(state)
        script = FauxBackend(script=_faux_item_script())
        status = run_loop(
            conn, path, RUN_ID, script, root, now=NOW, control_root=state
        )
        assert status == "goal_verified"
        beats = [e for e in read_events(path) if e["type"] == "loop.heartbeat"]
        # one at startup, one per boundary poll, one per step poll: >= 2 for
        # a one-item run, and every beat names this very process.
        assert len(beats) >= 2
        assert all(e["data"]["pid"] == os.getpid() for e in beats)
        conn.close()


def _faux_item_script():
    from plimsoll.faux_backend import text_response, tool_call_response

    return [
        text_response("plan: write out1.txt"),
        tool_call_response(
            [("write_file", {"path": "out1.txt", "content": "built 1\n"})]
        ),
        text_response("wrote out1.txt"),
        text_response("summary: out1.txt added"),
        # Run-end DOC AUDIT (1b-13): found nothing.
        tool_call_response([("emit_audit", {"findings": []})]),
    ]


# --- the real child ---------------------------------------------------------


class TestRealChild:
    def test_end_to_end_detached_run(self, tmp_path):
        """The real ``-m plimsoll.detached`` entry: seeded worktree +
        faux script, started detached, drives the run to goal_verified."""
        root = tmp_path / "repo"
        root.mkdir()
        _git(root, "init", "-q")
        _git(root, "config", "user.name", "detached-test")
        _git(root, "config", "user.email", "detached-test@example.invalid")
        _git(root, "config", "commit.gpgsign", "true")  # harness must override
        (root / "README.md").write_text("hello\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "--no-gpg-sign", "-m", "initial")

        conn = open_db(root)  # production layout: .plimsoll inside the worktree
        _insert_run(conn, started_at=int(time.time()))
        _insert_item(conn, "i_aaaaaaaaaaaa", verify=("test -f out1.txt",))
        conn.close()

        script_path = tmp_path / "script.json"
        script_path.write_text(
            json.dumps(
                [
                    {"text": "plan: write out1.txt"},
                    {
                        "tool_calls": [
                            ["write_file", {"path": "out1.txt", "content": "built 1\n"}]
                        ]
                    },
                    {"text": "wrote out1.txt"},
                    {"text": "summary: out1.txt added"},
                    {"tool_calls": [["emit_audit", {"findings": []}]]},
                ]
            ),
            encoding="utf-8",
        )

        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT) + (
            os.pathsep + env["PYTHONPATH"] if "PYTHONPATH" in env else ""
        )
        pid = detached.start(root, run_id=RUN_ID, script=script_path, env=env)
        try:
            path = events_path(root)

            def run_ended():
                try:
                    return [e for e in read_events(path) if e["type"] == "run.ended"]
                except CorruptStream:
                    return None

            # start already returned — the run has not ended (nor could the
            # child have finished in the interpreter's own startup time).
            assert not run_ended()
            ended = _wait_until(run_ended, timeout_s=30.0)
            assert ended, detached.attach(root)
            assert ended[0]["data"]["end_reason"] == "goal_verified"
            # the item was really built and committed by the child.
            assert (root / "out1.txt").exists()
            assert "i_aaaaaaaaaaaa" in _git(root, "log", "--format=%s")
            beats = [
                e for e in read_events(path) if e["type"] == "loop.heartbeat"
            ]
            assert beats and all(e["data"]["pid"] == pid for e in beats)
            # the child's log is observable and says what happened.
            _wait_until(lambda: "goal_verified" in detached.attach(root),
                        timeout_s=10.0)
            assert "goal_verified" in detached.attach(root)
        finally:
            _kill(pid)


# --- attach -----------------------------------------------------------------


class TestAttach:
    def test_attach_is_read_only(self, tmp_path):
        log = detached.log_path(tmp_path)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("line 1\nline 2\nline 3\n", encoding="utf-8")
        before = log.stat()
        assert detached.attach(tmp_path) == "line 1\nline 2\nline 3\n"
        assert detached.attach(tmp_path, lines=2) == "line 2\nline 3\n"
        after = log.stat()
        # observation did not disturb: nothing written, nothing truncated.
        assert (before.st_size, before.st_mtime_ns) == (
            after.st_size,
            after.st_mtime_ns,
        )

    def test_attach_missing_log_is_empty(self, tmp_path):
        assert detached.attach(tmp_path) == ""
