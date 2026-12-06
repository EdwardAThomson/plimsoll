"""COMMIT starts a fresh session; the note it needs is handed to it as data.

**Measured, not reasoned into.** Two live runs of one prompt on one pinned
harness, one variable changed: ``r_82a8ccd47e77`` (baseline) and
``r_248706c5cd37``, which added ``--step-model COMMIT=claude-haiku-4-5``.
Haiku is exactly 5x cheaper than Opus on input and on output, so a pure model
swap cannot move a step's cost by more than 5x. COMMIT's moved by 10.4x
($1.344 to $0.129 a step), and its *input* halved, 136,590 tokens a step to
66,852. No model swap can halve an input count.

What halved it was that a session is bound to the model it was opened on, so
the tiered COMMIT could not ``--resume`` the PREPARE and EXECUTE session and
started fresh. It therefore stopped paying to re-establish the whole
accumulated transcript of an item's work in order to write two sentences of
prose. On the baseline that transcript was 37% of the entire run's bill for
1.8% of its output.

So the saving is available without changing which model writes anything, and
this file is that change. Four claims, and the last two are the ones that stop
it going too far:

- COMMIT's invocation carries no resume flag, on the ``claude -p`` route and on
  the ``codex exec`` route, asserted against the argv each executor constructs
  rather than against a constant;
- what COMMIT loses with the transcript, EXECUTE's closing note, now reaches it
  as data, asserted from the call site (`loop.run_item`) rather than by calling
  the payload builder directly;
- **EXECUTE still resumes PREPARE.** Removing resume wholesale would be a
  different and much larger change: those two steps share a worktree, a plan
  and an intent, and the note is a summary of the plan rather than the plan;
- **a retry still starts fresh at PREPARE**, which is the guarantee that
  predates all of this (SPEC.md §16: per-item freshness survives delegation).

``-k "commit and session and control"`` selects the controls; the module name
carries the first two words.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import codex_backend, loop, step_tools, supervise
from plimsoll.codex_backend import CodexExecutor
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.executor import DelegateExecutor
from plimsoll.faux_backend import FauxBackend
from plimsoll.loop import PinnedContext, StepPayload, StepResult, assemble_payload

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200
A = "i_aaaaaaaaaaaa"
B = "i_bbbbbbbbbbbb"

EXECUTE_NOTE = (
    "EXECUTE-NOTE-6f21: added parse_manifest() in reader.py and left the old"
    " loader in place behind a flag"
)
PREPARE_SENTINEL = "PREPARE-SENTINEL-9f3c1d"
NO_CLI = "plimsoll-test-no-such-claude"


# --- the two delegate invocations -------------------------------------------


def _payload(step: str, item_id: str = A) -> StepPayload:
    return assemble_payload(
        step,
        PinnedContext(
            goal="build the thing",
            item_id=item_id,
            statement="do it",
            state="running",
            verify_commands=("test -f accepted.py",),
            blocked=(),
        ),
        carry="note",
    )


def _capture_delegate_argv(monkeypatch) -> list[list[str]]:
    """Record every argv `DelegateExecutor` builds; run no CLI at all.

    Patched at `supervise.run_supervised`, which is where the delegate's fork
    lives since 2026-12-06 and the last point before a process would exist.

    `NO_CLI` is the second guard. When the fork moved, the old patch point
    stopped intercepting it and these tests ran the installed CLI for real, on
    the account of whoever ran the suite. A binary name that cannot exist
    turns the next such miss into a failed assertion instead of a bill.
    """
    seen: list[list[str]] = []

    def fake_run(argv, **kwargs):
        seen.append(list(argv))
        return supervise.Supervised.from_output(
            0, '{"result": "ok", "session_id": "sid-1", "num_turns": 1}'
        )

    monkeypatch.setattr("plimsoll.executor.supervise.run_supervised", fake_run)
    return seen


def _capture_codex_argv(monkeypatch) -> list[list[str]]:
    """Record every argv `CodexExecutor` builds; run no CLI at all.

    The fake writes the ``--output-last-message`` file the executor reads, so
    the step succeeds and the session id is recorded exactly as it would be on
    a real call. The user-namespace probe is stubbed out because it is a fact
    about the host kernel and would otherwise fork ``unshare`` here.
    """
    seen: list[list[str]] = []

    class _Done:
        returncode = 0
        stdout = json.dumps({"type": "thread.started", "thread_id": "th_1"})
        stderr = ""

    def fake_run(argv, **kwargs):
        seen.append(list(argv))
        target = Path(argv[argv.index("--output-last-message") + 1])
        target.write_text("the commit body", encoding="utf-8")
        return _Done()

    monkeypatch.setattr(codex_backend, "_userns_launch_prefix", lambda: [])
    monkeypatch.setattr(subprocess, "run", fake_run)
    return seen


def test_commit_starts_a_fresh_delegate_session(tmp_path, monkeypatch):
    """No ``--resume`` on COMMIT's argv, and the session id was there to use.

    The second half is what makes the first half mean anything: the executor is
    holding ``sid-1`` from the work phase at the moment it builds this argv, so
    the flag's absence is a decision and not an empty dictionary.
    """
    seen = _capture_delegate_argv(monkeypatch)
    executor = DelegateExecutor(claude_bin=NO_CLI)

    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("EXECUTE"))
    executor.run_step(A, tmp_path, _payload("COMMIT"))

    _, _, commit = seen
    assert executor.sessions[A] == "sid-1"
    assert "--resume" not in commit


def test_commit_starts_a_fresh_codex_session(tmp_path, monkeypatch):
    """The same claim in the other CLI's vocabulary: no ``exec resume <ID>``.

    Codex has no ``--resume`` flag; resuming is a positional subcommand, so the
    assertion is that the subcommand is ``exec`` and nothing follows it but
    flags. Asserted against the argv `CodexExecutor` constructs, because the
    step is what decides and `codex_argv` never sees a step.
    """
    seen = _capture_codex_argv(monkeypatch)
    executor = CodexExecutor(codex_bin="codex")

    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("EXECUTE"))
    executor.run_step(A, tmp_path, _payload("COMMIT"))

    _, _, commit = seen
    assert executor.sessions[A] == "th_1"
    assert "resume" not in commit
    assert commit[:3] == ["codex", "exec", "--json"]


def test_commit_session_control_execute_still_resumes_prepare(tmp_path, monkeypatch):
    """The control that stops this change going too far, on both routes.

    PREPARE and EXECUTE are one session on purpose: they share a worktree and
    an intent, EXECUTE's carry is a *summary* of what PREPARE decided, and the
    transcript is where the reading PREPARE did actually lives. Nothing
    measured says that hand-off is wasted, and removing resume wholesale would
    be a different change with no evidence behind it. This must fail if it is
    made.
    """
    seen = _capture_delegate_argv(monkeypatch)
    executor = DelegateExecutor(claude_bin=NO_CLI)
    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("EXECUTE"))
    prepare, execute = seen
    assert "--resume" not in prepare
    assert execute[-2:] == ["--resume", "sid-1"]

    codex_seen = _capture_codex_argv(monkeypatch)
    codex = CodexExecutor(codex_bin="codex")
    codex.run_step(A, tmp_path, _payload("PREPARE"))
    codex.run_step(A, tmp_path, _payload("EXECUTE"))
    codex_prepare, codex_execute = codex_seen
    assert "resume" not in codex_prepare
    assert codex_execute[1:4] == ["exec", "resume", "th_1"]


def test_commit_session_control_a_retry_starts_fresh_at_prepare(
    tmp_path, monkeypatch
):
    """Per-item freshness, unchanged: no attempt ever resumes another's session.

    The rule this fix narrows is *which steps continue a session within one
    attempt*, and it must not touch the older rule that an attempt is a
    boundary. A retry's worktree was just reset to the last commit, so a
    session that remembered the tree as it stood before the reset would be
    reasoning about files that no longer exist.
    """
    seen = _capture_delegate_argv(monkeypatch)
    executor = DelegateExecutor(claude_bin=NO_CLI)

    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("EXECUTE"))
    executor.run_step(A, tmp_path, _payload("COMMIT"))
    executor.run_step(B, tmp_path, _payload("PREPARE", B))
    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("EXECUTE"))

    _, _, _, other_item, retry, retry_execute = seen
    assert "--resume" not in other_item, "a different item resumed a session"
    assert "--resume" not in retry, "a retry resumed the failed attempt's session"
    # And the retry's own attempt is still one session, so what the retry lost
    # is the stale session and not the hand-off.
    assert retry_execute[-2:] == ["--resume", "sid-1"]


def test_commit_session_control_the_table_is_read_not_copied(tmp_path, monkeypatch):
    """The declaration moves the invocation, on both routes.

    `step_tools.session_to_resume` is one authority read at call time, in the
    shape `delegate_tool_argv` and `codex_sandbox_for` already use for the tool
    set. Declare that COMMIT continues the session and both invocations resume
    again; a copy of the rule living in either executor would not.
    """
    monkeypatch.setattr(
        step_tools, "CONTINUES_SESSION", frozenset({"EXECUTE", "COMMIT"})
    )
    seen = _capture_delegate_argv(monkeypatch)
    executor = DelegateExecutor(claude_bin=NO_CLI)
    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("COMMIT"))
    assert seen[1][-2:] == ["--resume", "sid-1"]

    codex_seen = _capture_codex_argv(monkeypatch)
    codex = CodexExecutor(codex_bin="codex")
    codex.run_step(A, tmp_path, _payload("PREPARE"))
    codex.run_step(A, tmp_path, _payload("COMMIT"))
    assert codex_seen[1][1:4] == ["exec", "resume", "th_1"]


# --- what COMMIT gains, asserted from the call site --------------------------


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _registered_worktrees(root: Path) -> list[str]:
    listing = subprocess.run(
        ["git", "-C", str(root), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
    ).stdout
    return [
        line.split(" ", 1)[1]
        for line in listing.splitlines()
        if line.startswith("worktree ")
        and Path(line.split(" ", 1)[1]).resolve() != Path(root).resolve()
    ]


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo, reaped of every linked worktree before it is released."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "commit-session-test")
    _git(root, "config", "user.email", "commit-session-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    try:
        yield root
    finally:
        for path in _registered_worktrees(root):
            subprocess.run(
                ["git", "-C", str(root), "worktree", "remove", "--force", path],
                capture_output=True,
            )
            shutil.rmtree(path, ignore_errors=True)
        subprocess.run(
            ["git", "-C", str(root), "worktree", "prune"], capture_output=True
        )


@pytest.fixture
def db(tmp_path):
    """State store in a sibling dir, so ``git add -A`` never sweeps the db."""
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'delegate', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(conn: sqlite3.Connection, iid: str = A) -> None:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, 0, ?, 'build', 'agent', 'ready', 0, 0, 0, ?)",
            (iid, RUN_ID, f"do {iid}", NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (f"v_{iid}", iid, "test -f accepted.py"),
        )
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


@dataclass
class Recorder:
    """A delegate-shaped executor: writes into the tree, records every payload.

    Faithful to SPEC.md §16 in the one way that matters here: it owns its own
    tool loop, so the harness sees a written file and a returned note and
    nothing in between. What each step returns is what the next step's payload
    may carry.
    """

    payloads: list[StepPayload] = field(default_factory=list)

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        self.payloads.append(payload)
        if payload.step == "PREPARE":
            return _result(PREPARE_SENTINEL)
        if payload.step == "EXECUTE":
            (Path(worktree) / "accepted.py").write_text("a = 1\n", encoding="utf-8")
            return _result(EXECUTE_NOTE)
        return _result("summary of the work")

    def payload_for(self, step: str) -> StepPayload:
        return next(p for p in self.payloads if p.step == step)


def _result(text: str) -> StepResult:
    return StepResult(
        text=text, tool_calls=0, requeries=0, transport_retries=0, usages=()
    )


def test_the_execute_note_reaches_the_commit_payload(repo, db):
    """What replaces the transcript, asserted where a run would produce it.

    From `loop.run_item`, not by calling `assemble_payload` directly: this
    project's filed signature failure is machinery that is authored, stored,
    enforced and reached by nothing, and a payload field with no call site that
    fills it would be exactly that a fourth time.

    EXECUTE's returned note had no reader at all before this. The step prompt
    asks every step for "a short plain-text note for the next step", PREPARE's
    note becomes EXECUTE's carry, and EXECUTE's was dropped on the floor,
    because the delegate's resumed session made it look redundant on the one
    route where anybody was looking. On the API routes, which hold no session
    between steps, it was simply lost.
    """
    conn, path = db
    _mk_item(conn)
    executor = Recorder()

    assert (
        loop.run_item(
            conn, path, A, FauxBackend(script=[]), repo, now=NOW, executor=executor
        )
        == "done"
    )

    commit = executor.payload_for("COMMIT")
    assert EXECUTE_NOTE in commit.carry
    assert EXECUTE_NOTE in commit.render()
    # What it already had, unchanged: the note is an addition, not a swap.
    assert "verify: exit 0" in commit.carry
    assert "staged diff: 1 file(s), +1 -0" in commit.carry


def test_commit_session_control_the_payload_is_still_a_note_never_a_transcript(
    repo, db
):
    """SPEC.md §4's rule survives the fix: a step gets notes, not history.

    The cheap way to give COMMIT back what resume was giving it would be to
    accumulate the steps' text and hand the lot over, which is the tax §4 exists
    to refuse and which the measurement above is a bill for. So exactly one
    step's closing note crosses, and PREPARE's does not reach COMMIT at all.
    """
    conn, path = db
    _mk_item(conn)
    executor = Recorder()

    loop.run_item(
        conn, path, A, FauxBackend(script=[]), repo, now=NOW, executor=executor
    )

    commit = executor.payload_for("COMMIT")
    assert PREPARE_SENTINEL in executor.payload_for("EXECUTE").carry
    assert PREPARE_SENTINEL not in commit.render(), (
        "PREPARE's note reached COMMIT: the carry is accumulating history"
    )


# --- the payload stops asking COMMIT to do what it cannot ------------------


def _rendered(step: str) -> str:
    """One payload per step, built the way `assemble_payload` builds them."""
    from plimsoll.payload import PinnedContext, StepPayload

    return StepPayload(
        step=step,
        pinned=PinnedContext(
            goal="g",
            item_id="i_000000000001",
            state="running",
            statement="write the thing",
            verify_commands=("true",),
            blocked=(),
            verify_ids=("v1",),
        ),
        carry="staged diff: 2 file(s), +7 -0",
    ).render()


def test_commit_is_told_it_has_no_tools_and_what_to_write_from():
    """The defect `r_c393aac18630` wrote into permanent git history.

    That run put 21 lines of literal ``<invoke ...>`` markup into its commit
    bodies, against zero on the two runs before it. The cause was one sentence
    rendered to every step, "Reading git is fine and often useful", which
    stopped being true for COMMIT when it stopped resuming the work phase's
    session: it has no tools on either executor path, so it tried, failed, and
    the attempt was prose by the time anyone saw it.

    Fails before the fix, where COMMIT is told looking is useful.
    """
    body = _rendered("COMMIT")

    assert "Reading git" not in body
    assert "no tools in this step" in body
    # and it is told what it *does* have, or the prohibition is all it gets
    assert "item statement" in body
    assert "verify outcome" in body
    assert "the note the previous step returned" in body


def test_commit_session_control_the_working_steps_may_still_read_git():
    """The control: the fix must not silence the steps that can look.

    PREPARE and EXECUTE hold tools and run in the item's worktree, where
    reading git is exactly as useful as the original sentence said. A fix that
    removed the invitation everywhere would pass the test above and take a
    real capability away from the two steps that do the work.
    """
    for step in ("PREPARE", "EXECUTE"):
        body = _rendered(step)
        assert "Reading git" in body, step
        assert "no tools in this step" not in body, step


def test_commit_session_control_every_step_is_still_told_the_commit_is_the_harness_s():
    """The other control: the git-ownership rule is not step-specific.

    `_commit_block` exists because a delegate committed on all six items of
    `r_bf597934b31e`. Splitting one sentence out of it must not split the
    prohibition, which every step needs and which the harness checks rather
    than merely asks.
    """
    for step in ("PREPARE", "EXECUTE", "COMMIT"):
        body = _rendered(step)
        assert "The commit is the harness's, not yours" in body, step
        assert "This is checked, not merely asked." in body, step


# --- COMMIT is shown the patch it is describing ----------------------------


def _repo_with_change(tmp_path):
    """A real repository with one commit and one staged-able change."""
    import subprocess

    root = tmp_path / "r"
    root.mkdir()
    def g(*a):
        return subprocess.run(
            ["git", "-C", str(root), *a], capture_output=True, text=True, check=True
        )
    g("init", "-q")
    g("config", "user.name", "t")
    g("config", "user.email", "t@example.invalid")
    g("config", "commit.gpgsign", "false")
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    g("add", "-A")
    g("commit", "-q", "-m", "one")
    (root / "a.py").write_text("x = 2\ny = 3\n", encoding="utf-8")
    return root


def test_the_staged_patch_reaches_the_commit_payload(tmp_path):
    """The patch, not a count of it.

    `r_c393aac18630` is the case: COMMIT knew "1 file(s), +2 -1" and nothing
    about what the lines were, so a step with no tools tried to go and read
    them. Fails before the fix, where `staged_patch` does not exist.
    """
    from plimsoll import repo

    root = _repo_with_change(tmp_path)
    patch = repo.staged_patch(root)

    assert "y = 3" in patch, "the added line is not in the patch shown"
    assert "-x = 1" in patch, "the removed line is not in the patch shown"
    assert "diff --git" in patch


def test_commit_session_control_a_large_patch_is_cut_and_says_so(tmp_path):
    """The control: truncation is stated, never silent.

    A body written from a patch that stopped halfway, with nothing saying it
    stopped, is an instrument that lies. This fails if the cap is applied
    quietly, and it fails if the cap is not applied at all.
    """
    from plimsoll import repo

    root = _repo_with_change(tmp_path)
    (root / "big.py").write_text(
        "\n".join(f"line_{i} = {i}" for i in range(20_000)), encoding="utf-8"
    )

    patch = repo.staged_patch(root, limit=4_000)

    assert len(patch) < 6_000, "the cap did not bite"
    assert "diff truncated" in patch
    assert "characters not shown" in patch
    assert "do not describe what you cannot see" in patch


def test_commit_session_control_a_patch_under_the_cap_is_untouched(tmp_path):
    """The other side of the cap: an ordinary commit gains no truncation note.

    Most commits are far under the cap (the median across two real runs is
    about 2,800 tokens against a 32,000-character bound). If a note appeared on
    those, every commit body would inherit a caveat about nothing.
    """
    from plimsoll import repo

    root = _repo_with_change(tmp_path)
    patch = repo.staged_patch(root)

    assert "diff truncated" not in patch
