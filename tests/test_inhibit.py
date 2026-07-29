"""Suspend inhibition around long runs (core-plan-1b 1b-10, SPEC §7).

The verify contract: the ``systemd-inhibit`` wrapper is applied when the
binary is available — a holder process spawned for the body's duration and
terminated on exit, including exceptional exit — and its absence (or a
failed spawn) is warned, never fatal: the body runs either way. The
detached entry wraps ``run_loop`` in it, so every real run is covered.
"""

from __future__ import annotations

import subprocess

import pytest

from build_harness import detached, inhibit
from build_harness.db import open_db

RUN_ID = "r_000000000001"
NOW = 1_753_747_200


class FakeHolder:
    def __init__(self):
        self.terminated = False
        self.waited = False

    def terminate(self):
        self.terminated = True

    def wait(self):
        assert self.terminated, "wait() must follow terminate()"
        self.waited = True


class Recorder:
    """Injectable which/popen/warn triple with a call log."""

    def __init__(self, *, which_result="/usr/bin/systemd-inhibit", spawn_error=None):
        self.which_result = which_result
        self.spawn_error = spawn_error
        self.which_calls = []
        self.popen_calls = []
        self.warnings = []
        self.holder = FakeHolder()

    def which(self, name):
        self.which_calls.append(name)
        return self.which_result

    def popen(self, argv, **kwargs):
        self.popen_calls.append((argv, kwargs))
        if self.spawn_error is not None:
            raise self.spawn_error
        return self.holder

    def warn(self, message):
        self.warnings.append(message)

    def inhibited(self, run_id):
        return inhibit.inhibited(
            run_id, which=self.which, popen=self.popen, warn=self.warn
        )


class TestInhibitArgv:
    def test_argv_blocks_sleep_and_idle_for_the_run(self):
        argv = inhibit.inhibit_argv(RUN_ID)
        assert argv[0] == "systemd-inhibit"
        assert "--mode=block" in argv
        assert "--what=sleep:idle" in argv
        assert "--who=build-harness" in argv
        # the run id is visible in `systemd-inhibit --list` output.
        assert any(RUN_ID in arg for arg in argv if arg.startswith("--why="))
        # the holder body keeps the lock alive and does nothing else.
        assert argv[-2:] == ["sleep", "infinity"]


class TestInhibited:
    def test_available_spawns_holder_and_terminates_it(self):
        rec = Recorder()
        ran = False
        with rec.inhibited(RUN_ID) as holder:
            ran = True
            assert holder is rec.holder
            assert not rec.holder.terminated
        assert ran
        assert rec.which_calls == ["systemd-inhibit"]
        (argv, kwargs), = rec.popen_calls
        assert argv == inhibit.inhibit_argv(RUN_ID)
        # the holder must not inherit the loop's stdio (run.log).
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["stdout"] is subprocess.DEVNULL
        assert kwargs["stderr"] is subprocess.DEVNULL
        assert rec.holder.terminated and rec.holder.waited
        assert rec.warnings == []

    def test_absent_warns_once_and_body_still_runs(self):
        rec = Recorder(which_result=None)
        ran = False
        with rec.inhibited(RUN_ID) as holder:
            ran = True
            assert holder is None
        assert ran
        assert rec.popen_calls == []
        (message,) = rec.warnings
        assert "suspend" in message

    def test_spawn_failure_warns_and_body_still_runs(self):
        rec = Recorder(spawn_error=OSError("exec format error"))
        ran = False
        with rec.inhibited(RUN_ID) as holder:
            ran = True
            assert holder is None
        assert ran
        (message,) = rec.warnings
        assert "suspend" in message

    def test_body_exception_propagates_and_holder_dies(self):
        # inhibit must not eat run errors, and must not leak the holder.
        rec = Recorder()
        with pytest.raises(RuntimeError, match="run blew up"):
            with rec.inhibited(RUN_ID):
                raise RuntimeError("run blew up")
        assert rec.holder.terminated and rec.holder.waited


class TestDetachedWiring:
    def test_main_wraps_run_loop_in_inhibited(self, tmp_path, monkeypatch):
        # A zero-item delegate run: run_loop completes without a backend, so
        # the test isolates the wiring. The recording context manager must
        # see the run id and be open across the run_loop call.
        events = []

        class RecordingCM:
            def __init__(self, run_id):
                events.append(("enter", run_id))

            def __enter__(self):
                return None

            def __exit__(self, *exc):
                events.append(("exit",))
                return False

        monkeypatch.setattr(inhibit, "inhibited", RecordingCM)

        real_run_loop = detached.lifecycle.run_loop

        def spying_run_loop(*args, **kwargs):
            events.append(("run_loop",))
            return real_run_loop(*args, **kwargs)

        monkeypatch.setattr(detached.lifecycle, "run_loop", spying_run_loop)

        root = tmp_path / "repo"
        root.mkdir()
        conn = open_db(root)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition,"
                " backend, model, preset, started_at) VALUES (?, 'p',"
                " 'closed', 'g', 'create', 'faux', 'faux-1', 'full', ?)",
                (RUN_ID, NOW),
            )
        conn.close()

        rc = detached.main(
            [str(root), "--run-id", RUN_ID, "--executor", "delegate"]
        )
        assert rc == 0
        assert events == [("enter", RUN_ID), ("run_loop",), ("exit",)]
