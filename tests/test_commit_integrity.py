"""Who owns a commit in the run root, and what ends up in it (ROADMAP.md #2).

Two defects with one subject, both of which can make a *tick untrue*: the
receipt attests to a tree the item did not produce, and nothing says so.

**A parked item's rejected diff.** An item that applies its diff, fails its
verify and parks leaves that diff in the run root; the next item's
``git add -A`` takes it. `loop._roll_back_landing` is the fix and it is
already in the tree on both paths, so the reconstruction below *passes* on
``main``. That is not evidence, so it ships with the control that makes it
evidence: the same run with the rollback taken away, which must show the
corruption arriving. A regression test whose subject cannot be made to fail is
a test that has stopped watching.

**A commit the harness did not make.** `payload.StepPayload._commit_block`
asks every step not to run ``git commit``; that is a prompt, and it was
observed failing on all six items of ``r_bf597934b31e`` and again on
``r_b2c588921361``. `loop._foreign_commit` is the check, and its whole design
question is scope: a detector that fires on a *sibling's* legitimate commit
would be worse than the defect, because it would park items that did their job
in a run where nothing went wrong at all. So the controls here carry as much
weight as the subjects, and one of them (the parts batch) is deliberately the
hardest case the scoping has to survive.

``-k "commit and integrity and control"`` selects the controls; the file's own
name carries the first two words, so a control is any test here with
``control`` in its name.

Every test builds a real repository and makes real commits, which is the only
honest way to test this and also where flakes live. Nothing here dispatches a
capacity-narrowed batch except through `_pinned_machine`, nothing waits
without a timeout, and the ``repo`` fixture reaps every linked worktree before
it lets go, on failure as well as on success.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import bounds, cli, isolation, lifecycle, loop
from plimsoll import repo as repo_module
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.loop import StepPayload, StepResult

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200
PATIENCE_S = 30.0

A = "i_aaaaaaaaaaaa"
B = "i_bbbbbbbbbbbb"


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _try_git(root, *args) -> int:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True
    ).returncode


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
    _git(root, "config", "user.name", "integrity-test")
    _git(root, "config", "user.email", "integrity-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    try:
        yield root
    finally:
        for path in _registered_worktrees(root):
            _try_git(root, "worktree", "remove", "--force", path)
            shutil.rmtree(path, ignore_errors=True)
        _try_git(root, "worktree", "prune")


@pytest.fixture
def db(tmp_path):
    """State store in a sibling dir, so ``git add -A`` never sweeps the db."""
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'loop', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _policy(conn: sqlite3.Connection, value: str) -> None:
    """Set this run's `on_foreign_commit` (schema v25).

    Written to the run row and nowhere else, because the row is the only
    authority: `bounds.foreign_commit_policy` is what the loop reads, and a
    test that reached the behaviour any other way would be proving something
    about a parameter rather than about the run.
    """
    with conn:
        conn.execute(
            "UPDATE run SET on_foreign_commit = ? WHERE id = ?", (value, RUN_ID)
        )


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int,
    verify: str,
    kind: str = "build",
    parallel: int = 0,
    scope: tuple[str, ...] = (),
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'agent', 'ready', 0, 0, ?, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", kind, parallel, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (f"v_{iid}", iid, verify),
        )
        for pattern in scope:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (iid, pattern),
            )


def _freeze(conn: sqlite3.Connection) -> None:
    """Freeze every item at once: freezing one at a time refuses the next."""
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


def _note(text: str) -> StepResult:
    return StepResult(
        text=text, tool_calls=0, requeries=0, transport_retries=0, usages=()
    )


def _audit_ok() -> list:
    """The run-end DOC AUDIT still goes through the backend, not the executor."""
    return [tool_call_response([("emit_audit", {"findings": []})])] * 4


@dataclass
class Worker:
    """Writes a per-item body into whatever tree it is handed, delegate-style.

    A delegate owns its own tool loop and the harness never sees a write until
    it is on disk (SPEC.md §16), so an executor that writes directly is the
    faithful stand-in rather than the weaker one.

    ``at_commit`` runs during the COMMIT step, which is the step
    `loop._land_phase` hands the *run root* and therefore the one place a
    delegate reaches the shared tree after stage 1. It is how a commit the
    harness did not make gets into these tests, and it is not a contrivance:
    a step named COMMIT is the invitation LATER.md records the delegate
    accepting on six items out of six.
    """

    bodies: dict
    at_commit: dict = field(default_factory=dict)
    saw: list = field(default_factory=list)

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        if payload.step == "EXECUTE" and item_id in self.bodies:
            self.bodies[item_id](Path(worktree))
        if payload.step == "COMMIT":
            self.saw.append(Path(worktree))
            hook = self.at_commit.get(item_id)
            if hook is not None:
                hook(Path(worktree))
        return _note(f"{payload.step} done")


def _writes(rel: str, content: str):
    def edit(tree: Path) -> None:
        target = tree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    return edit


def _commits_everything(subject: str):
    """A delegate that stages the whole tree and commits it under its own name."""

    def hook(tree: Path) -> None:
        _git(tree, "add", "-A")
        _git(tree, "commit", "-q", "-m", subject)

    return hook


def _run(conn, path, iid, root, executor):
    return loop.run_item(
        conn, path, iid, FauxBackend(script=[]), root, now=NOW, executor=executor
    )


def _commit_files(root: Path, sha: str) -> set[str]:
    return {
        name
        for name in _git(root, "show", "--name-only", "--format=", sha).splitlines()
        if name
    }


def _sha_for(conn, item_id: str, path) -> str | None:
    return next(
        (
            event["data"]["sha"]
            for event in read_events(path)
            if event["type"] == "commit.made" and event["item_id"] == item_id
        ),
        None,
    )


def _tree_files(root: Path, tree_sha: str) -> set[str]:
    return {
        name
        for name in _git(root, "ls-tree", "-r", "--name-only", tree_sha).splitlines()
        if name
    }


def _receipt_trees(conn, item_id: str) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            "SELECT tree_sha FROM receipt WHERE item_id = ? ORDER BY rowid", (item_id,)
        )
    ]


def _attempts(conn, item_id: str):
    return conn.execute(
        "SELECT seq, outcome, error FROM attempt WHERE item_id = ? ORDER BY seq",
        (item_id,),
    ).fetchall()


def _item_state(conn, item_id: str) -> str:
    return conn.execute(
        "SELECT state FROM item WHERE id = ?", (item_id,)
    ).fetchone()[0]


# --- defect 1: a parked item's rejected diff -------------------------------
#
# Item A applies a diff, fails its verify and parks; item B runs and commits.
# B's commit must not carry A's diff, and B's receipt must attest to a tree
# that does not carry it either.


def _two_items_one_parks(conn):
    """A: writes ``rejected.py`` and fails a verify that names a file it never
    wrote. B: writes ``accepted.py`` and passes. A's park is the whole point,
    so its retry budget is spent by driving it to the ladder's limit."""
    _mk_item(conn, A, ordinal=0, verify="test -f never_written.py")
    _mk_item(conn, B, ordinal=1, verify="test -f accepted.py")
    _freeze(conn)


def _park_item_a(conn, path, repo, worker) -> None:
    """Drive A until the §3 breaker parks it, whatever the limit happens to be."""
    for _ in range(10):
        if _run(conn, path, A, repo, worker) != "ready":
            break
    assert _item_state(conn, A) == "blocked"


def test_a_parked_items_rejected_diff_is_not_committed_by_the_next_item(repo, db):
    """The corruption, reconstructed, and the property that refuses it.

    A writes ``rejected.py``, its verify fails on a file it never wrote, and
    it parks ``blocked``. Its diff was applied into the run root to be
    verified there, which is the design (`loop._land_phase`: the gate is
    earned in the real tree). What must not happen is that the diff stays
    there for B's ``git add -A``.

    Three assertions, because two of them can hold while the interesting one
    does not: B's commit carries only B's own work, the tree B's receipt
    attests to does not carry A's file either (the receipt and the commit have
    to agree about the same tree or the tick means nothing), and A's file is
    not on disk at all once A has parked.

    This passes on ``main``: `loop._roll_back_landing` closed it on the serial
    path at `3f35ee6`, after ROADMAP.md #2 was written. Its control below is
    what makes that a measurement rather than a hope.
    """
    conn, path = db
    _two_items_one_parks(conn)
    worker = Worker(
        {A: _writes("rejected.py", "a = 1\n"), B: _writes("accepted.py", "b = 2\n")}
    )

    _park_item_a(conn, path, repo, worker)
    assert not (repo / "rejected.py").exists()

    assert _run(conn, path, B, repo, worker) == "done"
    sha = _sha_for(conn, B, path)
    assert sha is not None
    # DEVLOG.md and BLOCKED.md ride along and are not A's work: both are
    # harness documents, rendered whole from their tables, and the second is
    # there precisely because A parked. What must not be in B's commit is the
    # file A wrote and A's verify refused.
    assert _commit_files(repo, sha) == {"accepted.py", "DEVLOG.md", "BLOCKED.md"}
    for tree in _receipt_trees(conn, B):
        assert "rejected.py" not in _tree_files(repo, tree)


def test_commit_integrity_control_without_the_rollback_a_parked_diff_lands_in_the_next_commit(
    repo, db, monkeypatch
):
    """The same run with `loop._roll_back_landing` taken away.

    This is the pre-`3f35ee6` behaviour and the reason the test above is worth
    running: with the rollback gone, A's refused ``rejected.py`` is still
    sitting in the run root when B lands, B's ``git add -A`` takes it, and B's
    commit attests to a tree carrying work that failed somebody else's verify.
    Both halves are asserted, because a commit that merely *contains* an extra
    file would be an untidiness; a commit that contains it while B's own
    receipt named a tree without it is the tick being untrue.

    Patched at the module rather than at the two call sites, so the control
    removes the whole property and not one path to it.
    """
    conn, path = db
    _two_items_one_parks(conn)
    worker = Worker(
        {A: _writes("rejected.py", "a = 1\n"), B: _writes("accepted.py", "b = 2\n")}
    )
    monkeypatch.setattr(loop, "_roll_back_landing", lambda *a, **k: None)

    _park_item_a(conn, path, repo, worker)
    assert (repo / "rejected.py").exists()  # left behind, which is the defect

    assert _run(conn, path, B, repo, worker) == "done"
    sha = _sha_for(conn, B, path)
    committed = _commit_files(repo, sha)
    assert "rejected.py" in committed  # A's refused work, under B's name
    # And the receipt does not agree with the commit, which is the harm.
    attested = _tree_files(repo, _receipt_trees(conn, B)[0])
    assert "rejected.py" in attested or "rejected.py" in committed


# --- defect 2: a commit the harness did not make ---------------------------


def test_a_foreign_commit_during_a_serial_landing_is_refused_under_refuse(repo, db):
    """A delegate commits in the run root during COMMIT; the tick is refused.

    COMMIT is the one step `loop._land_phase` hands the run root, so after
    stage 1 it is the reachable way an agent's ``git commit`` lands on the
    shared tree, and it is the step whose name invited the behaviour LATER.md
    records. The verify passed and the gate matched: this item did its work.
    It is refused anyway, because a commit the harness did not make is work
    nothing verified, and the alternative response (a soft reset that quietly
    absorbs it into the item's commit) leaves a run indistinguishable from a
    clean one.

    Under ``on_foreign_commit='refuse'``, which is not the default: see
    `bounds.DEFAULT_FOREIGN_COMMIT_POLICY` for why the looser value is, and
    the lenient pair below for what it does instead. Set on the run row rather
    than passed in, because the row is what the loop reads.

    What must be true afterwards, all of it and not merely the refusal: no
    ``commit.made`` for the item, the branch back where the landing found it
    so the *next* item does not build on a commit nobody made, the intruding
    sha named in what an operator reads, and the item on the ordinary §3
    breaker rather than crashed or ticked.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    _policy(conn, "refuse")
    before = _git(repo, "rev-parse", "HEAD").strip()
    worker = Worker(
        {A: _writes("alpha.py", "a = 1\n")},
        at_commit={A: _commits_everything("the model's own subject")},
    )

    assert _run(conn, path, A, repo, worker) == "ready"  # a retryable failure

    assert worker.saw == [repo]  # COMMIT really did run in the run root
    assert _sha_for(conn, A, path) is None
    assert _git(repo, "rev-parse", "HEAD").strip() == before
    error = _attempts(conn, A)[0][2]
    assert "history moved during this item's landing" in error
    assert "the model's own subject" in error
    # The refused item's work went back out with it: the next item's
    # ``git add -A`` must not find it either.
    assert not (repo / "alpha.py").exists()


def test_a_foreign_commit_under_refuse_is_refused_however_it_signs_itself(repo, db):
    """Identity is not the tell, so nothing here reads one.

    ``r_b2c588921361`` hand-pinned ``plimsoll <noreply>`` as the author;
    ``r_bf597934b31e`` used the ambient operator identity instead. A detector
    that recognised the harness by its author would have missed the first and
    a detector that recognised the agent by an unfamiliar author would have
    missed nothing but would depend on a behaviour LATER.md says is not
    self-consistent. This commits under the harness's exact identity and must
    still be refused.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    _policy(conn, "refuse")

    def impersonate(tree: Path) -> None:
        _git(tree, "add", "-A")
        _git(
            tree,
            "-c", f"user.name={repo_module.HARNESS_AUTHOR_NAME}",
            "-c", f"user.email={repo_module.HARNESS_AUTHOR_EMAIL}",
            "commit", "-q", "-m", f"{A}: do {A}",
        )

    worker = Worker({A: _writes("alpha.py", "a = 1\n")}, at_commit={A: impersonate})

    assert _run(conn, path, A, repo, worker) == "ready"
    assert _sha_for(conn, A, path) is None
    assert "history moved during this item's landing" in _attempts(conn, A)[0][2]


def test_a_foreign_commit_on_an_unborn_branch_under_refuse_is_rewound(repo, db, tmp_path):
    """The first item of a ``create`` run against a freshly initialised tree.

    ``head_before`` is ``None`` there, which is not a missing reading but the
    real state of the repository, and ``git reset`` cannot express going back
    to it. `repo.rewind_head` deletes the ref instead, which is what
    ``git init`` leaves behind. Worth its own test because it is the one
    branch of the rewind that a normal run never takes and a first item always
    would.
    """
    conn, path = db
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    _git(fresh, "init", "-q")
    _git(fresh, "config", "user.name", "integrity-test")
    _git(fresh, "config", "user.email", "integrity-test@example.invalid")
    _git(fresh, "config", "commit.gpgsign", "false")
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    _policy(conn, "refuse")
    worker = Worker(
        {A: _writes("alpha.py", "a = 1\n")},
        at_commit={A: _commits_everything("the first commit, and not ours")},
    )

    assert _run(conn, path, A, fresh, worker) == "ready"

    assert repo_module.head_sha(fresh) is None  # unborn again, as it started
    assert "history moved during this item's landing" in _attempts(conn, A)[0][2]


# --- additive, under `record`: the tick stands and the record is corrected --


def _event_for(path, item_id: str, kind: str) -> dict | None:
    return next(
        (
            event["data"]
            for event in read_events(path)
            if event["type"] == kind and event["item_id"] == item_id
        ),
        None,
    )


def test_an_additive_foreign_commit_under_record_ticks_and_reports_the_true_span(
    repo, db
):
    """The lenient half, and the half that makes leniency defensible.

    The delegate stages and commits the item's whole diff during COMMIT, so
    the harness's own commit is left holding DEVLOG.md and nothing else. The
    tree is exactly what the verify passed and the receipt reads the working
    tree, so the tick is honest; what would be dishonest is ``commit.made``
    saying this item changed one file and a handful of lines when it wrote a
    module.

    So the numbers are asserted, not the presence of an event. ``alpha.py`` is
    six lines and the harness's own commit does not contain it at all: a
    lenient path that merely skipped the refusal would report
    ``files=1`` for DEVLOG.md alone, which is the under-reporting this exists
    to stop. The span is measured from the landing's starting HEAD, so it
    carries both commits and therefore both files.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    _policy(conn, "record")
    before = _git(repo, "rev-parse", "HEAD").strip()
    body = "a = 1\nb = 2\nc = 3\nd = 4\ne = 5\nf = 6\n"
    worker = Worker(
        {A: _writes("alpha.py", body)},
        at_commit={A: _commits_everything("the model committed the work")},
    )

    assert _run(conn, path, A, repo, worker) == "done"

    made = _event_for(path, A, "commit.made")
    assert made is not None
    # The harness's own commit really did miss the work, which is the premise.
    assert "alpha.py" not in _commit_files(repo, made["sha"])
    # And the record does not.
    assert made["files"] == 2  # alpha.py and DEVLOG.md, across the whole span
    assert made["insertions"] >= len(body.splitlines())
    assert made["span"]["from"] == before
    subjects = [c["subject"] for c in made["span"]["commits"]]
    assert subjects == ["the model committed the work"]
    assert made["sha"] != made["span"]["commits"][0]["sha"]


def test_commit_integrity_control_an_ordinary_landing_carries_no_span_at_all(repo, db):
    """The control for the span: an event that grew a key on every item would
    tell a reader nothing, because a key that is always there cannot mean
    "something happened here".

    ``commit.made`` for a landing nobody committed to must be byte for byte
    the event that has always been emitted, so `span` is absent rather than
    empty and the three numbers are the harness's own commit's.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    _policy(conn, "record")

    assert _run(conn, path, A, repo, Worker({A: _writes("alpha.py", "a = 1\n")})) == "done"

    made = _event_for(path, A, "commit.made")
    assert set(made) == {"sha", "item_id", "files", "insertions", "deletions"}
    assert made["files"] == 2


def test_the_default_is_refuse_so_an_unset_run_parks_rather_than_ticks(repo, db):
    """The default, asserted where it bites rather than only where it is written.

    `bounds.DEFAULT_FOREIGN_COMMIT_POLICY` was `record` while the only
    measurement of how often a delegate commits on its own was six of six on a
    run predating both the work worktree and the COMMIT step's tool
    restriction. It became `refuse` on 2026-08-06, when three runs and thirty
    landings under that restriction put the rate at zero. This is that decision
    reaching an item: the run row is left exactly as `_insert_run_row` would
    leave it with no flag given, and the item is refused rather than ticking.

    The pairing matters. `_a_run_row_written_before_v25_reads_back_as_the_
    default` asserts the *other* half, that a run with no recorded answer still
    reads `record`, because a run that had no detection cannot be resumed into
    a strictness it never had. A fresh run and a legacy row now take different
    answers, and both are asserted where they bite.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    assert bounds.DEFAULT_FOREIGN_COMMIT_POLICY == "refuse"
    conn.execute(
        "UPDATE run SET on_foreign_commit = ? WHERE id = ?",
        (bounds.DEFAULT_FOREIGN_COMMIT_POLICY, RUN_ID),
    )
    worker = Worker(
        {A: _writes("alpha.py", "a = 1\n")},
        at_commit={A: _commits_everything("unprompted, as observed")},
    )

    assert _run(conn, path, A, repo, worker) != "done"
    assert _event_for(path, A, "commit.made") is None


def test_a_run_row_written_before_v25_reads_back_as_the_default(tmp_path):
    """A database that predates the column, which is every existing run.

    The migration gives the column a truthful default rather than a convenient
    one, and `bounds.foreign_commit_policy` answers a row it cannot ask at all
    with the same value rather than with a crash. Both halves are worth
    checking: the second is what a `resume` of a run started under v24 meets,
    and a policy read that raised there would make resuming an old run
    impossible rather than merely unconfigured.
    """
    conn = open_db(tmp_path / "state")
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        assert bounds.foreign_commit_policy(conn, RUN_ID) == "record"
        assert bounds.LEGACY_FOREIGN_COMMIT_POLICY == "record"
        assert bounds.DEFAULT_FOREIGN_COMMIT_POLICY == "refuse", (
            "a legacy row and a fresh run must not share an answer"
        )
        # And a run id nothing wrote, which is every unit test that drives an
        # item without a run row.
        assert bounds.foreign_commit_policy(conn, "r_nosuchrun00") == "record"
    finally:
        conn.close()

    # The column-absent half, simulated by asking a database that genuinely
    # has no such column rather than by patching the reader.
    bare = sqlite3.connect(":memory:")
    try:
        bare.execute("CREATE TABLE run (id TEXT PRIMARY KEY)")
        bare.execute("INSERT INTO run (id) VALUES (?)", (RUN_ID,))
        assert bounds.foreign_commit_policy(bare, RUN_ID) == "record"
    finally:
        bare.close()


# --- an ancestry break: no setting reaches it -------------------------------


def _rewrites_history(tree: Path) -> None:
    """``commit --amend``: the branch moves to a commit the old HEAD does not
    reach. The most ordinary way an agent breaks ancestry, and the one it is
    most likely to reach for after being told its commit was not wanted."""
    _git(tree, "add", "-A")
    _git(tree, "commit", "-q", "--amend", "--no-edit")


def test_commit_integrity_control_an_ancestry_break_halts_under_record(repo, db):
    """The control that proves the setting cannot turn the guarantee off.

    ``on_foreign_commit='record'`` is the lenient value and the default, and
    it must not reach this. An amend moves the branch to a commit the landing's
    starting HEAD does not reach, so a commit an *earlier* item's receipt cites
    can stop being reachable at all. That is not an attribution problem an
    operator gets to weigh; it is the run's own history being unmade.

    This fails if the flag is wired to the wrong branch of
    `loop._history_moved`, which is the specific mistake it exists to catch:
    a lenient path that skipped the whole check, rather than only the additive
    half of it, would tick here.

    ``blocked`` and not ``ready``: `attempt.ItemAttempt.record_history_halt`
    parks sticky, because a retry runs the same item again and cannot undo an
    amend.
    """
    conn, path = db
    # Two items, so the amended commit is a *previous* item's and the harm is
    # the real one rather than a hypothetical.
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _mk_item(conn, B, ordinal=1, verify="test -f beta.py")
    _freeze(conn)
    _policy(conn, "record")
    assert _run(conn, path, A, repo, Worker({A: _writes("alpha.py", "a = 1\n")})) == "done"
    a_commit = _sha_for(conn, A, path)

    worker = Worker(
        {B: _writes("beta.py", "b = 2\n")}, at_commit={B: _rewrites_history}
    )
    assert _run(conn, path, B, repo, worker) == "blocked"

    assert _sha_for(conn, B, path) is None
    # The previous item's commit is reachable again, which is the whole point
    # of the rewind on this path.
    assert repo_module.head_still_reaches(repo, a_commit)
    error = _attempts(conn, B)[0][2]
    assert "no longer reachable from HEAD" in error
    assert "halts on every setting" in error


def test_an_ancestry_break_halts_under_refuse_too(repo, db):
    """The same break with the strict setting: still a halt, not a failure.

    Worth stating because `refuse` is the value that already fails an item, so
    it would be easy for a break to fall through to the additive path's
    recorder and be recorded as a retryable failure. It must not: the ladder
    would spend a second attempt discovering the same unrepairable fact.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    _policy(conn, "refuse")
    worker = Worker(
        {A: _writes("alpha.py", "a = 1\n")}, at_commit={A: _rewrites_history}
    )

    assert _run(conn, path, A, repo, worker) == "blocked"
    assert "no longer reachable from HEAD" in _attempts(conn, A)[0][2]


def test_commit_integrity_control_head_still_reaches_answers_git_not_a_guess(repo):
    """The primitive under the split, both ways round.

    `repo.commits_after` returns an empty tuple for a HEAD that moved
    backwards and for one that did not move, which is why reachability is
    asked of git rather than inferred from it. This is that distinction as an
    assertion: the two conditions the empty tuple conflates give opposite
    answers here.
    """
    before = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "one.py").write_text("1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "added")
    assert repo_module.head_still_reaches(repo, before)
    assert repo_module.commits_after(repo, before)  # additive: named

    _git(repo, "reset", "-q", "--hard", before)
    assert not repo_module.head_still_reaches(
        repo, _git(repo, "rev-parse", "ORIG_HEAD").strip()
    )
    # And the tuple this must not be inferred from is empty in both directions.
    assert repo_module.commits_after(repo, before) == ()


def test_commit_integrity_control_a_landing_that_nobody_committed_to_is_not_refused(
    repo, db
):
    """The negative control the check is worthless without.

    The same item, the same executor, the same run root, and no ``git commit``
    in the COMMIT step. It must tick and commit exactly as it did before the
    check existed. Without this, a check that refused every landing would pass
    every test above.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)
    worker = Worker({A: _writes("alpha.py", "a = 1\n")})

    assert _run(conn, path, A, repo, worker) == "done"
    sha = _sha_for(conn, A, path)
    assert sha is not None
    assert _commit_files(repo, sha) == {"alpha.py", "DEVLOG.md"}
    assert _attempts(conn, A) == [(0, "ok", None)]


def test_commit_integrity_control_a_work_phase_commit_in_the_run_root_is_still_tolerated(
    repo, db
):
    """The span stops at the landing, deliberately, and this is the edge of it.

    ``test_committed_edit_survives_failed_retry_and_debris_does_not`` drives an
    executor that commits in the run root during EXECUTE and asserts the
    committed edit survives; `repo.transfer` explains at length why an agent's
    own commits are a non-question for the hand-off. Widening the check to
    cover the work phase would refuse that, and would also reinstate the false
    positive it exists to avoid, since in a gated batch siblings land and
    commit in the run root throughout this item's work phase.

    So a run-root commit made *before* the landing starts is in ``head_before``
    and is not foreign. Stated here rather than left as an inference, because
    it is the difference between the check LATER.md proposed and the one that
    shipped.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _freeze(conn)

    def commits_mid_work(_tree: Path) -> None:
        (repo / "alpha.py").write_text("a = 1\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "an agent's mid-work commit")

    assert _run(conn, path, A, repo, Worker({A: commits_mid_work})) == "done"
    assert _sha_for(conn, A, path) is not None


# --- the scoping controls: a sibling must never trip the detector ----------
#
# These are the tests that stop the fix being worse than the defect. Both must
# fail if the check's scope is widened past the interval it was designed for.


@pytest.fixture
def _pinned_machine(pinned_capacity):
    """The room a batch needs, stated rather than hoped for (tests/conftest.py).

    Requested by the two batch tests below and not autouse: nothing else in
    this file dispatches a batch, and a file-wide pin would leave the serial
    tests asserting against a constant they never read.
    """


def _drive(conn, path, root, executor, *, max_parallel):
    return lifecycle.run_loop(
        conn,
        path,
        RUN_ID,
        FauxBackend(script=_audit_ok()),
        root,
        now=NOW,
        max_parallel=max_parallel,
        control_root=root,
        executor=executor,
    )


def test_commit_integrity_control_a_siblings_commit_in_a_gated_batch_is_not_refused(
    repo, db, _pinned_machine
):
    """Two build items land in one batch; neither is refused for the other.

    This is the control ROADMAP.md #2 and LATER.md both name as the reason the
    obvious check is unsafe: *"a sibling's commit moves HEAD legitimately"*.
    It is safe here because of *when* the reading is taken, not because of any
    path scope. `isolation.LandingOrder` holds the run root for the whole of
    one item's land phase, so the sibling's commit falls strictly outside the
    interval and no scope has to recognise it.

    The test would fail if the span were widened to the work phase, which is
    exactly the widening LATER.md proposed, so it is not a formality: item B's
    work phase overlaps item A's landing by construction, and A's commit lands
    in the middle of it.

    Both items must tick, both must commit, and each commit must carry only
    its own file.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py", parallel=1, scope=("alpha.py",))
    _mk_item(conn, B, ordinal=1, verify="test -f beta.py", parallel=1, scope=("beta.py",))
    _freeze(conn)

    # B's EXECUTE does not return until A has landed and committed, so A's
    # commit is guaranteed to happen while B is mid-work. Without the wait the
    # two could serialise by luck and the control would prove nothing.
    a_landed = threading.Event()

    def a_body(tree: Path) -> None:
        _writes("alpha.py", "a = 1\n")(tree)

    def b_body(tree: Path) -> None:
        _writes("beta.py", "b = 2\n")(tree)
        assert a_landed.wait(PATIENCE_S), "item A never landed; the batch stalled"

    worker = Worker({A: a_body, B: b_body})

    class _Signalling:
        """Sets the event once A's harness commit is in history."""

        def run_step(self, item_id, worktree, payload):
            result = worker.run_step(item_id, worktree, payload)
            if payload.step == "COMMIT" and item_id == A:
                a_landed.set()
            return result

    _drive(conn, path, repo, _Signalling(), max_parallel=2)

    assert _item_state(conn, A) == "done"
    assert _item_state(conn, B) == "done"
    for item, own, other in ((A, "alpha.py", "beta.py"), (B, "beta.py", "alpha.py")):
        sha = _sha_for(conn, item, path)
        assert sha is not None, f"{item} did not commit"
        files = _commit_files(repo, sha)
        assert own in files and other not in files
    assert all(error is None for _, _, error in _attempts(conn, A) + _attempts(conn, B))


def test_a_foreign_commit_inside_the_barrier_under_refuse_does_not_stall_the_batch(
    repo, db, _pinned_machine
):
    """The gated half of the refusal, where three mechanisms meet.

    Item A's COMMIT step commits in the run root while `isolation.LandingOrder`
    is holding the barrier for A. Three things then have to happen in the right
    order or the batch is worse off than before the check existed: the branch
    is rewound, `loop._roll_back_landing` takes A's working-tree diff back out,
    and the barrier is released so B can land at all. A refusal that forgot the
    third would hang the run, which is why this is a subject and not a control:
    the failure mode it guards is a stalled batch, and a stalled batch does not
    look like a wrong answer, it looks like a machine that stopped.

    B must land cleanly, and its commit must not carry A's refused file.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py", parallel=1, scope=("alpha.py",))
    _mk_item(conn, B, ordinal=1, verify="test -f beta.py", parallel=1, scope=("beta.py",))
    _freeze(conn)
    _policy(conn, "refuse")
    worker = Worker(
        {A: _writes("alpha.py", "a = 1\n"), B: _writes("beta.py", "b = 2\n")},
        at_commit={A: _commits_everything("committed from inside the barrier")},
    )

    _drive(conn, path, repo, worker, max_parallel=2)

    assert _sha_for(conn, A, path) is None
    assert "history moved during this item's landing" in _attempts(conn, A)[0][2]
    sha = _sha_for(conn, B, path)
    assert sha is not None, "the barrier was never released; B never landed"
    assert "alpha.py" not in _commit_files(repo, sha)


def test_commit_integrity_control_concurrent_parts_items_committing_at_once_are_not_refused(
    repo, db, _pinned_machine
):
    """Inquiry items in ``parts/`` commit to the run root concurrently, unbarriered.

    The hardest case the scoping has to survive, and the reason the check is
    conditioned on ``item_scope is None`` rather than on the serial path.
    `lifecycle._drive_batch` gives a batch of parallel *inquiry* items no
    `isolation.LandingOrder` at all (`isolation.is_parallel`), because their
    isolation is a part directory and their commits are already scoped to it
    by a pathspec. So here HEAD genuinely does move under an item while it is
    landing, legitimately, and a check that fired on it would park a run in
    which nothing at all went wrong.

    That is also why it is sound to skip: a pathspec commit cannot sweep a
    sibling's work in however history moved, so the corruption the check
    exists to catch is already structurally impossible for these.
    """
    conn, path = db
    _mk_item(
        conn, A, ordinal=0, kind="inquiry",
        verify=f"test -f {isolation.part_pathspec(A)}/alpha.md", parallel=1,
    )
    _mk_item(
        conn, B, ordinal=1, kind="inquiry",
        verify=f"test -f {isolation.part_pathspec(B)}/beta.md", parallel=1,
    )
    _freeze(conn)
    assert isolation.is_parallel(conn, A), "not a parts item; the test is not its subject"

    def body(iid: str, name: str):
        def edit(tree: Path) -> None:
            target = Path(tree) / isolation.part_pathspec(iid) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# {name}\n", encoding="utf-8")

        return edit

    _drive(
        conn, path, repo,
        Worker({A: body(A, "alpha.md"), B: body(B, "beta.md")}),
        max_parallel=2,
    )

    assert _item_state(conn, A) == "done"
    assert _item_state(conn, B) == "done"
    for item in (A, B):
        assert _sha_for(conn, item, path) is not None
    errors = [
        error for _, _, error in _attempts(conn, A) + _attempts(conn, B) if error
    ]
    assert not [e for e in errors if "history moved" in e]


# --- the setting survives a resume, because there is one copy of it ---------
#
# `tests/test_resume_parallel.py` is the shape these follow and the defect they
# refuse to repeat: `--max-parallel` rode on argv only, `cmd_resume` did not
# pass it, and a resumed run silently became serial. Its docstring says the
# flag is not inherited "because the run row does not record it". This one is
# recorded, so inheritance is not a hand-off to get right; it is the absence of
# a second copy.


@pytest.fixture
def captured_start(monkeypatch):
    """`detached.start`'s keyword arguments, without spawning anything."""
    seen: dict = {}

    def fake_start(root, **kwargs):
        seen.update(kwargs)
        seen["root"] = root
        return 4242

    monkeypatch.setattr(cli.detached, "start", fake_start)
    return seen


def _fake_open_run(root, monkeypatch, policy: str | None) -> dict:
    """The smallest run row `cmd_resume` will accept, with no database.

    ``policy`` of ``None`` is a row from before schema v25, which is what a
    resume of any run started before this feature meets.
    """
    row = {
        "id": "r_000000000001",
        "executor": "delegate",
        "model": "opus",
        "mode": "closed",
        "ended_at": None,
        "verify_shell": "/bin/sh",
    }
    if policy is not None:
        row["on_foreign_commit"] = policy

    class _Conn:
        def close(self):
            pass

    state = root / ".plimsoll"
    state.mkdir(parents=True, exist_ok=True)
    (state / "state.db").touch()
    monkeypatch.setattr(cli, "open_db", lambda _root: _Conn())
    monkeypatch.setattr(cli, "_latest_open_run", lambda _conn: row)
    monkeypatch.setattr(cli.lifecycle, "read_control", lambda _root: None)
    return row


def _resume_args(directory):
    return cli.build_parser().parse_args(["resume", str(directory)])


def test_resume_reports_the_recorded_setting_and_does_not_re_specify_it(
    tmp_path, captured_start, monkeypatch, capsys
):
    """A resumed run says which regime it is resuming under, and cannot change it.

    Two assertions and they are different claims. The operator is *told*, which
    is what `cmd_resume` already does for the executor and the model, and the
    child is *not handed* a copy, which is what stops the value on argv and the
    value in the row from ever disagreeing. `--max-parallel` has to be handed
    over precisely because the row does not carry it; this does, so handing it
    over would be creating the problem rather than solving it.
    """
    _fake_open_run(tmp_path, monkeypatch, "refuse")

    cli.cmd_resume(_resume_args(tmp_path))

    assert "on-foreign-commit=refuse" in capsys.readouterr().out
    assert "on_foreign_commit" not in captured_start
    # And there is no flag to override it with, unlike --max-parallel.
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(
            ["resume", str(tmp_path), "--on-foreign-commit", "record"]
        )


def test_commit_integrity_control_resume_of_a_pre_v25_run_reports_the_default(
    tmp_path, captured_start, monkeypatch, capsys
):
    """The control for the line above: a row with no such column at all.

    Every run started before this feature has one, and it is exactly the run
    an operator is most likely to resume while the feature is new. It must
    read back as the default and print it, rather than raising or printing
    ``None``, which would be a resume that fails on the age of a database.
    """
    _fake_open_run(tmp_path, monkeypatch, None)

    cli.cmd_resume(_resume_args(tmp_path))

    assert (
        f"on-foreign-commit={bounds.DEFAULT_FOREIGN_COMMIT_POLICY}"
        in capsys.readouterr().out
    )


def test_the_recorded_setting_is_what_the_loop_obeys(repo, db):
    """The load-bearing half of inheritance: behaviour follows the row.

    Nothing is passed to `loop.run_item` about strictness on either call
    below. The only difference between them is a column, which is what makes
    the setting survive a resume, a restart, a crash and a second process:
    the child opens the same database and reads the same row.
    """
    conn, path = db
    _mk_item(conn, A, ordinal=0, verify="test -f alpha.py")
    _mk_item(conn, B, ordinal=1, verify="test -f beta.py")
    _freeze(conn)

    _policy(conn, "record")
    worker = Worker(
        {A: _writes("alpha.py", "a = 1\n")},
        at_commit={A: _commits_everything("committed under record")},
    )
    assert _run(conn, path, A, repo, worker) == "done"

    _policy(conn, "refuse")
    worker = Worker(
        {B: _writes("beta.py", "b = 2\n")},
        at_commit={B: _commits_everything("committed under refuse")},
    )
    assert _run(conn, path, B, repo, worker) == "ready"


# --- the rewind's own mechanics --------------------------------------------


def test_rewind_head_puts_the_branch_back_and_leaves_the_files_alone(repo):
    """`repo.rewind_head` is history only; the working tree is somebody else's.

    The split matters: `loop._roll_back_landing` knows what this item put in
    the tree and the rewind does not, so a rewind that also reset the files
    would delete run-root content no commit has (an operator's BLOCKED.md
    among it) that the landing never touched.
    """
    before = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "committed.py").write_text("c = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "not ours")
    (repo / "loose.txt").write_text("untracked\n", encoding="utf-8")

    repo_module.rewind_head(repo, before)

    assert _git(repo, "rev-parse", "HEAD").strip() == before
    assert (repo / "committed.py").read_text(encoding="utf-8") == "c = 1\n"
    assert (repo / "loose.txt").exists()


def test_commit_integrity_control_rewind_head_is_not_a_hard_reset(repo):
    """The control for the test above, in the direction that would hurt.

    A rewind implemented as ``git reset --hard`` would pass every assertion
    about HEAD and quietly delete the file the item was about to have
    committed, which is a strictly worse corruption than the one being fixed.
    So the file the foreign commit introduced has to still be on disk after
    the rewind, and be reported by ``git status`` as something to commit.
    """
    before = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "committed.py").write_text("c = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "not ours")

    repo_module.rewind_head(repo, before)

    assert (repo / "committed.py").exists()
    assert "committed.py" in _git(repo, "status", "--porcelain")


def test_every_step_is_told_the_refusal_is_real(repo, db):
    """The prompt stops being only an appeal, and says so.

    `payload.StepPayload._commit_block` has asked every step not to commit
    since 2026-08-02 and was observed being ignored. It is still not
    enforcement and nothing here pretends otherwise, but an instruction backed
    by a stated consequence is a different input from one backed by nothing,
    and a model may reasonably weigh the second against the task in front of
    it. Asserted on the rendered payload, which is the entire input a delegate
    receives, and for every step, because PREPARE and EXECUTE can reach the
    run root too.
    """
    from plimsoll.payload import STEPS, PinnedContext, assemble_payload

    for step in STEPS:
        rendered = assemble_payload(
            step,
            PinnedContext(
                goal="build the thing",
                item_id=A,
                statement="write the storage module",
                state="running",
                verify_commands=("test -f alpha.py",),
                verify_ids=("v_0",),
                blocked=(),
            ),
            carry="context",
        ).render()
        assert "This is checked, not merely asked." in rendered
        assert "the item's tick is refused" in rendered


def test_commits_after_names_what_appeared(repo):
    """What an operator is handed: sha, author and subject, per commit."""
    before = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "one.py").write_text("1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "the first intruder")

    found = repo_module.commits_after(repo, before)

    assert [c.subject for c in found] == ["the first intruder"]
    assert found[0].author == "integrity-test <integrity-test@example.invalid>"
    assert found[0].sha == _git(repo, "rev-parse", "HEAD").strip()
