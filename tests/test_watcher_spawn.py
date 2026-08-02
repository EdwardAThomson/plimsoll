"""Starting the watcher: the edge that never existed (run r_8d33e3b4185c).

`plimsoll/watcher.py` has been complete since core-plan #17 (six alert
kinds, its own heartbeat, pluggable delivery, a full test file) and nothing
ever started it. No run launched it, `--detach` did not spawn it, and no
document told an operator to. So on 2026-08-02 run r_8d33e3b4185c exhausted
its queue at 01:40 with one item parked and five behind it, and the operator
read about it at 11:00. SPEC.md §7 warns that "detached is not supervised";
in this codebase that had stopped being a warning and become the behaviour.

The verify contract here is the reachability, not the watcher: a detached
run spawns one, scoped to the run and told which pid to outlive; the
operator's `--notify-cmd` reaches it; alerts land somewhere durable with
nothing configured; a watcher that cannot be spawned does not take the run
with it; and the watcher does not outlive the loop, including on the paths
where the run ends without writing `run.ended`.

Every spawned process is SIGKILLed in a finally and every wait is a bounded
deadline poll. A test suite that leaks watcher processes is its own
incident.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from plimsoll import cli, detached, watcher
from plimsoll.db import open_db
from plimsoll.events import append_event, events_path

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]

EXHAUSTED_DATA = {
    "items_done": 2,
    "items_total": 8,
    "blocked": ["#3 i_aaaaaaaaaaaa"],
    "waiting_on_blocked": 5,
}


def _kill(pid: int | None) -> None:
    """SIGKILL and (when it is our direct child) reap: never leak a watcher."""
    if pid is None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, 0)


def _child_env() -> dict[str, str]:
    """This checkout on the child's path, as `TestRealChild` does it.

    The watcher child is spawned with `cwd=root` (the same convention the
    loop child uses), so a worktree with no `plimsoll` package in it would
    otherwise leave the child unable to import the code under test.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + (
        os.pathsep + env["PYTHONPATH"] if "PYTHONPATH" in env else ""
    )
    return env


def _wait_until(predicate, *, timeout_s: float = 30.0, interval_s: float = 0.05):
    """Bounded deadline poll: never a bare sleep as an assertion."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval_s)
    return None


def _seed_exhausted_run(root: Path) -> None:
    """A run whose queue has halted: the r_8d33e3b4185c shape, on disk."""
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (RUN_ID, NOW),
        )
    path = events_path(root)
    append_event(conn, path, RUN_ID, "run.started", data={"mode": "closed"})
    append_event(conn, path, RUN_ID, "run.exhausted", data=EXHAUSTED_DATA)
    conn.close()


# --- argv: one place, beside the loop child's -------------------------------


class TestArgv:
    def test_argv_names_the_run_and_the_pid_to_outlive(self):
        argv = detached.watcher_argv("/tmp/x", RUN_ID, until_pid=4242)
        # `-P` since 2026-08-02: the watcher is spawned with `cwd=root` like
        # the loop child and had the same defect
        # (tests/test_detached_safepath.py).
        assert argv[:4] == [
            sys.executable,
            detached.SAFE_PATH,
            "-m",
            "plimsoll.watcher",
        ]
        assert argv[4] == "/tmp/x"
        assert argv[argv.index("--run-id") + 1] == RUN_ID
        assert argv[argv.index("--until-pid") + 1] == "4242"

    def test_argv_forwards_the_operators_notify_cmd(self):
        argv = detached.watcher_argv("/tmp/x", RUN_ID, notify_cmd="ntfy pub build")
        assert argv[argv.index("--notify-cmd") + 1] == "ntfy pub build"

    def test_argv_omits_what_was_not_asked_for(self):
        """The negative control on the builder: absent options send no flag,
        so the watcher's own defaults apply rather than a second copy of them
        maintained here. `--alert-log` is never sent for exactly that reason."""
        argv = detached.watcher_argv("/tmp/x", RUN_ID)
        for flag in ("--notify-cmd", "--until-pid", "--interval-s", "--ttl-s",
                     "--alert-log"):
            assert flag not in argv


# --- the reachability: --detach starts one ----------------------------------


class _FakeInterp:
    mode = "closed"
    goal = "build the thing"
    decision = "create"


@pytest.fixture
def stub_preamble(monkeypatch):
    """SURVEY/INTERPRET/PLAN stubbed out: this file is about the hand-off.

    Both are the real module-level names `cmd_run` calls, so the code under
    test is unchanged; what is removed is two model calls.
    """
    monkeypatch.setattr(cli, "interpret", lambda *a, **k: _FakeInterp())
    monkeypatch.setattr(cli, "plan_until_accepted", lambda *a, **k: None)


def _run_detached(tmp_path, *extra):
    return cli.main(
        [
            "run",
            str(tmp_path),
            "--prompt",
            "build the thing",
            "--executor",
            "delegate",
            "--run-id",
            RUN_ID,
            "--detach",
            *extra,
        ]
    )


class TestDetachStartsAWatcher:
    def test_detached_run_spawns_a_watcher_for_that_run_and_pid(
        self, tmp_path, stub_preamble, monkeypatch, capsys
    ):
        """The defect itself: `--detach` spawned a loop and nothing else."""
        calls: list[tuple] = []
        monkeypatch.setattr(detached, "start", lambda *a, **k: 424242)
        monkeypatch.setattr(
            detached,
            "start_watcher",
            lambda root, run_id, **kw: calls.append((root, run_id, kw)) or 424243,
        )

        assert _run_detached(tmp_path) == 0
        assert len(calls) == 1, "a detached run must be watched by something"
        root, run_id, kw = calls[0]
        assert Path(root) == tmp_path.resolve()
        assert run_id == RUN_ID
        # Scoped to this run's loop: the watcher stops when that pid does.
        assert kw["until_pid"] == 424242
        assert "watching, pid 424243" in capsys.readouterr().out

    def test_notify_cmd_reaches_the_watcher_child(
        self, tmp_path, stub_preamble, monkeypatch
    ):
        calls: list[dict] = []
        monkeypatch.setattr(detached, "start", lambda *a, **k: 424242)
        monkeypatch.setattr(
            detached,
            "start_watcher",
            lambda root, run_id, **kw: calls.append(kw) or 424243,
        )
        assert _run_detached(tmp_path, "--notify-cmd", "ntfy pub build") == 0
        assert calls[0]["notify_cmd"] == "ntfy pub build"

    def test_notify_cmd_without_detach_is_refused_not_ignored(
        self, tmp_path, capsys
    ):
        """An attached run has no watcher to hand it to, and a flag that
        silently does nothing is how an operator comes to believe they
        arranged to be paged when they did not."""
        target = tmp_path / "never-created"
        assert (
            cli.main(
                [
                    "run",
                    str(target),
                    "--prompt",
                    "p",
                    "--executor",
                    "delegate",
                    "--notify-cmd",
                    "ntfy pub build",
                ]
            )
            == 1
        )
        assert "--detach" in capsys.readouterr().err
        # Refused before anything is created, like the §5 ceiling checks: the
        # operator retypes one flag rather than cleaning up after a run that
        # should not have started.
        assert not target.exists()

    def test_watcher_spawn_failure_leaves_the_run_running_control(
        self, tmp_path, stub_preamble, monkeypatch, capsys
    ):
        """The must-not-fire direction, and the one that matters most.

        A supervisor that can take the workload down with it is worse than no
        supervisor, so an unspawnable watcher is reported and the run carries
        on. The failure is injected at the real `Popen` (`start_watcher`
        itself is not stubbed), so this exercises the actual guard rather
        than a stand-in for it.
        """
        monkeypatch.setattr(detached, "start", lambda *a, **k: 424242)

        def boom(*a, **k):
            raise OSError(12, "Cannot allocate memory")

        # Rebinding the name in `detached`'s namespace, not the module
        # itself: `cli` runs git through the same `subprocess`.
        monkeypatch.setattr(
            detached,
            "subprocess",
            types.SimpleNamespace(Popen=boom, DEVNULL=subprocess.DEVNULL),
        )

        assert _run_detached(tmp_path) == 0
        captured = capsys.readouterr()
        assert "detached, pid 424242" in captured.out
        # Loudly, in the channel a monitor uses for anything else (§7), and
        # with the command to start one by hand.
        assert "watcher not started" in captured.err
        assert "-m plimsoll.watcher" in captured.err


# --- durable by default, and delivered ---------------------------------------


class TestDurableDelivery:
    def test_alerts_land_in_the_default_file_with_nothing_configured(self, tmp_path):
        """An operator who configures nothing still has the record by morning."""
        _seed_exhausted_run(tmp_path)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "plimsoll.watcher",
                str(tmp_path),
                "--once",
                "--ttl-s",
                "999999",
            ],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr
        lines = [
            json.loads(line)
            for line in watcher.alerts_path(tmp_path).read_text().splitlines()
        ]
        assert [a["kind"] for a in lines] == ["EXHAUSTED"]
        assert lines[0]["data"] == EXHAUSTED_DATA

    def test_alert_log_is_written_before_and_besides_the_notify_cmd(self, tmp_path):
        """A notify command that drops its input must not lose the alert."""
        problems = watcher.deliver(
            [{"kind": "FAIL", "run_id": RUN_ID, "item_id": "i", "detail": "d",
              "data": {}}],
            "exit 7",
            alert_log=watcher.alerts_path(tmp_path),
        )
        assert problems == ["notify-cmd exited 7 for FAIL alert"]
        assert json.loads(watcher.alerts_path(tmp_path).read_text())["kind"] == "FAIL"

    def test_an_unwritable_alert_log_is_reported_not_swallowed(self, tmp_path):
        """§7: every monitor fails loudly. A delivery that silently did not
        happen is the failure this whole module is named after."""
        # A plain file where the state directory should be: the append
        # creates missing parents (the default log's `.plimsoll/` may not
        # exist yet), so the log has to be blocked by something mkdir cannot
        # resolve rather than by mere absence.
        blocker = tmp_path / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        problems = watcher.deliver(
            [{"kind": "FAIL", "run_id": RUN_ID, "item_id": "i", "detail": "d",
              "data": {}}],
            "true",
            alert_log=blocker / "alerts.jsonl",
        )
        assert problems and "unwritable" in problems[0]


# --- it does not outlive the run ---------------------------------------------


class TestDoesNotOutliveTheRun:
    def test_watcher_exits_when_the_loop_it_watches_dies(self, tmp_path):
        """The exhausted-run path has no `run.ended` to key off.

        An exhausted run stays open by design (`lifecycle.run_loop` returns
        "blocked" with the row still open) and its loop process simply exits,
        as do paused, budget_exhausted and a SIGKILL. ENDED alone would leave
        a watcher polling a corpse for days, which is a false liveness signal
        of exactly the kind §7 forbids.
        """
        _seed_exhausted_run(tmp_path)
        loop_proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(0.3)"]
        )
        watcher_pid = detached.start_watcher(
            tmp_path,
            RUN_ID,
            until_pid=loop_proc.pid,
            interval_s=0.1,
            ttl_s=999999,
            env=_child_env(),
        )
        try:
            assert watcher_pid is not None
            loop_proc.wait(timeout=30)
            gone = _wait_until(
                lambda: not detached.pid_alive(watcher_pid), timeout_s=30.0
            )
            assert gone, "the watcher outlived the loop it was watching"
            # It exited having delivered, not merely exited: the halt that
            # killed the run is in the alert log.
            alerts = [
                json.loads(line)
                for line in watcher.alerts_path(tmp_path).read_text().splitlines()
            ]
            assert "EXHAUSTED" in [a["kind"] for a in alerts]
        finally:
            _kill(watcher_pid)
            loop_proc.kill()
            loop_proc.wait(timeout=30)

    def test_watcher_holds_no_copy_of_the_run_lock(self, tmp_path):
        """The lock lives exactly as long as the loop.

        `start` hands the lock fd to the loop child through `pass_fds`; a
        watcher that inherited a copy would keep the worktree locked after
        the loop died, and the operator's `resume` would be refused by its
        own supervisor. A long interval keeps this watcher demonstrably
        alive across the assertion.
        """
        loop_pid = detached.start(tmp_path, SLEEPER)
        watcher_pid = detached.start_watcher(
            tmp_path,
            RUN_ID,
            until_pid=loop_pid,
            interval_s=30.0,
            ttl_s=999999,
            env=_child_env(),
        )
        try:
            assert watcher_pid is not None
            # Its own heartbeat, before anything is concluded from its
            # liveness: a watcher that failed to import would otherwise sit
            # in the pid table just long enough to make this pass vacuously.
            assert _wait_until(
                lambda: watcher.watcher_heartbeat_status(
                    tmp_path, now=time.time(), ttl_s=999999
                )
                == "fresh",
                timeout_s=30.0,
            ), detached.watcher_log_path(tmp_path).read_text(errors="replace")
            _kill(loop_pid)

            def try_start():
                try:
                    return detached.start(tmp_path, SLEEPER)
                except detached.AlreadyRunning:
                    return None

            assert detached.pid_alive(watcher_pid), "watcher died before the check"
            second = _wait_until(try_start, timeout_s=15.0)
            assert second is not None, "the watcher was still holding the run lock"
            _kill(second)
        finally:
            _kill(watcher_pid)
            _kill(loop_pid)
