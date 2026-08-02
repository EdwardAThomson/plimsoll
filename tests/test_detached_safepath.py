"""The spawned children must import the operator's plimsoll, not the clone.

`start` and `start_watcher` both spawn with `cwd=root`, and they have to: root
is the tree the run builds in and the item's own work happens there. But
`python -m plimsoll.<module>` prepends the working directory to `sys.path`,
and every tree this harness drives is a clone of this project, so every one of
them contains a `plimsoll/`. The children imported the copy they were editing,
and a run that broke the harness broke its own driver mid-flight.

Recorded five times. On 2026-08-01 a resume of `r_6323a6e98c87` was launched
that way and blocked again on the same `toolchain` misparse it had just been
rescued from, against the unfixed parser it had just been given a fix for; the
same shape bit a `plimsoll finding` invocation later that day; and three
agents hit it from worktrees on 2026-08-02, one of them reading
"state.db is schema v16, newer than supported v15" because a subprocess had
resolved plimsoll out of a different tree. Nothing in any of the output said
which harness was executing (DEVLOG.md).

The fix is `detached.SAFE_PATH` in both children's argv. Every spawn test here
runs a child into a root holding a deliberately poisoned `plimsoll/` package:
the shipped argv must reach the real module, and the control, which is the
same spawn with the flag removed, must reach the poisoned one. That is the old
behaviour shown failing, in the only terms that mean anything here: the wrong
copy actually imported. A control that could not import the poison, or one
that merely asserted a string was absent from a list, would prove nothing.

The disclosure tests are the other half. `-P` fixes the children this module
spawns; it does nothing for a `plimsoll` command an operator or an agent runs
by hand inside a clone. Those are covered by saying which copy is executing:
the child writes it to `run.log` before anything that can fail, and
`progress`'s header names it beside the liveness line.

Every spawned process is SIGKILLed in a finally, per `test_detached.py`: a
detached straggler outliving the test run is the hazard that module manages.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from plimsoll import detached, progress, watcher
from plimsoll.db import open_db
from plimsoll.events import CorruptStream, events_path, read_events

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "r_5afe9a746000"
NOW = 1_753_747_200

# Printed by the poisoned copy and by nothing else, so its presence in a
# child's log is unambiguous evidence of which package was imported.
POISON_MARKER = "POISONED-PLIMSOLL-IMPORTED"

EXHAUSTED_DATA = {
    "items_done": 2,
    "items_total": 8,
    "blocked": ["#3 i_aaaaaaaaaaaa"],
    "waiting_on_blocked": 5,
}


def _kill(pid: int | None) -> None:
    if pid is None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, 0)


def _wait_until(predicate, *, timeout_s: float = 30.0, interval_s: float = 0.05):
    """Bounded deadline poll, never a bare sleep as an assertion."""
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


def _poison(root: Path) -> None:
    """Plant a `plimsoll/` package in root that announces itself and stops.

    `-m plimsoll.<module>` imports the package before running the submodule as
    `__main__`, so whichever `plimsoll/` wins the path decides both. Both
    entry points this module spawns are shadowed, since both are spawned into
    root and both had the defect. The submodules ignore their arguments: they
    exist to say they ran.
    """
    pkg = root / "plimsoll"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(f'MARKER = "{POISON_MARKER}"\n', encoding="utf-8")
    body = (
        "import sys\n"
        f'print("{POISON_MARKER}", *sys.argv[1:], flush=True)\n'
        "raise SystemExit(0)\n"
    )
    (pkg / "detached.py").write_text(body, encoding="utf-8")
    (pkg / "watcher.py").write_text(body, encoding="utf-8")


def _child_env() -> dict[str, str]:
    """The operator's plimsoll on PYTHONPATH, exactly as the e2e tests do it.

    Passed identically to the control and to the shipped spawn, so the flag is
    the only difference between them. It also sharpens the control: the real
    package is reachable and the poisoned copy still wins, because `-m` puts
    the working directory ahead of PYTHONPATH.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + (
        os.pathsep + env["PYTHONPATH"] if "PYTHONPATH" in env else ""
    )
    return env


def _insert_run(conn, *, started_at=NOW, mode="closed"):
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', ?, 'build the thing',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (RUN_ID, mode, started_at),
        )


def _insert_item(conn, iid, *, verify=()):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (iid, RUN_ID, f"do {iid}", NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}_{index}", iid, command),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _seed_worktree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "safepath-test")
    _git(root, "config", "user.email", "safepath-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _faux_script(tmp_path: Path) -> Path:
    path = tmp_path / "script.json"
    path.write_text(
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
    return path


# --- the flag is in the argv the caller actually spawns ---------------------


def test_the_flag_is_in_the_loop_child_argv(tmp_path):
    argv = detached.child_argv(tmp_path, RUN_ID)
    # Immediately after the interpreter: `-P` is an interpreter option, and
    # anything after `-m` belongs to the module.
    assert argv[:4] == [sys.executable, "-P", "-m", "plimsoll.detached"]


def test_the_flag_is_in_the_watcher_argv(tmp_path):
    """`watcher_argv` lives beside `child_argv` so that one correction reaches
    both. It is asserted separately because that intent is only worth anything
    if it is checked: the watcher is spawned into the same root, and a
    supervisor running the code under construction is the worst copy of all to
    get wrong, since it is the thing that decides whether a run is dead."""
    argv = detached.watcher_argv(tmp_path, RUN_ID)
    assert argv[:4] == [sys.executable, "-P", "-m", "plimsoll.watcher"]


def test_start_keeps_cwd_at_root(monkeypatch, tmp_path):
    """The flag is the fix, not a change of working directory: the child still
    runs in the tree it is building, which is why the flag is needed at all."""
    captured: dict[str, object] = {}

    class FakeProc:
        pid = 4242

    def fake_popen(argv, **kwargs):
        captured["argv"] = list(argv)
        captured["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(detached.subprocess, "Popen", fake_popen)
    (tmp_path / ".git").mkdir()
    detached.start(tmp_path, run_id=RUN_ID)
    assert "-P" in captured["argv"]
    assert Path(captured["kwargs"]["cwd"]) == tmp_path


def test_the_hand_start_command_carries_the_flag(tmp_path, monkeypatch, capsys):
    """`start_watcher` prints a command for the operator to run when the spawn
    failed, and the operator is standing in the clone when they run it. A
    printed command without the flag hands back the exact defect."""

    def boom(*a, **k):
        raise OSError(12, "Cannot allocate memory")

    monkeypatch.setattr(detached.subprocess, "Popen", boom)
    assert detached.start_watcher(tmp_path, RUN_ID) is None
    assert "-P -m plimsoll.watcher" in capsys.readouterr().err


# --- the spawned loop child: real module vs poisoned copy -------------------


class TestSpawnedChild:
    def test_the_real_child_ignores_the_clones_plimsoll(self, tmp_path):
        """The shipped spawn, into a root whose own `plimsoll/` would break the
        run: the operator's copy drives it through to goal_verified."""
        root = _seed_worktree(tmp_path)
        _poison(root)

        conn = open_db(root)  # production layout: .plimsoll inside the worktree
        _insert_run(conn, started_at=int(time.time()))
        _insert_item(conn, "i_aaaaaaaaaaaa", verify=("test -f out1.txt",))
        conn.close()

        pid = detached.start(
            root,
            run_id=RUN_ID,
            script=_faux_script(tmp_path),
            env=_child_env(),
        )
        try:
            path = events_path(root)

            def run_ended():
                try:
                    return [e for e in read_events(path) if e["type"] == "run.ended"]
                except CorruptStream:
                    return None

            ended = _wait_until(run_ended, timeout_s=60.0)
            assert ended, detached.attach(root)
            assert ended[0]["data"]["end_reason"] == "goal_verified"
            assert (root / "out1.txt").exists()
            log = detached.attach(root)
            # The poisoned copy never ran: the child imported past it.
            assert POISON_MARKER not in log
            # And the log says so itself, before anything that could fail.
            assert f"harness: {REPO_ROOT / 'plimsoll'} driving {root}" in log
        finally:
            _kill(pid)

    def test_control_without_the_flag_imports_the_poisoned_copy(self, tmp_path):
        """The old behaviour, shown failing. Same `start`, same env, same root,
        with only the flag removed, and the child announces that it loaded the
        `plimsoll/` sitting in the tree it was supposed to be building."""
        root = _seed_worktree(tmp_path)
        _poison(root)

        argv = [a for a in detached.child_argv(root, RUN_ID) if a != detached.SAFE_PATH]
        assert argv[:3] == [sys.executable, "-m", "plimsoll.detached"]

        pid = detached.start(root, argv, env=_child_env())
        try:
            logged = _wait_until(
                lambda: POISON_MARKER in detached.attach(root), timeout_s=30.0
            )
            assert logged, (
                "the pre-fix argv did not import the poisoned copy; the control"
                f" proves nothing. log: {detached.attach(root)!r}"
            )
        finally:
            _kill(pid)


# --- the spawned watcher: the same pair ------------------------------------


class TestSpawnedWatcher:
    def _seed_exhausted(self, root: Path) -> None:
        conn = open_db(root)
        _insert_run(conn)
        path = events_path(root)
        from plimsoll.events import append_event

        append_event(conn, path, RUN_ID, "run.started", data={"mode": "closed"})
        append_event(conn, path, RUN_ID, "run.exhausted", data=EXHAUSTED_DATA)
        conn.close()

    def test_the_real_watcher_ignores_the_clones_plimsoll(self, tmp_path):
        """Spawned by `start_watcher` into a poisoned root, told to outlive a
        pid that is already gone, so the real watcher scans once and exits
        having delivered. The alert is the proof that the real module ran: the
        poisoned copy has no scan and writes no alert log."""
        root = _seed_worktree(tmp_path)
        self._seed_exhausted(root)
        _poison(root)

        dead = subprocess.Popen([sys.executable, "-c", ""])
        dead.wait(timeout=30)

        pid = detached.start_watcher(
            root, RUN_ID, until_pid=dead.pid, interval_s=0.1, ttl_s=999999,
            env=_child_env(),
        )
        try:
            assert pid is not None
            alerts_file = watcher.alerts_path(root)
            got = _wait_until(
                lambda: alerts_file.exists() and alerts_file.read_text().strip(),
                timeout_s=30.0,
            )
            assert got, detached.watcher_log_path(root).read_text(errors="replace")
            kinds = [json.loads(line)["kind"] for line in got.splitlines()]
            assert "EXHAUSTED" in kinds
            log = detached.watcher_log_path(root).read_text(errors="replace")
            assert POISON_MARKER not in log
        finally:
            _kill(pid)

    def test_control_watcher_without_the_flag_imports_the_poisoned_copy(
        self, tmp_path, monkeypatch
    ):
        """The watcher's own pre-fix behaviour, shown failing. `start_watcher`
        is the real one, spawning the real way into the real root; only the
        argv builder is stripped of the flag."""
        root = _seed_worktree(tmp_path)
        self._seed_exhausted(root)
        _poison(root)

        real = detached.watcher_argv
        monkeypatch.setattr(
            detached,
            "watcher_argv",
            lambda *a, **k: [x for x in real(*a, **k) if x != detached.SAFE_PATH],
        )

        pid = detached.start_watcher(root, RUN_ID, env=_child_env())
        try:
            assert pid is not None
            log_file = detached.watcher_log_path(root)
            logged = _wait_until(
                lambda: POISON_MARKER
                in log_file.read_text(errors="replace"),
                timeout_s=30.0,
            )
            assert logged, (
                "the pre-fix watcher argv did not import the poisoned copy; the"
                f" control proves nothing. log:"
                f" {log_file.read_text(errors='replace')!r}"
            )
        finally:
            _kill(pid)


# --- saying which copy is executing ----------------------------------------


class TestDisclosure:
    def test_the_header_names_the_harness_that_rendered_it(self, tmp_path):
        """`-P` cannot reach a `plimsoll` command someone runs by hand inside a
        clone. Naming the executing package turns that into a one-glance
        diagnosis instead of an afternoon."""
        root = _seed_worktree(tmp_path)
        conn = open_db(root)
        _insert_run(conn, started_at=NOW)
        _insert_item(conn, "i_aaaaaaaaaaaa")
        try:
            out = progress.render_progress(conn, now=NOW, git_root=str(root))
        finally:
            conn.close()
        assert f"harness: {REPO_ROOT / 'plimsoll'}" in out

    def test_a_harness_inside_the_run_root_is_called_out(self):
        """The case worth reading, not merely the path: this test asks about
        the root that really does contain the running package, so it is the
        actual condition rather than a fabricated one."""
        line = progress.harness_line(str(REPO_ROOT))
        assert str(REPO_ROOT / "plimsoll") in line
        assert "inside this run's own root" in line

    def test_control_a_harness_outside_the_run_root_is_not_called_out(
        self, tmp_path
    ):
        """The negative control on the callout: a line that said this every
        time would say nothing, and the ordinary case is exactly this one."""
        line = progress.harness_line(str(tmp_path))
        assert str(REPO_ROOT / "plimsoll") in line
        assert "inside this run's own root" not in line

    def test_no_root_still_names_the_harness(self):
        """Unlike the liveness and last-commit lines, this one is never
        omitted: there is nothing to probe and nothing to guess. The module
        doing the rendering knows where it was imported from."""
        assert str(REPO_ROOT / "plimsoll") in progress.harness_line(None)
