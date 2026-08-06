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
Every run authored before this existed is serial by default, which is the
direction a mistake should fail in.

Build items were refused outright until 2026-08-02, on the ground that their
whole purpose is to change the shared tree and a build item confined to a
scratch directory has not built anything. That ground is still true and it was
never an argument against concurrency: it is an argument against *this*
isolation unit, which PARALLEL-BUILD.md §1 says was read for a year as an
argument against the goal. Stage 2 admits build items by giving them the other
unit: a worktree for the work, the run root for the landing, one at a time at
a barrier (`LandingOrder`). It adds the one condition that unit needs, which
is that the item declares what it touches (`_eligible`). A build item confined
to a scratch directory still has not built anything, and nothing here does
that to one.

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
leaves the part directory to inquiry items, which is what it is for; and
because the choice is one predicate, a batch is all of one kind or the other
and the two units never meet in flight (`parallel_batch`).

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

import os
import shutil
import sqlite3
import sys
import threading
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from pathlib import Path

from plimsoll import assumptions, audit, blocked, capacity, db, events, findings
from plimsoll.events import append_event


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


def is_harness_document(path: str) -> bool:
    """Is this repo-relative path one of the four the harness writes itself?

    The one predicate both escape reports ask, rather than the membership test
    each was written with. `part_escapes` below had the exclusion from the day
    it was written and `loop.run_item`'s post-commit scope diff never got it,
    which is the drift a shared list invites and a shared *question* does not:
    a list can be consulted by one caller and forgotten by another, and the
    only way to notice is to read both. Run ``r_bb72cd6e0801`` raised eight
    ``scope.exceeded`` events and seven of them named ``DEVLOG.md`` and nothing
    else; ``r_43aca2c63ab3`` raised five, all of them ``DEVLOG.md`` alone.

    What makes the answer the same on both paths: whatever put one of these
    files in an item's footprint, its *committed* content is the harness's.
    `loop.run_item` re-renders DEVLOG.md whole from the ``devlog`` table after
    the footprint is captured and before the commit is made, and the other
    three render from their own tables the same way. An agent that keeps the
    log by hand (which agents do, in the worktree they are handed, and which is
    how the file reaches the run root at all) has its text replaced before
    anything is committed. So the file named in the report is never the work
    the report claims it is, on either path.

    A path an item's declared scope covers never reaches this question: the
    matcher has already accepted it. This only ever drops a *reported* name.
    """
    return path in HARNESS_DOCUMENTS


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
        if not path.startswith(prefix) and not is_harness_document(path)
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
    """Whether this item runs isolated in its own **directory**.

    This is the part-directory question, not the concurrency question, and
    since stage 2 the two are no longer the same. A parallel *build* item runs
    concurrently and is not confined to ``parts/<id>/``: its deliverable is a
    diff to the repository, so it gets the worktree unit instead (see this
    module's docstring on why the two units are not rivals). ``is_concurrent``
    below answers "may this run beside its siblings"; this one answers "is its
    output confined to a directory inside the shared tree", and the answer for
    a build item is still no, exactly as it was before stage 2.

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


def _eligible(parallel: object, kind: str, has_scope: bool) -> bool:
    """Whether a ``(parallel, kind, has_scope)`` row may run beside siblings.

    One place, because the dispatcher and the single-item predicate disagreeing
    is how ``a5c13d0``'s bug happened: a column one half of the system honoured
    and the other quietly ignored.

    An **inquiry** item needs nothing but the flag; its isolation is the part
    directory and its scope declaration is not what makes it safe.

    A **build** item needs the flag *and* a declared scope (PARALLEL-BUILD.md
    stage 2). The flag on a build item is a claim that this work is safe to do
    while siblings do theirs, and an item that declares no scope has made that
    claim in a form nothing can check, report on, or refuse. Three concrete
    things go missing with the declaration: `loop._verify_artifacts` cannot
    tell the harness's own verify droppings from the item's deliverables and so
    commits them; the post-commit `scope.exceeded` diff, which at stage 2 is
    the operator's only account of what an item touched versus what it said it
    would, is not emitted at all; and `plan.validate_dependency_justification`
    treats an unscoped item as saying nothing, so a checklist can assert
    independence and duck the check that tests it in the same stroke. Refusing
    at freeze costs one PLAN call; refusing here is the belt to that brace, for
    a row written before this rule existed or by hand.
    """
    return bool(parallel) and (kind == "inquiry" or (kind == "build" and has_scope))


def is_concurrent(conn: sqlite3.Connection, item_id: str) -> bool:
    """Whether this item may run at the same time as its siblings.

    The dispatcher's question. Defensive in the same direction `is_parallel`
    is: an item we cannot read is serial.
    """
    row = conn.execute(
        "SELECT parallel, kind,"
        " EXISTS (SELECT 1 FROM item_scope WHERE item_id = item.id)"
        " FROM item WHERE id = ?",
        (item_id,),
    ).fetchone()
    return False if row is None else _eligible(row[0], row[1], bool(row[2]))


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


def _events_file(conn: sqlite3.Connection) -> Path | None:
    """Where this connection's run writes its event stream, or None.

    `parallel_batch` is called by `lifecycle.run_loop` with the connection and
    the run id and nothing else, and the narrowing has to be recorded from
    inside it, where the two bounds actually meet. Rather than thread a path
    down through a caller this module does not own, the file is derived the
    way `db.reconnect` derives the database: the state dir holds both, so the
    events file is the database file's neighbour.

    ``None`` for an in-memory database, which has no state dir and therefore
    no stream to append to. Nothing in a run reaches here that way.
    """
    row = conn.execute("PRAGMA database_list").fetchone()
    filename = row[2] if row else ""
    return Path(filename).with_name(events.EVENTS_FILENAME) if filename else None


def _record_narrowing(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    eligible: int,
    workers: int,
    limit: int,
    reason: str | None,
) -> None:
    """Write down that a batch was cut, by which bound, and to what.

    Until this existed the narrowing was a line on stderr and nothing else. A
    reader of a finished run could see from the run-start capacity pin that a
    run *could* have been narrowed and never that it *was*, and the two bounds
    that can cut a batch are not the same fact: ``--max-parallel`` is the
    operator's ceiling and `capacity.affordable_workers` is the machine's, and
    an operator who cannot tell them apart cannot act on either. It matters
    most at ``workers`` of 1, where the batch is dropped and the items run one
    at a time: a parallel run that quietly went serial is otherwise
    indistinguishable from a run that had no parallel items, which is exactly
    the condition PARALLEL-BUILD.md's M1 flake fires under.

    **It rides ``loop.heartbeat``, on a field.** The ``type`` CHECK is
    generated from ``db.EVENT_TYPES``, so a new type is a migration; SCHEMA.md
    §3 has taken the field route three times already (``plan.frozen``'s
    ``growth``, ``run.started``'s ``capacity``, ``item.state_changed``'s
    ``landing``). The carrier is the right one rather than merely the
    available one: the loop already beats at every control poll, the item
    boundary included, and a batch is dispatched at that same boundary, so
    this is the loop saying what it decided where it was already saying it was
    alive. The pid is the loop's own, so the beat is a true beat and the
    liveness readers (`detached.last_heartbeat`, `progress`) take it as one.

    Absent means not narrowed. Nothing is written when the batch got every
    eligible item, so the silence stays worth reading.
    """
    path = _events_file(conn)
    if path is None:
        return
    if reason is None:
        bound = "operator"
    elif eligible > limit:
        bound = "both"
    else:
        bound = "capacity"
    append_event(
        conn,
        path,
        run_id,
        "loop.heartbeat",
        data={
            "pid": os.getpid(),
            "narrowing": {
                "eligible": eligible,
                "workers": workers,
                "bound": bound,
                "limit": limit,
                "reason": reason,
            },
        },
    )


def eligible_run(conn: sqlite3.Connection, run_id: str) -> list[str]:
    """The ready items at the head of the queue that may run together, in order.

    The unbounded answer: neither ``--max-parallel`` nor the machine's memory
    has been applied. `parallel_batch` narrows this to the number of *workers*;
    `lifecycle.run_loop` dispatches this whole run to those workers, because
    the two numbers stopped being the same the moment a worker could hand its
    landing over and pick up the next item (`LandingOrder.defer`). Six eligible
    items and four workers is now four model sessions at a time over six items,
    where before it was four items and then, separately, two.

    Stops at the first item that may not join: a serial item, an item of a
    different kind, an item with no declared scope. See `parallel_batch` for
    why each of those ends the run rather than being skipped over.
    """
    rows = conn.execute(
        "SELECT i.id, i.parallel, i.kind,"
        " EXISTS (SELECT 1 FROM item_scope s WHERE s.item_id = i.id)"
        " FROM item i WHERE i.run_id = ? AND i.state = 'ready' ORDER BY i.ordinal",
        (run_id,),
    ).fetchall()
    eligible: list[str] = []
    head_kind: str | None = None
    for item_id, parallel, kind, has_scope in rows:
        if not _eligible(parallel, kind, bool(has_scope)):
            break
        if head_kind is None:
            head_kind = kind
        elif kind != head_kind:
            break
        eligible.append(item_id)
    return eligible


def parallel_batch(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    limit: int = DEFAULT_MAX_PARALLEL,
) -> list[str]:
    """How many workers this dispatch gets, named as the items they start with.

    Since `LandingOrder.defer`, this is the *width* rather than the whole of
    what will run: `eligible_run` is the set of items dispatched, this is how
    many of them are in flight at once, and `lifecycle.run_loop` composes the
    two. Everything below is unchanged, including which items are eligible and
    every narrowing it records — those were always statements about how many
    model sessions may run together, and that is exactly what this still is.

    Deliberately all-or-nothing on the head of the queue. Mixing a serial item
    into a parallel batch would put a whole-tree ``git add -A`` alongside
    workers writing files, which is the exact corruption this module exists to
    prevent. So: if the lowest-ordinal ready item is parallel, take the
    parallel run of ready items; otherwise the caller runs one item serially,
    exactly as before.

    **One kind per batch** (PARALLEL-BUILD.md stage 2). The run stops at the
    first item of a different kind as well as at the first serial one, because
    the two isolations do not mix in flight. A parallel inquiry item writes
    into ``parts/<id>/`` *in the run root*, throughout its work phase; a
    parallel build item's landing runs that item's verify in the run root, at
    the barrier, and §2's measurement is that a sibling **editing** the tree
    during a verify costs eight extra failures in modules unrelated to the file
    being edited, none of which reads as "a sibling edited the tree". The
    barrier serialises landings against each other; it cannot serialise them
    against an inquiry item's work, which has nowhere else to happen. So the
    two kinds take separate batches, one after the other, and the queue's
    ordinal order decides which goes first.

    **Every cut is recorded** (`_record_narrowing`), not only the one that gets
    logged: the eligible run is counted whole, before either bound is applied,
    because "how many could have run together" is the number both bounds are
    read against and it is not recoverable afterwards from the batch that came
    out. A batch that lost nothing writes nothing.
    """
    if sqlite3.threadsafety < 3:
        # The batch shares one connection across threads. CPython ships
        # sqlite3 compiled SERIALIZED, but a build that does not would corrupt
        # rather than raise, so this is checked rather than assumed. Serial is
        # always correct; parallel on an unserialized driver is not.
        return []
    eligible = eligible_run(conn, run_id)
    # The operator's bound, applied to the whole eligible run rather than
    # stopping the scan at it, so the count the machine's bound is recorded
    # against is what the planner authored and not what --max-parallel left.
    wanted = eligible[:limit]
    reason: str | None = None
    batch: list[str] = []
    if len(wanted) > 1:
        # `limit` counts items; the machine counts megabytes. Nothing in this
        # harness asked what the machine had until 2026-08-01, so an operator
        # passing --max-parallel 8 on a small box would get eight `claude -p`
        # sessions and find out from the OOM killer. Narrowed rather than
        # refused: capacity.affordable_workers never returns zero, because
        # declining to run anything is an outage rather than a safeguard.
        #
        # The megabytes are this target's own, when it has enough of them.
        # `worker_memory` reads the delegate step subtrees recorded against
        # this `state.db` by runs that ended before this one and returns a
        # measured reservation once there are enough, from enough runs; short
        # of that it returns the guess and says so. Read here, at the dispatch,
        # rather than taken from what `run.started` pinned, for the same reason
        # the reading is re-probed here: this function is the one that spends
        # the number, and a value it merely inherited could not be shown to be
        # the value it used. The two agree by construction anyway, since both
        # exclude this run, so both see the same rows for its whole life.
        worker = capacity.worker_memory(conn, exclude_run_id=run_id)
        allowed, reason = capacity.affordable_workers(
            len(wanted), worker_mb=worker.mb
        )
        if reason is not None:
            log(f"narrowing the batch to {allowed}: {reason}")
        batch = wanted[:allowed] if allowed > 1 else []
    # One item dispatched alone is one worker, whether it got there by a bound
    # or by being the only thing ready, so that is what is recorded: the batch
    # is dropped and the caller runs it serially, which is a narrowing to 1 and
    # not an absence of parallelism.
    workers = len(batch) or 1
    if len(eligible) > 1 and workers < len(eligible):
        _record_narrowing(
            conn,
            run_id,
            eligible=len(eligible),
            workers=workers,
            limit=limit,
            reason=reason,
        )
    return batch


# How often a worker waiting at the barrier proves it is alive, in seconds.
# The wait is bounded by a sibling's whole model session, which on this
# project's own build items has a mean of 16.2 minutes (PARALLEL-BUILD.md §3),
# and `progress` calls a loop that has not beaten for `HEARTBEAT_TTL_S` dead
# rather than quiet. So the wait beats; it does not merely block.
LANDING_TICK_S = 5.0


class LandingOrder:
    """The barrier a parallel batch's landings pass through, one at a time.

    PARALLEL-BUILD.md stage 2: *"the landing phase runs in ordinal order at a
    barrier, one item at a time, unchanged from stage 1."* Work happens in
    per-item worktrees and cannot collide; landing happens in the run root and
    would. The whole of the design's safety rests on nothing else touching the
    run root while an item's verify runs there, so what is serialised is the
    entire land phase (apply, verify, gate, DEVLOG, commit, scope diff) and
    not merely the commit. Serialising only the commit would leave two verifies
    running in one tree against each other's half-applied diffs, which §2
    measured at eight extra failures in modules unrelated to the file being
    edited, none of which reads as anything but an ordinary defect.

    **Ordinal order, not completion order.** The item that finishes its work
    first does not necessarily land first: it waits until every item before it
    in the checklist has landed or given up. Completion order would be faster,
    since a landing could overlap a slower sibling's model session where
    ordinal order cannot, and it would cost the property SPEC.md §1 freezes
    the checklist for. In ordinal order the history a run leaves is the checklist
    in checklist order, ``git log`` reads as an index of it, and "4 of 6 done"
    still describes the first four. The cost is bounded: a batch's wall clock
    is the slowest work phase plus every landing, and ordinal order pays that
    in the worst case rather than the average.

    **Mutual exclusion is a consequence, not a second mechanism.** An item may
    proceed only when every item before it has been released, and an item is
    released only after its own landing is over, so the un-released item with
    the lowest ordinal is the only one that can be inside. There is no separate
    lock to keep in step with the ordering, and therefore no way for the two to
    disagree.

    **Release is unconditional and is the caller's ``finally``.** Every way
    `loop.run_item` can end releases, including the endings that never reach a
    landing at all (a pause, a parked credential, a ceiling trip), and
    including an exception on its way to `lifecycle._drive_batch`. An item that
    ends in its work phase never held the barrier and has nothing to give back,
    but it must still stop being something its successors are waiting for, or
    one parked item deadlocks the rest of the batch.

    **The wait is not paid by a worker** (2026-08-03). Run ``r_b03a05f4933d``
    measured what the first version of this class cost: items 2, 3 and 4
    finished their model sessions and then sat inside `loop.run_item` for 16,
    15 and 12 minutes holding a worker slot, waiting for item 1 — which was
    still *working*, not landing — while items 5 and 6 stayed ``ready`` and
    unclaimed for the whole 57 minutes. Landing serially is the deliberate
    property; a worker blocked in a queue is not, and the two were the same
    line of code.

    So the barrier is now a **hand-off**, not a wait. An item whose work is
    done calls `defer` with the callable that finishes it, gives its worker
    back, and is landed later by whoever calls `drain` — in production
    `lifecycle._drive_batch`, on the driver thread. Nothing about *when* an
    item lands changed: `drain` walks ``self._order``, so the landings happen
    in the same order at the same points they did before. What changed is who
    is idle in between, and that a slot freed at the hand-off can start the
    next item in the checklist.

    Three consequences worth stating, because each is a property somebody
    could reasonably fear was traded away:

    - **Ordinal order is stronger, not weaker.** It used to be a rule every
      worker independently obeyed by asking `_blocking`; it is now the order of
      a ``for`` loop over the frozen checklist order. "4 of 6 done" still means
      the first four, and ``git log`` is still the checklist read backwards.
    - **One landing at a time is stronger, not weaker.** There is one lander,
      so the property is structural rather than derived from every worker
      releasing correctly.
    - **What a deferred item *is* has a name already.** It is in ``verifying``,
      with `loop._landing_reason`'s existing sentence on its state change, and
      there is no ninth ``item.state`` for "finished but not landed" because
      ``verifying`` is exactly that and always was: the harness owns the item,
      the model does not, and the receipt has not been earned. `queue.reclaim_stale`
      sweeps ``running`` only, so a claim nobody is beating for cannot be taken
      away from an item queued to land.

    **`hold` is the one genuinely new mechanism**, and it is a lock rather than
    an ordering. A worker that starts an item while a sibling is landing would
    seed its worktree (`repo.open_work_tree`) from a run root holding that
    sibling's applied-but-unverified diff, and that half-tree would become the
    base of its own landing patch. Before deferral this could not happen: every
    worktree in a batch was opened before any landing began. So the lander
    holds this for the whole of each landing and `loop.run_item` takes it for
    the moment it seeds. The cost is bounded by one landing and is paid by a
    worker that would otherwise not have started at all.
    """

    def __init__(self, order: Iterable[str]) -> None:
        self._order = tuple(order)
        self._position = {item_id: n for n, item_id in enumerate(self._order)}
        self._released: set[str] = set()
        # item -> the callable that finishes its landing, parked here between
        # the worker that produced it and the lander that runs it.
        self._pending: dict[str, Callable[[], str]] = {}
        self._outcomes: dict[str, str] = {}
        self._errors: dict[str, BaseException] = {}
        self._cv = threading.Condition()
        # Held for the whole of a landing; taken briefly by a worker seeding a
        # worktree. Not the barrier: the barrier orders landings against each
        # other, and this excludes a landing from a tree being copied out of.
        self._floor = threading.Lock()

    def _blocking(self, item_id: str) -> tuple[str, ...]:
        """Items before ``item_id`` that have not landed or given up yet.

        An id this barrier has never heard of sorts last, which is the
        conservative direction: it waits for everybody rather than cutting in.
        """
        cut = self._position.get(item_id, len(self._order))
        return tuple(i for i in self._order[:cut] if i not in self._released)

    def pending_before(self, item_id: str) -> tuple[str, ...]:
        """Who ``item_id`` would have to wait for, read without waiting."""
        with self._cv:
            return self._blocking(item_id)

    def defer(self, item_id: str, land: Callable[[], str]) -> None:
        """Hand this item's landing over, and give the worker slot back.

        ``land`` is everything `loop.run_item` would have done after the
        barrier and everything its ``finally`` owed: the land phase, the
        worktree, the rollback of a landing that did not commit, and the
        `release`. It is called by `drain`, once, on the lander's thread, and
        what it returns is the item's final state.

        Called *after* the item has been moved to ``verifying`` with the reason
        that says what it is waiting for, so an operator reading the event
        stream sees the hand-off, not a gap.
        """
        with self._cv:
            self._pending[item_id] = land
            self._cv.notify_all()

    def release(self, item_id: str) -> None:
        """Stop being something the rest of the batch is waiting for.

        Idempotent, and never raises: it runs in a ``finally``, where a failure
        would turn a recorded park into a crash and strand every sibling.
        """
        with self._cv:
            self._released.add(item_id)
            self._cv.notify_all()

    def hold(self) -> AbstractContextManager[None]:
        """Exclude a landing for as long as the caller is reading the run root.

        One caller, `loop.run_item`, for the one operation that copies the run
        root out of itself: seeding a work worktree. See the class docstring.
        """
        return self._floor

    def outcome(self, item_id: str) -> str | None:
        """The final state `drain` got out of this item's landing, if it landed."""
        with self._cv:
            return self._outcomes.get(item_id)

    def outcomes(self) -> dict[str, str]:
        """Every landed item's final state, by item."""
        with self._cv:
            return dict(self._outcomes)

    def errors(self) -> dict[str, BaseException]:
        """Landings that raised, by item. Empty is the normal case."""
        with self._cv:
            return dict(self._errors)

    def _claim_next(
        self,
        item_id: str,
        tick: Callable[[], object] | None,
        poll_s: float,
    ) -> Callable[[], str] | None:
        """Wait until ``item_id`` has handed over a landing, or will never.

        ``tick`` is called while waiting and its return value discarded. It is
        the run driver's control poll, which beats the loop's heartbeat: the
        lander waiting on the slowest item's model session is the longest this
        harness is ever deliberately idle, and an idle loop that stops beating
        is indistinguishable from a dead one. The verb the poll returns is
        deliberately not acted on here: an item that has finished its work and
        is queued to land is past the point where a pause can abandon it
        cheaply, and the next poll after the landing is where the operator's
        verb is answered.
        """
        while True:
            with self._cv:
                if item_id in self._pending:
                    return self._pending.pop(item_id)
                if item_id in self._released:
                    return None
                self._cv.wait(poll_s)
                if item_id in self._pending:
                    return self._pending.pop(item_id)
                if item_id in self._released:
                    return None
            if tick is not None:
                tick()

    def drain(
        self,
        *,
        tick: Callable[[], object] | None = None,
        poll_s: float = LANDING_TICK_S,
    ) -> dict[str, str]:
        """Land every item that has work to land, in ordinal order, one at a time.

        The whole of the barrier's meaning, now said once in one place instead
        of being derived from every worker obeying the same rule: this walks
        the frozen checklist order and does not move to the next item until the
        current one has landed or has told the barrier it never will.

        A landing that *raises* is recorded and the walk continues, because
        "nothing is cancelled when one item fails" is the batch's stated
        policy (`lifecycle._drive_batch`) and it would be odd for the lander to
        be the one place that abandons the rest. The caller re-raises after
        collecting; see `errors`.
        """
        for item_id in self._order:
            land = self._claim_next(item_id, tick, poll_s)
            if land is None:
                continue
            with self._floor:
                try:
                    self._outcomes[item_id] = land()
                except Exception as exc:  # noqa: BLE001 — recorded, re-raised by the caller
                    self._errors[item_id] = exc
        return dict(self._outcomes)
