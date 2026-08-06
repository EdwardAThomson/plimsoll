"""1b-2: ``DelegateExecutor`` — ``claude -p`` behind the seam (SPEC.md §16).

Hermetic throughout: a fake ``claude`` (an executable script in ``tmp_path``,
passed as ``claude_bin``) records its argv, env and stdin, then prints a
canned ``--output-format json`` report. The real CLI's presence or auth is
1b-3's business, not this file's.

The claims, per the checklist item:

- usage is populated from the JSON the wrapper in ``llm-backends`` throws
  away — tokens, ``total_cost_usd``, model;
- the subprocess env carries no metered API key and no auth sock, and does
  carry the §8 git envelope;
- a timeout (or non-zero exit, or garbage JSON) becomes a failure the item
  state machine absorbs — never a raise;
- sessions resume within an item attempt's *work phase* and never across items,
  attempts, or into COMMIT (the reason the seam carries ``item_id``).
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from plimsoll import loop
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.executor import DelegateExecutor, Executor
from plimsoll.loop import PinnedContext, assemble_payload

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
OTHER = "i_bbbbbbbbbbbb"
NOW = 1_753_747_200

REPORT = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": "wrote out.txt",
    "session_id": "sid-1",
    "num_turns": 7,
    "total_cost_usd": 0.25,
    "usage": {
        "input_tokens": 100,
        "cache_creation_input_tokens": 30,
        "cache_read_input_tokens": 20,
        "output_tokens": 40,
    },
    "modelUsage": {"claude-opus-5": {}},
}


def _fake_claude(
    tmp_path: Path,
    report: object = None,
    *,
    sleep_s: float = 0.0,
    exit_code: int = 0,
    raw_stdout: str | None = None,
) -> tuple[Path, Path]:
    """An executable stand-in for ``claude``; returns (script, call log)."""
    log = tmp_path / "calls.jsonl"
    body = (
        f"#!{sys.executable}\n"
        "import json, os, sys, time\n"
        f"time.sleep({sleep_s!r})\n"
        "rec = {'argv': sys.argv[1:], 'env': dict(os.environ),"
        " 'stdin': sys.stdin.read()}\n"
        f"with open({str(log)!r}, 'a') as f:\n"
        "    f.write(json.dumps(rec) + '\\n')\n"
    )
    if raw_stdout is not None:
        body += f"sys.stdout.write({raw_stdout!r})\n"
    else:
        body += f"print(json.dumps({report!r}))\n"
    body += f"sys.exit({exit_code!r})\n"
    script = tmp_path / "fake-claude"
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return script, log


def _calls(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _pinned(item_id: str = ITEM) -> PinnedContext:
    return PinnedContext(
        goal="build the thing",
        item_id=item_id,
        statement="do it",
        state="running",
        verify_commands=("test -f out.txt",),
        blocked=(),
    )


def _payload(step: str = "EXECUTE", item_id: str = ITEM):
    return assemble_payload(step, _pinned(item_id), carry="note")


# --- protocol ---------------------------------------------------------------


def test_delegate_executor_satisfies_protocol(tmp_path):
    script, _ = _fake_claude(tmp_path, REPORT)
    assert isinstance(DelegateExecutor(claude_bin=str(script)), Executor)


# --- usage from the JSON ----------------------------------------------------


def test_usage_populated_from_json(tmp_path):
    script, log = _fake_claude(tmp_path, REPORT)
    executor = DelegateExecutor(claude_bin=str(script))

    result = executor.run_step(ITEM, tmp_path, _payload())

    assert result.text == "wrote out.txt"
    assert result.tool_calls == 7  # num_turns, the closest available analogue
    assert result.requeries == 0 and result.transport_retries == 0
    (usage,) = result.usages
    assert usage.prompt_tokens == 150  # input + cache creation + cache read
    assert usage.completion_tokens == 40
    assert usage.cost_usd == 0.25
    assert usage.model == "claude-opus-5"
    # The prompt went over stdin, rendered exactly as any executor sees it.
    (call,) = _calls(log)
    assert call["stdin"] == _payload().render()
    # bypassPermissions is load-bearing: without it a headless -p run denies
    # every file edit (found by smoke_delegate, 1b-3).
    assert call["argv"][:5] == [
        "-p",
        "--output-format",
        "json",
        "--permission-mode",
        "bypassPermissions",
    ]


# --- the env walls ----------------------------------------------------------


def test_env_carries_no_key_no_auth_sock_and_the_git_envelope(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-metered")
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-metered-2")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
    script, log = _fake_claude(tmp_path, REPORT)

    DelegateExecutor(claude_bin=str(script)).run_step(ITEM, tmp_path, _payload())

    (call,) = _calls(log)
    env = call["env"]
    for absent in ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "SSH_AUTH_SOCK"):
        assert absent not in env
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "commit.gpgsign"
    assert env["GIT_CONFIG_VALUE_0"] == "false"
    assert env["GIT_CONFIG_KEY_1"] == "core.hooksPath"
    assert env["GIT_CONFIG_VALUE_1"] == "/dev/null"


# --- session scoping --------------------------------------------------------


def test_session_resumes_within_the_work_phase_never_across(tmp_path):
    script, log = _fake_claude(tmp_path, REPORT)
    executor = DelegateExecutor(claude_bin=str(script))

    executor.run_step(ITEM, tmp_path, _payload("PREPARE"))
    executor.run_step(ITEM, tmp_path, _payload("EXECUTE"))
    executor.run_step(ITEM, tmp_path, _payload("COMMIT"))
    executor.run_step(OTHER, tmp_path, _payload("PREPARE", OTHER))
    executor.run_step(ITEM, tmp_path, _payload("PREPARE"))  # retry: fresh

    argvs = [call["argv"] for call in _calls(log)]
    assert "--resume" not in argvs[0]  # first step of the item
    assert argvs[1][-2:] == ["--resume", "sid-1"]  # same work phase resumes
    # COMMIT does not, on any route or tier: it is a fresh session handed the
    # diff stat, the verify outcome and EXECUTE's note as data. Measured, and
    # the numbers are in `step_tools.CONTINUES_SESSION`;
    # ``tests/test_commit_session.py`` is where the claim is tested rather than
    # noted in passing.
    assert "--resume" not in argvs[2]
    assert "--resume" not in argvs[3]  # a different item never resumes
    assert "--resume" not in argvs[4]  # a new attempt (PREPARE) never resumes


# --- failure is an answer, not a crash --------------------------------------


def test_nonzero_exit_is_a_failure_result(tmp_path):
    script, _ = _fake_claude(tmp_path, REPORT, exit_code=3)
    result = DelegateExecutor(claude_bin=str(script)).run_step(
        ITEM, tmp_path, _payload()
    )
    assert result.text.startswith("delegate step failed: exited 3")
    assert result.usages == ()


def test_garbage_stdout_is_a_failure_result(tmp_path):
    script, _ = _fake_claude(tmp_path, raw_stdout="not json at all")
    result = DelegateExecutor(claude_bin=str(script)).run_step(
        ITEM, tmp_path, _payload()
    )
    assert result.text.startswith("delegate step failed: output was not JSON")
    assert result.usages == ()


def test_missing_binary_is_a_failure_result(tmp_path):
    result = DelegateExecutor(claude_bin=str(tmp_path / "no-such-claude")).run_step(
        ITEM, tmp_path, _payload()
    )
    assert result.text.startswith("delegate step failed: could not start")
    assert result.usages == ()


# --- a timeout parks the item through the state machine ---------------------


def _git(root, *args):
    subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "delegate-test")
    _git(root, "config", "user.email", "delegate-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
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
            " 'delegate', 'claude-opus-5', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(conn: sqlite3.Connection):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do it', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_0', ?, 'test -f out.txt', 60)",
            (ITEM,),
        )
        conn.execute("UPDATE item SET frozen = 1")


def test_timeout_parks_the_item_not_a_raise(repo, db, tmp_path):
    """A wedged delegate becomes a failed attempt via the harness verify —
    run_item returns a state, raises nothing, and the attempt records why."""
    conn, path = db
    _mk_item(conn)
    script, _ = _fake_claude(tmp_path, REPORT, sleep_s=30.0)
    executor = DelegateExecutor(claude_bin=str(script), timeout=0.5)

    state = loop.run_item(
        conn,
        path,
        ITEM,
        backend=None,  # the executor is explicit; no Backend is ever touched
        root=repo,
        now=NOW,
        executor=executor,
    )

    assert state == "ready"  # first failure, back for retry — never a crash
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "failed"
    assert "verify failed (1): test -f out.txt" in error
