"""Suspend inhibition around long runs (core-plan-1b 1b-10, SPEC §7).

The verify contract: the ``systemd-inhibit`` wrapper is applied when the
binary is available — a holder process spawned for the body's duration and
terminated on exit, including exceptional exit — and its absence (or a
failed spawn) is warned, never fatal: the body runs either way. The
detached entry wraps ``run_loop`` in it, so every real run is covered.

One case was missing and it is the one this box is in: in an unprivileged LXC
container the binary resolves, ``Popen`` succeeds, and the holder then exits 1
with ``Failed to inhibit: Access denied``. Neither warning path fired, so the
run believed it was protected while nothing was holding a lock. A holder that
starts is not a holder that holds.
"""

from __future__ import annotations

import io
import subprocess

import pytest

from build_harness import detached, inhibit
from build_harness.db import open_db

RUN_ID = "r_000000000001"
NOW = 1_753_747_200


class FakeHolder:
    """Lives until terminated, unless ``exits_with`` makes it give up at once.

    ``wait(timeout=...)`` is the grace-window probe and ``wait()`` is the
    reap in ``finally``; they mean different things, so the fake answers them
    differently rather than collapsing both into one call.
    """

    def __init__(self, *, exits_with=None, stderr_text=""):
        self.terminated = False
        self.waited = False
        self.exits_with = exits_with
        self.stderr = io.StringIO(stderr_text)

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        if timeout is not None:
            if self.exits_with is None:
                raise subprocess.TimeoutExpired(cmd="systemd-inhibit", timeout=timeout)
            return self.exits_with
        assert self.terminated, "wait() must follow terminate()"
        self.waited = True
        return self.exits_with or 0


class Recorder:
    """Injectable which/popen/warn triple with a call log."""

    def __init__(
        self,
        *,
        which_result="/usr/bin/systemd-inhibit",
        spawn_error=None,
        holder_exits_with=None,
        holder_stderr="",
    ):
        self.which_result = which_result
        self.spawn_error = spawn_error
        self.which_calls = []
        self.popen_calls = []
        self.warnings = []
        self.holder = FakeHolder(
            exits_with=holder_exits_with, stderr_text=holder_stderr
        )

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
        # stderr is a pipe, not DEVNULL: the refusal is written there, and
        # discarding it left the one warning that matters with nothing to say.
        assert kwargs["stderr"] is subprocess.PIPE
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


class TestHolderThatStartsButDoesNotHold:
    """The LXC case: binary present, spawn fine, lock refused."""

    def test_immediate_exit_warns_and_yields_none(self):
        rec = Recorder(
            holder_exits_with=1,
            holder_stderr="Failed to inhibit: Access denied\n",
        )
        ran = False
        with rec.inhibited(RUN_ID) as holder:
            ran = True
            assert holder is None, (
                "a refused lock must not be yielded as if it were held"
            )
        assert ran, "inhibition is protection, never a precondition"
        (message,) = rec.warnings
        # The operator needs the reason, not just the fact — "Access denied"
        # and "Failed to connect to bus" are different problems to fix.
        assert "Access denied" in message
        assert "NOT inhibited" in message
        assert "suspend" in message

    def test_refused_holder_is_not_terminated_as_if_live(self):
        rec = Recorder(holder_exits_with=1)
        with rec.inhibited(RUN_ID):
            pass
        assert not rec.holder.terminated

    def test_a_holder_that_lives_is_not_mistaken_for_a_refusal(self):
        """The negative control: the check must not condemn a working holder.

        A grace probe that always reported failure would 'fix' this bug by
        warning on every host, which is the same as not warning at all.
        """
        rec = Recorder()
        with rec.inhibited(RUN_ID) as holder:
            assert holder is rec.holder
        assert rec.warnings == []


class TestAgainstRealSubprocesses:
    """No fakes: the grace probe against actual processes.

    The mocked tests above assert the wiring; these assert that `wait`,
    `TimeoutExpired` and the stderr pipe behave as the wiring assumes. The
    bug being fixed was invisible to mocks precisely because it lived in
    what a real process does after `Popen` returns.
    """

    def test_a_process_that_exits_is_detected_with_its_stderr(self):
        warnings = []
        script = "echo 'Failed to inhibit: Access denied' >&2; exit 1"

        with inhibit.inhibited(
            RUN_ID,
            which=lambda name: "/bin/sh",
            popen=lambda argv, **kw: subprocess.Popen(["sh", "-c", script], **kw),
            warn=warnings.append,
        ) as holder:
            assert holder is None
        (message,) = warnings
        assert "exited 1" in message
        assert "Access denied" in message

    def test_a_process_that_stays_up_is_held_and_then_reaped(self):
        warnings = []
        holders = []

        with inhibit.inhibited(
            RUN_ID,
            which=lambda name: "/bin/sh",
            popen=lambda argv, **kw: subprocess.Popen(["sh", "-c", "sleep 30"], **kw),
            warn=warnings.append,
            grace_s=0.2,
        ) as holder:
            assert holder is not None
            holders.append(holder)
            assert holder.poll() is None, "holder must be alive inside the body"
        assert warnings == []
        # Terminated on the way out, not leaked: `sleep 30` outliving the run
        # would be the leak the finally exists to prevent.
        assert holders[0].poll() is not None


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
