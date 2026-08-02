"""Per-item isolation: what makes two items safe to run at the same time.

The state layer has always been shaped for concurrency — `claim_id`,
`heartbeat_at`, `reclaim_stale`, a real dependency DAG, and `promote_ready`
promoting every eligible item at once — while the driver ran one item at a
time. The obstacle was never the queue. It was the worktree: three operations
in `loop.run_item` are whole-tree operations that would corrupt a sibling's
work outright.

``git add -A`` before each commit would sweep a sibling's half-finished files
into the wrong item's commit. ``receipts.worktree_sha`` hashes the whole tree,
so a sibling saving a file between an item's verify and its gate silently
expires a receipt that was honestly earned. And ``reset_worktree`` runs
``git reset --hard`` and ``git clean -fd`` on every retry, which would delete
a concurrent item's work with no trace that it ever existed.

A git worktree per item would fix all three and costs a checkout per item,
plus merge conflicts as a brand new failure mode the harness has no concept
of. The cheaper unit is a directory: a parallel item writes only inside
``parts/<item_id>/``, and the three operations above are scoped to it. An item
that needs to work on a shared document copies it in and edits the copy; the
join item that depends on the parallel set reads their directories and
produces the merged artifact. That join is an ordinary DAG node — `item_dep`
already expresses it — so nothing new is needed to express "then triage".

Confining the commit to the directory means anything written outside it is
committed by nobody. Until 2026-08-02 that was also *silent*: the write never
reached the staged name-list, so the scope diff could not report it either,
and the next worktree reset deleted it with no event, file or report that it
had existed. Both doors are now shut. The harness-owned tool loop refuses the
write at the moment it is attempted (`loop._dispatch_tool`), and every path is
checked against `part_escapes` at commit time, which is the only door the
delegate path has: `claude -p` owns its own tool loop and writes files the
harness never sees until they are on disk.

Commits are serialised rather than removed. Only one thread is inside git at a
time, which keeps SPEC.md §9's tick-and-commit a single atomic claim and keeps
one item equal to one commit. Serialising the commit is cheap; serialising the
work is the thing worth avoiding.

**Parallel is opt-in and per item** (`item.parallel`, schema v14, default 0).
Build items are refused outright: their whole purpose is to change the shared
tree, and a build item confined to a scratch directory has not built anything.
Every run authored before this existed is serial by default, which is the
direction a mistake should fail in.

**The second unit: a git worktree for the work phase** (PARALLEL-BUILD.md
stage 1). An item that is *not* confined to a part directory does its PREPARE
and EXECUTE in `work_tree_dir(root, item_id)` and lands in the real tree
afterwards (`repo.transfer`, `loop._land_phase`). The two units do not overlap
and are chosen by one predicate:

    scope_of(...) is not None  ->  parts/<item_id>/, no worktree
    scope_of(...) is None      ->  a worktree, no part directory

That is deliberately the *same* question `scope_of` already answers, so there
is never a moment where an item has both or neither. They are not two rival
isolations racing to become the one: they isolate different things. A part
directory isolates an item's **output** inside the shared tree, because a
parallel inquiry item's deliverable is a directory a later join item reads —
so it must be visible to its siblings, and a worktree would hide it. A
worktree isolates an item's **work** from the tree that holds the harness's
own database, documents and verify commands, because a build item's
deliverable is a diff to the repository itself — so it must not be visible
until it has been verified. Stage 2 gives build items the worktree unit and
leaves the part directory to inquiry items, which is what it is for.

The worktree lives under the state dir (``<root>/.plimsoll/worktrees/<id>``),
which carries a self-ignoring ``.gitignore`` (`db.ensure_state_dir`, contents
``*``). So the real tree's ``git add -A``, its ``receipts.worktree_sha`` and
its ``git clean -fd`` are all blind to it: a nested checkout inside the run
root that no whole-tree operation can see, stage or delete. `repo` holds the
git verbs (`open_work_tree`, `close_work_tree`, `transfer`); the naming and
the policy above are here, because this is the module that decides what an
item is allowed to touch.
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import threading
from collections.abc import Iterable
from pathlib import Path

from plimsoll import assumptions, audit, blocked, capacity, db, findings


def log(message: str) -> None:
    """A narrowing an operator can see. Silent capacity limits are the same
    lie as a silent cap on a list: the result looks like a decision the
    planner made rather than one the machine forced."""
    print(f"plimsoll: {message}", file=sys.stderr, flush=True)


PARTS_DIRNAME = "parts"

# Where the per-item work worktrees live, relative to the state dir. Under
# `.plimsoll/` rather than beside it, because that directory ignores itself
# (`db.ensure_state_dir` writes a `.gitignore` of `*`), so a checkout placed
# here is invisible to every whole-tree operation the real tree runs — the
# staging `git add -A`, `receipts.worktree_sha`, and `git clean -fd`, which
# takes ignored files only with `-x` and is never given it. Placing it outside
# the run root instead would need a second cleanup story for a directory
# nothing in the run knows about; here, `git worktree list` and a directory
# listing agree.
WORKTREES_DIRNAME = "worktrees"

# One thread inside git at a time, process-wide. git's index is a single file
# with its own lock, and two concurrent `git add` calls against one repo fail
# or interleave; neither is a thing to discover during a run. Held for the
# whole add+commit so no other item can stage between our add and our commit.
COMMIT_LOCK = threading.RLock()

# Default limit on concurrent items. Not a throughput knob: each parallel item
# is a whole `claude -p` session on the delegate path, so this bounds how many
# sessions one run has open at once, and how many failures an operator has to
# read at the same time.
#
# Not called a ceiling, and not one. SPEC.md §5's ceiling is spend, it is what
# the operator sets to make an unbounded open run safe to walk away from, and
# it alerts rather than stops (`bounds.py`). This is a count of work the
# planner authored, it is then narrowed by what the machine can take
# (`capacity.affordable_workers`, below), and neither of those is money. Three
# different bounds meet in this one dispatch and reading any of them as the
# others is how an operator ends up believing a run inside its budget is a run
# with room to work in.
DEFAULT_MAX_PARALLEL = 4


# The run root's own documents, written by the harness while an item runs and
# so dirty in the worktree at the moment a parallel item commits. SPEC.md §7's
# artifact table owns all four: `loop.run_item` records the item's own DEVLOG
# entry and re-renders the file, `plimsoll finding` and `plimsoll assumption`
# are the recorders an inquiry item is told to use (the step prompt's findings
# block), and BLOCKED.md is re-rendered whenever any item parks. None of them is
# the item's own writing, so counting them as escaped work would fire the report
# on every parallel item and teach an operator to ignore the one event that
# means something. That a parallel item's scoped commit never takes these
# either is a real and separate gap: the next serial item's `git add -A`
# sweeps them up, and a serial retry's `git reset --hard` reverts them. What
# that gap costs has changed for DEVLOG.md, which is a rendering of the
# `devlog` table since schema v18: the entry itself is durable, the next
# render restores it whole, and the COMMIT gate asks the table, so a reverted
# file no longer fails the item that wrote it. FINDINGS.md and ASSUMPTIONS.md
# have the same property through their own tables, and so does BLOCKED.md. The
# gap that remains is which commit the file rides in, not whether the record
# survives.
HARNESS_DOCUMENTS = frozenset(
    {
        audit.DEVLOG,
        blocked.BLOCKED_FILENAME,
        findings.FINDINGS_FILENAME,
        assumptions.ASSUMPTIONS_FILENAME,
    }
)


def part_escapes(paths: Iterable[str]) -> tuple[str, ...]:
    """Of ``paths`` (repo-relative, POSIX), the ones no item's commit will take.

    A parallel item's commit is scoped to ``parts/<item_id>`` and so is the
    reset that follows a failed attempt. Everything under ``parts/`` therefore
    belongs to some item and gets committed by it; everything else, written by
    a parallel item, is committed by nobody. It survives in the worktree until
    the next serial item's ``git add -A`` claims it under the wrong item's
    name or the next ``reset_worktree`` deletes it, and until this function
    existed neither outcome left an event, a file or a line of report behind.

    Deliberately blind to *which* part directory a path is under. While a
    batch runs, a sibling's half-written files are legitimately dirty under
    their own directory, and nothing in the tree can tell those apart from our
    agent writing into a sibling's directory. That failure is the
    interleaving one, not the silent-loss one, and it is `stage_all`'s scoped
    commit that prevents it.
    """
    prefix = f"{PARTS_DIRNAME}/"
    return tuple(
        path
        for path in paths
        if not path.startswith(prefix) and path not in HARNESS_DOCUMENTS
    )


def part_dir(root: str | Path, item_id: str) -> Path:
    """Where this item may write. Relative to the run root, inside the repo."""
    return Path(root) / PARTS_DIRNAME / item_id


def part_pathspec(item_id: str) -> str:
    """The item's directory as a git pathspec, POSIX separators always."""
    return f"{PARTS_DIRNAME}/{item_id}"


def work_tree_dir(root: str | Path, item_id: str) -> Path:
    """Where this item's work phase runs, when it gets a worktree at all.

    Named after the item although the directory's life is one attempt: the
    name has to identify what would be found there after a crash, and "the
    item that was mid-flight" is that. Nothing resumes into it — SPEC.md §4's
    resume is of the model's written *content*, which `loop.run_item` lands in
    the run root before it releases the claim.

    The last path component is the item id, which is also the name
    ``git worktree`` records under ``.git/worktrees/``. Item ids are unique
    per repository (`i_<12 hex>`), so two items never contend for one entry,
    and a retry reuses the name after the previous attempt gave it back.
    """
    return db.state_dir(root) / WORKTREES_DIRNAME / item_id


def ensure_ignored_state_dir(root: str | Path) -> Path:
    """Give ``root`` a state dir that ignores itself, and return it.

    `db.ensure_state_dir` writes the ``.gitignore`` of ``*``; this is only the
    two-line wrapper that resolves *which* directory, so that both trees in
    the work/land split can be given one. Both need it, for reasons that are
    mirror images:

    - **The run root** needs it before a checkout appears underneath, or its
      own ``git add -A`` stages the work worktree as a gitlink and the item's
      commit carries a bare ``Subproject commit`` line. That is not
      hypothetical: it is what ``test_events_emitted_for_verify_and_commit``
      reported the first time this directory was made with a plain ``mkdir``.
    - **The work worktree** needs it because the file is untracked in the run
      root — it ignores itself, so no checkout carries it — and a worktree
      without it treats ``.plimsoll/`` as ordinary content. An agent writing
      there would have its file picked up by `repo.content_tree` and applied
      into the run root's *state* directory, on top of the run's database.
      Found by ``test_land_phase.py``'s T6 control, which is the only test
      that writes where the hand-off is supposed to be blind.

    A run root the harness has opened a database on already has the file;
    a run root that keeps its state elsewhere (every test fixture) does not.
    """
    return db.ensure_state_dir(db.state_dir(root))


def ensure_work_tree_dir(root: str | Path) -> Path:
    """Make the parent the work worktrees live in, ignoring itself first."""
    target = ensure_ignored_state_dir(root) / WORKTREES_DIRNAME
    target.mkdir(parents=True, exist_ok=True)
    return target


def is_work_tree_dir(root: str | Path, candidate: str | Path) -> bool:
    """Whether ``candidate`` is one of this run root's own work worktrees.

    Used by `safety.assert_not_main_checkout` to tell the harness's own
    administrative state apart from the operator's linked worktrees. The test
    is containment in the state dir rather than a name prefix: a name is a
    convention an operator could accidentally match, and the directory is
    ours by construction.
    """
    home = (Path(root) / db.STATE_DIR / WORKTREES_DIRNAME).resolve()
    legacy = (Path(root) / db.LEGACY_STATE_DIR / WORKTREES_DIRNAME).resolve()
    candidate = Path(candidate).resolve()
    return any(
        candidate == owner or owner in candidate.parents for owner in (home, legacy)
    )


def is_parallel(conn: sqlite3.Connection, item_id: str) -> bool:
    """Whether this item runs isolated in its own directory.

    Read defensively: a row from a database predating the column has no such
    key, and serial is the safe answer for anything we cannot ask.
    """
    row = conn.execute(
        "SELECT parallel, kind FROM item WHERE id = ?", (item_id,)
    ).fetchone()
    if row is None:
        return False
    parallel, kind = row
    return bool(parallel) and kind == "inquiry"


def ensure_part_dir(root: str | Path, item_id: str) -> Path:
    """Create the item's directory before it runs, so it always has one."""
    target = part_dir(root, item_id)
    target.mkdir(parents=True, exist_ok=True)
    return target


def reset_part(root: str | Path, item_id: str) -> None:
    """Discard a failed attempt's debris, scoped to one item.

    The serial equivalent is ``git reset --hard && git clean -fd``, and the
    meaning is identical: a retry starts from a known state rather than from
    whatever the failed attempt left, which could make the retry's verify pass
    spuriously. What differs is the blast radius. Run against the whole tree
    while a sibling is working, it would delete that sibling's files outright.
    """
    target = part_dir(root, item_id)
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)


def scope_of(conn: sqlite3.Connection, root: str | Path, item_id: str) -> Path | None:
    """The subtree an item's receipts and commits are confined to, or None.

    ``None`` means the whole worktree: the serial case, unchanged.
    """
    if not is_parallel(conn, item_id):
        return None
    return part_dir(root, item_id)


def parallel_batch(
    conn: sqlite3.Connection, run_id: str, *, limit: int = DEFAULT_MAX_PARALLEL
) -> list[str]:
    """Ready items that may run together, or [] if the next one may not.

    Deliberately all-or-nothing on the head of the queue. Mixing a serial item
    into a parallel batch would put a whole-tree ``git add -A`` alongside
    workers writing files, which is the exact corruption this module exists to
    prevent. So: if the lowest-ordinal ready item is parallel, take the
    parallel run of ready items; otherwise the caller runs one item serially,
    exactly as before.
    """
    if sqlite3.threadsafety < 3:
        # The batch shares one connection across threads. CPython ships
        # sqlite3 compiled SERIALIZED, but a build that does not would corrupt
        # rather than raise, so this is checked rather than assumed. Serial is
        # always correct; parallel on an unserialized driver is not.
        return []
    rows = conn.execute(
        "SELECT id, parallel, kind FROM item"
        " WHERE run_id = ? AND state = 'ready' ORDER BY ordinal",
        (run_id,),
    ).fetchall()
    batch: list[str] = []
    for item_id, parallel, kind in rows:
        if not (parallel and kind == "inquiry"):
            break
        batch.append(item_id)
        if len(batch) >= limit:
            break
    if len(batch) <= 1:
        return []
    # `limit` counts items; the machine counts megabytes. Nothing in this
    # harness asked what the machine had until 2026-08-01, so an operator
    # passing --max-parallel 8 on a small box would get eight `claude -p`
    # sessions and find out from the OOM killer. Narrowed rather than refused:
    # capacity.affordable_workers never returns zero, because declining to run
    # anything is an outage rather than a safeguard.
    allowed, reason = capacity.affordable_workers(len(batch))
    if reason is not None:
        log(f"narrowing the batch to {allowed}: {reason}")
    return batch[:allowed] if allowed > 1 else []
