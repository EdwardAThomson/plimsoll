"""The land phase against a run root that legitimately moved while work ran.

Stage 1 lands an item by ``git apply``-ing a patch whose base is the *seed*,
the run root's content at the moment the item's worktree opened, and that base
is right (`repo.WorkTree`): read the run root late instead and a file somebody
else put there while this item worked would be silently reverted. What the seed
alone cannot express is that the run root moved for reasons belonging to *this*
item, and two of the harness's own facilities move it that way on every open
run. Both were measured on run ``r_136b30b1ef70`` at
``~/Projects/llm-brain-alt``, in that run's own ``FINDINGS.md``:

- **F-58**. ``plimsoll finding`` rewrites ``FINDINGS.md`` whole at the run
  root on every call, and an open run is findings (SPEC.md §7): the step prompt
  tells the agent to record them *as it works*. An item whose own footprint
  includes that file then cannot land, so the correction path the project built
  and the landing mechanic it built later refuse each other.
- **F-73**. Every verify command hard-codes ``cd <run root>``, so an agent
  that rehearses its own verify to self-check writes the verify's output into
  the run root while its work is in the worktree. That run's item
  ``i_6713d33345d5`` failed its first attempt exactly this way, on
  ``evidence/demo-manifest-end.txt``.

`loop.land_work` is the answer: the seed first and unchanged, and on a refusal
a second apply from `repo.reconciled_base`, which concedes only paths where
conceding provably loses nothing. The controls are the other half, what must
still refuse, and ``-k "seed and control"`` selects them, per SPEC.md:567
(*"a verification that has never failed is not evidence"*).

Every test here creates git worktrees and the ``repo`` fixture reaps them,
on failure as well as on success, for the reason
``tests/test_land_phase.py`` gives: a leaked ``.git/worktrees/`` entry outlives
the process that made it.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from plimsoll import isolation, loop
from plimsoll import repo as repo_module
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend
from plimsoll.loop import StepPayload, StepResult

RUN_ID = "r_136b30b1ef70"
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
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "seed-test")
    _git(root, "config", "user.email", "seed-test@example.invalid")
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
def db(repo):
    """State store in the run root, because `plimsoll finding` finds it there.

    The load-bearing test shells out to the real subcommand, which takes the
    run root as its argument and opens the database under it. A sibling state
    directory would make that call impossible to write faithfully, so the
    database lives where a real run's does; ``.plimsoll/`` ignores itself, so
    ``git add -A`` still never sweeps it.
    """
    conn = open_db(repo)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'learn the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(repo)
    conn.close()


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int = 0,
    verify: tuple[str, ...] = (),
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
        conn.execute("UPDATE item SET frozen = 1")


def _note(text: str) -> StepResult:
    return StepResult(
        text=text, tool_calls=0, requeries=0, transport_retries=0, usages=()
    )


class Worker:
    """An executor whose EXECUTE runs ``edit(worktree)``, delegate-style."""

    def __init__(self, edit: Callable[[Path], None]) -> None:
        self.edit = edit
        self.saw: list[Path] = []

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        if payload.step == "EXECUTE":
            self.saw.append(Path(worktree))
            self.edit(Path(worktree))
        return _note(f"{payload.step} note")


def _run(conn, path, iid, root, executor):
    return loop.run_item(
        conn, path, iid, FauxBackend(script=[]), root, now=NOW, executor=executor
    )


def _last_attempt(conn, iid) -> tuple[str, str | None]:
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ? AND ended_at IS NOT NULL"
        " ORDER BY seq DESC LIMIT 1",
        (iid,),
    ).fetchone()
    return outcome, error


def _record_a_finding(root: Path, claim: str) -> str:
    """Run the real ``plimsoll finding`` subcommand against ``root``.

    A subprocess and not a call to `findings.record_finding`, because the
    fidelity is the point: this is what the step prompt's findings block tells
    the agent to run (`payload.PromptParts._findings_block`), it takes the run
    root as an argument and so writes ``FINDINGS.md`` *there* whatever
    directory the agent is standing in, and the whole defect is that the
    landing patch is computed somewhere else.
    """
    done = subprocess.run(
        [
            sys.executable, "-m", "plimsoll.cli", "finding", str(root),
            "--established",
            "--claim", claim,
            "--evidence", "the transcript above",
            "--obtained-by", "read it",
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
    )
    assert done.returncode == 0, (done.stdout, done.stderr)
    return done.stdout.strip()


def _findings(conn) -> list[str]:
    return [c for (c,) in conn.execute(
        "SELECT claim FROM finding WHERE run_id = ? ORDER BY rowid", (RUN_ID,)
    )]


def _committed(root: Path, sha: str) -> set[str]:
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


# --- F-58: a finding recorded mid-work must not refuse the landing -----------


def test_seed_an_item_that_records_a_finding_mid_work_still_lands(repo, db):
    """The load-bearing case, in the shape that actually happened (F-58).

    The item's own deliverable *is* ``FINDINGS.md`` (run ``r_136b30b1ef70``'s
    item ``i_b6245301d11b`` assembled it out of five part files) and it
    records findings while it does so, because that is what the step prompt
    tells an open run's agent to do and because a finding that stays in a file
    is invisible to the harness. Two writers, two trees: ``plimsoll finding``
    regenerates the run root's copy, the item writes the worktree's, and before
    `loop.land_work` the landing patch was computed from a seed neither of them
    matches and ``git apply`` refused with *"FINDINGS.md: already exists in
    working directory"*.

    Both must survive: the item's assembled file lands and is committed, and
    the finding is a row in the database, which is where a finding actually
    lives (SCHEMA.md §2: the file is a rendering).
    """
    conn, path = db
    item = "i_b6245301d11b"
    _mk_item(conn, item, verify=("test -f FINDINGS.md && test -f parts.txt",))

    def assembles_findings(tree: Path) -> None:
        _record_a_finding(repo, "the splicer is fence-aware")
        (tree / "parts.txt").write_text("five part files\n", encoding="utf-8")
        _record_a_finding(repo, "all five frozen verifies pass")
        (tree / "FINDINGS.md").write_text(
            "# Findings\n\nAssembled, and deliberately unstamped.\n", encoding="utf-8"
        )

    assert _run(conn, path, item, repo, Worker(assembles_findings)) == "done"
    assert _last_attempt(conn, item) == ("ok", None)

    # The item's version is what landed, and it is in the item's own commit.
    assert (repo / "FINDINGS.md").read_text(encoding="utf-8").startswith("# Findings")
    assert "FINDINGS.md" in _committed(repo, _sha_for(conn, item, path))
    # And neither finding was lost: the record is the row, not the file.
    assert _findings(conn) == [
        "the splicer is fence-aware",
        "all five frozen verifies pass",
    ]


def test_seed_control_a_render_the_item_never_touched_is_not_reverted(repo, db):
    """The control on the concession above, and the failure it is narrow to avoid.

    ``FINDINGS.md`` is conceded on the harness-document ground only when the
    *item* changed it too, and the second half of that sentence is the whole
    control. Drop it and the ordinary open-run item, one that records a
    finding and never touches the file, has its own *stale* worktree copy
    basing the patch against the fresh render, so landing reverts the file to
    the seed and the entry the operator reads disappears. A silent revert
    dressed as a fix, and strictly worse than the refusal it replaces.

    Set up so that the reconciliation is actually reached: the item also
    rehearses a verify that writes into the run root, which is what makes the
    seed refuse in the first place. Without that the straight apply succeeds
    and this test would pass against any concession rule at all, including a
    wrong one.
    """
    conn, path = db
    item = "i_aaaaaaaaaaaa"
    _mk_item(conn, item, verify=("test -f work.txt && test -f stamp.txt",))

    # A render already in the run root at seed time, so the item's worktree
    # copy is stale rather than absent: the case a blanket concession reverts.
    _record_a_finding(repo, "an earlier item established this")

    def records_only(tree: Path) -> None:
        _record_a_finding(repo, "and this item established that")
        (tree / "work.txt").write_text("its actual work\n", encoding="utf-8")
        # The rehearsal (F-73's shape), so the seed base refuses and the
        # conceded base is the one that lands.
        for where in (tree, repo):
            (where / "stamp.txt").write_text("rehearsed\n", encoding="utf-8")

    assert _run(conn, path, item, repo, Worker(records_only)) == "done"
    rendered = (repo / "FINDINGS.md").read_text(encoding="utf-8")
    assert "and this item established that" in rendered
    assert "an earlier item established this" in rendered
    assert _findings(conn) == [
        "an earlier item established this",
        "and this item established that",
    ]


# --- F-73: an item that rehearses its own verify must still land -------------


def test_seed_an_item_that_runs_its_own_verify_mid_work_still_lands(repo, db):
    """F-73, verbatim in shape: the verify writes into the run root.

    The verify command carries ``cd <run root>`` because that is where the
    harness runs it, and an agent that self-checks by running it runs it *as
    written*. So the output lands in the run root while the item's own copy of
    the same artefact is in the worktree, and the landing patch, which adds
    that path, met a run root that already had it. Run ``r_136b30b1ef70``'s
    item ``i_6713d33345d5`` failed its first attempt on exactly this, and the
    entry is careful that it is *"not a defect in the verify"*: run after
    landing, which is when the harness runs it, the command writes a file that
    already exists with the same content and its check is a real one.

    So the rehearsal must cost the item nothing, and the tick must still be
    earned the way `_land_phase` earns it: the whole run root, after the apply.
    """
    conn, path = db
    item = "i_6713d33345d5"
    manifest = "evidence/manifest.txt"
    command = (
        f"cd {repo} && mkdir -p evidence"
        f" && printf 'one\\ntwo\\nthree\\n' > {manifest}"
        f" && test -s {manifest}"
    )
    _mk_item(conn, item, verify=(command,))

    def builds_the_manifest(tree: Path) -> None:
        (tree / "evidence").mkdir(parents=True, exist_ok=True)
        (tree / manifest).write_text("one\ntwo\nthree\n", encoding="utf-8")
        # The self-check, run exactly as frozen: `cd <run root>` and all.
        assert subprocess.run(command, shell=True, cwd=tree).returncode == 0

    assert _run(conn, path, item, repo, Worker(builds_the_manifest)) == "done"
    assert _last_attempt(conn, item) == ("ok", None)
    assert (repo / manifest).read_text(encoding="utf-8") == "one\ntwo\nthree\n"
    assert manifest in _committed(repo, _sha_for(conn, item, path))

    # The receipt is still the *whole run root* after the apply, which is
    # `_land_phase`'s guarantee and the reason design C was chosen over B and
    # D. `receipts.worktree_sha` writes a real tree object, so the claim is
    # checkable rather than merely asserted: read the item's landed work out
    # of the tree the tick was earned against, and a file the item never
    # touched out of the same one.
    (tree_sha,) = conn.execute(
        "SELECT tree_sha FROM receipt WHERE item_id = ? ORDER BY rowid DESC LIMIT 1",
        (item,),
    ).fetchone()
    assert _git(repo, "show", f"{tree_sha}:{manifest}") == "one\ntwo\nthree\n"
    assert _git(repo, "show", f"{tree_sha}:README.md") == "hello repo\n"
    assert _registered_worktrees(repo) == []


def test_seed_control_a_rehearsal_that_disagrees_is_still_a_recorded_conflict(repo, db):
    """The control on the rehearsal concession: *identical* is what makes it safe.

    A path is conceded on this ground only when the run root already holds
    byte for byte what the item produced, so the apply's outcome is the same
    whether the hunk runs or not. Change one byte and the two are genuinely
    different content on one path, nothing in the harness can say which is the
    item's answer, and it must refuse: an ordinary recorded failure naming
    the file, exactly as a sibling collision does. Silently preferring either
    side here is how a landing starts discarding work.
    """
    conn, path = db
    item = "i_cccccccccccc"
    _mk_item(conn, item, verify=("test -f evidence.txt",))

    def disagrees(tree: Path) -> None:
        (tree / "evidence.txt").write_text("the item's answer\n", encoding="utf-8")
        (repo / "evidence.txt").write_text("a different answer\n", encoding="utf-8")

    assert _run(conn, path, item, repo, Worker(disagrees)) == "ready"
    outcome, error = _last_attempt(conn, item)
    assert outcome == "failed"
    assert error.startswith("landing conflicted")
    assert "evidence.txt" in error
    # All-or-nothing held: the run root is exactly as the work phase left it.
    assert (repo / "evidence.txt").read_text(encoding="utf-8") == "a different answer\n"


# --- what must not change: the run root's own moves are still not reverted ----


def test_seed_control_a_committed_edit_in_the_run_root_is_not_reverted(repo, db):
    """The control stage 1 already named, restated in this file's vocabulary.

    ``tests/test_retry_resume.py::test_committed_edit_survives_failed_retry_and_debris_does_not``
    is why the base is the seed and not the run root read late, and it is the
    thing any tolerance of a moved run root has to be checked against. The
    executor commits ``kept.txt`` in the run root and leaves ``debris.txt``
    there, and the item's worktree mentions neither. A base that conceded the
    run root wholesale would compute a patch that *deletes* both, because the
    worktree does not have them; a base that concedes only paths the item also
    changed leaves them alone. Both must still be here after the item lands.
    """
    conn, path = db
    item = "i_dddddddddddd"
    _mk_item(conn, item, verify=("test -f kept.txt && test -f mine.txt",))

    def commits_in_the_run_root(tree: Path) -> None:
        (repo / "kept.txt").write_text("solved\n", encoding="utf-8")
        _git(repo, "add", "kept.txt")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "the correct edit")
        (repo / "debris.txt").write_text("half-work\n", encoding="utf-8")
        # And the item does its own work, in its own tree, so there is a patch
        # to apply at all: a no-op transfer would prove nothing here.
        (tree / "mine.txt").write_text("the item's own\n", encoding="utf-8")

    assert _run(conn, path, item, repo, Worker(commits_in_the_run_root)) == "done"
    assert (repo / "kept.txt").read_text(encoding="utf-8") == "solved\n"
    assert _git(repo, "show", "HEAD~1:kept.txt") == "solved\n"
    assert (repo / "debris.txt").read_text(encoding="utf-8") == "half-work\n"
    assert (repo / "mine.txt").read_text(encoding="utf-8") == "the item's own\n"


def test_seed_control_an_unmoved_run_root_takes_the_seed_and_nothing_else(repo, db):
    """The control on the cost: the reconciliation is reached only on a refusal.

    `loop.land_work` tries the seed first, exactly as before, and computes a
    conceded base only when ``git apply`` has already said no. An ordinary
    item, whose run root did not move, must therefore never reach
    `repo.reconciled_base` at all: not one extra git call, and no way for a
    conceding base to change what an item that was landing fine already lands.
    """
    conn, path = db
    item = "i_eeeeeeeeeeee"
    _mk_item(conn, item, verify=("test -f quiet.txt",))
    calls: list[tuple] = []
    real = repo_module.reconciled_base

    def counting(*args):
        calls.append(args)
        return real(*args)

    repo_module.reconciled_base = counting
    try:
        assert _run(
            conn, path, item, repo,
            Worker(lambda tree: (tree / "quiet.txt").write_text("q\n", encoding="utf-8")),
        ) == "done"
    finally:
        repo_module.reconciled_base = real
    assert calls == []


# --- the transport-abandon landing, which had no handler at all --------------


def test_seed_a_transport_abandon_that_will_not_apply_is_dropped_not_crashed(repo, db):
    """The same hazard on the path that could not report it.

    SPEC.md §4, 1b-8: a transport-exhausted abandon lands its partial work
    unverified so the next attempt resumes rather than restarts. That landing
    is the same `git apply` as the land phase's, and it was the one with no
    ``except`` around it, and a `repo.TransferConflict` there leaves `run_item`
    entirely and takes `lifecycle._drive_batch` and the run with it. Before the
    split it could not happen (the work was already in the run root); with an
    agent writing to the run root mid-work it can, and weather is the one
    thing SPEC.md §4 is emphatic must never cost more than a retry.

    So: the partial work is dropped, the abandon is still an abandon, the
    counter is untouched, and the run is still alive to retry.
    """
    conn, path = db
    item = "i_ffffffffffff"
    _mk_item(conn, item, verify=("test -f half.txt",))

    class DiesAfterDivergingTheRunRoot:
        def run_step(self, item_id, worktree, payload):
            if payload.step == "PREPARE":
                return _note("plan")
            (Path(worktree) / "half.txt").write_text("the item's\n", encoding="utf-8")
            (repo / "half.txt").write_text("something else's\n", encoding="utf-8")
            raise loop.TransientBackendError("the weather")

    state = loop.run_item(
        conn, path, item, FauxBackend(script=[]), repo, now=NOW,
        executor=DiesAfterDivergingTheRunRoot(), sleep=lambda _: None,
    )
    assert state == "transport_exhausted"
    outcome, error = _last_attempt(conn, item)
    assert outcome == "abandoned"
    assert error.startswith(loop.TRANSPORT_EXHAUSTED)
    # Nothing was forced over the run root's copy, and no worktree survived.
    assert (repo / "half.txt").read_text(encoding="utf-8") == "something else's\n"
    assert _registered_worktrees(repo) == []
    assert not isolation.work_tree_dir(repo, item).exists()
