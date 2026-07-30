"""Toolchain preflight (core-plan 1b-6, SPEC.md §8).

A ``verify`` naming an absent binary parks the item at exit 2 — blocked,
sticky, zero executor steps spent — and never ticks. The parse is fail-open:
anything unclassifiable yields no requirement, because a false "missing"
that parks a runnable verify is the worse error.
"""

from __future__ import annotations

import os
import sqlite3
import stat
import subprocess

import pytest

from build_harness import safety
from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.loop import StepResult, run_item
from build_harness.toolchain import (
    discharge_command,
    missing_binaries,
    required_binaries,
)

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# A name no machine has on PATH.
ABSENT = "no-such-binary-9f3c1d"


# --- required_binaries ------------------------------------------------------


def test_simple_head():
    assert required_binaries("pytest -q tests/") == ("pytest",)


def test_builtin_only_command_yields_nothing():
    assert required_binaries("test -f out.txt") == ()
    assert required_binaries("[ -f out.txt ]") == ()
    assert required_binaries("echo hello && true") == ()


def test_env_assignment_prefix_is_skipped():
    assert required_binaries("FOO=bar BAZ=1 pytest -q") == ("pytest",)


def test_chains_yield_each_head():
    assert required_binaries("make build && pytest -q") == ("make", "pytest")
    assert required_binaries("cat log | grep err; sort names") == (
        "cat",
        "grep",
        "sort",
    )


def test_heads_deduplicate_in_order():
    assert required_binaries("git add -A && git commit") == ("git",)


def test_path_heads_returned():
    assert required_binaries(".venv/bin/python -m pytest") == (".venv/bin/python",)
    # env is a binary like any other; what it wraps is not parsed (fail open).
    assert required_binaries("/usr/bin/env python -V") == ("/usr/bin/env",)


def test_unparseable_fails_open():
    assert required_binaries("pytest 'unclosed") == ()


def test_expansion_in_head_fails_open():
    assert required_binaries("$PYTHON -m pytest") == ()
    assert required_binaries("~/bin/tool run") == ()


def test_redirect_target_is_not_a_head():
    assert required_binaries("sort in.txt > out.txt") == ("sort",)


def test_arguments_after_builtin_are_not_heads():
    # `echo done` — `done` is a plain word here, not a keyword, not a head.
    assert required_binaries("echo done") == ()
    assert required_binaries("echo if make") == ()


def test_for_loop_variable_is_not_a_head():
    assert required_binaries("for f in a b; do cat f; done") == ("cat",)


def test_if_is_transparent_to_head_position():
    assert required_binaries("if grep -q x f; then echo y; fi") == ("grep",)


# --- heredocs ---------------------------------------------------------------
#
# The run that motivated these: PLAN wrote every verify as `python - <<'PY'`,
# the parser read the Python body as shell, and item 0 parked on twenty
# invented requirements. Ten of eleven items depended on it transitively, so
# one false "missing" ended the build with a single item shipped.


VERIFY_FROM_THE_DEAD_RUN = (
    "cd /tmp/todo-run && /tmp/venv/bin/python - <<'PY'\n"
    "import os,sys,tempfile\n"
    "sys.path.insert(0,'.')\n"
    "from todoapp import store as S\n"
    "d=tempfile.mkdtemp(); path=os.path.join(d,'t.json')\n"
    "s=S.Store(path)\n"
    "assert len(s.list())==0, 'fresh store not empty: %r'%(s.list(),)\n"
    "a=s.add('alpha'); b=s.add('beta')\n"
    "act=s.list(status='active'); dn=s.list(status='done')\n"
    "assert len(act)+len(dn)==len(s.list()), (act,dn)\n"
    "assert [t['id'] for t in dn]==[b['id']], dn\n"
    "print('OK store checks=7')\n"
    "PY"
)


def test_the_verify_that_killed_the_run():
    """The regression, whole and verbatim: the interpreter, and nothing else."""
    assert required_binaries(VERIFY_FROM_THE_DEAD_RUN) == ("/tmp/venv/bin/python",)


def test_heredoc_body_yields_no_requirements():
    assert required_binaries("cat <<EOF\nmake all\npytest -q\nEOF") == ("cat",)


def test_quoted_and_dashed_delimiters_are_understood():
    assert required_binaries("cat <<'EOF'\nmake x\nEOF") == ("cat",)
    assert required_binaries('cat <<"EOF"\nmake x\nEOF') == ("cat",)
    # `<<-` strips leading tabs from the terminator, so the body still ends.
    assert required_binaries("cat <<-EOF\n\tmake x\n\tEOF") == ("cat",)


def test_commands_after_the_heredoc_still_parse():
    """Skipping the body must not swallow the shell that follows it."""
    assert required_binaries(
        "python - <<'PY'\nimport sys\nPY\npytest -q && make check"
    ) == ("python", "pytest", "make")


def test_here_string_is_not_a_heredoc():
    """`<<<` has no body; treating it as one would eat the lines after it."""
    assert required_binaries('grep -q x <<< "$text"\nmake all') == ("grep", "make")


def test_a_newline_separates_commands():
    """Shell's other separator. Nothing multi-line reached this parser before.

    Without it the word after a newline stays out of head position, so every
    command below the first in a multi-line verify went unprobed — a silent
    hole that only opened once PLAN started writing heredocs.
    """
    assert required_binaries("make build\npytest -q") == ("make", "pytest")
    assert required_binaries("cd src\nnpm ci\nnpm test") == ("npm",)


def test_line_continuation_is_not_a_separator():
    """A `\\` before the newline makes one command, so the next word is not a head."""
    assert required_binaries("pytest \\\n  -q tests/") == ("pytest",)


def test_unterminated_heredoc_fails_open():
    """Consuming to EOF can only lose requirements, never invent them."""
    assert required_binaries("python - <<'PY'\nimport sys\nmake all") == ("python",)


def test_implausible_head_discredits_the_whole_parse():
    """A misread string's other heads are misreadings too, not requirements.

    The second layer, asserted independently of the heredoc rule: whatever
    produced `OK store checks=7` was not shell, so `alpha` beside it is not a
    binary the item needs — it is another fragment of the same mistake.
    """
    # Quoted, because that is how it reached the parser: the token came from
    # `print('OK store checks=7')`, and posix lexing hands back one word.
    assert required_binaries("alpha && 'OK store checks=7'") == ()
    assert required_binaries("act,dn,al") == ()
    assert required_binaries("make all\nb[id],") == ()


def test_plausible_names_are_not_over_rejected():
    """The negative control on that filter: it must not reject real tools.

    A filter that condemns everything would also 'fix' this bug — by making
    the preflight useless. These are the shapes real binaries have.
    """
    assert required_binaries("docker-compose up") == ("docker-compose",)
    assert required_binaries("python3.12 -V") == ("python3.12",)
    assert required_binaries("g++ -o out main.cc") == ("g++",)
    assert required_binaries("./scripts/run_all.sh") == ("./scripts/run_all.sh",)
    assert required_binaries("/usr/local/bin/node --version") == (
        "/usr/local/bin/node",
    )


# --- missing_binaries -------------------------------------------------------


@pytest.fixture
def bindir(tmp_path):
    """A controlled PATH dir with one real executable: `present`."""
    d = tmp_path / "bin"
    d.mkdir()
    exe = d / "present"
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return d


def test_absent_name_detected(tmp_path, bindir):
    env = {"PATH": str(bindir)}
    assert missing_binaries([f"{ABSENT} --version"], tmp_path, env=env) == (ABSENT,)


def test_present_name_not_missing(tmp_path, bindir):
    env = {"PATH": str(bindir)}
    assert missing_binaries(["present --run"], tmp_path, env=env) == ()


def test_missing_set_dedups_across_commands(tmp_path, bindir):
    env = {"PATH": str(bindir)}
    cmds = [f"{ABSENT} a", f"present x && {ABSENT} b"]
    assert missing_binaries(cmds, tmp_path, env=env) == (ABSENT,)


def test_relative_path_resolved_against_root(tmp_path, bindir):
    tool = tmp_path / "tools" / "runner"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    env = {"PATH": str(bindir)}
    assert missing_binaries(["tools/runner go"], tmp_path, env=env) == ()
    assert missing_binaries(["tools/absent go"], tmp_path, env=env) == (
        "tools/absent",
    )


def test_non_executable_file_with_slash_is_missing(tmp_path, bindir):
    plain = tmp_path / "tools" / "data.txt"
    plain.parent.mkdir()
    plain.write_text("not a program\n", encoding="utf-8")
    env = {"PATH": str(bindir)}
    assert missing_binaries(["tools/data.txt"], tmp_path, env=env) == (
        "tools/data.txt",
    )


def test_default_env_is_agent_env(tmp_path, monkeypatch):
    """The probe answers for the environment run_verify executes in."""
    calls = []

    def fake_agent_env(base=None):
        calls.append(True)
        return {"PATH": ""}

    monkeypatch.setattr(safety, "agent_env", fake_agent_env)
    assert missing_binaries(["sh -c 'exit 0'"], tmp_path) == ("sh",)
    assert calls, "missing_binaries must default to safety.agent_env()"


def test_discharge_command_shape():
    assert (
        discharge_command([ABSENT, "tools/runner"])
        == f"command -v {ABSENT} && test -x tools/runner"
    )
    # The probe's own exit codes are the unblock contract: 0 iff all present.
    assert subprocess.run(["sh", "-c", discharge_command(["sh"])]).returncode == 0
    assert subprocess.run(["sh", "-c", discharge_command([ABSENT])]).returncode != 0


# --- run_item integration ---------------------------------------------------


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "toolchain-test")
    _git(root, "config", "user.email", "toolchain-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(conn: sqlite3.Connection, *, verify: tuple[str, ...]):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do the thing', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{ITEM}_{index}", ITEM, command),
            )
        conn.execute("UPDATE item SET frozen = 1")


class RecordingExecutor:
    """Counts steps; EXECUTE writes the file the happy-path verify checks."""

    def __init__(self):
        self.steps: list[str] = []

    def run_step(self, item_id, worktree, payload):
        self.steps.append(payload.step)
        if payload.step == "EXECUTE":
            (worktree / "out.txt").write_text("built\n", encoding="utf-8")
        return StepResult(
            text=f"{payload.step} done",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(),
        )


def test_absent_binary_parks_blocked_without_spending_steps(db, repo):
    conn, path = db
    _mk_item(conn, verify=(f"{ABSENT} --check",))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "blocked"
    assert executor.steps == [], "preflight must spend zero executor steps"
    row = conn.execute(
        "SELECT state, block_kind, block_reason FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    assert row[0] == "blocked" and row[1] == "sticky"
    assert ABSENT in row[2]
    # What is owed is the discharging probe itself.
    assert f"command -v {ABSENT}" in row[2]
    attempt = conn.execute(
        "SELECT outcome FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1",
        (ITEM,),
    ).fetchone()
    assert attempt[0] == "abandoned"
    failures = conn.execute(
        "SELECT consecutive_failures FROM item WHERE id = ?", (ITEM,)
    ).fetchone()[0]
    assert failures == 0, "exit 2 is neither pass nor fail — counter untouched"
    types = [e["type"] for e in read_events(path)]
    assert "blocked.raised" in types
    raised = next(e for e in read_events(path) if e["type"] == "blocked.raised")
    assert f"command -v {ABSENT}" in raised["data"]["owed"]


def test_runnable_verify_flows_unchanged(db, repo):
    conn, path = db
    _mk_item(conn, verify=("test -f out.txt",))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "done"
    assert executor.steps == ["PREPARE", "EXECUTE", "COMMIT"]


def test_present_binary_verify_flows_unchanged(db, repo):
    """A verify naming a real binary is untouched by the preflight."""
    conn, path = db
    _mk_item(conn, verify=("git status", "test -f out.txt"))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "done"
    assert executor.steps == ["PREPARE", "EXECUTE", "COMMIT"]


def test_preflight_probes_agent_env_path(db, repo, monkeypatch, tmp_path):
    """The preflight asks agent_env's PATH, not the operator's ambient one."""
    conn, path = db
    _mk_item(conn, verify=("git status",))
    executor = RecordingExecutor()
    monkeypatch.setattr(
        safety, "agent_env", lambda base=None: {"PATH": str(tmp_path / "empty")}
    )

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "blocked"
    assert executor.steps == []


def test_module_never_reads_ambient_environ_for_probes(tmp_path):
    """PATH comes from the env argument, never os.environ, when given."""
    assert "sh" not in missing_binaries(
        ["sh -c 'exit 0'"], tmp_path, env={"PATH": os.environ.get("PATH", "")}
    )
    assert missing_binaries(["sh -c 'exit 0'"], tmp_path, env={"PATH": ""}) == ("sh",)


# --- arithmetic expansion -----------------------------------------------------
#
# Found by the second open run, in a frozen verify: `n=$((n+1))` parked the
# item. `shlex` splits the `$` from the `((`, and `(` is a connector, so `n+1`
# reached command position and the `$`-in-head guard never saw it.


VERIFY_WITH_A_COUNTER = (
    'cd /tmp/audit && n=0; for f in A.md B.md; do test -s "$f" && n=$((n+1)); done;'
    ' echo "ARTIFACTS_PRESENT: $n"; test "$n" -eq 2'
)


def test_the_counter_verify_that_would_have_parked():
    assert required_binaries(VERIFY_WITH_A_COUNTER) == ()


def test_arithmetic_expansion_yields_no_requirements():
    assert required_binaries("n=$((n+1)) make all") == ("make",)
    assert required_binaries("echo $((2 * 3))") == ()
    # Nested parentheses must not end the span early and spill the tail.
    assert required_binaries("x=$(( (a+b) * c )); make all") == ("make",)


def test_command_substitution_is_left_alone():
    """The negative control: `$(...)` contents ARE commands, unlike `$((...))`.

    A fix that stripped both would hide a real requirement — a binary needed
    inside a substitution is genuinely needed, and the preflight exists to
    catch exactly that.
    """
    assert "pytest" in required_binaries("out=$(pytest -q); echo $out")
