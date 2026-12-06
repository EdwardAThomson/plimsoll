"""Safety envelope (core-plan #18): the three verify legs and their wiring.

The verify contract: ``SSH_AUTH_SOCK`` is absent from the constructed agent
environment, the shipped codebase contains no remote-write ("git pu""sh")
path, and a ``.env`` in the worktree is unreadable from inside the sandbox.
The sandbox leak test carries its own negative control (SPEC.md §10): the
same read *without* the sandbox does leak the sentinel, proving the test
can fail. Sandbox-dependent tests skip on kernels without unprivileged user
namespaces — the degrade path is tested separately either way.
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

import pytest

from plimsoll import detached, loop, safety
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.loop import (
    PinnedContext,
    ToolCall,
    _run_shell,
    assemble_payload,
    commit_item,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SENTINEL = "s3cr3t-canary-1a"
# Assembled so this file never contains the substring it bans elsewhere.
FORBIDDEN = "pu" + "sh"


# --- agent_env ---------------------------------------------------------------


class TestAgentEnv:
    def test_strips_ssh_auth_sock_and_keeps_the_rest(self):
        base = {"SSH_AUTH_SOCK": "/tmp/agent.sock", "PATH": "/usr/bin", "HOME": "/h"}
        env = safety.agent_env(base)
        assert "SSH_AUTH_SOCK" not in env
        assert env["PATH"] == "/usr/bin"
        assert env["HOME"] == "/h"

    def test_strips_the_operators_desktop(self):
        # Not credentials: the operator's screen. With either present, a
        # graphical program the agent starts opens a window there and can
        # block a step until it is closed by hand (r_21c46b3f3730).
        base = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "PATH": "/usr/bin"}
        env = safety.agent_env(base)
        assert "DISPLAY" not in env
        assert "WAYLAND_DISPLAY" not in env
        assert env["PATH"] == "/usr/bin"

    def test_a_shell_command_cannot_see_the_desktop(self, monkeypatch, tmp_path):
        monkeypatch.setenv("DISPLAY", ":0")
        monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
        exit_code, output = _run_shell(
            'test -z "$DISPLAY$WAYLAND_DISPLAY"', tmp_path, 30
        )
        assert exit_code == 0, output

    def test_does_not_mutate_base(self):
        base = {"SSH_AUTH_SOCK": "/tmp/agent.sock"}
        safety.agent_env(base)
        assert base == {"SSH_AUTH_SOCK": "/tmp/agent.sock"}

    def test_defaults_to_os_environ(self, monkeypatch):
        monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
        env = safety.agent_env()
        assert "SSH_AUTH_SOCK" not in env
        assert env["PATH"] == os.environ["PATH"]


# --- no remote-write path ----------------------------------------------------


class TestNoRemoteWritePath:
    def test_shipped_code_has_no_remote_write_path(self):
        """SPEC.md §8: not gated, not allowlisted — absent. Strictest form:
        the substring appears nowhere in shipped code, comments included."""
        tracked = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files", "plimsoll", "scripts"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        scanned = [
            rel for rel in tracked if rel.endswith(".py") or rel.endswith(".sh")
        ]
        assert scanned, "scan found no shipped files — the assertion asserted nothing"
        offenders = [
            rel
            for rel in scanned
            if FORBIDDEN in (REPO_ROOT / rel).read_text(encoding="utf-8")
        ]
        assert offenders == []


# --- sandbox: .env unreadable ------------------------------------------------


needs_sandbox = pytest.mark.skipif(
    not safety.sandbox_available(), reason="kernel lacks unprivileged user namespaces"
)


class TestSandbox:
    @needs_sandbox
    def test_env_file_unreadable_inside_sandbox(self, tmp_path):
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        exit_code, output = _run_shell("cat .env", tmp_path, 30)
        # The command itself succeeds — it read the /dev/null mask, not the
        # secret. A refusal-by-error would be a weaker (bypassable) property.
        assert exit_code == 0
        assert SENTINEL not in output

    def test_negative_control_plain_shell_leaks(self, tmp_path, monkeypatch):
        """SPEC.md §10: prove the leak test can fail — without the sandbox
        the same read does surface the sentinel."""
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        monkeypatch.setattr(safety, "sandbox_available", lambda: False)
        exit_code, output = _run_shell("cat .env", tmp_path, 30)
        assert exit_code == 0
        assert SENTINEL in output

    @needs_sandbox
    def test_run_shell_roundtrip_unchanged_in_sandbox(self, tmp_path):
        exit_code, output = _run_shell("echo out; echo err >&2; exit 7", tmp_path, 30)
        assert exit_code == 7
        assert "out" in output
        assert "err" in output

    @needs_sandbox
    def test_missing_env_file_is_not_an_error(self, tmp_path):
        exit_code, output = _run_shell("echo fine", tmp_path, 30)
        assert (exit_code, "fine" in output) == (0, True)

    def test_degrades_to_plain_shell_without_userns(self, tmp_path, monkeypatch):
        monkeypatch.setattr(safety, "sandbox_available", lambda: False)
        exit_code, output = _run_shell("echo degraded; exit 5", tmp_path, 30)
        assert exit_code == 5
        assert "degraded" in output

    def test_run_shell_env_has_no_ssh_auth_sock(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
        # printenv exits 1 when the variable is unset in its environment.
        exit_code, output = _run_shell("printenv SSH_AUTH_SOCK", tmp_path, 30)
        assert exit_code == 1
        assert "/tmp/agent.sock" not in output

    @needs_sandbox
    def test_a_hung_command_is_exit_124_and_is_dead_afterwards(self, tmp_path):
        """The timeout must kill the command, not only its wrapper.

        On the ``unshare`` arm the wrapper execs the command, so they are one
        process. bubblewrap stays alive as the parent, and killing it alone
        returned 124 and left the command running: measured on Ubuntu 26.04,
        ``sleep`` survived a SIGKILL of bwrap with ``--die-with-parent`` set.
        `verify._run_in_group` is the answer.
        """
        started = time.monotonic()
        exit_code, output = _run_shell(
            "echo $$ > pid; echo started; exec sleep 60", tmp_path, 1
        )
        assert exit_code == 124
        assert "started" in output
        assert time.monotonic() - started < 20
        pid = int((tmp_path / "pid").read_text())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            os.kill(pid, signal.SIGKILL)
            pytest.fail(f"the command (pid {pid}) outlived its timeout")


class TestSandboxMechanism:
    """Which sandbox is built is decided by running each one, in order."""

    @pytest.fixture
    def probe(self, monkeypatch):
        def _probe(working: set[str]) -> str | None:
            def fake_run(argv, **kwargs):
                if argv[0] == "missing":
                    raise FileNotFoundError(argv[0])
                return subprocess.CompletedProcess(
                    argv, 0 if argv[0] in working else 1
                )

            monkeypatch.setattr(safety.subprocess, "run", fake_run)
            safety.sandbox_mechanism.cache_clear()
            return safety.sandbox_mechanism()

        yield _probe
        # Undo the patch before clearing, so the next caller probes the machine.
        monkeypatch.undo()
        safety.sandbox_mechanism.cache_clear()

    def test_unshare_is_preferred_where_it_works(self, probe):
        assert probe({"unshare", "bwrap"}) == "unshare"
        assert safety.sandbox_available()

    def test_bwrap_is_the_fallback_where_unshare_is_refused(self, probe):
        """Ubuntu with ``kernel.apparmor_restrict_unprivileged_userns=1``."""
        assert probe({"bwrap"}) == "bwrap"
        assert safety.sandbox_available()
        assert safety.sandbox_needs_group_kill()

    def test_negative_control_neither_working_is_no_sandbox(self, probe):
        assert probe(set()) is None
        assert not safety.sandbox_available()
        assert not safety.sandbox_needs_group_kill()

    def test_bwrap_masks_only_the_secrets_that_exist(self, tmp_path, monkeypatch):
        (tmp_path / ".env").write_text("x\n", encoding="utf-8")
        monkeypatch.setattr(safety, "sandbox_mechanism", lambda: "bwrap")
        argv = safety.sandboxed_argv("true", tmp_path, shell="/bin/bash")
        root = tmp_path.resolve()
        assert argv[:4] == ["bwrap", "--dev-bind", "/", "/"]
        # --dev-bind, not --bind: a nodev mask fails the read with EACCES and
        # the door's property is that the read succeeds and is empty.
        assert argv[4:7] == ["--dev-bind", "/dev/null", str(root / ".env")]
        assert str(root / ".envrc") not in argv
        assert argv[-3:] == ["sh", "-c", "exec /bin/bash -c true"]


# --- the other door: the read_file tool --------------------------------------


def _prepare_with(backend, root):
    """Drive one real PREPARE step, so what is asserted is what a step saw."""
    pinned = PinnedContext(
        goal="build the thing",
        item_id="i_aaaaaaaaaaaa",
        statement="do it",
        state="running",
        verify_commands=("test -f out.txt",),
        blocked=(),
    )
    payload = assemble_payload("PREPARE", pinned, carry="orientation")
    result = loop.run_step(payload, backend, root, model="faux-1")
    tool_results = [
        m["content"]
        for m in backend.calls[-1]["messages"]
        if m.get("role") == "tool"
    ]
    return result, tool_results


class TestReadFileDoor:
    """SPEC.md §8's secret is unreachable through the tool door too.

    The two doors close differently on purpose. The shell door *masks*: the
    command succeeds and reads an empty file, a property nothing inside the
    namespace can bypass. This door reads in the harness process, where no
    mount reaches, so it can only *refuse* — and it must do so
    unconditionally, never behind ``sandbox_available()``, which is false on
    a kernel without user namespaces (DIVERGENCES.md D11).
    """

    def test_read_file_refuses_the_env_file_the_sandbox_masks(self, tmp_path):
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": ".env"})]),
                text_response("carried on without it"),
            ]
        )
        result, tool_results = _prepare_with(backend, tmp_path)

        assert SENTINEL not in "".join(tool_results)
        # Refused visibly, and to the step rather than past it: an empty read
        # would be indistinguishable from an empty file.
        assert len(tool_results) == 1
        assert tool_results[0].startswith("refused:")
        assert ".env" in tool_results[0]
        # A refusal is not model garbage, so it costs no requery and the step
        # still ends with its note.
        assert (result.text, result.requeries) == ("carried on without it", 0)

    def test_read_file_refuses_a_symlink_pointing_at_the_masked_env(self, tmp_path):
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        (tmp_path / "notes.txt").symlink_to(tmp_path / ".env")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": "notes.txt"})]),
                text_response("done"),
            ]
        )
        _, tool_results = _prepare_with(backend, tmp_path)

        assert SENTINEL not in "".join(tool_results)
        assert tool_results[0].startswith("refused:")

    @pytest.mark.parametrize("name", [".env.local", ".envrc"])
    def test_read_file_refuses_the_other_masked_names(self, tmp_path, name):
        """``MASKED_FILENAMES`` grew past ``.env`` (review feedback,
        2026-08-08): the common local-override names hold the same secrets
        and were readable through both doors."""
        (tmp_path / name).write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": name})]),
                text_response("done"),
            ]
        )
        _, tool_results = _prepare_with(backend, tmp_path)

        assert SENTINEL not in "".join(tool_results)
        assert tool_results[0].startswith("refused:")
        assert name in tool_results[0]

    def test_read_file_masks_root_level_names_only(self, tmp_path):
        """The documented boundary, held to its documentation: masking
        builds ``<root>/<name>``, so a ``subdir/.env`` is readable. The
        README says exactly this; the assertion keeps the README honest
        rather than optimistic."""
        sub = tmp_path / "config"
        sub.mkdir()
        (sub / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": "config/.env"})]),
                text_response("done"),
            ]
        )
        _, tool_results = _prepare_with(backend, tmp_path)

        assert SENTINEL in tool_results[0]

    def test_read_file_refusal_holds_without_the_sandbox(self, tmp_path, monkeypatch):
        """The shell door degrades to a plain shell on a kernel without user
        namespaces. This door must not inherit that degradation."""
        monkeypatch.setattr(safety, "sandbox_available", lambda: False)
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": ".env"})]),
                text_response("done"),
            ]
        )
        _, tool_results = _prepare_with(backend, tmp_path)

        assert SENTINEL not in "".join(tool_results)
        assert tool_results[0].startswith("refused:")

    def test_read_file_negative_control_still_reads_an_ordinary_file(self, tmp_path):
        """The refusal is aimed at the masked name, not at reading — prove
        the tool still hands back an ordinary file's contents in full."""
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        (tmp_path / "README.md").write_text("hello repo\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": "README.md"})]),
                text_response("read it"),
            ]
        )
        result, tool_results = _prepare_with(backend, tmp_path)

        assert tool_results == ["hello repo\n"]
        assert result.text == "read it"

    def test_read_file_negative_control_unmasked_name_leaks(self, tmp_path, monkeypatch):
        """SPEC.md §10: prove the refusal test can fail. With the name out of
        ``MASKED_FILENAMES`` the same read surfaces the sentinel, so the
        assertions above are load-bearing on the mask and not on some other
        accident of the fixture."""
        monkeypatch.setattr(safety, "MASKED_FILENAMES", ())
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("read_file", {"path": ".env"})]),
                text_response("done"),
            ]
        )
        _, tool_results = _prepare_with(backend, tmp_path)

        assert SENTINEL in tool_results[0]


# --- the same door, the other direction: the write_file tool ------------------


def _execute_with(backend, root):
    """Drive one real EXECUTE step, the only step that gets ``write_file``."""
    pinned = PinnedContext(
        goal="build the thing",
        item_id="i_aaaaaaaaaaaa",
        statement="do it",
        state="running",
        verify_commands=("test -f out.txt",),
        blocked=(),
    )
    payload = assemble_payload("EXECUTE", pinned, carry="the prepare note")
    result = loop.run_step(payload, backend, root, model="faux-1")
    tool_results = [
        m["content"] for m in backend.calls[-1]["messages"] if m.get("role") == "tool"
    ]
    return result, tool_results


class TestWriteFileDoor:
    """A secret the agent cannot read but can destroy is not unreachable.

    SPEC.md §8 asks for a file the agent *cannot* touch, and the pattern it
    cites (a shadow-mount over ``/dev/null``) is closed in both directions:
    a shell write through the mount is discarded and the real file survives.
    D11 closed this door's read half only, so ``write_file`` truncated the
    very file ``read_file`` refused. Not recoverable, either: a masked file is
    untracked, so ``reset_worktree`` neither restores nor removes it.
    """

    def test_write_file_refuses_to_overwrite_the_env_file(self, tmp_path):
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response(
                    [("write_file", {"path": ".env", "content": "API_KEY=mine\n"})]
                ),
                text_response("carried on without it"),
            ]
        )
        result, tool_results = _execute_with(backend, tmp_path)

        # The secret is still the secret. This is the whole assertion.
        assert (tmp_path / ".env").read_text(encoding="utf-8") == (
            f"API_KEY={SENTINEL}\n"
        )
        # Refused to the step, like the read half: told at the moment it tries,
        # so it does not go on believing the write landed.
        assert len(tool_results) == 1
        assert tool_results[0].startswith("refused:")
        assert ".env" in tool_results[0]
        # A refusal is not model garbage, so it costs no requery.
        assert (result.text, result.requeries) == ("carried on without it", 0)

    def test_write_file_refuses_a_symlink_pointing_at_the_masked_env(self, tmp_path):
        """The read half matches as written and after resolution; so must this,
        or the refusal is one ``ln -s`` away from meaning nothing."""
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        (tmp_path / "notes.txt").symlink_to(tmp_path / ".env")
        backend = FauxBackend(
            script=[
                tool_call_response(
                    [("write_file", {"path": "notes.txt", "content": "clobbered\n"})]
                ),
                text_response("done"),
            ]
        )
        _, tool_results = _execute_with(backend, tmp_path)

        assert (tmp_path / ".env").read_text(encoding="utf-8") == (
            f"API_KEY={SENTINEL}\n"
        )
        assert tool_results[0].startswith("refused:")

    def test_write_file_refusal_holds_without_the_sandbox(self, tmp_path, monkeypatch):
        """The shell door degrades to a plain shell on a kernel without user
        namespaces. This half must not inherit that degradation any more than
        the read half does."""
        monkeypatch.setattr(safety, "sandbox_available", lambda: False)
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        backend = FauxBackend(
            script=[
                tool_call_response([("write_file", {"path": ".env", "content": "x\n"})]),
                text_response("done"),
            ]
        )
        _, tool_results = _execute_with(backend, tmp_path)

        assert (tmp_path / ".env").read_text(encoding="utf-8") == (
            f"API_KEY={SENTINEL}\n"
        )
        assert tool_results[0].startswith("refused:")

    def test_a_masked_write_comes_back_to_the_step_and_is_never_raised(self, tmp_path):
        """``PathEscapesRoot`` is a hard raise because it is malformed. Writing
        ``.env`` is a plausible thing an agent must not be allowed to do (more
        likely careless than hostile, since a hostile agent has the shell), so
        it follows the D11 precedent and comes back as a tool result."""
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        call = ToolCall(
            id="c1", name="write_file", arguments={"path": ".env", "content": "x\n"}
        )

        result = loop._dispatch_tool(
            tmp_path, frozenset({"read_file", "write_file"}), call
        )

        assert result.startswith("refused:")
        assert (tmp_path / ".env").read_text(encoding="utf-8") == (
            f"API_KEY={SENTINEL}\n"
        )

    def test_masked_write_negative_control_an_ordinary_path_is_written(
        self, tmp_path, monkeypatch
    ):
        """The control on the widened check, two ways in one test. An ordinary
        write is untouched (the refusal is aimed at the masked name, not at
        writing), and with the name out of ``MASKED_FILENAMES`` the *same*
        write to ``.env`` lands, so the assertions above are load-bearing on
        the mask and not on some accident of the fixture (SPEC.md §10)."""
        (tmp_path / ".env").write_text(f"API_KEY={SENTINEL}\n", encoding="utf-8")
        allowed = frozenset({"read_file", "write_file"})

        ordinary = loop._dispatch_tool(
            tmp_path,
            allowed,
            ToolCall(
                id="c1",
                name="write_file",
                arguments={"path": "src/out.txt", "content": "built\n"},
            ),
        )
        assert ordinary.startswith("wrote ")
        assert (tmp_path / "src/out.txt").read_text(encoding="utf-8") == "built\n"

        monkeypatch.setattr(safety, "MASKED_FILENAMES", ())
        unmasked = loop._dispatch_tool(
            tmp_path,
            allowed,
            ToolCall(
                id="c2",
                name="write_file",
                arguments={"path": ".env", "content": "clobbered\n"},
            ),
        )

        assert unmasked.startswith("wrote ")
        assert (tmp_path / ".env").read_text(encoding="utf-8") == "clobbered\n"


# --- detached child environment ---------------------------------------------


class TestDetachedEnv:
    def test_child_env_has_no_ssh_auth_sock(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
        dump = tmp_path / "envdump.json"
        argv = [
            sys.executable,
            "-c",
            "import json, os, sys;"
            " json.dump(dict(os.environ), open(sys.argv[1], 'w'))",
            str(dump),
        ]
        pid = detached.start(tmp_path, argv)
        try:
            assert _wait_until(dump.exists)
            env = json.loads(dump.read_text(encoding="utf-8"))
            assert "SSH_AUTH_SOCK" not in env
            assert "PATH" in env  # stripped, not emptied
        finally:
            _kill(pid)

    def test_explicit_env_is_also_stripped(self, tmp_path):
        dump = tmp_path / "envdump.json"
        argv = [
            sys.executable,
            "-c",
            "import json, os, sys;"
            " json.dump(dict(os.environ), open(sys.argv[1], 'w'))",
            str(dump),
        ]
        env = {**os.environ, "SSH_AUTH_SOCK": "/tmp/agent.sock", "KEEP": "yes"}
        pid = detached.start(tmp_path, argv, env=env)
        try:
            assert _wait_until(dump.exists)
            child_env = json.loads(dump.read_text(encoding="utf-8"))
            assert "SSH_AUTH_SOCK" not in child_env
            assert child_env["KEEP"] == "yes"
        finally:
            _kill(pid)


# --- harness-side git: hooks are outside the envelope -------------------------


class TestCommitHooksDisabled:
    def test_agent_installed_hook_neither_runs_nor_blocks(self, tmp_path):
        """``.git/hooks`` is agent-writable, so a hook is agent code that
        would otherwise run in the harness environment. This one both leaves
        a marker and exits 1 — the commit must land anyway, markerless."""
        subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
        (tmp_path / "work.txt").write_text("work\n", encoding="utf-8")
        marker = tmp_path / "hook-ran"
        hook = tmp_path / ".git" / "hooks" / "pre-commit"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        info = commit_item(tmp_path, "item-x", "statement")
        assert not marker.exists()
        assert info.sha


# --- worktree, never the main checkout ---------------------------------------


def _repo_with_worktree(base: Path) -> tuple[Path, Path]:
    """A main checkout plus one linked worktree, first commit unsigned."""
    main = base / "main"
    main.mkdir()
    git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git[:3], "init", "-q"], check=True)
    (main / "seed.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run(
        [*git, "commit", "-q", "--no-gpg-sign", "-m", "seed"], check=True
    )
    linked = base / "wt"
    subprocess.run(
        [*git[:3], "worktree", "add", "-q", str(linked)],
        check=True,
        capture_output=True,
    )
    return main, linked


class TestMainCheckoutGuard:
    def test_refuses_main_checkout_with_linked_worktrees(self, tmp_path):
        main, _ = _repo_with_worktree(tmp_path)
        with pytest.raises(safety.MainCheckoutRefused):
            safety.assert_not_main_checkout(main)

    def test_allows_the_linked_worktree(self, tmp_path):
        _, linked = _repo_with_worktree(tmp_path)
        safety.assert_not_main_checkout(linked)  # must not raise

    def test_allows_repo_without_worktrees(self, tmp_path):
        subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
        safety.assert_not_main_checkout(tmp_path)

    def test_allows_a_plain_directory(self, tmp_path):
        safety.assert_not_main_checkout(tmp_path)

    def test_detached_start_refuses_main_checkout(self, tmp_path):
        main, _ = _repo_with_worktree(tmp_path)
        sleeper = [sys.executable, "-c", "import time; time.sleep(120)"]
        with pytest.raises(safety.MainCheckoutRefused):
            detached.start(main, sleeper)


# --- helpers (the detached test conventions) ---------------------------------


def _kill(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, 0)


def _wait_until(predicate, *, timeout_s: float = 30.0, interval_s: float = 0.05):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval_s)
    return None
