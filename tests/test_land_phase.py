"""The work/land split: PARALLEL-BUILD.md stage 1, and its T4/T5/T6 acceptance.

Stage 1 moves PREPARE and EXECUTE into a per-item git worktree and lands the
result in the run root, where the verify, the gate, the DEVLOG entry and the
mechanical commit go on happening exactly as they did. Nothing about it is
visible to an operator, which is the point: *"the riskiest thing it tests is
that an item's diff can be moved from a worktree into the real tree without
losing anything, which is the mechanic every later stage depends on."*

The three numbered acceptance tests of §4.2, for a single item (§5, stage 1):

- **T4** — each commit contains exactly its own item's footprint, and no file
  another item wrote. §4.2 calls the existing part-directory version *"the
  property the whole feature is for"*; this is it generalised to real source
  files, which is where a build item's work actually lives.
- **T5** — every item's commit is a tree that passes that item's verify. This
  is what bisect assumes and what the receipt claims, and it is the test that
  fails for any design that carries a tick across a merge.
- **T6** — nothing was lost. The union of the committed diffs equals the union
  of what the items wrote; no ``scope.exceeded`` naming a part directory;
  ``git status --porcelain`` clean at the item boundary.

Each names its control, per SPEC.md:567 (*"a verification that has never
failed is not evidence"*); ``-k "land and control"`` selects them.

Every test here creates git worktrees, and every one of them removes them
again, on failure as well as on success: the ``repo`` fixture reaps whatever
is registered before it lets go, and asserts nothing was left. A suite that
leaks into ``.git/worktrees/`` of the repository under test is its own
incident.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import isolation, loop, safety
from plimsoll import repo as repo_module
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend
from plimsoll.loop import StepPayload, StepResult
from plimsoll.turn import TransientBackendError

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _try_git(root, *args) -> int:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True
    ).returncode


def _registered_worktrees(root: Path) -> list[str]:
    """The linked worktrees git currently knows about, by path."""
    listing = subprocess.run(
        ["git", "-C", str(root), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
    ).stdout
    paths = [
        line.split(" ", 1)[1]
        for line in listing.splitlines()
        if line.startswith("worktree ")
    ]
    return [p for p in paths if Path(p).resolve() != Path(root).resolve()]


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo, reaped of every linked worktree before it is released.

    The reap runs whether the test passed or failed, because a failing test is
    exactly when a worktree is most likely to be left behind, and a leaked
    entry under ``.git/worktrees/`` outlives the process that made it.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "land-test")
    _git(root, "config", "user.email", "land-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    (root / "doomed.txt").write_text("delete me\n", encoding="utf-8")
    (root / "mode.sh").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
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
    """State store in a sibling dir, so git add -A never sweeps the db."""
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


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int = 0,
    verify: tuple[str, ...] = (),
    scope: tuple[str, ...] = (),
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}_{index}", iid, command),
            )
        for pattern in scope:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (iid, pattern),
            )


def _freeze(conn: sqlite3.Connection) -> None:
    """Freeze every item at once. A frozen closed run takes no new items, so
    this cannot be folded into `_mk_item`: freezing the first would refuse the
    second."""
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


def _note(text: str) -> StepResult:
    return StepResult(
        text=text, tool_calls=0, requeries=0, transport_retries=0, usages=()
    )


@dataclass
class Worker:
    """An executor that edits the worktree it is handed, delegate-style.

    The ``LoopExecutor`` write tool can write text files and nothing else, and
    T6 is about binaries, deletions, mode bits and symlinks. A delegate has
    the whole filesystem (SPEC.md §16: ``claude -p`` owns its tool loop and
    the harness never sees a write until it is on disk), so an executor that
    writes directly is the *more* faithful stand-in here, not the weaker one.

    ``wrote`` records what it claims to have produced, relative to the tree it
    was handed. T6 compares that claim against what the commit actually
    carries; nothing else in the harness would notice the difference.

    ``saw`` is where the *work* steps ran and ``landed_in`` where COMMIT did,
    kept apart because they are two different tree and two different claims.
    PREPARE and EXECUTE belong to the work phase and must not be handed the run
    root; COMMIT belongs to the land phase and must be, since the diff it
    summarises is applied there and the worktree it would otherwise be given is
    about to be removed.
    """

    edit: Callable[[Path], list[str]]
    wrote: list[str] = field(default_factory=list)
    saw: list[Path] = field(default_factory=list)
    landed_in: list[Path] = field(default_factory=list)

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        if payload.step == "COMMIT":
            self.landed_in.append(Path(worktree))
        else:
            self.saw.append(Path(worktree))
        if payload.step == "EXECUTE":
            self.wrote.extend(self.edit(Path(worktree)))
            return _note("wrote the work")
        return _note(f"{payload.step} note")


def _writes(files: dict[str, str]) -> Callable[[Path], list[str]]:
    def edit(tree: Path) -> list[str]:
        for rel, content in files.items():
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return list(files)

    return edit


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


def _sha_for(conn, item_id: str, path) -> str:
    return next(
        event["data"]["sha"]
        for event in read_events(path)
        if event["type"] == "commit.made" and event["item_id"] == item_id
    )


# --- T4: each commit contains exactly its own item's footprint ---------------


def test_t4_each_commit_contains_only_the_files_its_own_item_wrote(repo, db):
    """PARALLEL-BUILD.md §4.2 T4, for a single item at a time.

    Two items land through the split, one after the other. Each commit carries
    the file its own item wrote and does not carry the other's — which is the
    part that could break, because both items' work passes through the same
    run root and the second item's worktree is seeded from a tree the first
    one's commit is already in.
    """
    conn, path = db
    _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f alpha.py",))
    _mk_item(conn, "i_bbbbbbbbbbbb", ordinal=1, verify=("test -f beta.py",))
    _freeze(conn)

    _run(conn, path, "i_aaaaaaaaaaaa", repo, Worker(_writes({"alpha.py": "a = 1\n"})))
    _run(conn, path, "i_bbbbbbbbbbbb", repo, Worker(_writes({"beta.py": "b = 2\n"})))

    first = _commit_files(repo, _sha_for(conn, "i_aaaaaaaaaaaa", path))
    second = _commit_files(repo, _sha_for(conn, "i_bbbbbbbbbbbb", path))
    # DEVLOG.md rides in both: the harness writes the item's own entry before
    # the commit (SPEC.md §3, 1b-13), which is a fact about the harness's
    # footprint, not the item's.
    assert first == {"alpha.py", "DEVLOG.md"}
    assert second == {"beta.py", "DEVLOG.md"}
    assert "beta.py" not in first
    assert "alpha.py" not in second


def test_t4_control_a_write_into_another_items_file_is_reported_not_hidden(repo, db):
    """The control §4.2 names: *"an item that deliberately writes into a file
    inside a sibling's footprint must be reported, not silently committed
    under the wrong item's name."*

    The second item edits the first item's ``alpha.py`` as well as its own
    ``beta.py``, having declared only ``beta.py``. Two things must be true and
    the test is worth nothing unless both are: the overreach lands in the
    *second* item's commit (never backdated into the first item's), and
    ``scope.exceeded`` names the file. This is the assertion of T4 above
    failing on purpose: ``second`` is no longer ``{"beta.py", "DEVLOG.md"}``.
    """
    conn, path = db
    _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f alpha.py",))
    _mk_item(
        conn,
        "i_bbbbbbbbbbbb",
        ordinal=1,
        verify=("test -f beta.py",),
        scope=("beta.py",),
    )
    _freeze(conn)

    _run(conn, path, "i_aaaaaaaaaaaa", repo, Worker(_writes({"alpha.py": "a = 1\n"})))
    _run(
        conn,
        path,
        "i_bbbbbbbbbbbb",
        repo,
        Worker(_writes({"beta.py": "b = 2\n", "alpha.py": "a = 999  # stolen\n"})),
    )

    first = _commit_files(repo, _sha_for(conn, "i_aaaaaaaaaaaa", path))
    second = _commit_files(repo, _sha_for(conn, "i_bbbbbbbbbbbb", path))
    assert second != {"beta.py", "DEVLOG.md"}  # T4's assertion, failing
    assert "alpha.py" in second
    assert first == {"alpha.py", "DEVLOG.md"}  # and not rewritten under A's name
    exceeded = [
        event
        for event in read_events(path)
        if event["type"] == "scope.exceeded" and event["item_id"] == "i_bbbbbbbbbbbb"
    ]
    assert [event["data"]["files"] for event in exceeded] == [["alpha.py"]]


# --- T5: every commit is a tree that passes that item's verify ---------------


def _reverify(root: Path, sha: str, commands: tuple[str, ...], scratch: Path) -> int:
    """Check ``sha`` out on its own and run ``commands`` against that tree.

    The whole of T5 is that this is possible and passes: a commit whose tree
    does not satisfy the item's verify is a commit whose green tick was earned
    against some other tree. The scratch worktree is removed in a ``finally``
    and pruned afterwards, so a failing assertion cannot leak one.
    """
    _git(root, "worktree", "add", "--detach", "-q", str(scratch), sha)
    try:
        for command in commands:
            result = subprocess.run(
                command, shell=True, cwd=scratch, capture_output=True
            )
            if result.returncode != 0:
                return result.returncode
        return 0
    finally:
        _try_git(root, "worktree", "remove", "--force", str(scratch))
        shutil.rmtree(scratch, ignore_errors=True)
        _try_git(root, "worktree", "prune")


def test_t5_each_items_commit_is_a_tree_that_passes_that_items_verify(repo, db, tmp_path):
    """PARALLEL-BUILD.md §4.2 T5, for a single item at a time.

    The second item's verify needs the first item's file as well as its own,
    so the two commits are a landing order and not just two independent trees.
    Both are checked out fresh and re-verified: what the receipt claims, an
    unrelated checkout can confirm.
    """
    conn, path = db
    _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f alpha.py",))
    _mk_item(
        conn,
        "i_bbbbbbbbbbbb",
        ordinal=1,
        verify=("test -f alpha.py && test -f beta.py",),
    )
    _freeze(conn)

    _run(conn, path, "i_aaaaaaaaaaaa", repo, Worker(_writes({"alpha.py": "a = 1\n"})))
    _run(conn, path, "i_bbbbbbbbbbbb", repo, Worker(_writes({"beta.py": "b = 2\n"})))

    first_sha = _sha_for(conn, "i_aaaaaaaaaaaa", path)
    second_sha = _sha_for(conn, "i_bbbbbbbbbbbb", path)
    assert _reverify(repo, first_sha, ("test -f alpha.py",), tmp_path / "rv1") == 0
    assert (
        _reverify(
            repo,
            second_sha,
            ("test -f alpha.py && test -f beta.py",),
            tmp_path / "rv2",
        )
        == 0
    )


def test_t5_control_a_landing_out_of_order_fails_the_same_check(repo, db, tmp_path):
    """The control §4.2 names: *"a deliberately reordered landing, where item
    B's commit is made before item A's work is applied but its receipt was
    earned after, must fail this test."*

    Built without moving anything: the tree *before* item A landed is exactly
    the tree item B's commit would have had if B had been committed first, and
    B's receipt was earned after A landed either way. Re-verifying B's verify
    against that tree must fail, or T5 above is checking nothing.
    """
    conn, path = db
    _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f alpha.py",))
    _mk_item(
        conn,
        "i_bbbbbbbbbbbb",
        ordinal=1,
        verify=("test -f alpha.py && test -f beta.py",),
    )
    _freeze(conn)

    _run(conn, path, "i_aaaaaaaaaaaa", repo, Worker(_writes({"alpha.py": "a = 1\n"})))
    _run(conn, path, "i_bbbbbbbbbbbb", repo, Worker(_writes({"beta.py": "b = 2\n"})))

    before_a = _git(repo, "rev-parse", f"{_sha_for(conn, 'i_aaaaaaaaaaaa', path)}^").strip()
    assert (
        _reverify(
            repo,
            before_a,
            ("test -f alpha.py && test -f beta.py",),
            tmp_path / "rv3",
        )
        != 0
    )


# --- T6: nothing was lost moving the work out of the worktree ----------------


def _awkward(tree: Path) -> list[str]:
    """One of every diff shape the hand-off has to carry without losing it."""
    (tree / "built.bin").write_bytes(b"\x00\x01\xff\xfe binary payload \x00\n")
    (tree / "plain.txt").write_text("ordinary text\n", encoding="utf-8")
    (tree / "doomed.txt").unlink()  # a tracked file, deleted
    os.chmod(tree / "mode.sh", 0o755)  # a mode change, no content change
    (tree / "link.txt").symlink_to("plain.txt")
    (tree / "nested" / "deep").mkdir(parents=True)
    (tree / "nested" / "deep" / "leaf.txt").write_text("deep\n", encoding="utf-8")
    return [
        "built.bin",
        "plain.txt",
        "doomed.txt",
        "mode.sh",
        "link.txt",
        "nested/deep/leaf.txt",
    ]


def test_t6_nothing_is_lost_moving_the_work_out_of_the_worktree(repo, db):
    """PARALLEL-BUILD.md §4.2 T6, for a single item.

    *"The union of the batch's committed diffs equals the union of what the
    items wrote."* The item is driven by a worker that produces one of every
    diff shape git can express — a binary blob, a plain text file, a deletion
    of a tracked file, a mode change with no content change, a symlink and a
    new subdirectory — and every one of them has to arrive in the run root
    byte for byte and then in the commit. Plus the two clauses §4.2 attaches:
    no ``scope.exceeded`` naming a part directory, and ``git status
    --porcelain`` clean at the item boundary.

    And the fact that makes it stage 1 rather than a refactor: the worker was
    handed a directory that is *not* the run root, and it is gone afterwards.
    """
    conn, path = db
    item = "i_cccccccccccc"
    _mk_item(conn, item, verify=("test -f built.bin && test ! -f doomed.txt",))
    _freeze(conn)
    worker = Worker(_awkward)

    assert _run(conn, path, item, repo, worker) == "done"

    # The work did not happen in the run root, and its worktree was given back.
    assert worker.saw and all(seen != repo for seen in worker.saw)
    assert all(not seen.exists() for seen in worker.saw)
    assert _registered_worktrees(repo) == []
    # And the landing did. COMMIT is a land-phase step: it ran in the run
    # root, where its diff already is, and not in the worktree that is gone by
    # the time this line reads it. It has no tools today, so nothing was lost
    # while this was wrong; what was wrong was that the only thing keeping it
    # harmless was the tool table, two modules away.
    assert worker.landed_in == [repo]

    # Every shape arrived, in the tree and in the commit.
    assert (repo / "built.bin").read_bytes() == b"\x00\x01\xff\xfe binary payload \x00\n"
    assert not (repo / "doomed.txt").exists()
    assert os.stat(repo / "mode.sh").st_mode & 0o111
    assert (repo / "link.txt").is_symlink()
    assert (repo / "nested/deep/leaf.txt").read_text(encoding="utf-8") == "deep\n"

    committed = _commit_files(repo, _sha_for(conn, item, path))
    assert not set(worker.wrote) - committed, "the hand-off lost work"
    assert committed == set(worker.wrote) | {"DEVLOG.md"}

    # Nothing left over, and nothing reported as having escaped a scope.
    assert _git(repo, "status", "--porcelain") == ""
    assert not [e for e in read_events(path) if e["type"] == "scope.exceeded"]


def test_t6_control_a_file_the_hand_off_cannot_see_is_reported_as_lost(repo, db):
    """The control §4.2 names: *"a worker that writes a file the landing phase
    is not told about must make this test fail."*

    ``.plimsoll/`` ignores itself, which is precisely what keeps the work
    worktrees invisible to the run root's own ``git add -A`` — so it is also
    the one place a worker can write where ``repo.content_tree`` cannot look
    and no patch will ever carry it. T6's union check must report that as a
    loss rather than pass, and the file must be gone rather than silently
    sitting in the run root under nobody's name.
    """
    conn, path = db
    item = "i_dddddddddddd"
    _mk_item(conn, item, verify=("test -f visible.txt",))
    _freeze(conn)

    def hides_one(tree: Path) -> list[str]:
        (tree / "visible.txt").write_text("landed\n", encoding="utf-8")
        (tree / ".plimsoll").mkdir(parents=True, exist_ok=True)
        (tree / ".plimsoll" / "invisible.txt").write_text("lost\n", encoding="utf-8")
        return ["visible.txt", ".plimsoll/invisible.txt"]

    worker = Worker(hides_one)
    assert _run(conn, path, item, repo, worker) == "done"

    committed = _commit_files(repo, _sha_for(conn, item, path))
    lost = set(worker.wrote) - committed
    assert lost == {".plimsoll/invisible.txt"}, "the union check must report the loss"
    assert not (repo / ".plimsoll" / "invisible.txt").exists()
    assert "visible.txt" in committed


# --- the worktree's own lifecycle --------------------------------------------


def test_a_transport_abandon_lands_its_partial_work_and_keeps_no_worktree(repo, db):
    """SPEC.md §4, 1b-8 under the split: a retry resumes, never restarts.

    Before the split, the model's interrupted work was already in the run root
    and the retry simply skipped the reset. Now it is in a worktree that does
    not outlive the call, so the abandon lands it — unverified, uncommitted,
    exactly the tree the pre-split loop left behind — and the next attempt's
    seed contains it. That is the answer to PARALLEL-BUILD.md §6's open
    question about *"what the transport-abandon resume does to a per-item
    worktree"*: nothing, because the worktree is per attempt.
    """
    conn, path = db
    item = "i_eeeeeeeeeeee"
    _mk_item(conn, item, verify=("test -f half.txt",))
    _freeze(conn)

    class DiesAfterWriting:
        def run_step(self, item_id, worktree, payload):
            if payload.step == "PREPARE":
                return _note("plan")
            (Path(worktree) / "half.txt").write_text("half\n", encoding="utf-8")
            raise TransientBackendError("the weather")

    state = loop.run_item(
        conn, path, item, FauxBackend(script=[]), repo, now=NOW,
        executor=DiesAfterWriting(), sleep=lambda _: None,
    )
    assert state == "transport_exhausted"
    # Landed, so the resume has something to resume; and no worktree survives
    # it, so nothing has to prune the ones whose items never come back.
    assert (repo / "half.txt").read_text(encoding="utf-8") == "half\n"
    assert _registered_worktrees(repo) == []
    assert not isolation.work_tree_dir(repo, item).exists()

    # The resume seeds from that tree, writes nothing of its own, and passes.
    assert _run(conn, path, item, repo, Worker(_writes({}))) == "done"
    assert "half.txt" in _commit_files(repo, _sha_for(conn, item, path))


def test_a_repository_with_no_commits_still_runs(repo, db, tmp_path):
    """The bootstrap case: the first item of a run against a fresh ``git init``.

    ``git worktree add --detach`` has no reference to check out. ``--orphan``
    covers it from git 2.42; older git falls through to the run root, which is
    the pre-split behaviour reached by the same lines, and says so on stderr
    rather than silently. Either way the item completes and commits, which is
    the property that matters: an isolation the harness cannot provide must
    not become an item it cannot run.
    """
    conn, path = db
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, "init", "-q")
    _git(empty, "config", "user.name", "land-test")
    _git(empty, "config", "user.email", "land-test@example.invalid")
    _git(empty, "config", "commit.gpgsign", "false")
    item = "i_ffffffffffff"
    _mk_item(conn, item, verify=("test -f made.txt",))
    _freeze(conn)
    try:
        assert (
            _run(conn, path, item, empty, Worker(_writes({"made.txt": "new\n"})))
            == "done"
        )
        assert (empty / "made.txt").read_text(encoding="utf-8") == "new\n"
        head = _git(empty, "rev-parse", "HEAD").strip()
        assert "made.txt" in _commit_files(empty, head)
    finally:
        for leftover in _registered_worktrees(empty):
            _try_git(empty, "worktree", "remove", "--force", leftover)
            shutil.rmtree(leftover, ignore_errors=True)
        _try_git(empty, "worktree", "prune")


def test_a_leaked_work_worktree_does_not_refuse_the_next_launch(repo):
    """A killed process leaves ``.git/worktrees/<item>`` behind, and
    `safety.assert_not_main_checkout` refuses a main checkout whose
    ``worktrees/`` is non-empty (`detached.start` calls it before every
    launch). Without the exemption, one SIGKILL turns the next
    ``plimsoll resume`` on that root into a hard refusal telling the operator
    to point the run at a worktree the harness itself made and then deleted.
    """
    work = repo_module.open_work_tree(repo, "i_aaaaaaaaaaaa")
    assert work.isolated
    assert (repo / ".git" / "worktrees").is_dir()
    safety.assert_not_main_checkout(repo)  # must not raise


def test_control_an_operators_own_linked_worktree_still_refuses(repo, tmp_path):
    """The control on the exemption above. The guard exists to keep a run out
    of the operator's main checkout when a safer sibling exists, and an
    exemption that swallowed *every* worktree would delete the guard while
    leaving its name in place. A worktree outside the state dir still refuses.
    """
    _git(repo, "worktree", "add", "-q", str(tmp_path / "their-worktree"))
    with pytest.raises(safety.MainCheckoutRefused):
        safety.assert_not_main_checkout(repo)


def test_work_the_delegate_committed_in_its_worktree_lands_like_any_other(repo, db):
    """The delegate commits, and nothing can stop it (LATER.md).

    All six items of ``r_bf597934b31e`` self-committed unprompted under
    ``--permission-mode bypassPermissions``, and ``isolation.COMMIT_LOCK`` is
    a ``threading.RLock`` that excludes a separate process from nothing. So
    the work worktree routinely holds agent-made commits *and* dirty files on
    top of them, and the hand-off has to be designed for that rather than
    against it. It is: `repo.content_tree` reads the working files, and a
    commit is already in them, so committed, staged, dirty and untracked work
    arrive by one route and the patch cannot tell which was which.

    This is also why the hand-off is not a cherry-pick or a merge. Both would
    take the agent's commits and only the agent's commits, so ``dirty.txt``
    below would be dropped, and both would put a model-authored commit into
    history where SPEC.md §9 says one item makes one harness-made commit.
    """
    conn, path = db
    item = "i_777777777777"
    _mk_item(conn, item, verify=("test -f committed.txt && test -f dirty.txt",))
    _freeze(conn)

    def commits_then_dirties(tree: Path) -> list[str]:
        (tree / "committed.txt").write_text("agent committed this\n", encoding="utf-8")
        _git(tree, "add", "committed.txt")
        _git(tree, "-c", "user.name=agent", "-c", "user.email=a@a",
             "commit", "-q", "--no-gpg-sign", "-m", "the agent's own commit")
        (tree / "dirty.txt").write_text("and left this uncommitted\n", encoding="utf-8")
        (tree / "staged.txt").write_text("and this staged\n", encoding="utf-8")
        _git(tree, "add", "staged.txt")
        return ["committed.txt", "dirty.txt", "staged.txt"]

    worker = Worker(commits_then_dirties)
    before = _git(repo, "rev-list", "--count", "HEAD").strip()
    assert _run(conn, path, item, repo, worker) == "done"

    # All three arrived, in one commit, made by the harness.
    committed = _commit_files(repo, _sha_for(conn, item, path))
    assert not set(worker.wrote) - committed
    # One item, one commit (SPEC.md §9): the agent's own commit is not in the
    # run root's history at all, because only its content ever crossed.
    assert int(_git(repo, "rev-list", "--count", "HEAD").strip()) == int(before) + 1
    assert "the agent's own commit" not in _git(repo, "log", "--format=%s")
    assert _git(repo, "log", "-1", "--format=%an %ae").strip() == (
        f"{repo_module.HARNESS_AUTHOR_NAME} {repo_module.HARNESS_AUTHOR_EMAIL}"
    )
    # And the worktree came back even though its HEAD had moved off ours.
    assert _registered_worktrees(repo) == []
