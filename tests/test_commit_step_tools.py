"""What the COMMIT step may do, on both executor paths (LATER.md, 2026-08-04).

``step_tools.STEP_TOOLS["COMMIT"]`` is the empty tuple and always was. It was
read by one of the two executors. `step.py` reads it and hands the model that
step's tools; `executor.DelegateExecutor` built one argv for all three steps
with the permission gate conceded and no tool restriction of any kind, so a
delegate's COMMIT session held every tool the CLI has, with ``cwd`` set to the
run root, running *after* `receipts.check_gate` had already passed. Every
observation LATER.md records came from that path.

The loud half of that hole was closed by `loop._foreign_commit`: a session that
commits is seen. This file is about the quiet half. A session that merely
**writes** was seen by nothing at all, because the receipt attests to the tree
as it stood at the gate and `repo.commit_item` stages whatever the tree holds
afterwards. Between those two instants the project's central claim, that a tick
means a verify exited 0 against this exact tree, was unguarded.

Two fixes and therefore two kinds of test:

- **Exclusion.** `step_tools.delegate_tool_argv` carries the declared set into
  the delegate's invocation (``--tools ""`` on the installed CLI, which is a
  tool *set* and not a permission rule, so ``bypassPermissions`` does not reach
  past it). Asserted against the constructed argv, never against a constant.
- **A backstop that does not depend on the executor.**
  `loop._unaccounted_writes` compares the tree the gate passed on with the tree
  about to be committed and refuses the difference the harness cannot account
  for. It asks nothing about who ran the step or whether a flag worked.

``-k "commit and tools and control"`` selects the controls; the module name
carries the first two words. The control that decides whether the backstop is
usable at all is `test_harness_writes_between_gate_and_commit_are_accounted_control`:
a check that fires on every item is worse than no check, because it gets turned
off, and the harness legitimately writes to the run root in exactly this span.
It must fail if the accounting is narrowed to less than the code really writes.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import findings, loop, step_tools, supervise
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.executor import DelegateExecutor
from plimsoll.faux_backend import FauxBackend
from plimsoll.interpret import render_stamp
from plimsoll.loop import PinnedContext, StepPayload, StepResult, assemble_payload

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200
GENERATED_AT = "2025-07-29T00:00:00Z"

A = "i_aaaaaaaaaaaa"
LEDGER = "LEDGER.md"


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
    _git(root, "config", "user.name", "step-tools-test")
    _git(root, "config", "user.email", "step-tools-test@example.invalid")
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


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    verify: str,
    assembles: tuple[str, ...] = (),
) -> None:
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
            (f"v_{iid}", iid, verify),
        )
        for document in assembles:
            conn.execute(
                "INSERT INTO item_assembly (item_id, document) VALUES (?, ?)",
                (iid, document),
            )
    # After the assembly rows: the frozen triggers refuse an insert, which is
    # the checklist being immutable and not this test being clever.
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


@dataclass
class Worker:
    """Writes into whatever tree it is handed, delegate-style.

    A delegate owns its own tool loop and the harness never sees a write until
    it is on disk (SPEC.md §16), so an executor that writes directly is the
    faithful stand-in rather than the weaker one. ``at_commit`` runs during the
    COMMIT step, which `loop._land_phase` hands the *run root*; that is not a
    contrivance but the invitation LATER.md records a delegate accepting on six
    items out of six.
    """

    bodies: dict = field(default_factory=dict)
    at_commit: dict = field(default_factory=dict)

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        if payload.step == "EXECUTE" and item_id in self.bodies:
            self.bodies[item_id](Path(worktree))
        if payload.step == "COMMIT" and item_id in self.at_commit:
            self.at_commit[item_id](Path(worktree))
        return StepResult(
            text=f"{payload.step} done",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(),
        )


def _writes(files: dict[str, str]):
    """A step body that writes these repo-relative paths into the tree it is given."""

    def edit(tree: Path) -> None:
        for rel, content in files.items():
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    return edit


def _run(conn, path, root, executor):
    return loop.run_item(
        conn, path, A, FauxBackend(script=[]), root, now=NOW, executor=executor
    )


def _sha_for(conn, path) -> str | None:
    return next(
        (
            event["data"]["sha"]
            for event in read_events(path)
            if event["type"] == "commit.made" and event["item_id"] == A
        ),
        None,
    )


def _commit_files(root: Path, sha: str) -> set[str]:
    return {
        name
        for name in _git(root, "show", "--name-only", "--format=", sha).splitlines()
        if name
    }


def _last_error(conn) -> str:
    return conn.execute(
        "SELECT error FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1", (A,)
    ).fetchone()[0]


def _item_state(conn) -> str:
    return conn.execute("SELECT state FROM item WHERE id = ?", (A,)).fetchone()[0]


# --- the quiet half: a COMMIT session that writes ---------------------------


def test_a_commit_session_write_is_not_committed_under_an_earned_tick(repo, db):
    """The defect, reconstructed. Fails on ``main``.

    The item does real work, its verify passes, and the gate grants the tick
    against that tree. Then its COMMIT session writes ``smuggled.py`` in the
    run root, which is the one tree a delegate's COMMIT step is handed and the
    one moment no receipt covers. On ``main`` `repo.commit_item` stages it with
    ``git add -A`` and the item ticks: a commit carrying a file nothing
    verified, under a receipt attesting to a tree that never held it.

    Three assertions rather than one, because the weak version of this fix
    passes the first and fails the rest. The item must not tick; the file must
    not reach any commit; and the run root must not be left holding it for the
    next item's ``git add -A`` to take, which is the corruption
    `loop._roll_back_landing` exists to prevent and which a refusal here would
    otherwise create.
    """
    conn, path = db
    _mk_item(conn, A, verify="test -f accepted.py")
    worker = Worker(
        bodies={A: _writes({"accepted.py": "a = 1\n"})},
        at_commit={A: _writes({"smuggled.py": "print('nothing verified this')\n"})},
    )

    outcome = _run(conn, path, repo, worker)

    assert outcome != "done"
    assert _item_state(conn) == "ready"
    assert _sha_for(conn, path) is None
    assert not (repo / "smuggled.py").exists()
    error = _last_error(conn)
    assert "stale" in error and "smuggled.py" in error


def test_the_refusal_is_retryable_and_the_item_lands_when_the_session_behaves(repo, db):
    """A retry re-earns the tick, which is what makes ``stale`` the right word.

    The refusal above rides the §3 breaker as an ordinary recorded failure, not
    a halt, and this is the difference that claim rests on: the same item, with
    the COMMIT session no longer writing, lands on its next attempt. A verdict
    a retry cannot clear would have to be `record_gate_halt` instead, and
    saying so is cheaper than discovering it on an unattended run.
    """
    conn, path = db
    _mk_item(conn, A, verify="test -f accepted.py")
    worker = Worker(
        bodies={A: _writes({"accepted.py": "a = 1\n"})},
        at_commit={A: _writes({"smuggled.py": "x\n"})},
    )
    assert _run(conn, path, repo, worker) != "done"

    worker.at_commit.clear()
    assert _run(conn, path, repo, worker) == "done"
    sha = _sha_for(conn, path)
    assert sha is not None
    assert "smuggled.py" not in _commit_files(repo, sha)


# --- the control that decides whether the backstop is usable ----------------


def test_harness_writes_between_gate_and_commit_are_accounted_control(repo, db):
    """The harness's own writes in this span must not trip the backstop.

    The tree genuinely moves between `receipts.check_gate` and
    `repo.commit_item`, on every item, because `loop._land_phase` writes there
    itself and does so deliberately and after the staged footprint is captured.
    A comparison that does not account for that fires on every item, and this
    project's recorded failure mode for instruments is that an operator learns
    to skip the ones that always fire.

    Every writer the span has is exercised here at once, so the control fails
    if the accounting is narrowed to any subset of them:

    - ``DEVLOG.md``, re-rendered from the ``devlog`` table by
      `audit.record_devlog` (every item, unconditionally);
    - ``LEDGER.md``, an assembled document rendered from this item's fragment
      by `assembly.assemble_for_item` (PARALLEL-BUILD.md stage 4);
    - ``FINDINGS.md``, re-rendered from the ``finding`` table by
      `findings.record_finding`. That call is the *harness's* recorder, not the
      agent's writing: ``plimsoll finding`` reaches it from the CLI, and during
      a gated landing so does a sibling still working in a detached worktree.
      It is made at the COMMIT step here only because that is when the span is
      open.

    The item must land, and the three files must be in its commit, since a
    backstop that let the item tick while quietly dropping the harness's own
    renders out of the commit would pass a weaker version of this test.
    """
    conn, path = db
    _mk_item(conn, A, verify="test -f accepted.py", assembles=(LEDGER,))

    def harness_records_a_finding(tree: Path) -> None:
        findings.record_finding(
            conn,
            path,
            RUN_ID,
            status="established",
            claim="the run root is written to while an item lands",
            evidence="this test",
            obtained_by="reading loop._land_phase",
            root=tree,
            generated_at=GENERATED_AT,
            recorded_at=NOW,
        )

    worker = Worker(
        bodies={
            A: _writes(
                {
                    "accepted.py": "a = 1\n",
                    f"parts/{A}/{LEDGER}": "- this item's line\n",
                }
            )
        },
        at_commit={A: harness_records_a_finding},
    )

    outcome = _run(conn, path, repo, worker)

    assert outcome == "done", f"backstop refused a clean landing: {_last_error(conn)}"
    sha = _sha_for(conn, path)
    assert sha is not None
    committed = _commit_files(repo, sha)
    assert {"DEVLOG.md", LEDGER, "FINDINGS.md"} <= committed


def test_a_rendered_document_rewritten_by_the_session_is_refused_control(repo, db):
    """A conceded path is not an unguarded one where a render still runs.

    The tree comparison concedes every path the harness renders, so it does not
    catch a COMMIT session that overwrites one. For a document the landing
    re-renders, something else does, and it is worth pinning which: D7's stamp
    discipline. The session's text carries no provenance stamp, so
    `assembly.write_document` refuses to overwrite it (`interpret.RefusingHumanOverwrite`)
    and the item does not land. Two mechanisms happen to cover this path and
    the test says which one fired, so that a later change to either is not
    mistaken for the other still holding.
    """
    conn, path = db
    _mk_item(conn, A, verify="test -f accepted.py", assembles=(LEDGER,))
    worker = Worker(
        bodies={
            A: _writes(
                {
                    "accepted.py": "a = 1\n",
                    f"parts/{A}/{LEDGER}": "- the fragment is the record\n",
                }
            )
        },
        at_commit={A: _writes({LEDGER: "vandalised\n"})},
    )

    assert _run(conn, path, repo, worker) != "done"
    assert _sha_for(conn, path) is None
    error = _last_error(conn)
    assert "assembled document" in error and "stamp" in error


def test_an_unstamped_rewrite_of_a_harness_document_is_refused_control(repo, db):
    """A harness *path* is not conceded; a harness path with its stamp is.

    ``FINDINGS.md`` is one of `isolation.HARNESS_DOCUMENTS` and, unlike the
    DEVLOG and the assembled documents, nothing in the landing re-renders it.
    A membership test would therefore have conceded it outright, and the cost
    would not have been the lost text: an unstamped file reads as
    human-authored, so `findings.write_findings` refuses it from then on
    (D7), and the rendering of the record is stuck for the rest of the run
    while the ``finding`` table quietly carries on being right.

    So the concession asks for the stamp `survey.parse_stamp` reads, which
    every harness render leaves and this session does not. The item is refused
    and the finding's rendering survives, which is the assertion that says the
    accounting is doing something a filename list would not.
    """
    conn, path = db
    _mk_item(conn, A, verify="test -f accepted.py")
    findings.record_finding(
        conn,
        path,
        RUN_ID,
        status="established",
        claim="the record is the table",
        evidence="this test",
        obtained_by="reading findings.py",
        root=repo,
        generated_at=GENERATED_AT,
        recorded_at=NOW,
    )
    worker = Worker(
        bodies={A: _writes({"accepted.py": "a = 1\n"})},
        at_commit={A: _writes({"FINDINGS.md": "vandalised\n"})},
    )

    assert _run(conn, path, repo, worker) != "done"
    assert _sha_for(conn, path) is None
    error = _last_error(conn)
    assert "stale" in error and "FINDINGS.md" in error
    assert "the record is the table" in (repo / "FINDINGS.md").read_text(
        encoding="utf-8"
    )


def test_a_stamped_rewrite_is_the_named_limit_control(repo, db):
    """What the backstop does *not* close, asserted rather than left implied.

    The concession is "a path the harness renders, carrying the stamp a render
    leaves". A COMMIT session that keeps the stamp and rewrites the body under
    it is inside that concession, and the item lands with the session's text in
    the commit. Nothing here catches it, and saying so is the point of the
    test: the residual is a forged stamp, which is a different and much louder
    kind of failure than an unguarded tree, and it is the same residual every
    other §2 stamp in this project already rests on.
    """
    conn, path = db
    _mk_item(conn, A, verify="test -f accepted.py")
    forged = render_stamp(RUN_ID, GENERATED_AT) + "\nnot what any table says\n"
    worker = Worker(
        bodies={A: _writes({"accepted.py": "a = 1\n"})},
        at_commit={A: _writes({"FINDINGS.md": forged})},
    )

    assert _run(conn, path, repo, worker) == "done"
    sha = _sha_for(conn, path)
    assert sha is not None and "FINDINGS.md" in _commit_files(repo, sha)
    assert "not what any table says" in (repo / "FINDINGS.md").read_text(
        encoding="utf-8"
    )


# --- exclusion: the declared set reaches the delegate's argv -----------------


def _capture_argv(monkeypatch) -> list[list[str]]:
    """Record every argv `DelegateExecutor` builds; run no CLI at all.

    Patched at `supervise.run_supervised` since 2026-12-06, when the delegate
    step's fork moved there so its stream can be read while it runs
    (`plimsoll/supervise.py`); it was `footprint.run_watched` from schema v28.
    Still the last point before a process would exist, and what the argv
    carries is what this asserts.

    `NO_CLI` is the second guard. When the fork moved, the old patch point
    stopped intercepting it and this test ran the installed CLI for real, on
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


NO_CLI = "plimsoll-test-no-such-claude"


def _payload(step: str):
    return assemble_payload(
        step,
        PinnedContext(
            goal="build the thing",
            item_id=A,
            statement="do it",
            state="running",
            verify_commands=("test -f accepted.py",),
            blocked=(),
        ),
        carry="note",
    )


def _pairs(argv: list[str]) -> list[tuple[str, str]]:
    return list(zip(argv, argv[1:], strict=False))


def test_declared_commit_tools_reach_the_delegate_invocation_control(
    tmp_path, monkeypatch
):
    """The table is read by the delegate, and read rather than copied.

    Three claims, and the third is the one that keeps the first two honest:

    - COMMIT's declared empty set arrives as a restriction on the constructed
      argv (``--tools ""``, which the installed CLI documents as "disable all
      tools" and which is a tool set rather than a permission rule, so the
      ``bypassPermissions`` in the same argv does not reach past it);
    - the steps that do declare tools are not restricted, because §16 concedes
      per-step granularity to the delegate and the two vocabularies do not
      translate;
    - editing ``STEP_TOOLS`` moves the invocation. Asserted by giving COMMIT a
      tool and watching the restriction go, which is exactly what a delegate
      holding its own copy of the table would fail to do.
    """
    seen = _capture_argv(monkeypatch)
    executor = DelegateExecutor(claude_bin=NO_CLI)

    executor.run_step(A, tmp_path, _payload("PREPARE"))
    executor.run_step(A, tmp_path, _payload("EXECUTE"))
    executor.run_step(A, tmp_path, _payload("COMMIT"))

    prepare, execute, commit = seen
    assert ("--tools", "") in _pairs(commit)
    assert "--tools" not in prepare and "--tools" not in execute
    # Still conceded for the steps that need it, so this is a narrowing of one
    # step and not a rewrite of the delegate's envelope.
    assert ("--permission-mode", "bypassPermissions") in _pairs(commit)

    seen.clear()
    monkeypatch.setitem(
        step_tools.STEP_TOOLS, "COMMIT", (step_tools.READ_FILE_TOOL,)
    )
    executor.run_step(A, tmp_path, _payload("COMMIT"))
    (relaxed,) = seen
    assert "--tools" not in relaxed
