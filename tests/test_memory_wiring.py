"""The memory store's reachable surfaces (SPEC.md §6, schema v22).

`docs/PARALLEL-BUILD.md:595-609`'s rule 2 — "the failure mode of this
codebase is unreachable machinery" — is why this file exists beside
`tests/test_memory.py`. That file proves the index renders correctly and the
re-probe helpers answer correctly in isolation; it proves nothing about
whether a real caller ever reaches them. This file drives the three surfaces
that matter, each from where a real caller actually starts:

- `plimsoll run`'s own preamble (`cli.cmd_run`), for the mandatory
  first-step-of-every-run probe and the index reaching a real item's payload.
- `lifecycle.run_loop` → `loop.run_item`'s toolchain preflight, for the
  re-probe at the park decision — the test the design note's own
  2026-08-04 re-grounding flagged as the one that matters most and was
  unwritten.
- `plimsoll finding`'s CLI path, for the re-probe before a `ruled_out`
  environmental obstruction, and `plimsoll memo`, the only reachable write
  surface for a memo in this version.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from plimsoll import cli, memory, safety
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.loop import StepResult, run_item

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200


# =====================================================================
# 1. The toolchain preflight's park decision (plimsoll/loop.py, run_item)
# =====================================================================


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "memory-wiring-test")
    _git(root, "config", "user.email", "memory-wiring-test@example.invalid")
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


def _mk_item(conn, *, verify):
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


# See tests/test_memory.py: the probe's binary is a name no machine can carry,
# and PATH is the real one with the fixture in front. A PATH holding only the
# fixture cannot find `unshare`, which verify._run_shell needs when the sandbox
# is available, so the probe returned 127 and every absence was the sandbox
# failing rather than the capability missing.
PROBE_BIN = "plimsoll-probe-9f3c1d"
PROBE_CMD = f"command -v {PROBE_BIN}"


def _bindir(tmp_path, name: str) -> Path:  # noqa: F821 - typing only
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    exe = d / name
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(0o755)
    return d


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


class _TogglingEnv:
    """`safety.agent_env` that answers absent for the first N calls, then present.

    Models "a capability that appears between run start and the block
    decision": `toolchain.missing_binaries` (called once, before the
    re-probe) sees the first answer; `memory.recheck_absent`'s re-probe
    (called after it) sees the second.

    Built on top of the *real* `agent_env` rather than replacing it wholesale:
    `run_item` itself shells out to real `git` (worktree setup) through this
    same function, and a PATH that cannot find `git` fails the harness's own
    plumbing rather than testing anything about the preflight. Only
    `bindir` is added or withheld; everything else in the real environment is
    untouched, so this is the narrowest change that makes `mytool` toggle.
    """

    def __init__(self, real_agent_env, bindir, flip_after: int = 1):
        self.calls = 0
        self._real = real_agent_env
        self.bindir = bindir
        self.flip_after = flip_after

    def __call__(self, base=None):
        self.calls += 1
        env = dict(self._real(base))
        if self.calls > self.flip_after:
            env["PATH"] = f"{self.bindir}{os.pathsep}{env.get('PATH', '')}"
        return env


class TestToolchainPreflightReprobe:
    """SPEC.md §6's re-probe-at-consequence rule, first site."""

    def test_a_capability_that_appears_before_the_park_decision_is_not_parked(
        self, db, repo, monkeypatch, tmp_path
    ):
        conn, path = db
        bindir = _bindir(tmp_path, "mytool")
        toggler = _TogglingEnv(safety.agent_env, bindir)
        monkeypatch.setattr(safety, "agent_env", toggler)
        memory.register_probe(conn, scope="run", name="mytool", command="command -v mytool")
        _mk_item(conn, verify=("mytool --check", "test -f out.txt"))
        executor = RecordingExecutor()

        state = run_item(conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor)

        assert state == "done", "the capability appeared before the park; must not park"
        assert executor.steps == ["PREPARE", "EXECUTE", "COMMIT"]
        # The re-probe left a record, not just a second shutil.which call.
        row = conn.execute(
            "SELECT value, exit_code FROM observation ORDER BY observed_at DESC LIMIT 1"
        ).fetchone()
        assert row is not None and row[1] == 0
        assert toggler.calls >= 2, "the test proves nothing unless both checks actually ran"

    def test_control_a_capability_still_absent_at_the_park_decision_still_parks(
        self, db, repo
    ):
        """The negative control the design note's 2026-08-04 re-grounding named
        as the one that matters most: without it, the positive test above would
        equally pass on a re-probe wired to always answer "present". No PATH
        override needed at all: `mytool` is a name no real machine has."""
        conn, path = db
        memory.register_probe(conn, scope="run", name="mytool", command="command -v mytool")
        _mk_item(conn, verify=("mytool --check",))
        executor = RecordingExecutor()

        state = run_item(conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor)

        assert state == "blocked"
        assert executor.steps == [], "preflight must still spend zero executor steps"
        row = conn.execute(
            "SELECT value, exit_code FROM observation ORDER BY observed_at DESC LIMIT 1"
        ).fetchone()
        assert row is not None and row[0] is None and row[1] != 0

    def test_a_name_with_no_registered_probe_is_unaffected(self, db, repo):
        """Regression control: `toolchain`'s own tests already cover this shape
        end to end and still pass unmodified; this restates it here so the
        claim "unregistered names are untouched" is asserted beside the two
        cases the reprobe actually changes, not only implied by silence."""
        conn, path = db
        _mk_item(conn, verify=("no-such-binary-9f3c1d --check",))
        executor = RecordingExecutor()

        state = run_item(conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor)

        assert state == "blocked"
        assert executor.steps == []


# =====================================================================
# 2. `plimsoll finding`'s ruled_out gate (plimsoll/cli.py, cmd_finding)
# =====================================================================


def _mk_run(root):
    conn = open_db(root)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, executor, started_at)"
                " VALUES (?, 'p', 'open', 'g', 'create', 'claude-cli', 'opus',"
                " 'full', 'delegate', ?)",
                (RUN_ID, NOW),
            )
        return conn
    finally:
        conn.close()


class TestFindingRuledOutReprobe:
    """SPEC.md §6's re-probe-at-consequence rule, second site."""

    def test_an_obstruction_naming_a_now_present_capability_is_refused(
        self, tmp_path, monkeypatch, capsys
    ):
        _mk_run(tmp_path)
        conn = open_db(tmp_path)
        try:
            bindir = tmp_path / "bin"
            bindir.mkdir()
            (bindir / PROBE_BIN).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (bindir / PROBE_BIN).chmod(0o755)
            memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        finally:
            conn.close()
        monkeypatch.setattr(
            safety,
            "agent_env",
            lambda base=None: {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"},
        )

        code = cli.main(
            [
                "finding",
                str(tmp_path),
                "--ruled-out",
                "--claim",
                "containerised builds are unavailable",
                "--evidence",
                "docker was absent at run start",
                "--obtained-by",
                "environment probe",
                "--obstruction",
                "docker is not installed on this machine",
            ]
        )

        assert code == 1
        err = capsys.readouterr().err
        assert "docker" in err and "re-probed present" in err
        conn = open_db(tmp_path)
        try:
            (count,) = conn.execute("SELECT COUNT(*) FROM finding").fetchone()
            assert count == 0, "the refused write must not have landed"
        finally:
            conn.close()

    def test_control_an_obstruction_naming_nothing_known_is_recorded_normally(
        self, tmp_path, monkeypatch
    ):
        """Negative control: no known probe is mentioned, so nothing is refused."""
        _mk_run(tmp_path)
        code = cli.main(
            [
                "finding",
                str(tmp_path),
                "--ruled-out",
                "--claim",
                "the remote API is unreachable",
                "--evidence",
                "connection refused",
                "--obtained-by",
                "curl against the endpoint",
                "--obstruction",
                "no network route to the service",
            ]
        )
        assert code == 0
        conn = open_db(tmp_path)
        try:
            (count,) = conn.execute("SELECT COUNT(*) FROM finding").fetchone()
            assert count == 1
        finally:
            conn.close()

    def test_control_a_named_probe_still_absent_is_recorded_normally(self, tmp_path, monkeypatch):
        """Second negative control: the gate only refuses a *contradicted*
        absence, not every mention of a known capability."""
        _mk_run(tmp_path)
        conn = open_db(tmp_path)
        try:
            memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        finally:
            conn.close()
        monkeypatch.setattr(
            safety, "agent_env", lambda base=None: {"PATH": os.environ["PATH"]}
        )

        code = cli.main(
            [
                "finding",
                str(tmp_path),
                "--ruled-out",
                "--claim",
                "containerised builds are unavailable",
                "--evidence",
                "docker absent",
                "--obtained-by",
                "environment probe",
                "--obstruction",
                "docker is not installed on this machine",
            ]
        )
        assert code == 0


# =====================================================================
# 3. `plimsoll memo` — the only reachable write surface for a memo
# =====================================================================


class TestMemoCli:
    def test_an_established_memo_reaches_the_table_and_the_file(self, tmp_path):
        _mk_run(tmp_path)
        code = cli.main(
            [
                "memo",
                str(tmp_path),
                "--scope",
                "project",
                "--kind",
                "decision",
                "--key",
                "containerisation",
                "--body",
                "containerisation is out of scope for this project",
                "--evidence",
                "docker absent at run start, see MEMORY.md",
                "--obtained-by",
                "environment probe at run start",
                "--rejected",
                "installing docker mid-run",
            ]
        )
        assert code == 0
        conn = open_db(tmp_path)
        try:
            row = conn.execute(
                "SELECT scope, kind, key, body FROM memo WHERE run_id = ?", (RUN_ID,)
            ).fetchone()
        finally:
            conn.close()
        assert row == (
            "project",
            "decision",
            "containerisation",
            "containerisation is out of scope for this project",
        )
        text = (tmp_path / memory.MEMORY_FILENAME).read_text(encoding="utf-8")
        assert "containerisation" in text

    def test_an_empty_body_is_refused_in_the_librarys_own_words(self, tmp_path, capsys):
        _mk_run(tmp_path)
        code = cli.main(
            [
                "memo",
                str(tmp_path),
                "--scope",
                "project",
                "--kind",
                "decision",
                "--key",
                "k",
                "--body",
                "   ",
                "--evidence",
                "e",
                "--obtained-by",
                "o",
            ]
        )
        assert code == 1
        assert "body must be a non-empty string" in capsys.readouterr().err

    def test_control_the_well_formed_memo_above_is_what_the_empty_one_is_compared_against(
        self, tmp_path
    ):
        _mk_run(tmp_path)
        code = cli.main(
            [
                "memo",
                str(tmp_path),
                "--scope",
                "project",
                "--kind",
                "decision",
                "--key",
                "k",
                "--body",
                "a real body",
                "--evidence",
                "e",
                "--obtained-by",
                "o",
            ]
        )
        assert code == 0

    def test_no_write_tool_exists_for_a_loop_executor_step(self):
        """Operator decision (notes/memory-design.md §9.3/9.4): a memo is not
        writable from the harness-owned loop path at all in this version —
        `plimsoll memo` above is the only door."""
        from plimsoll.step_tools import STEP_TOOLS

        names = {tool["name"] for tools in STEP_TOOLS.values() for tool in tools}
        assert "write_memo" not in names
        assert names == {"read_file", "write_file"}


# =====================================================================
# 4. `plimsoll run`'s own preamble: the mandatory first-step probe, and the
#    index reaching a real item's rendered payload.
# =====================================================================


def _spec_call() -> dict:
    return {
        "goal": "One text artifact exists: out.txt.",
        "mode": "closed",
        "mode_reason": "the end state is one enumerable file",
        "acceptance": [{"criterion": "the artifact exists", "command": "test -f out.txt"}],
        "scope": ["one text file at the project root"],
        "out_of_scope": ["anything beyond that file"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


def _checklist_call() -> dict:
    return {
        "items": [
            {
                "statement": "write out.txt",
                "kind": "build",
                "owner": "agent",
                "bears_on": "the whole goal",
                "deps": [],
                "verify": [
                    {"command": "test -f out.txt", "negative_control": "test ! -f out.txt"}
                ],
            }
        ]
    }


def _script() -> list:
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        tool_call_response([("emit_checklist", _checklist_call())]),
        text_response("plan: write out.txt"),
        tool_call_response([("write_file", {"path": "out.txt", "content": "built\n"})]),
        text_response("wrote out.txt"),
        text_response("summary: out.txt added"),
        tool_call_response([("emit_audit", {"findings": []})]),
    ]


class TestRunPreambleReprobe:
    """SPEC.md §6's mandatory first-step-of-every-run re-probe, driven from
    `plimsoll run`'s actual argv entry point — not a unit test of
    `memory.observe_environment` in isolation."""

    def test_environment_facts_are_probed_recorded_and_reach_the_first_payload(
        self, tmp_path, monkeypatch
    ):
        backend = FauxBackend(script=_script())
        monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
        root = tmp_path / "project"
        root.mkdir()

        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                "Build one text artifact, out.txt, stating it was built.",
                "--executor",
                "loop",
                "--run-id",
                RUN_ID,
            ]
        )

        assert code == 0

        conn = open_db(root)
        try:
            (probe_count,) = conn.execute("SELECT COUNT(*) FROM probe").fetchone()
            (obs_count,) = conn.execute(
                "SELECT COUNT(*) FROM observation WHERE run_id = ?", (RUN_ID,)
            ).fetchone()
        finally:
            conn.close()
        assert probe_count > 0, "environment.py's facts must have been registered"
        assert obs_count == probe_count, "every registered probe must have been observed this run"

        memory_md = (root / memory.MEMORY_FILENAME).read_text(encoding="utf-8")
        assert "# Memory" in memory_md
        # `git` is genuinely on PATH wherever this suite runs, so its probe
        # observed a real value rather than staying UNOBSERVED.
        assert "UNOBSERVED — run: `command -v git`" not in memory_md

        # The item's own step payload — not a hand-built PinnedContext — carries
        # the same index. FauxBackend records every call it received.
        rendered = [call["messages"][0]["content"] for call in backend.calls]
        step_prompts = [text for text in rendered if "## Memory" in text]
        assert step_prompts, "no step payload carried the memory index"

    def test_control_a_run_with_no_environment_facts_writes_an_empty_index(
        self, tmp_path, monkeypatch
    ):
        """Negative control: with the environment probe list emptied, the index
        says so rather than fabricating content — proves the assertions above
        are reading real output, not a string that is always present."""
        backend = FauxBackend(script=_script())
        monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
        monkeypatch.setattr("plimsoll.environment.probe", lambda: [])
        root = tmp_path / "project"
        root.mkdir()

        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                "Build one text artifact, out.txt, stating it was built.",
                "--executor",
                "loop",
                "--run-id",
                RUN_ID,
            ]
        )

        assert code == 0
        memory_md = (root / memory.MEMORY_FILENAME).read_text(encoding="utf-8")
        assert "No probes registered." in memory_md
