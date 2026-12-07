"""Per-item loop — PREPARE → EXECUTE → COMMIT, fresh session per step (core-plan #11).

SPEC.md §4's biggest single change: each step gets a **fresh session with an
explicit context payload**. The step declares what it needs; the harness
assembles it. Leak-proofing is a property of construction, not discipline —
``run_step`` builds a new ``Turn`` from nothing but the payload's rendered
text, so a large read in PREPARE dies with PREPARE's session and cannot be
re-billed by every later call (fractal measured that tax at 10×).

The payload's pinned set (§4, exempt from any future condenser): the frozen
goal, the current item with its verify and state, and the open blocked items.
Step-specific carry is an explicit string — EXECUTE gets PREPARE's returned
note, never its transcript; COMMIT gets the staged diff stat, the verify
outcome and EXECUTE's returned note, and no transcript either. COMMIT starts a
fresh session on the delegate routes as well as this one, which is measured
rather than assumed: `step_tools.CONTINUES_SESSION` carries the two runs and
the arithmetic.

No REVIEW step: PLAN.md §5 ships three steps in 1a, deliberately. The COMMIT
session summarizes for the commit body; the git commit itself is made
mechanically by the harness, citing the item id, as ``plimsoll``
and never signed (SPEC.md §9, core-plan #13).

One conditional fourth step, REPAIR (2026-12-07, `plimsoll.repair`). It is not
a REVIEW and judges nothing: it runs only after the harness's own verify has
failed against work that finished, hands the model that failure and the tree
it built, and is followed by the whole verify sequence again. A pass there is
an ordinary pass and a failure is the ordinary recorded failure, reset and
retry included. `plimsoll.repair` carries why the reset-on-failure rule
survives it; `_land_phase` is where it is called from.

Bounds (core-plan #14, SPEC.md §3 table + §5) are enforced here at their
seams: ``run_step`` caps tool calls at 25 and requeries at 3 — on either
limit it autosubmits (tells the model the budget is gone and returns its
final text) — and wraps every ``send()`` in the §4 response ladder
(``_send_on_ladder``, 1b-14): bounded backoff for ``TransientBackendError``
(a rate limit is transport weather, never an item attempt), one
condense-and-retry for ``ContextOverflow``, credential rotation for
``AuthFailure`` (exhausted → the item parks ``blocked``), and a recorded
model fallback on repeated hard failure. ``run_item`` refuses to claim past the run's
``ceil(1.5 × items)`` iteration budget and checks the item ceiling after
every step, aborting the item immediately on a trip rather than winding
down through the remaining, more expensive steps (§5). That ceiling is in
whichever unit the run's backend charges in (``bounds.item_ceiling``):
dollars on a metered backend, wall-clock on a subscription one, where the
reported dollars are notional. A trip parks the item ``blocked(sticky)`` —
re-running an item into the same bound is the one response guaranteed not
to work. Garbage tool calls
(unknown tool, malformed arguments) are fed back as tool-result errors and
counted as requeries — "the model produced garbage" is not "the task
failed" — while ``PathEscapesRoot`` stays a hard raise: that is the §8
safety envelope, not model garbage.

Ticks are receipt-gated (core-plan #12): every verify execution writes a
receipt (``plimsoll.receipts``), and ``_tick`` runs only behind a
``check_gate`` verdict of ``ok`` — exit 0 against the tree the verify sequence
closed on and, where defined, a failing negative control. Exit 2 routes to
``blocked(sticky)`` without failing (SPEC.md §3 on-verify rule 1); an
assertion-count drop or a passing control halts the item sticky, because a
retry would just re-run the same lying verify.

Timestamps are parameters, never clocked here (project convention).

**Where the rest of this module lives.** SPEC.md §11 budgets the loop "a hard
line limit" and says to split when it is hit; DIVERGENCES.md D15 recorded that
it had been hit and was getting worse, four fixes in one day having landed here
because this was already where everything was. The seams are the ones the
section comments already named:

- ``plimsoll.loop_errors`` — the ``LoopError`` hierarchy, which the split made
  shared; the bottom of the import graph.
- ``plimsoll.payload`` — §4's pinned set, the prompt rendering, ``_pinned``.
- ``plimsoll.step_tools`` — the tool definitions and the §8 dispatch door.
- ``plimsoll.step`` — ``run_step``: one session, its bounds, the §4 ladder.
- ``plimsoll.repo`` — the mechanical git: reset, stage, commit (§9).
- ``plimsoll.verify`` — running the verify commands and writing their receipts.
- ``plimsoll.attempt`` — what an attempt spent, and every recorded way it ends.
- ``plimsoll.repair``: the REPAIR step. When a failed verify earns one, what
  it is told, and every way it can come to nothing. Written after the split
  and kept out of this module from the start, for D15's reason.

``plimsoll.loop`` remains the address: every name those modules define is
re-exported below, so no caller and no test had to change. ``run_item`` — the
narrative that claims an item, drives the three steps, verifies, gates, ticks
and commits — stays here, because that narrative *is* this module.

**The work/land split** (PARALLEL-BUILD.md stage 1). That narrative is now
told in three functions rather than one, cut at the seam it already had:
``_work_phase`` (PREPARE and EXECUTE, in a per-item git worktree),
``_land_phase`` (apply, verify, gate, DEVLOG, commit, scope diff, in the run
root), and ``run_item``, which claims the item, owns the worktree's lifetime
and hands one phase to the other. The cut is at ``queue.start_verifying``,
which is where the item stops being the model's and starts being the
harness's. `repo` holds the git of both sides; nothing above this module
learns that the work happened somewhere else.
"""

from __future__ import annotations

import dataclasses
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

from plimsoll import (
    assembly,
    audit,
    blocked,  # noqa: F401 — re-export
    bounds,
    isolation,
    memory,
    notes,
    queue,
    receipts,
    repair,
    repo,
    repomap,
    safety,  # noqa: F401 — re-export
    scope,
    survey,
    toolchain,
)
from plimsoll.attempt import (
    TRANSPORT_EXHAUSTED,  # noqa: F401 — re-export
    ItemAttempt,
    _attempt_cost,  # noqa: F401 — re-export
    _is_transport_abandon,
    _prior_attempt,
    _served_model,  # noqa: F401 — re-export
    _tick,  # noqa: F401 — re-export
)
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event
from plimsoll.findings import fence_for  # noqa: F401 — re-export
from plimsoll.interpret import RefusingHumanOverwrite
from plimsoll.loop_errors import (
    EmptyExtraction,
    LoopError,  # noqa: F401 — re-export
    NotReady,
    PathEscapesRoot,  # noqa: F401 — re-export
    UnknownStep,  # noqa: F401 — re-export
    UnknownTool,  # noqa: F401 — re-export
)
from plimsoll.payload import (
    RETRY_OUTPUT_CHARS,  # noqa: F401 — re-export
    STEPS,  # noqa: F401 — re-export
    BlockedEntry,  # noqa: F401 — re-export
    PinnedContext,  # noqa: F401 — re-export
    PriorAttempt,  # noqa: F401 — re-export
    StepPayload,  # noqa: F401 — re-export
    _pinned,
    assemble_payload,
)
from plimsoll.repo import (
    _COMMIT_ENV,  # noqa: F401 — re-export
    HARNESS_AUTHOR_EMAIL,  # noqa: F401 — re-export
    HARNESS_AUTHOR_NAME,  # noqa: F401 — re-export
    CommitInfo,  # noqa: F401 — re-export
    _diff_vs_head,  # noqa: F401 — re-export
    _git,  # noqa: F401 — re-export
    _numstat_totals,  # noqa: F401 — re-export
    _orientation,
    commit_item,
    commit_subject,  # noqa: F401 — re-export
    out_of_part_changes,
    reset_worktree,
    stage_all,
)
from plimsoll.step import (
    _CONDENSE_MARKER,  # noqa: F401 — re-export
    LadderRecord,  # noqa: F401 — re-export
    StepResult,  # noqa: F401 — re-export
    _condense_messages,  # noqa: F401 — re-export
    _extracts_nothing,  # noqa: F401 — re-export
    _refuse_calls,  # noqa: F401 — re-export
    _send_on_ladder,  # noqa: F401 — re-export
    run_step,  # noqa: F401 — re-export
)
from plimsoll.step_tools import (
    READ_FILE_TOOL,  # noqa: F401 — re-export
    STEP_TOOLS,  # noqa: F401 — re-export
    WRITE_FILE_TOOL,  # noqa: F401 — re-export
    _dispatch_tool,  # noqa: F401 — re-export
    _resolve,  # noqa: F401 — re-export
)
from plimsoll.turn import (
    AuthFailure,
    Backend,
    ContextOverflow,  # noqa: F401 — re-export
    ToolCall,  # noqa: F401 — re-export
    TransientBackendError,
    Turn,  # noqa: F401 — re-export
    Usage,  # noqa: F401 — re-export
)
from plimsoll.verify import (
    _run_shell,  # noqa: F401 — re-export
    _text,  # noqa: F401 — re-export
    run_verify,
    shell_for_run,
)

if TYPE_CHECKING:
    from plimsoll.executor import Executor


# --- the per-item loop ------------------------------------------------------


# A shell refusing to run what it was handed, in the words the shells actually
# use. Anchored on the diagnostic's own prefix. Dash writes
# ``sh: 1: Syntax error: "(" unexpected``, bash writes
# ``bash: -c: line 1: syntax error near unexpected token``, zsh writes
# ``zsh:1: parse error near``, so the leading name ending in ``sh`` is what
# separates the shell's complaint from a *program's*. That distinction is the
# whole point: a linter reporting "syntax error" in a file it was asked to
# check is the item's work being judged and must never be read as the harness
# failing to run the check. Python's ``SyntaxError`` has no space and does not
# match either.
_SHELL_CANNOT_RUN = re.compile(
    r"^(?P<line>(?:[^\s:]*/)?[\w.-]*sh(?:\.exe)?[^\n]*?:[ \t]*"
    r"(?:syntax|parse)\s+error\b[^\n]*)",
    re.IGNORECASE | re.MULTILINE,
)


def shell_refused_to_run(output: str) -> str | None:
    """The shell's own words when it could not run the command, else ``None``.

    The signal that separates SPEC.md §3 rule 1's two populations. Exit 2 is
    "preconditions unmet" only if running the command again could one day
    reach 0; a command the shell cannot parse never will, in that shell, on
    any day. Run ``r_d8fd827fa511`` wrote ``diff <(a) <(b)`` and ran it under
    dash, which exits 2 on a parse error, and the harness filed three of them
    as chores an operator could discharge.

    Read from the receipt the verify already wrote (schema v15 stores the
    output for exactly this class of question) rather than by running anything
    again: re-running to classify would execute a command whose defining
    property is that the harness does not understand it, and a second run of
    a verify has side effects the first one's receipt has already been
    written against.

    Conservative by construction. Unrecognised output falls through to
    ``None`` and the item parks as a precondition exactly as it does today,
    because the cost of the two mistakes is not symmetric: calling a real
    unmet precondition unrunnable tells an operator to amend a verify that
    was fine, while missing an unrunnable one leaves today's behaviour, which
    at least has a run's worth of precedent.
    """
    match = _SHELL_CANNOT_RUN.search(output or "")
    return match.group("line").strip() if match else None


def _last_verify_output(conn: sqlite3.Connection, attempt_id: str) -> str:
    """What this attempt's last verify command printed, as the receipt kept it.

    ``run_verify`` stops at the first non-zero command and returns only its
    text and exit code, so the output is reachable solely through the receipt
    it wrote on the way, which is the ordering the receipt gate already
    relies on: every completed execution has written one before the verdict
    is read.
    """
    row = conn.execute(
        "SELECT output_tail FROM receipt WHERE attempt_id = ?"
        " ORDER BY ran_at DESC, rowid DESC LIMIT 1",
        (attempt_id,),
    ).fetchone()
    return (row[0] or "") if row is not None else ""


def _verify_artifacts(
    conn: sqlite3.Connection,
    root: Path,
    item_id: str,
    before: tuple[str, ...],
    item_scope: Path | None,
) -> tuple[str, ...]:
    """Discard what the harness's own verify commands left outside the item.

    Item 1 of run r_bf597934b31e declared the scope
    ``todo/__init__.py, todo/storage.py``, passed, and then had
    ``scope.exceeded`` fired at it naming two ``.pyc`` files. Those were
    written by the item's own third verify, ``python -m compileall -q todo``,
    which the *harness* runs; the harness's ``git add -A`` then swept them into
    the item's commit, so ``git show --stat`` for that commit is DEVLOG.md plus
    two bytecode blobs. Item 5 of the same run got the same event naming a
    ``.pyc`` for a test file another item had written, because its verify ran
    the suite and recompiled it. Three faults from one ordering: the harness
    dirties the tree, commits the dirt, and reports its own footprint as the
    item's overreach.

    The distinguishing fact is not "a verify made it". A verify that builds
    the artefact the item was asked to deliver makes files too, and those must
    still be committed. What separates them is what the item *said it was
    for*: the declared scope, frozen with the checklist. A file that appears
    while the harness is running verify commands and falls outside that
    declaration is the harness's own droppings, not the item's work, and it is
    removed before the commit sees it. A file that appears inside the
    declaration is a deliverable however it came to exist, and nothing here
    touches it.

    Three consequences, all deliberate:

    - An item that declared no scope is left exactly as it was. There is then
      no statement in the system about what the item was supposed to touch, so
      there is nothing to measure a dropping against, and the alternative is a
      blacklist of filename patterns that would be wrong for some project on
      its first day. ``scope.item_patterns`` returning nothing already means
      "nothing to exceed, no event" (`scope.py`); it now also means nothing to
      discard.
    - Only what appeared *after* ``before`` was taken. A file the agent wrote
      in EXECUTE and left outside its scope is genuinely the item's overreach:
      it stays, it is committed, and ``scope.exceeded`` still names it, which
      is the whole of what the 1b-4 diff is for.
    - Serial items only. A parallel item's footprint cannot be read off the
      whole tree, because a sibling writing at the same time appears in
      exactly the same way as a verify's dropping, and deleting a sibling's
      in-flight work is a far worse fault than the one being fixed here. The
      defect does not arise there anyway: a parallel item's commit is scoped
      to ``parts/<item_id>`` (`isolation.part_pathspec`), so a verify writing
      outside it is not committed by anybody. What is left unfixed on that
      path is the reporting half — `out_of_part_changes` can still name a
      verify's dropping as an escape — and closing that needs a footprint
      the harness cannot currently take without a per-item view of the tree.

    **Called before every tree SHA the receipt gate reasons about**, which is
    where the original "after the gate, never before" rule ended up once run
    ``r_b03a05f4933d`` showed what the old placement cost. That rule was
    written against a single call and it was right about that call:
    ``receipts.check_gate`` compares the tree to the SHA the receipt recorded,
    that SHA covers untracked files (`receipts.worktree_sha`), so a discard
    inserted between the receipt and the gate expires a receipt the item
    honestly earned.

    What it missed is that two verify commands take two SHAs, and bytecode
    from the first moves the tree under it before the second has even run. All
    six items of that run exited 0 on every command and were refused ``stale``.
    Neither placement of a single call can fix that; what fixes it is calling
    this *before* each measurement (`verify.run_verify` takes it as ``tidy``)
    and once more before the gate. Then every SHA in play is a tree without
    the harness's droppings in it, and this can no longer expire anything,
    because nothing it removes was ever inside a SHA that was recorded.

    **What this cannot reach, and where that is now handled** (2026-08-04).
    A dropping *inside* the declared scope is not a dropping — a directory
    grant such as ``filters/`` covers the item's own bytecode — so the two
    SHAs above are still two different trees whenever the scope is a
    directory and the verify imports what it tests. Run ``r_bb72cd6e0801``
    item 10 is that shape, and it was refused ``stale`` with every command at
    exit 0, which is the same defect this docstring describes surviving the
    fix that was written for it. Nothing here changed to close it: the gate
    stopped requiring the tree to hold still *during* a verify sequence and
    now measures the tree the sequence closed on (`receipts.check_gate`).

    **What this is still for, now that bytecode never reaches it** (2026-08-05).
    `repo.ensure_artifact_excludes` puts ``__pycache__``, ``*.pyc`` and
    ``.pytest_cache/`` in the run root's ``.git/info/exclude``, so they are
    outside every ``git add`` the harness makes and therefore outside
    ``repo.footprint``, which is what this reads. The three cases that made this
    function get written are all of them bytecode, so the sweep will now find
    nothing on most Python runs. It is not redundant and is not being removed.
    Two reasons, and they are different reasons:

    - The exclusion is a **fixed list of derived-artefact names**, and this is a
      **statement of what the item was for**. A verify that writes a scratch
      file, a coverage report, a log, a ``node_modules/`` or a ``target/`` is
      still the harness dirtying the tree, and none of those is or should be in
      that list. This is the general answer and the exclusion is the specific
      one; the specific one exists because the general one cannot reach a
      dropping *inside* a directory grant, which is the whole of
      ``r_bb72cd6e0801`` and ``r_96187080b710``.
    - The watcher on ``r_96187080b710`` observed that `_unaccounted_writes`
      never saw the bytecode churn only because this ran first, so a newer
      protection was resting on an older one. That is now untrue in the
      direction that matters: bytecode is invisible to `receipts.worktree_sha`
      by exclusion, not by having been deleted in time, so the two checks no
      longer share a dependency on this function's placement.

    Idempotent by construction and safe to call repeatedly: it names the files
    that are on disk now and are not in ``before``, so a second call over a
    tree it has already swept finds nothing and does nothing.
    """
    if item_scope is not None:
        return ()
    patterns = list(scope.item_patterns(conn, item_id))
    if not patterns:
        return ()
    appeared = tuple(p for p in repo.footprint(root) if p not in before)
    return repo.discard(root, scope.out_of_scope(appeared, patterns))


def run_item(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    backend: Backend,
    root: Path,
    *,
    now: int,
    model: str = "faux-1",
    claim_id: str | None = None,
    control: Callable[[], str | None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    executor: Executor | None = None,
    clock: Callable[[], int] | None = None,
    landing: isolation.LandingOrder | None = None,
) -> str:
    """Drive one ready item through the three steps; return its final state.

    ``executor`` is the SPEC.md §16 seam: every step runs through it. When
    ``None`` (every 1a caller), a ``LoopExecutor`` over ``backend``/``model``/
    ``sleep`` is built here, which is exactly the pre-seam behaviour.

    ``control``, when given, is polled before each step and before the verify
    (SPEC.md §7): a ``'pause'`` answer abandons the in-flight work — the open
    attempt ends ``outcome='abandoned'`` with its accumulated usage, the claim
    is released ``running`` → ``ready``, and ``'paused'`` is returned. A
    committed item is never lost because pause is not polled after the tick.
    ``'stop'`` is deliberately NOT honored here — stop finishes the current
    item; the run driver acts on it at the item boundary.

    claim → attempt → (worktree reset when any prior attempt ended — a retry
    starts from the last commit, EXCEPT after a transport-exhausted abandon,
    which resumes the written tree per §4) → PREPARE → EXECUTE → verifying → verify
    (receipts written) → gate → tick + mechanical commit; or exit 2 →
    ``record_precondition_unmet``; gate anomaly → ``record_halt``; anything
    else non-zero (or a stale receipt) → ``record_failure``. One detour, taken
    only when the work phase finished by itself and a verify command then
    failed: ``verifying`` → ``running`` for a REPAIR step on the tree as it
    stands, then ``verifying`` again and the whole verify sequence from its
    first command (`plimsoll.repair`). Bounded by ``run.max_repairs`` per
    attempt, never taken in a gated landing, and when it does not end in a
    passing verify the ending is the ``record_failure`` above, unchanged.

    **Two phases with an explicit hand-off** (PARALLEL-BUILD.md stage 1). The
    line above is cut in half at the verify, which is a seam the narrative
    already had: everything up to ``start_verifying`` is the *work* and
    everything after it is the *landing*. `_work_phase` runs PREPARE and
    EXECUTE in a per-item git worktree (`repo.open_work_tree`); `_land_phase`
    applies what came out of it into the run root (`repo.transfer`) and then
    verifies, gates, records the DEVLOG entry, commits and reports the scope
    diff there, unchanged. This function keeps the narrative and owns the
    worktree's lifetime, which is exactly one call: it is opened after the
    claim and given back in a ``finally``, on every ending and on the way out
    of an exception.

    Nothing about this is visible to an operator, and that is the whole of the
    stage. What it buys is that the model's two sessions stop running in the
    tree that holds the harness's database, its documents and its verify
    commands — the hazard class ``fix/safe-path`` (`396ef35`) closed for
    spawned children and could not close for the agent itself — and that the
    apply-and-verify mechanic every later stage depends on is exercised
    serially, at ``max_parallel=1``, where exactly one item is in flight, the
    base never moves and no conflict is possible by construction.

    **``landing``: the barrier the work/land split was cut for**
    (PARALLEL-BUILD.md stage 2). ``None`` is the serial case and every line
    below behaves as it did at stage 1. Given a `isolation.LandingOrder`, this
    item is one of a batch whose work phases are running at the same time, and
    the whole of everything that touches the run root (the apply, the verify,
    the gate, the DEVLOG entry, the commit, the scope diff) happens while the
    barrier is holding this item and nothing else. That is what makes the
    verify's *cd into the run root* safe: while an item is landing, no sibling
    is applying, committing, resetting or running a verify there, and the
    siblings that are still working are working inside
    ``.plimsoll/worktrees/``, which the run root's own git ignores.

    **The landing is handed over, not waited for** (2026-08-03). This call used
    to block inside ``wait_for_turn`` until its turn came, which meant a worker
    slot was spent on an item that had finished everything a worker is for.
    Run ``r_b03a05f4933d`` paid 16, 15 and 12 minutes of three workers that way
    while two ready items went unclaimed. So the work phase's end is now a
    hand-off: the item moves to ``verifying`` with the same reason it always
    carried, `isolation.LandingOrder.defer` takes the callable that finishes
    it, this returns `LANDING_DEFERRED`, and the worker starts the next item.
    The landing itself is unchanged, happens at the same point in ordinal
    order, and is described in `_deferred_landing`.

    Two things the barrier obliges that the serial path does not:

    - **A landing that does not commit rolls the run root back to HEAD**
      before releasing. Otherwise the failed item's applied-but-unverified
      diff is still lying in the tree when the next item lands on top of it,
      and that item's ``git add -A`` commits it under the wrong item's name.
      The reset is the one `reset_worktree` already performs before a retry,
      moved to the point where "next" means a different item rather than the
      next attempt of this one.
    - **A transport-exhausted abandon does not land its partial work.** SPEC.md
      §4's resume is the model's written work surviving to the next attempt,
      and at stage 1 that is achieved by landing it into the run root
      uncommitted. In a batch that same uncommitted work would be swept into
      the *next sibling's* commit, and an item committing another item's
      abandoned, unverified half-work under its own name is a worse outcome
      than one lost model session. So a gated abandon restarts rather than
      resumes, and says so.

    Every one of those that parks the item re-renders BLOCKED.md through
    ``park_recorded`` before returning, so what an item is owed is legible
    while the run carries on rather than only when the queue runs dry. SPEC.md
    §7 names two of them, exit 2 and ``record_failure`` reaching the §3
    ladder's limit; the ceiling trip, the exhausted credential and the gate
    anomaly park ``blocked(sticky)`` just as finally, and BLOCKED.md is a
    whole-file rendering of current state, so a park that skipped the re-render
    left a complete-looking ledger with the parked item missing from it. See
    ``ItemAttempt.park_recorded``.

    Two run-level bounds (#14): the iteration budget is checked before the
    claim — an exhausted run raises ``bounds.IterationBudgetExhausted`` and
    nothing is claimed or attempted — and the item ceiling is checked after
    every step, aborting the item immediately on a trip (SPEC.md §5: the cap
    "aborts cheaply", never winding down through the remaining steps). The
    ceiling's unit follows ``run.backend``: USD on the metered API, wall-clock
    on a subscription CLI. The abort parks ``blocked(sticky)`` rather than
    ending ``ready`` for a retry: the next attempt would take the same item the
    same way into the same bound, so it is a park for an operator, not a
    failure for the breaker. Each
    transport backoff a step survived is emitted as a ``transport.retry``
    event; the attempt count is untouched by them (§4). Past a step's bounded
    backoff, ``TransientBackendError`` does not escape either: the attempt is
    abandoned with the ``transport exhausted`` reason, the claim released, and
    ``'transport_exhausted'`` returned — never a crash with the claim held,
    and never an item attempt consumed by weather.

    A step that stays empty past its in-step requery (SPEC.md §3, 1b-9)
    surfaces as ``EmptyExtraction`` and is recorded as an ordinary failure —
    ``empty extraction: <raw response>`` in the attempt's error field — riding
    the same breaker as a failed verify: retry from the last commit, then
    ``blocked`` with the mismatch on record.

    ``clock`` (SPEC.md §3, 1b-11) is read once after each step that ran in
    the ``running`` state to refresh the claim's heartbeat — step-boundary
    granularity is the finest the executor seam allows, since a delegate
    step owns its own interior (§16). ``None`` beats with the frozen
    ``now``: correct for closed replays, where nothing is concurrent enough
    to reclaim.

    Every way this attempt can end, and everything it spends on the way, is
    ``plimsoll.attempt.ItemAttempt`` (``att`` below): the recorders were
    closures over this function's locals until the D15 split, which is how
    they came to be unreadable without it.
    """
    root = Path(root)
    # Before anything measures or stages this tree. `repo.ensure_artifact_excludes`
    # is idempotent and after the first item is a single file read, and it is
    # here rather than only at run start because this is the function every path
    # that commits an item goes through: serial, parallel, detached and resumed
    # alike. A run whose exclude was written by an entry point some later caller
    # forgot is the drift this project keeps refusing.
    repo.ensure_artifact_excludes(root)
    if executor is None:
        # Imported here, not at module top: executor.py wraps this module's
        # run_step, so a top-level import would be circular.
        from plimsoll.executor import LoopExecutor

        executor = LoopExecutor(backend=backend, model=model, sleep=sleep)
    row = conn.execute(
        "SELECT run_id, statement, state FROM item WHERE id = ?", (item_id,)
    ).fetchone()
    if row is None:
        raise queue.UnknownItem(f"no item {item_id!r}")
    run_id, statement, state = row
    if state != "ready":
        raise NotReady(f"item {item_id!r} is {state!r}; run_item claims from ready")

    bounds.check_iteration_budget(conn, run_id)
    ceiling = bounds.item_ceiling(conn, run_id)

    # `None` for a serial item: the whole worktree, exactly as before. For a
    # parallel item it is the one directory that item may write, and the three
    # whole-tree operations below (retry reset, receipt tree_sha, commit) are
    # scoped to it so concurrent items cannot destroy, expire or steal each
    # other's work.
    item_scope = isolation.scope_of(conn, root, item_id)
    if item_scope is not None:
        isolation.ensure_part_dir(root, item_id)

    prior = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ? AND ended_at IS NOT NULL"
        " ORDER BY seq DESC LIMIT 1",
        (item_id,),
    ).fetchone()

    cid = claim_id or f"loop-{item_id}"
    beat_now = clock if clock is not None else (lambda: now)
    queue.claim(conn, path, item_id, claim_id=cid, now=now)
    # Live clock, not the frozen ``now``: end_attempt derives wall_ms from
    # ended_at - started_at, so a frozen pair records every attempt as 0ms.
    # The wc2 runs took 26 minutes and recorded none of it (§5 makes
    # wall-clock the ceiling's unit on a subscription backend).
    # The item's wall-clock zero (SPEC.md §5). Read from the same clock the
    # heartbeat uses, so a closed replay (``clock=None``, frozen ``now``)
    # measures an elapsed of 0 and the wall-clock bound cannot fire there:
    # nothing in a replay is actually elapsing.
    item_started = beat_now()
    attempt = queue.start_attempt(
        conn, path, item_id, started_at=item_started, model=model
    )
    att = ItemAttempt(
        conn=conn,
        path=path,
        run_id=run_id,
        item_id=item_id,
        attempt=attempt,
        root=root,
        model=model,
        claim_id=cid,
        ceiling=ceiling,
        started_at=item_started,
        beat_now=beat_now,
        control=control,
        # Read once, here, off the run row (`bounds.repair_limit`): how many
        # times this attempt may hand a failed verify back to the model
        # before the failure is recorded. 0 for a run that predates the column
        # and for an item driven without a run row.
        repair_limit=bounds.repair_limit(conn, run_id),
    )
    # Any ended attempt makes this a retry — reset, reclaimed or failed —
    # EXCEPT a transport-exhausted abandon: §4, a retry resumes, never
    # restarts. The model's written work is the state being resumed; wiping it
    # is NullClaw's bug. Pause and every other abandon still reset — their
    # debris could make the retry's verify pass spuriously.
    if prior is not None and not _is_transport_abandon(*prior):
        # Scoped for a parallel item: `git reset --hard` here would delete
        # a sibling's in-flight work with no record it ever existed.
        if item_scope is not None:
            isolation.reset_part(root, item_id)
        elif landing is None:
            # Still the run root, and still for the same reason, but under the
            # work/land split what it discards is different: a previous
            # attempt's *landed* diff. An apply that succeeded and then failed
            # its verify leaves that diff here, and the retry's verify would
            # otherwise run against it. The half-work the model wrote no
            # longer needs discarding at all — it was in a worktree that did
            # not outlive the attempt, and the new one is seeded from the tree
            # this line has just cleaned.
            reset_worktree(root)
        # In a batch this is `reset_batch_base`'s, done once by the driver
        # before any worker started. Here it would be N concurrent
        # `git reset --hard` calls in one tree, at the moment every sibling is
        # reading that same tree to seed its worktree from: one item's retry
        # would decide what another item's work is a diff against.

    # Toolchain preflight (SPEC.md §8, 1b-6): a verify naming an absent binary
    # can never pass, so park it exit-2-style now and spend zero executor
    # steps. After the claim because park mechanics need an open attempt;
    # before PREPARE because that is the point.
    verify_commands = [
        c
        for (c,) in conn.execute(
            "SELECT command FROM verify_cmd WHERE item_id = ?"
            f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
            (item_id, item_id),
        )
    ]
    absent = toolchain.missing_binaries(verify_commands, root)
    if absent:
        # SPEC.md §6's re-probe-at-consequence rule, first site (operator
        # decision, notes/memory-design.md §9.5): before an absence is spent
        # on a park, re-check every name that has a registered probe through
        # the memory store's registry and this run's own verify shell, rather
        # than trusting the `shutil.which` reading above unrecorded.
        # `missing_binaries` was already fresh (no cache, so R1 is not the bug
        # here); what this adds is that a capability which appeared since run
        # start is caught here rather than parking the item anyway, and the
        # reading is recorded either way — an `observation`, and a
        # `memory.contradicted` event if it flipped since this probe was last
        # read. A name with no registered probe is left exactly as
        # `missing_binaries` found it, since there is nothing more
        # authoritative here to ask.
        absent = memory.recheck_absent(
            conn,
            path,
            run_id,
            root,
            shell_for_run(conn, run_id),
            absent,
            now=beat_now(),
        )
    if absent:
        queue.start_verifying(
            conn,
            path,
            item_id,
            reason=f"toolchain preflight: missing {', '.join(absent)}",
        )
        # A genuine unmet precondition and the model case for one: the binary
        # is absent, installing it is the action, and running the install to 0
        # is what clears the park. Through the recorder on `att` for the
        # clock, which is the same fix the exit-2 park below needed: this
        # park read the run-level frozen ``now`` too, and recorded the same
        # ``ended_at`` before ``started_at``.
        return att.park_precondition_unmet(toolchain.discharge_command(absent))

    if att.pause_requested():
        return att.pause_item()
    # Read after `start_attempt` only because it reads nothing that call
    # writes: the new attempt row has `ended_at IS NULL` and is excluded, and
    # `consecutive_failures` was last moved by the previous attempt's
    # recorder. PREPARE and EXECUTE share this context; COMMIT gets its own
    # `_pinned` below, without it.
    pinned = _pinned(
        conn,
        run_id,
        item_id,
        root,
        _prior_attempt(conn, item_id),
        # COMPARISON.md axis 19's gap, closed here: the structural map that
        # tells PREPARE and EXECUTE which of this tree's files their item is
        # about. Composed at this call site rather than inside `_pinned`
        # because that function reads rows and this reads the tree; see
        # `PinnedContext.repo_map`.
        #
        # Built from the run root, before the worktree is opened a few lines
        # below, and the two are the same tree at this moment: the worktree is
        # seeded from the run root's content and nothing has run in it yet. The
        # run root is also the only tree available to a parallel item, whose
        # "worktree" is the run root itself.
        #
        # Deliberately not wrapped in a try. `repo.tracked_files` is the same
        # `git ls-files` `_orientation` already makes against the same tree,
        # and `repomap.build_map` turns every per-file failure it can meet into
        # a rendered reason rather than an exception, so a raise here is a
        # broken run root and not a broken map.
        repo_map=repomap.build_map(
            root,
            repo.tracked_files(root),
            scope_patterns=repomap.focus_patterns(conn, item_id),
        ),
    )
    # An item is confined to a part directory or given a worktree, never both
    # and never neither: `isolation.scope_of` decides, and that module's
    # docstring says why the two units are not rivals. A parallel item's
    # deliverable is a directory its siblings read, so hiding it in a worktree
    # would break the join item that depends on it.
    # The seed is a copy of the run root, so it is taken with no landing in
    # flight: a run root holding a sibling's applied-but-unverified diff would
    # become the base of this item's own landing patch. Free before deferral,
    # because every worktree in a batch was opened before any landing started;
    # since `LandingOrder.defer` an item may start while a sibling lands, so
    # the exclusion is asked for rather than assumed.
    # The progress note (`plimsoll/notes.py`), for an executor that owns its
    # own tool loop. Asked of the executor as a plain attribute compared with
    # ``True``, so a test double that answers every attribute does not opt in
    # by accident. Everything it changes about the prompt hangs off this one
    # answer, which is why a harness-owned loop's payload is byte for byte
    # what it was.
    keeps_note = getattr(executor, "owns_tool_loop", False) is True
    with _no_landing_in_flight(landing):
        if keeps_note and item_scope is None:
            # Before `open_work_tree` clears whatever a killed harness left of
            # this item's last worktree: the note in it is the one account of
            # an attempt nothing else recorded the end of.
            notes.rescue(root, item_id)
        work = (
            repo.WorkTree(path=root, seed=repo.content_tree(root), root=root)
            if item_scope is not None
            else repo.open_work_tree(root, item_id)
        )
    if keeps_note:
        # After the seed was measured, and under a directory that ignores
        # itself, so the note's directory is in no tree and no diff.
        notes.prepare(work.path, item_id)
        pinned = dataclasses.replace(
            pinned,
            owns_tool_loop=True,
            progress_note_path=notes.live_relpath(work.path, item_id),
            # What the last attempt of this item wrote as it worked, whatever
            # became of that attempt. Handed over as that session's account
            # and labelled as evidence of nothing; see the payload block.
            prior_note=notes.prior(root, item_id),
        )
    # How this call ended, and whether it ended by handing its landing over.
    # Both are read by the `finally` and both have to be right on the exception
    # path too, which is why they are set before the `try` rather than inside it.
    deferred = False
    outcome: str | None = None
    try:
        try:
            state = _work_phase(att, work=work, executor=executor, pinned=pinned)
        finally:
            if keeps_note:
                # However the work phase ended, a stop and an exception on
                # its way up included, and before the worktree is given back:
                # the note is copied out to where the next attempt and
                # `progress` can read it. It decides nothing here or anywhere.
                notes.harvest(root, work.path, item_id, attempt)
        if state is None:
            if landing is not None:
                # The hand-off. Everything this call still owes the item — the
                # land phase, the worktree, the rollback of a landing that does
                # not commit, the release — goes into one callable, and the
                # worker slot goes back to the batch. `_deferred_landing` is
                # the `finally` below, moved to the thread that will run it.
                queue.start_verifying(
                    conn, path, item_id,
                    reason=_landing_reason(
                        landing, item_id, att.verifying_reason()
                    ),
                    stopped=att.stopped_steps(),
                )
                deferred = True
                landing.defer(
                    item_id,
                    lambda: _deferred_landing(
                        att,
                        statement=statement,
                        work=work,
                        executor=executor,
                        pinned=pinned,
                        item_scope=item_scope,
                        now=now,
                        landing=landing,
                    ),
                )
                return LANDING_DEFERRED
            outcome = _land_phase(
                att,
                statement=statement,
                work=work,
                executor=executor,
                pinned=pinned,
                item_scope=item_scope,
                now=now,
                gated=False,
            )
            return outcome
        outcome = state
        if state == "transport_exhausted":
            # SPEC.md §4, 1b-8: exhaustion abandons with release semantics and
            # the model's written work is the state the retry resumes. Under
            # the split that work is in the worktree, and the worktree does
            # not outlive this call — so it is landed here, unverified and
            # uncommitted, which is exactly the tree the pre-split loop left
            # behind for the same reason. The next attempt seeds from it and
            # resumes rather than restarts. Nothing else lands: a pause, a
            # ceiling trip, an exhausted credential and an empty extraction
            # all reset on retry today, and dropping the worktree is that
            # reset.
            #
            # Not in a batch, where landing it would leave one item's
            # unverified half-work loose in the tree for the next sibling's
            # `git add -A` to commit under its own name. Said out loud rather
            # than dropped quietly: the next attempt restarts, and an operator
            # reading `run.log` is owed the reason the resume did not happen.
            if work.isolated and landing is None:
                try:
                    land_work(root, work, item_id)
                except repo.TransferConflict as exc:
                    # Before the split this landing could not fail: the work
                    # was already in the run root. It can now, and an
                    # exception here escapes `run_item` entirely and takes
                    # `lifecycle._drive_batch` with it: a transport hiccup
                    # turning into a dead run. The partial work is worth less
                    # than the run: drop it, say so, and let the next attempt
                    # restart rather than resume.
                    isolation.log(
                        f"{item_id}: transport exhausted, and this attempt's"
                        " partial work will not apply to the run root"
                        f" ({', '.join(exc.paths) or 'no file named by git'});"
                        " it is dropped rather than landed, so the next attempt"
                        " restarts rather than resumes (SPEC.md §4)"
                    )
            elif work.isolated:
                isolation.log(
                    f"{item_id}: transport exhausted inside a parallel batch;"
                    " this attempt's partial work is dropped rather than landed"
                    " unverified beside a sibling's, so the next attempt"
                    " restarts rather than resumes (SPEC.md §4)"
                )
        return state
    finally:
        # A deferred item owes none of this yet: its worktree is what the
        # landing is going to apply, and the barrier is what owns both until
        # `_deferred_landing` runs. Nothing else about this block moved.
        if not deferred:
            # Every ending gives the worktree back, including the ones already
            # reporting a failure and including an exception on its way to
            # `lifecycle._drive_batch`. A worktree left behind outlives the
            # process in `.git/worktrees/`, and administrative state that
            # outlives a crash is a thing the next run has to be able to ignore
            # rather than a thing to accumulate.
            if work.isolated:
                repo.close_work_tree(root, item_id)
            if landing is not None:
                # An item that ended in its work phase never touched the run
                # root, so there is nothing to roll back and a
                # `git reset --hard` from here would land in the middle of
                # whoever *is* landing. It must still stop being something its
                # successors are waiting for.
                landing.release(item_id)
            elif att.landed_from is not None and outcome != "done":
                # The serial half of the same obligation, which nothing did
                # until now: the next item's `git add -A` takes the whole tree,
                # so a parked item's diff left here is committed under the next
                # item's name (LATER.md; see `_roll_back_landing`).
                _roll_back_landing(att, root, outcome)


def _no_landing_in_flight(
    landing: isolation.LandingOrder | None,
) -> AbstractContextManager[None]:
    """The barrier's floor lock, or nothing at all on the serial path."""
    return nullcontext() if landing is None else landing.hold()


def _deferred_landing(
    att: ItemAttempt,
    *,
    statement: str,
    work: repo.WorkTree,
    executor: Executor,
    pinned: PinnedContext,
    item_scope: Path | None,
    now: int,
    landing: isolation.LandingOrder,
) -> str:
    """The land phase, plus the `run_item` obligations that came with it.

    Runs on the lander's thread (`isolation.LandingOrder.drain`) at exactly the
    point in ordinal order this item's landing would have happened anyway. What
    it is not is a second version of the landing: `_land_phase` is the same
    call with the same arguments, the rollback is the same `_roll_back_landing`
    on the same condition, and the release is the same release. Only the thread
    and the moment the *worker* was freed are different.

    Which is also the answer to "the landing no longer follows the work
    closely". It follows it exactly as closely as it did: an item deferred at
    the instant it used to start waiting, and lands at the instant its turn
    used to come. Nothing touches its worktree in between — the worktree is
    this closure's, and the barrier is holding the closure. Stage 2's rollback
    inverts ``att.landed_from``, captured inside the landing, and stage 3's
    conflict detail is written by `att.record_failure` inside the landing, so
    both still measure the interval they were written for.
    """
    root = att.root
    outcome: str | None = None
    try:
        outcome = _land_phase(
            att,
            statement=statement,
            work=work,
            executor=executor,
            pinned=pinned,
            item_scope=item_scope,
            now=now,
            gated=True,
        )
        return outcome
    finally:
        if work.isolated:
            repo.close_work_tree(root, att.item_id)
        # Before the release, so the next item's apply starts from HEAD and not
        # from this one's rejected diff. `outcome` is None when `_land_phase`
        # raised, which is still a landing that did not commit.
        if outcome != "done":
            _roll_back_landing(att, root, outcome)
        landing.release(att.item_id)


def _roll_back_landing(att: ItemAttempt, root: Path, outcome: str | None) -> None:
    """Take this attempt's landed diff back out of the run root, then re-report.

    The rollback half is LATER.md's "a serial item's rejected diff is left in
    the tree for the next item to commit", which stage 2 closed inside a batch
    and only there. It is the same defect on both paths and now the same
    function: an item applied its diff into the run root, did not earn a
    commit, and left it behind. On the serial path the next item's
    ``git add -A`` takes
    it, so one item's rejected or parked work is committed under another
    item's name with that item's receipt attesting to a tree it did not
    produce. Run ``r_d8fd827fa511`` parked three items and left six files
    untracked in its run root; item 9 of that checklist declared the scope
    ``filters/*.py, tests/*.py``, so had the run continued it would have
    committed all six.

    The re-render is the half stage 2 did not need to think about and this one
    does. ``reset_worktree`` is ``git reset --hard`` plus ``git clean -fd``,
    and BLOCKED.md is an untracked file in the run root that the park wrote
    moments ago, so a bare reset here deletes the report the operator is about
    to be sent to. ``park_recorded`` is the one writer and it is a whole-file
    render of current state, so writing it again after the tree settles is
    exactly right and is a no-op for every outcome that did not park.

    What is deliberately *not* rolled back: a transport-exhausted abandon,
    which lands on purpose so the retry resumes the model's written work
    (SPEC.md §4). It returns from the work phase, where ``att.landed_from`` is
    never set, so it does not reach here.
    """
    # The exact inverse of the landing, not a reset to HEAD, so that files the
    # run root legitimately holds and this item did not write are out of
    # reach. The reverse patch is computed against the tree as it stands, so
    # by construction it applies; the fallback exists only because raising out
    # of a `finally` would swallow the item's outcome. `reset_worktree` is
    # also what runs when there was no isolated landing to invert, which is a
    # parallel item writing straight into the run root.
    try:
        if att.landed_from is None:
            reset_worktree(root)
        else:
            repo.transfer(root, root, repo.content_tree(root), att.landed_from)
    except repo.TransferConflict as exc:
        isolation.log(
            f"{att.item_id}: could not take this attempt's landed diff back out"
            f" of the run root ({exc}); resetting to HEAD instead"
        )
        reset_worktree(root)
    if outcome is not None:
        # The rollback has just deleted BLOCKED.md if the park wrote it, and
        # `park_recorded` is a whole-file render of current state, so writing
        # it again here is the same document and not a second one. A no-op for
        # every outcome that did not park, and it still refuses a file it did
        # not stamp, which is how an operator's own notes survive both halves.
        att.park_recorded(outcome, at=att.beat_now())


def _history_moved(root: Path, head_before: str | None) -> tuple[bool, str] | None:
    """Did anything but the harness commit here during this landing? Say what.

    Returns ``None`` when the run root's history is where the landing found
    it, and otherwise ``(additive, sentence)``: whether the old HEAD is still
    reachable, and what the ending is recorded as. LATER.md, "The delegate
    commits, and nothing can stop it": `payload.StepPayload._commit_block`
    asks every step not to, `isolation.COMMIT_LOCK` is a ``threading.RLock``
    and the delegate is a separate process under
    ``--permission-mode bypassPermissions``, so the ask is the whole of the
    enforcement and it was observed failing on all six items of
    ``r_bf597934b31e`` and again on ``r_b2c588921361``. Author identity is not
    the tell: one of those runs hand-pinned the harness's own
    ``plimsoll <noreply>`` and the other used the ambient operator identity,
    so nothing here reads an author to decide anything. What is read is
    whether ``HEAD`` moved, which is a fact about the repository rather than
    about the agent's taste.

    **The interval, and why it is not the one LATER.md proposed.** That note
    suggested reading HEAD before PREPARE and comparing before `commit_item`,
    and said in the same breath why it is unsafe as written: a sibling's
    commit moves HEAD legitimately, so the check would have to be scoped to
    the item's own paths. Scoping by path is a heuristic, and a poor one: a
    sibling landing may touch any path it likes, so the scope that excludes it
    also excludes a foreign commit that happened to touch nothing this item
    declared. Scoping by *interval* is exact, and the interval already exists.
    This is read at the first instruction of the land phase and compared at
    the last one before the commit, and for the whole of that span the run
    root belongs to this item alone:

    - Serial (``landing is None``): nothing else in the run is running.
    - Gated (``landing is not None``): `isolation.LandingOrder` is holding
      this item and releasing nobody, so no sibling is applying, verifying,
      committing or resetting here. The siblings still working are in detached
      worktrees under ``.plimsoll/``, whose commits move that worktree's own
      HEAD and not this one's.

    So a HEAD that moved inside the span moved by something that is not the
    harness and not a sibling, and no path scope is needed to say so.

    **Two conditions wearing one symptom, and they are not the same.** A moved
    HEAD is reported as ``additive`` or not, because the harm differs by more
    than degree:

    - **Additive** (the old HEAD is still an ancestor). Nothing is lost. The
      tree is exactly what the verify passed, and the receipt reads the
      working tree, so the tick itself is honest. What is wrong is the
      *record*: `repo.commit_item` stages what the intruder left, so the
      harness's commit is empty or partial and ``commit.made`` then reports an
      item that changed almost nothing. A lying instrument, not a corrupt
      tree, and that is why an operator is allowed a say in what happens to it
      (`bounds.foreign_commit_policy`).
    - **An ancestry break** (it is not). Something amended, reset or moved the
      branch. The commit an *earlier* item's receipt cites may no longer be
      reachable, so the damage is to work the run already ticked and already
      reported as done. No retry repairs it, nothing legitimate produces it,
      and no setting reaches it: it halts on every configuration, through
      `attempt.ItemAttempt.record_history_halt`.

    Asked of git rather than inferred: `repo.head_still_reaches` runs
    ``merge-base --is-ancestor``. `commits_after` returns an empty tuple both
    for a HEAD that did not move and for one that moved backwards, so reading
    reachability out of it would make the more serious condition the quieter
    one.

    **Why only ``item_scope is None``.** The caller asks this exactly when the
    item's commit is a whole-tree ``git add -A``, which is exactly when a
    foreign commit can misattribute: the harness's commit is then whatever the
    intruder left uncommitted, and the intruder's is the work. A parts item
    (`isolation.is_parallel`, an inquiry item confined to ``parts/<id>/``)
    commits through a pathspec, so nothing outside its own directory can be
    swept into it however history moved; and it runs in a batch with no
    barrier at all (`lifecycle._drive_batch` passes ``landing=None`` for
    those), where concurrent siblings commit to the run root as their normal
    business and every reading here would be a false one. The condition that
    makes the check necessary and the condition that makes it sound are the
    same condition, which is why there is one flag and not two.

    **Refusal, not repair, and what that costs.** LATER.md names two honest
    responses: a soft reset, so the mechanical commit takes the whole diff, or
    a recorded refusal. The first is cheaper than it sounds and the note's own
    description of it is not quite right: `repo.commit_item` stages ``-A`` and
    the receipt's ``tree_sha`` is read off the working tree, so a soft reset
    would not absorb any *content* that was not going to be committed anyway.
    It changes where the work sits in history, not what the tick attests to.

    It is refused for two other reasons. It rewrites history the harness did
    not author on an inference it cannot check: the belief that the rewound
    commits are "the delegate re-committing this item's own work" is a guess,
    and if one of them is something else, a soft reset keeps the tick and
    stakes it on the guess being right. And it is invisible by construction.
    The defining property of this defect, in LATER.md and in ROADMAP.md #2, is
    that it happens *silently*; a response that produces a run indistinguishable
    from a clean one leaves the project no way to find out whether
    ``_commit_block`` ever works, which is the open question the whole item
    exists to answer. This project has shipped five instruments that lied and
    fixed each one afterwards, and a repair that erases its own evidence would
    be the sixth.

    The rewind performed *here* is not the same act wearing a different hat.
    It restores a sha the harness itself created, on the failure path, where
    the item's work is being discarded anyway; nothing is kept whose
    correctness the rewind has to underwrite. A soft reset keeps the tick and
    therefore has to be right. This does not.

    What refusing costs, said plainly because it is not small: an item whose
    work was correct and whose verify passed is failed for something the agent
    did rather than something the work is, and if the agent repeats it the §3
    ladder parks the item for an operator. On a run where the delegate commits
    on every item, and ``r_bf597934b31e`` is six out of six, that is the whole
    checklist parked and nothing built. What buys it back is that the run stops
    loudly on the first item instead of producing six ticks whose relationship
    to their commits nobody can reconstruct afterwards.

    It rides the ordinary breaker rather than parking sticky, which is the one
    place this differs from `abort_over_cap`'s reasoning that a retry
    guaranteed not to work should not be spent. A retry here is not guaranteed
    not to work: this sentence is what `payload.PriorAttempt.error` carries
    into the next attempt's prompt (``- recorded as: ...``), so attempt two is
    the standing instruction *plus* a demonstration that it is enforced, which
    is a different input from attempt one's.

    **What this deliberately does not see.** A commit made in the run root
    during PREPARE or EXECUTE. Stage 1 moved those steps into a per-item
    worktree, so reaching the run root from them now takes a deliberate
    ``git -C`` or a ``cd`` out of the tree the step was handed, and the
    hand-off is a diff between two tree objects, so work an agent committed in
    its own worktree is already in what crosses (`repo.transfer` says so at
    length). Widening the span to cover the work phase would also reinstate
    exactly the false positive above: in a gated batch, siblings land and
    commit in the run root throughout this item's work phase.
    ``test_committed_edit_survives_failed_retry_and_debris_does_not`` drives
    an executor that commits in the run root mid-EXECUTE on purpose, and it
    is meant to go on being tolerated.
    """
    head_now = repo.head_sha(root)
    if head_now == head_before:
        return None
    where = head_before or "the unborn branch it started on"
    preamble = (
        "the run root's history moved during this item's landing, and the"
        " harness did not move it. Only the harness commits here (SPEC.md §9:"
        " one item, one commit, made mechanically), and for the whole span"
        " between the apply and the commit nothing else in this run is allowed"
        " in this tree."
    )
    if not repo.head_still_reaches(root, head_before):
        return False, (
            f"{preamble} Worse than an extra commit: {where} is no longer"
            f" reachable from HEAD ({head_now or 'which is now unborn'}), so"
            " something amended, reset or moved the branch rather than adding"
            " to it. What that can destroy is not this item's work but an"
            " earlier item's, because a commit some already-granted receipt"
            " attests to may now be reachable from nothing."
        )
    intruders = repo.commits_after(root, head_before)
    named = "; ".join(str(commit) for commit in intruders[:4]) or (
        "nothing this can name, which should not be possible for a HEAD that"
        " moved forwards"
    )
    return True, (
        f"{preamble} What appeared: {named}. A commit the harness did not make"
        " is work nothing verified and nothing measured, and the harness's own"
        " commit is then left holding whatever the intruder did not stage, so"
        " on the numbers alone this item changed almost nothing. If a step ran"
        " `git commit` here, it must not: leave the work in the tree and let"
        " the harness commit it."
    )


def _unaccounted_writes(
    conn: sqlite3.Connection,
    root: Path,
    run_id: str,
    *,
    gate_tree: str,
    item_scope: Path | None,
) -> tuple[str, ...]:
    """Paths that moved between the gate and here that the harness did not write.

    The other half of `_history_moved`, and the quieter one. That check asks
    whether anything *committed* in the run root during the landing. This asks
    whether anything *wrote* there, which no commit has to have happened for
    and which nothing in the run was watching. LATER.md, "COMMIT has no tools
    on one path and every tool on the other": `receipts.check_gate` runs
    before the COMMIT step, `repo.commit_item` stages whatever the tree holds
    after it, and a delegate's COMMIT session sits between the two with
    ``cwd`` set to the run root. What that costs is the project's central
    claim, that a tick means a verify exited 0 against this exact tree.

    **Why this is not the tool restriction.** `step_tools.delegate_tool_argv`
    now carries the empty tool set across to the delegate's invocation, which
    is exclusion rather than detection and is the better fix where it reaches.
    It reaches exactly as far as one flag on one CLI. This does not ask who
    ran the step or what they were allowed to do; it compares two trees. A
    backend that ignores its flags, a CLI that renames one, a hook, or the
    next executor somebody writes all arrive here the same way.

    **What the harness itself legitimately writes in this span**, worked out
    from the code rather than guessed, because a check that fires on every
    item is worse than no check at all and gets turned off:

    - ``DEVLOG.md``, re-rendered whole from the ``devlog`` table by
      `audit.record_devlog`, which `_land_phase` calls after the COMMIT step
      and before the commit, deliberately.
    - The documents this run assembles from ``parts/`` fragments, rendered by
      `assembly.assemble_for_item` at the same point and for the same reason
      (PARALLEL-BUILD.md stage 4). Asked run-wide (`assembly.run_documents`),
      not per item: the question is whether this path is one the harness
      renders, and an item that declared no contribution does not make the
      path anybody else's.
    - The other three of `isolation.HARNESS_DOCUMENTS`. ``FINDINGS.md``,
      ``ASSUMPTIONS.md`` and ``BLOCKED.md`` are re-rendered whole from their
      own tables by recorders reachable from the CLI and, during a gated
      landing, from a sibling still working in a detached worktree. None of
      them is written by the item under the gate.

    Nothing else in the span touches the tree. The event stream, the database
    and the work worktrees are all under the state dir, which ignores itself
    (`db.ensure_state_dir` writes a ``.gitignore`` of ``*``) and so is outside
    every SHA `receipts.worktree_sha` takes; `isolation.log` goes to stderr;
    `repo.stage_all` moves the index and not the tree; and the verify's own
    droppings were swept before the gate's SHA was taken, not after it.

    **A path is not enough, so the concession is a path and a stamp.** Every
    writer in that list is a whole-file render under SCHEMA.md §2's stamp
    discipline, and every one of them leaves the provenance stamp
    `survey.parse_stamp` reads. So "the harness wrote this" is a question with
    an answer already in the file, and conceding by filename alone would
    concede more than the harness ever asked for: a COMMIT session that
    rewrote ``FINDINGS.md`` would go through, and the damage there is not the
    lost text but that the file then reads as human-authored and *every later
    render refuses it* (`findings.write_findings`), so the record's rendering
    is stuck for the rest of the run.

    Asking for the stamp costs one file read per moved document and makes the
    two cases separate as they should be: a sibling's stamped render passes,
    an unstamped rewrite does not, and a *deleted* harness document does not
    either, which is right and would otherwise have been conceded by a
    membership test.

    Which paths may be asked the question at all is
    `isolation.is_harness_document`, asked as that predicate rather than
    reimplemented as a list, which is the drift it exists to refuse.

    Scoped items get this nearly for free. `receipts.worktree_sha` hashes only
    ``parts/<item_id>`` for them, and every harness write above lands at the
    run root and outside that subtree, so the comparison for a parallel item
    concedes nothing at all.
    """
    now_tree = receipts.worktree_sha(root, item_scope)
    if now_tree == gate_tree:
        return ()
    assembled = assembly.run_documents(conn, run_id)

    def rendered_by_the_harness(path: str) -> bool:
        if not (isolation.is_harness_document(path) or path in assembled):
            return False
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # Gone, or no longer text. Either way there is no stamp to read
            # and no render that could have left it in this state.
            return False
        return survey.parse_stamp(text) is not None

    return tuple(
        path
        for path in receipts.tree_diff(root, gate_tree, now_tree)
        if not rendered_by_the_harness(path)
    )


def _stale_after_gate(paths: tuple[str, ...], gate_tree: str) -> str:
    """What a landing says when the tree stopped being the tree that verified.

    Recorded as ``stale``, which is `receipts.GateVerdict`'s word for a tree
    that moved under a passing verify, and reused because this is that
    condition and not merely something the label fits. The gate says it when
    the tree at gate time is not the tree the verify sequence closed on; this
    says it when the tree at commit time is not the tree the gate passed on.
    Same fact (the receipt names a tree that is not the one being committed),
    same measurement (`receipts.worktree_sha` over the same scope), and the
    same remedy, which is what settles it: a retry resets the run root to the
    last commit, redoes the work and re-earns the receipt against whatever
    tree it then produces. Inventing a second word for it would put two names
    on one condition and make an operator learn which of them meant the tick
    was refused for a reason a retry can clear.

    So it rides `attempt.ItemAttempt.record_failure` onto the §3 breaker, like
    every other ``stale``, and not `record_gate_halt`, which is for a verify
    that is lying and will lie again.

    It is *not* offered to ``on_foreign_commit``, and the difference from
    `_history_moved` is worth saying. An additive foreign commit leaves the
    tree exactly as the verify passed it, so the tick stays true and only the
    attribution is wrong, and an operator may reasonably choose to correct the
    record and carry on. Here the tree itself is not what was verified. There
    is no honest setting under which the harness grants a tick to a tree
    nothing checked, so there is nothing to configure.
    """
    named = ", ".join(paths[:8]) + ("..." if len(paths) > 8 else "")
    return (
        f"tick refused (stale): the run root changed after the receipt gate"
        f" passed on tree {gate_tree[:12]}, and the harness did not write"
        f" {named}. The only writes this span makes are the harness's own"
        " whole-file renders (the DEVLOG entry, the assembled documents, the"
        " recorders' documents), and each leaves the SCHEMA.md §2 provenance"
        " stamp these do not carry. No receipt covers a write made here, so"
        " the tick would attest to a tree no verify ever ran against."
        " SPEC.md §9 makes the commit mechanically from the tree the verify"
        " passed. If a step wrote this, it must not: the work belongs in"
        " EXECUTE, where a verify still gets to see it."
    )


# What was *done* about a moved HEAD, kept apart from what was found about it.
# `_history_moved` reports the finding and nothing else, because the same
# finding produces three different endings and a sentence claiming a rewind
# would have been false on the one that does not rewind. Assembled at the call
# site, so what the attempt row says the harness did is written beside the line
# that does it.
_HALTED_TAIL = (
    " This halts on every setting and is not what `on_foreign_commit` chooses"
    " between: a run may decide how to attribute an extra commit, and may not"
    " decide to tolerate its own history being unmade. The branch has been put"
    " back on {where} and the item is parked for an operator, because a retry"
    " would run the same item again and could not undo this."
)
_REFUSED_TAIL = (
    " The tick is refused and the branch has been put back on {where}"
    " (`on_foreign_commit=refuse`); the rewound commits are still in the object"
    " database and the reflog."
)
_RECORDED_TAIL = (
    " The tick stands and nothing has been rewound (`on_foreign_commit=record`,"
    " the default). What is corrected instead is the record: this item's"
    " `commit.made` reports the whole span of history from {where} rather than"
    " the harness's own commit alone, and names the commits above, so the"
    " numbers stop under-reporting even though the attribution in `git log` is"
    " still wrong."
)


def _commit_record(
    root: Path,
    item_id: str,
    info: repo.CommitInfo,
    *,
    spanned: bool,
    span_from: str | None,
) -> dict:
    """``commit.made``'s payload: what this item actually did to history.

    ``spanned`` is ``False`` on every ordinary landing, and this is then byte
    for byte the event that has always been emitted: one commit, and the three
    numbers `repo.commit_item` measured of it. A separate flag rather than
    ``span_from is not None``, because ``None`` is a real span start: the run
    whose first item is also the repository's first commit, where the intruder
    committed before the harness could.

    It is ``True`` only when something else committed here during the landing
    and the run's `bounds.foreign_commit_policy` was ``record``. Reporting
    ``info``'s numbers then would be the under-reporting that makes the lenient
    setting indefensible: the intruder took the item's diff, so the harness's
    commit holds whatever was left, and the event would say an item that
    rewrote a module changed four lines of a log. So the three numbers are
    re-measured across ``span_from..HEAD``, which is exactly this item's
    contribution to history however many commits it arrived in, and ``span``
    names what the extra commits were and where the span starts.

    ``sha`` stays the harness's own commit on both paths. It is the tip, it is
    what a reader checks out to see the item's result, and it is the commit
    `audit.py`'s window and SPEC.md §9's "one item, one commit" are about. What
    changed is not which commit is the item's; it is that the item's history is
    no longer only that commit, and the event now says so instead of measuring
    as though it were.
    """
    record = {
        "sha": info.sha,
        "item_id": item_id,
        "files": info.files,
        "insertions": info.insertions,
        "deletions": info.deletions,
    }
    if not spanned:
        return record
    files, insertions, deletions = repo.span_totals(root, span_from)
    intruders = repo.commits_after(root, span_from)
    record.update(
        files=files,
        insertions=insertions,
        deletions=deletions,
        span={
            "from": span_from,
            "commits": [
                {"sha": c.sha, "author": c.author, "subject": c.subject}
                for c in intruders
                if c.sha != info.sha
            ],
        },
    )
    return record


# What `run_item` returns when it handed its landing to the barrier instead of
# performing it. Deliberately **not** an `item.state`: the item is in
# `verifying`, which is where it has always been between EXECUTE and the tick,
# and SCHEMA.md's state CHECK is a migration nobody needs here. This is a
# return value only, and the one caller that can see it
# (`lifecycle._drive_batch`) replaces it with the state the landing produced,
# so nothing above the driver ever meets it.
LANDING_DEFERRED = "landing"


def _landing_reason(
    landing: isolation.LandingOrder, item_id: str, ended: str = "EXECUTE finished"
) -> str:
    """What ``verifying`` means for this item: landing now, or queued to.

    ``ended`` is how the work phase ended, in `ItemAttempt.verifying_reason`'s
    words, which are "EXECUTE finished" for every attempt the harness did not
    cut short.

    The operator's answer to "item 3 finished before item 1, so what is it
    doing". It rides `queue.start_verifying`'s existing reason, which reaches
    the ``item.state_changed`` event and `progress`'s alarm text, because a
    wait that is only visible as a process not doing anything is the shape of
    every hang this project has had to diagnose from the outside.
    """
    waiting = landing.pending_before(item_id)
    if not waiting:
        return ended
    return (
        f"{ended}; waiting at the landing barrier behind"
        f" {len(waiting)} item(s): {', '.join(waiting)}"
    )


def reset_batch_base(
    conn: sqlite3.Connection, root: Path, batch: list[str]
) -> bool:
    """Reset the run root to HEAD once, before a batch's workers start.

    The batch's version of `run_item`'s per-attempt reset, and it exists
    because that reset cannot be done per attempt any more. Every worker seeds
    its worktree from the run root within moments of starting, so a retrying
    item running ``git reset --hard`` in its own thread decides what its
    siblings' diffs are measured against, and does it at a moment none of
    them can see. Hoisted here it happens once, before any worktree is opened,
    with nothing else running.

    Only for items whose isolation is a worktree. A parallel *inquiry* item's
    reset is `isolation.reset_part`, which is confined to its own directory
    and is safe to run concurrently; that stays where it was.

    Returns whether anything was reset, which is only of interest to a test:
    a reset that never happens is indistinguishable from one that does when
    the tree was already clean, and this is the mechanism that guarantees a
    batch's first apply lands on the last commit.
    """
    for item_id in batch:
        if isolation.is_parallel(conn, item_id):
            continue
        prior = conn.execute(
            "SELECT outcome, error FROM attempt WHERE item_id = ?"
            " AND ended_at IS NOT NULL ORDER BY seq DESC LIMIT 1",
            (item_id,),
        ).fetchone()
        if prior is not None and not _is_transport_abandon(*prior):
            reset_worktree(root)
            return True
    return False


def land_work(root: Path, work: repo.WorkTree, item_id: str) -> None:
    """Move the work phase's tree into the run root. Raises `TransferConflict`.

    One `repo.transfer` from the seed, exactly as before, and a second attempt
    from `repo.reconciled_base` when the first refuses. The order matters and
    is the whole of the design: the seed is tried first and unchanged, so an
    apply that works today takes not one extra git call and cannot behave
    differently; the reconciliation is reached only on a refusal, which is a
    recorded item failure either way, so the worst it can cost is the failure
    the item was already going to take.

    What it buys is the two things run ``r_136b30b1ef70`` measured (FINDINGS.md
    F-58 and F-73): an item may call ``plimsoll finding`` while it works and
    still land, and an item may rehearse its own verify (which hard-codes
    ``cd <run root>`` and therefore writes there) and still land. Both were
    the harness's own facilities fighting its own landing mechanic. What it
    does not buy, deliberately, is any relaxation of the barrier: a path where
    the run root and this item's worktree hold genuinely different content is
    conceded to nobody, the apply refuses it as it does now, and
    `_land_phase` records it with the file named.
    """
    target = repo.content_tree(work.path)
    try:
        repo.transfer(root, root, work.seed, target)
        return
    except repo.TransferConflict:
        reconciled = repo.reconciled_base(
            root, work.seed, target, repo.content_tree(root)
        )
        if reconciled is None:
            raise
    base, conceded = reconciled
    # Said out loud. The one place a byte could go missing is a harness
    # document whose run-root render this item's own copy replaces, and an
    # operator reading `run.log` is owed the sentence rather than having to
    # infer it from a file that changed. The record itself is a row and
    # survives regardless (SCHEMA.md §2).
    isolation.log(
        f"{item_id}: the run root moved during this item's work phase;"
        f" landing on a base that concedes {', '.join(conceded)}"
    )
    repo.transfer(root, root, base, target)


def _run_step(
    att: ItemAttempt, executor: Executor, tree: Path, payload: StepPayload
) -> StepResult:
    """``executor.run_step``, with this attempt listening for liveness signals.

    The seam (SPEC.md §16) carries an item, a tree and a payload, and an
    executor has no database connection, so a step that wants to say "I have
    gone quiet" mid-flight has nobody to say it to. An executor that can raise
    such a signal exposes a ``monitors`` mapping (`DelegateExecutor` does);
    this registers `att.record_quiet` in it under the item's id for the length
    of the one call and takes it out again on every way out. An executor
    without the mapping is called exactly as it always was, which is every
    executor but that one and every test double.

    Keyed by item, because one executor instance serves a whole parallel
    batch. The callable runs on the thread that called ``run_step``, which is
    this one and is the thread that owns ``att.conn``.
    """
    monitors = getattr(executor, "monitors", None)
    if not isinstance(monitors, dict):
        return executor.run_step(att.item_id, tree, payload)
    step = payload.step
    monitors[att.item_id] = lambda signal: att.record_quiet(step, signal)
    try:
        return executor.run_step(att.item_id, tree, payload)
    finally:
        monitors.pop(att.item_id, None)


def _work_phase(
    att: ItemAttempt,
    *,
    work: repo.WorkTree,
    executor: Executor,
    pinned: PinnedContext,
) -> str | None:
    """PREPARE and EXECUTE, in the item's own worktree; ``None`` when they ran.

    The first half of PARALLEL-BUILD.md stage 1's split. Everything here is
    the model's: two sessions, their bounds, the §4 ladder and the §5 ceiling
    check after each. Nothing here touches the run root, which is the point of
    the stage — the tree the harness keeps its database, its documents and its
    verify commands in is not the tree an agent is editing while it works.
    Note what is *not* here: no verify, no receipt, no commit, no harness
    document. Those are the land phase's, they happen in the real tree, and
    keeping them there is what leaves SPEC.md §9 and the receipt gate exactly
    as they were.

    A return value is an ending: the attempt was released, parked or recorded
    as a failure, and `run_item` returns it unchanged. ``None`` means the work
    is done and there is something to land.
    """
    try:
        prepare = _run_step(
            att,
            executor,
            work.path,
            assemble_payload("PREPARE", pinned, carry=_orientation(work.path)),
        )
    except TransientBackendError as exc:
        return att.release_exhausted(exc)
    except AuthFailure as exc:
        return att.park_auth(exc, from_running=True)
    except EmptyExtraction as exc:
        return att.record_empty(exc, from_running=True)
    att.step_done(prepare)
    tripped = att.over_ceiling()
    if tripped:
        return att.abort_over_cap(tripped, from_running=True)
    if att.pause_requested():
        return att.pause_item()
    try:
        execute = _run_step(
            att,
            executor,
            work.path,
            assemble_payload("EXECUTE", pinned, carry=prepare.text),
        )
    except TransientBackendError as exc:
        return att.release_exhausted(exc)
    except AuthFailure as exc:
        return att.park_auth(exc, from_running=True)
    except EmptyExtraction as exc:
        return att.record_empty(exc, from_running=True)
    att.step_done(execute)
    # The one reader EXECUTE's note has ever had. Every step is asked for "a
    # short plain-text note for the next step" and PREPARE's has always been
    # carried into EXECUTE; EXECUTE's was dropped on the floor, because on the
    # delegate route the COMMIT session resumed this one and appeared not to
    # need it, and on the API routes, which resume nothing, nobody was looking.
    # COMMIT no longer resumes anything either (`step_tools.CONTINUES_SESSION`),
    # so the note is now what crosses instead of the transcript. Set before the
    # ceiling and pause checks below: an attempt that ends here lands nothing
    # and reads nothing, and an attempt that goes on to land must not depend on
    # which way those two checks went.
    att.execute_note = execute.text
    tripped = att.over_ceiling()
    if tripped:
        return att.abort_over_cap(tripped, from_running=True)
    if att.pause_requested():
        return att.pause_item()
    return None


def _staged_patch_block(root: Path, item_id: str, item_scope: Path | None) -> str:
    """The patch itself, which is the one thing a commit body is written from.

    Everything else COMMIT gets says something *about* the change: the item
    statement is the intent, the diff stat is the shape, EXECUTE's note is the
    account. None of them is the change. A step asked to describe work it
    cannot see is what `r_c393aac18630` demonstrated: 21 lines of attempted
    tool calls in its commit bodies, and a COMMIT step whose total wall clock
    nearly doubled while it tried to find out what it had done.

    Cheap, and measured before it was added: about 2,800 tokens at the median
    against the 136,590 a resumed session carried, so the saving that removing
    the transcript bought survives at roughly 2% of it spent back.

    Scoped exactly as the commit is (`isolation.part_pathspec` for a parallel
    item, the whole tree otherwise), so the patch shown and the patch committed
    are the same patch.
    """
    patch = repo.staged_patch(
        root, None if item_scope is None else isolation.part_pathspec(item_id)
    )
    if not patch.strip():
        return ""
    return f"\nThe staged patch, which is what will be committed:\n```diff\n{patch}```\n"


def _execute_note_block(note: str) -> str:
    """What EXECUTE reported, for a COMMIT session that did not watch it work.

    COMMIT starts a fresh session on every route now
    (`step_tools.CONTINUES_SESSION`, which carries the measurement), so this is
    the only account of the work it gets beyond the diff stat above it. Two
    things are said and both are load-bearing.

    The note itself, because a diff stat is a shape and a commit body is about
    an intent: "3 file(s), +81 -4" cannot say which of two plausible approaches
    was taken or what was deliberately left alone, and EXECUTE has been writing
    exactly that sentence into a note nothing read.

    And that this session did not run the other two steps, because the step
    prompt asks it to summarize *its* work, a resumed session used to have
    grounds for that reading, and this one does not. Saying so is what stops
    the body being written from a memory the session does not have. It is a
    prompt and prompts are not guarantees; what makes the claim checkable is
    the same thing that always did, that the commit is the harness's and its
    diff is the tree.

    Bounded by EXECUTE's own answer and not truncated here, following
    ``carry=prepare.text`` one step earlier: a cap invented at this seam would
    be a policy on how much a step may say to the next one, which is §4's
    business and not this call's.
    """
    if not note.strip():
        return (
            "The EXECUTE step returned no note, so the two lines above are the"
            " whole of what this step has. Describe the change they name and"
            " claim nothing beyond it.\n"
        )
    return (
        "You are a fresh session: you did not run PREPARE or EXECUTE and hold"
        " none of their history. Write the commit body from the two lines"
        " above and the note below, and describe no work they do not account"
        " for. The EXECUTE step's closing note, verbatim:\n"
        f"{note.strip()}\n"
    )


def _repair_note_block(notes_: list[str]) -> str:
    """What the REPAIR step reported, for the COMMIT step that follows it.

    Empty for every attempt that verified first time, which is nearly all of
    them, so the COMMIT payload is then byte for byte what it was. When a
    repair did run, EXECUTE's note above describes the tree as it was before
    the verify failed, and a commit body written from it alone would describe
    work the commit does not quite contain. So the body is told there was a
    second act and given its account, on `_execute_note_block`'s terms: the
    note is the step's own, and what makes any of it checkable is the staged
    patch below it.
    """
    told = [note.strip() for note in notes_ if note.strip()]
    if not told:
        return ""
    return (
        "After EXECUTE, the first run of the verify commands failed and a"
        " REPAIR step changed the tree before they passed. The staged diff"
        " includes that change. The REPAIR step's closing note, verbatim:\n"
        + "\n".join(told)
        + "\n"
    )


def _land_phase(
    att: ItemAttempt,
    *,
    statement: str,
    work: repo.WorkTree,
    executor: Executor,
    pinned: PinnedContext,
    item_scope: Path | None,
    now: int,
    gated: bool = False,
) -> str:
    """Apply, verify, gate, DEVLOG, commit, scope diff — in the real tree.

    The second half of PARALLEL-BUILD.md stage 1's split, and the half that
    was chosen over the alternatives (§3.C): **the gate is still earned in the
    real whole tree, after the apply.** The verify runs where it always ran,
    `receipts.worktree_sha` hashes what it always hashed, and the tick is
    granted against the tree that is about to be committed. Running the verify
    in the worktree instead would be cheaper and would make the receipt attest
    to a tree that never enters history, which is the quiet lie the gate
    exists to prevent and the reason designs B and D were refused.

    The apply is the first act, because everything after it is the existing
    tail unchanged. It is a patch between two tree objects (`repo.transfer`)
    whose base is ``work.seed`` — the run root as it stood when the worktree
    was opened — and not the run root as it stands now. The difference is the
    difference between carrying this item's delta and imposing this item's
    whole view of the repository: with the seed, a file that appeared in the
    run root while the work phase ran is left alone; with the run root read
    late, it would be silently deleted, because the worktree does not have it.
    At stage 1 nothing should appear there and the two bases agree. Something
    did anyway (``test_committed_edit_survives_failed_retry_and_debris_does_not``
    drives an executor that commits in the run root), and at stage 2 a sibling
    landing first makes it the normal case.

    A base that is *only* the seed also refuses two things the harness itself
    does on every open run, both measured on ``r_136b30b1ef70``: a
    ``plimsoll finding`` call during the work phase, and an agent rehearsing
    its own verify, which hard-codes ``cd <run root>``. `land_work` is the
    apply, and it is the seed first and a narrowly conceded base second.

    ``gated`` says this landing holds a `isolation.LandingOrder`: the item is
    one of a concurrent batch and `run_item` has already moved it to
    ``verifying`` and waited its turn. Two things follow from it and nothing
    else does: the state move is not repeated, and an apply that will not apply
    is recorded with the detail M1 counts. Everything between here and the
    commit is byte for byte the stage 1 tail, running in the same tree, with
    the same whole-tree ``worktree_sha`` under the same gate, which is the
    entire reason design C was chosen over B and D.

    **This span belongs to this item, and now it is checked** (ROADMAP.md #2).
    Serial or gated, nothing else in the run may touch the run root between
    the first line below and the commit at the end. HEAD is read at the top
    and compared at the bottom, and a movement in between is a commit the
    harness did not make and no sibling can account for. That is refused
    rather than absorbed; `_foreign_commit` carries the argument for the
    interval, for the one condition it is asked under, and for why refusing is
    the honest answer and a soft reset is not.
    """
    conn, path, root, item_id = att.conn, att.path, att.root, att.item_id
    if not gated:
        # "EXECUTE finished", unless the harness stopped it, in which case the
        # record says that instead and carries which step (SCHEMA.md §3,
        # schema v31). The verify below runs either way: it is the judge of
        # what is on disk, and a step that was cut off may have done the work.
        queue.start_verifying(
            conn,
            path,
            item_id,
            reason=att.verifying_reason(),
            stopped=att.stopped_steps(),
        )
    # The run root's history as the harness left it, read at the first
    # instruction of the landing and compared at the last one before the
    # commit. `_foreign_commit` carries the whole argument: which interval,
    # why that one, and why only for an item whose commit is the whole tree.
    watch_history = item_scope is None
    head_before = repo.head_sha(root) if watch_history else None
    if work.isolated:
        # What the run root held before this item's diff went into it, so a
        # landing that does not end in a commit can be taken back out again
        # without touching anything that was already there. Captured here
        # rather than derived from HEAD because HEAD is not the whole answer:
        # the run root can legitimately carry files no commit has, an
        # operator's own BLOCKED.md among them.
        pre_landing = repo.content_tree(root)
        try:
            land_work(root, work, item_id)
        except repo.TransferConflict as exc:
            # The tree moved under this item's work: a sibling landed first and
            # touched the same lines. `git apply` is all-or-nothing, so the run
            # root is exactly as it was and there is nothing to undo here.
            #
            # An ordinary recorded failure, which is the property that let this
            # design be built without inventing a state: it rides
            # `att.record_failure` onto the §3 breaker, the tree is already at
            # the last commit, and the retry re-does this item's work from the
            # new tip with the conflicting files named in its prior-attempt
            # context. What is *not* rescued is this attempt's model session:
            # the work is in a worktree that does not outlive the call, and
            # landing it unverified is the corruption the barrier exists to
            # prevent. §3 measured that cost as one item's model time and
            # called it the same thing a failed verify costs today.
            #
            # PARALLEL-BUILD.md §5 says stage 2 may treat a conflict as an
            # opaque verify failure and leave legibility to stage 3. Opaque is
            # not the same as silent: without this it is a `CalledProcessError`
            # out of a worker thread that takes the whole run with it.
            paths = ", ".join(exc.paths) or "no file named by git"
            return att.record_failure(
                f"landing conflicted: this item's diff no longer applies to the"
                f" run root, which moved while it worked ({paths}). git apply"
                f" said: {str(exc).splitlines()[0] if str(exc) else 'nothing'}",
                landing={
                    "phase": "apply",
                    "files": list(exc.paths),
                    "detail": str(exc)[:400],
                },
            )
        # The run root now holds this item's diff, and holds it whether or not
        # this attempt goes on to earn a commit. `run_item`'s `finally` reads
        # this to decide whether it owes the next item a rollback; see there.
        # Set only on the apply that succeeded, since the conflict above returns
        # with the run root untouched, because `git apply` is all-or-nothing.
        att.landed_from = pre_landing
    # The item's footprint the instant before the harness runs anything of its
    # own in the tree. Everything that appears between here and the gate below
    # was created by a command *this process* ran, not by the item's agent:
    # the work phase is over, its diff has just been applied, and nothing else
    # touches the tree in between. See `_verify_artifacts` for what is then
    # done with that fact.
    before_verify = repo.footprint(root)
    # Every file this landing discarded, named once, in the order it was first
    # discarded, so the one sentence an operator reads names every file however
    # many verify commands the item owns and counts each of them once.
    #
    # Deduplicated here because it cannot be deduplicated inside
    # `_verify_artifacts`: that runs once per verify command against a
    # ``before_verify`` captured once, and a ``.pyc`` that every command in the
    # sequence recreates is genuinely absent-then-present on every call, so
    # every call is individually right to name it. The comment that stood here
    # asserted the opposite invariant ("a path cannot be counted twice") and
    # was a false statement about a real one: the dedup held within a call and
    # not across calls. Run ``r_96187080b710`` items ``i_6a848435049a`` and
    # ``i_859e0b09db78`` each reported "discarded 4 file(s)" and then named one
    # file four times, once per verify command in the sequence.
    discarded: list[str] = []

    def tidy() -> None:
        for name in _verify_artifacts(
            conn, root, item_id, before_verify, item_scope
        ):
            if name not in discarded:
                discarded.append(name)

    # The live clock, for the reason every attempt timestamp now reads it: the
    # receipt's ``ran_at`` is what `progress` shows an operator as "verify last
    # ran at", and under the frozen run-level ``now`` every receipt in a run
    # carried the instant the run started. The orderings that read this column
    # already tie-break on rowid, so a real clock can only sharpen them.
    command, exit_code, window = run_verify(
        conn, path, att.run_id, item_id, att.attempt, root, now=att.beat_now(),
        item_scope=item_scope, tidy=tidy,
    )

    # The REPAIR detour (`plimsoll.repair`, which carries the whole argument).
    # A verify that failed against work that finished by itself is handed back
    # to the model once, on the tree it built, before the failure is recorded
    # and the tree reset. Everything that decides whether, and every way it
    # can come to nothing, is in that module; what is here is the one thing
    # that has to be: the verify that follows a repair is this function's own
    # verify, run again whole, under the same ``tidy`` and into a new window,
    # so the gate below cannot tell a tick earned on the second sequence from
    # one earned on the first except by the receipts being newer.
    #
    # A loop only because the bound is a number (``run.max_repairs``). At the
    # default of one it runs at most once, and at zero, which is every run
    # that predates the column, `repair.refusal` answers before anything
    # moves and this is the code that was here before.
    while exit_code not in (0, 2):
        why_not = repair.refusal(att, gated=gated, exit_code=exit_code)
        if why_not is not None:
            if (
                att.repair_limit > 0
                and not att.repairs
                and exit_code not in repair.NOT_A_JUDGEMENT
            ):
                # Said out loud: an operator who asked for repairs and sees a
                # reset instead is owed which rule decided it. Not after a
                # repair that was taken and did not work, where the attempt
                # row already says so.
                isolation.log(
                    f"{item_id}: verify failed ({exit_code}) and no repair"
                    f" step is taken: {why_not}"
                )
            break
        ended = repair.run_round(
            att,
            work=work,
            pinned=pinned,
            item_scope=item_scope,
            window=window,
            error=f"verify failed ({exit_code}): {command}",
            # The tree the work phase ran in, not the run root: a repair is
            # work, and work does not happen in the tree that holds the
            # harness's database and documents (PARALLEL-BUILD.md stage 1).
            run_step=lambda payload: _run_step(att, executor, work.path, payload),
            # The landing this function made above, available to be made
            # again: `repair._carry` says when it is needed.
            land=lambda: land_work(root, work, item_id),
        )
        if ended is not None:
            return ended
        # The item's footprint again, now that the repair's delta is in the
        # run root: what appears after this is once more only what the
        # harness's own commands leave. ``tidy`` reads the name, so it sweeps
        # against this from here on.
        before_verify = repo.footprint(root)
        command, exit_code, window = run_verify(
            conn, path, att.run_id, item_id, att.attempt, root,
            now=att.beat_now(), item_scope=item_scope, tidy=tidy,
            sequence=att.repairs,
        )

    if exit_code == 2:
        # SPEC.md §3 on-verify rule 1: preconditions unmet, nothing asserted —
        # neither pass nor fail. Parks sticky with the command as what is owed.
        #
        # "Owed" is a promise that an action exists. Exit 2 alone does not
        # establish one: a shell that cannot run the command exits 2 as
        # readily as a command that ran and found the world unready, and only
        # the first of those two is something an operator can go and do. So
        # the shell's own words decide which park this is. A parse error is
        # a defect in a frozen verify and no amount of patience clears it.
        refusal = shell_refused_to_run(_last_verify_output(conn, att.attempt))
        if refusal is not None:
            return att.park_unrunnable(command, refusal)
        return att.park_precondition_unmet(command)
    if exit_code != 0:
        # In a batch this is the other half of M1's count, and the honest
        # thing to say about it is that the harness cannot tell the two apart.
        # A verify that fails after a *clean* apply may be an ordinary defect
        # in this item's work, or it may be a semantic conflict (this item's
        # change and a sibling's both applying and being wrong together), and
        # nothing in the tree distinguishes them (§4.4). So the phase is
        # recorded as what it is, ``verify``, rather than as a conflict, and
        # the count is offered as a rate to judge a checklist by rather than
        # as a diagnosis of any one item.
        return att.record_failure(
            f"verify failed ({exit_code}): {command}",
            landing=(
                None
                if not gated
                else {"phase": "verify", "files": [], "detail": command[:400]}
            ),
        )

    # Before the gate's own measurement, for the same reason it runs before
    # each receipt's: the two have to be looking at one tree. The last verify
    # command's droppings were already swept inside `run_verify`, so on the
    # ordinary path this finds nothing; it is here so that the gate's SHA is
    # taken under the same rule as every SHA it is compared against, rather
    # than relying on the last thing `run_verify` happened to do.
    tidy()
    # ``window`` is the verify sequence that just closed: the receipts
    # `run_verify` wrote above and no others, and the tree it left. Without it
    # the gate compares every receipt to the tree it happened to see, which
    # refuses any sequence whose own first command moved the tree — the whole
    # of `r_bb72cd6e0801` item 10. With it, the comparison is between the tree
    # the sequence ended on and the tree about to be committed, and the span
    # between those two is where an edit by anything other than a verify
    # command shows up. See `receipts.check_gate`.
    # Named rather than passed inline, because it is compared twice: once here,
    # against the window the verify closed on, and once at the end of the
    # landing, against the tree `commit_item` is about to stage. This is the
    # tree the tick will be granted for, and everything between here and there
    # has to be accounted for or the tick attests to something else
    # (`_unaccounted_writes`).
    gate_tree = receipts.worktree_sha(root, item_scope)
    verdict = receipts.check_gate(
        conn,
        item_id,
        tree_sha=gate_tree,
        window=window,
    )
    if verdict.status in ("drop", "control_passed"):
        # The verify itself is lying; a retry re-runs the same lie. Halt.
        return att.record_gate_halt(verdict.detail)
    if verdict.status != "ok":
        # 'stale' (tree changed under a passing verify) or a missing/failed
        # receipt: suspicious on an unattended run, but a retry from the last
        # commit can legitimately re-earn the tick — a failure, not a halt.
        return att.record_failure(f"tick refused ({verdict.status}): {verdict.detail}")

    # Said once, here, for every discard this landing made. The sweeping itself
    # has already happened — before each receipt's SHA and before the gate's,
    # which is what stopped the harness's own bytecode from expiring the
    # item's receipt — and it happened before the footprint below is captured,
    # so the droppings are in neither the commit nor the scope diff.
    if discarded:
        # Said out loud rather than done quietly. This is the harness deleting
        # files from the tree it is building, and an operator reading
        # `run.log` is entitled to know which. It is not an event: SCHEMA.md
        # §3 enumerates the event types and adding one is not this fix's to
        # make.
        isolation.log(
            f"{item_id}: discarded {len(discarded)} file(s) created by this"
            f" item's verify commands outside its declared scope:"
            f" {', '.join(discarded)}"
        )

    files, insertions, deletions, staged_paths = stage_all(
        root, None if item_scope is None else isolation.part_pathspec(item_id)
    )
    # An item that wrote a document this run assembles from parts
    # (PARALLEL-BUILD.md stage 4). Refused here rather than allowed and then
    # silently overwritten by the render below, which is the failure this whole
    # stage exists to stop being silent. It is an ordinary recorded failure on
    # the §3 breaker, with the fragment path in the message, so the retry is
    # told where the entry actually goes; the freeze-time half
    # (`plan.validate_freeze_judgements`) catches the checklist that asked for
    # it, and this catches the item that did it anyway, on both executor paths.
    # After the gate and the staging, because it reads the item's staged
    # footprint, which is the one list that says what the item wrote whichever
    # side owned the tool loop (SPEC.md §16).
    trespass = assembly.direct_writes(conn, att.run_id, staged_paths)
    if trespass:
        return att.record_failure(assembly.trespass_message(item_id, trespass))
    # The other half of that scope: what the item wrote *outside* its part
    # directory, which the line above cannot see and no commit will take.
    # Captured at the same moment as the footprint, for the same reason (the
    # tree at this instant is this item's own writing) and reported after the
    # commit, below. Serial items are not scanned at all: `stage_all` above
    # already took the whole tree, so there is nothing outside it to lose.
    escaped_paths = () if item_scope is None else out_of_part_changes(root)
    # The item's whole footprint (1b-4): the worktree was reset to the last
    # commit at attempt start (or resumed from a transport-abandoned attempt's
    # tree — still this item's own writing), so the staged name-list at this
    # moment is exactly what this item touched. Captured before the COMMIT step
    # rather than after it, which is what keeps it a record of the item's work:
    # the delegate path gave that step a whole tool loop in this tree, and
    # `_unaccounted_writes` below is what now refuses anything it wrote there.
    # -z: raw NUL-separated names, so core.quotepath never octal-escapes a
    # non-ASCII path into a spurious mismatch.

    commit_payload = assemble_payload(
        "COMMIT",
        _pinned(conn, att.run_id, item_id, root),
        carry=(
            f"verify: exit 0 — all {len(pinned.verify_commands)} command(s)"
            " passed\n"
            f"staged diff: {files} file(s), +{insertions} -{deletions}\n"
            f"{_execute_note_block(att.execute_note)}"
            f"{_repair_note_block(att.repair_notes)}"
            f"{_staged_patch_block(root, item_id, item_scope)}"
        ),
    )
    try:
        # The run root, not ``work.path``. COMMIT is a land-phase step: the
        # diff it is summarising is already applied here, the worktree it was
        # written in is about to be given back, and a delegate runs its step
        # with ``cwd=`` whatever this argument says (SPEC.md §16). Anything it
        # wrote in the worktree would land after the transfer and be discarded
        # without a word. Safe under stage 2 for the same reason the verify
        # above it is: this runs inside the barrier.
        #
        # **Corrected 2026-08-04.** This comment used to say "It has no tools
        # today, so nothing was being lost", and that was the load-bearing
        # sentence in the argument for handing this step the run root. It was
        # true of `LoopExecutor`, which reads `step_tools.STEP_TOOLS` and finds
        # COMMIT's empty tuple, and false of `DelegateExecutor`, which built
        # one argv for all three steps with the permission gate conceded and no
        # tool restriction at all. Every observation in LATER.md's two entries
        # on this came from the delegate path, so the fact the safety argument
        # rested on was false wherever the failures were being seen.
        #
        # Two things now hold it up instead, and neither is a fact about
        # another module's table being remembered. The delegate's invocation
        # carries the empty set itself (`step_tools.delegate_tool_argv`,
        # exclusion), and the landing compares the tree the gate passed on with
        # the tree about to be committed (`_unaccounted_writes`, a backstop
        # that does not care which executor ran or whether its flags worked).
        # ``cwd`` is deliberately not the wall: an absolute path reaches the
        # run root from anywhere, so moving this step to a scratch directory
        # would buy the appearance of a boundary and not a boundary.
        commit_step = _run_step(att, executor, root, commit_payload)
    except TransientBackendError as exc:
        # Still in 'verifying' — release accepts that too (the COMMIT step
        # runs there), and the passed verify's receipt survives the abandon.
        return att.release_exhausted(exc)
    except AuthFailure as exc:
        # Also still in 'verifying' — the park's recorder requires it, and
        # the tick was never granted, so this is a park, not a retraction.
        return att.park_auth(exc, from_running=False)
    except EmptyExtraction as exc:
        # Also still in 'verifying': the tick was never granted, so a mute
        # COMMIT step is an ordinary recorded failure, not a retraction.
        return att.record_empty(exc, from_running=False)
    att.step_done(commit_step, beat=False)
    tripped = att.over_ceiling()
    if tripped:
        # Still in 'verifying' — the tick was never granted, so the abort is
        # a recorded park, not a retraction.
        return att.abort_over_cap(tripped, from_running=False)

    # DOC AUDIT, per-item half (SPEC.md §3, 1b-13): the loop records the dated
    # DEVLOG entry itself and re-renders DEVLOG.md from the table, after the
    # staged footprint was captured so the log never enters a scope diff,
    # and COMMIT will not complete unless the entry is there. The gate is a
    # structural obligation; a miss is an ordinary recorded failure riding the
    # §3 breaker, still in 'verifying' with the tick never granted. It asks
    # the `devlog` table rather than the file (schema v18), so a worktree
    # reset or a concurrent writer can no longer revert the evidence of an
    # obligation the item actually met.
    # A DEVLOG.md the §2 parser does not accept is human-authored and
    # read-only (D7), which is a fact about the project, not a crash. What
    # follows from that fact depends on whose tree this is, and until
    # r_76c07da2dede it did not: four items passed every verify (50, 50, 68 and
    # 40 assertions, exit 0 throughout) and were then failed for a target's own
    # 49KB DEVLOG.md not carrying a stamp the harness had just been forbidden to
    # write. Two contradictory things were being asked of the same file.
    #
    # On a `create` run the root is the harness's own, so an unstamped log there
    # is this harness's writer producing a file its own reader refuses. That is
    # D7, and it stays a recorded failure on the §3 ladder.
    #
    # On `adopt` and `extend` the target came with its documents. The refusal is
    # SCHEMA.md §2 working, the entry is in the `devlog` table either way (the
    # insert precedes the render, deliberately), and the gate below asks the
    # table. So the item lands. What is lost is the rendering, not the record,
    # and losing it silently is not an option: `audit.run_audit` reports the
    # unwritable log as a finding against question 1, into BLOCKED.md and the
    # `audit.ran` event, so an operator can tell "the harness kept its log" from
    # "the harness could not, because you own that file".
    try:
        audit.record_devlog(
            conn, root, item_id, statement, commit_step.text,
            run_id=att.run_id, now=now,
        )
    except RefusingHumanOverwrite as exc:
        if audit.harness_owns_documents(conn, att.run_id):
            return att.record_failure(f"doc audit: {exc}")
    # Unchanged and now the only per-item obligation: the record. It is asked of
    # the table, so it holds whether or not the rendering was allowed, and a
    # `create` run that reaches here without its entry still fails.
    if not audit.devlog_mentions(conn, item_id):
        return att.record_failure(f"doc audit: item id missing from {audit.DEVLOG}")

    # Documents this run assembles from parts (PARALLEL-BUILD.md stage 4),
    # rendered whole from every contributor's fragment in ordinal order. Here
    # for the three reasons the DEVLOG entry above is here: inside the landing
    # barrier, so nothing else is touching the run root; after the staged
    # footprint was captured, so the document is never reported as this item's
    # overreach; and before the commit, so it rides the contributing item's own
    # commit and one item is still one commit. An item that declares no
    # contribution reaches one indexed query and nothing else, which is what
    # keeps a checklist that never heard of this identical to the run it
    # produced before it existed.
    #
    # An operator's own unstamped copy is refused rather than replaced (D7,
    # `interpret.RefusingHumanOverwrite`), and joins the same recorded-failure
    # ladder the DEVLOG refusal above does. What is lost is the rendering; the
    # fragments are the record and they are this item's own files.
    try:
        assembly.assemble_for_item(
            conn, root, item_id, run_id=att.run_id, now=now
        )
    except RefusingHumanOverwrite as exc:
        return att.record_failure(f"assembled document: {exc}")

    # The last instruction before the tick, and the last moment the harness
    # can still tell whether the commit it is about to make is the only one
    # this item produced. `spanned` survives past here only on the one path
    # that lets the item tick anyway, and it is what stops the record
    # under-reporting when it does; see the `commit.made` emission below.
    spanned = False
    if watch_history:
        moved = _history_moved(root, head_before)
        if moved is not None:
            additive, found = moved
            where = head_before or "the unborn branch it started on"
            if not additive:
                # No setting reaches this. See `record_history_halt`.
                repo.rewind_head(root, head_before)
                return att.record_history_halt(
                    found + _HALTED_TAIL.format(where=where)
                )
            if bounds.foreign_commit_policy(conn, att.run_id) == "refuse":
                repo.rewind_head(root, head_before)
                return att.record_failure(found + _REFUSED_TAIL.format(where=where))
            # `record`: the tick stands and the attribution is corrected. Said
            # out loud on the way past, because an operator watching `run.log`
            # should not have to read the event stream to learn that something
            # else committed in the tree the harness is building. The event
            # below carries the numbers; this carries the fact.
            isolation.log(f"{item_id}: {found}{_RECORDED_TAIL.format(where=where)}")
            spanned = True

    # The tree half of the same span, asked after the history half because an
    # unmade history is the worse finding and should be the one reported when
    # both are true. Last, because the harness's own writes above it (the
    # DEVLOG render, the assembled documents) are part of what has to be
    # accounted for, and a check taken before them would have to predict them
    # instead of reading them. `_unaccounted_writes` carries the accounting;
    # `_stale_after_gate` carries why the answer is ``stale`` and why no
    # setting reaches it.
    strayed = _unaccounted_writes(
        conn, root, att.run_id, gate_tree=gate_tree, item_scope=item_scope
    )
    if strayed:
        return att.record_failure(_stale_after_gate(strayed, gate_tree))

    att.tick()
    info = commit_item(
        root,
        item_id,
        statement,
        body=commit_step.text,
        scope=None if item_scope is None else isolation.part_pathspec(item_id),
    )
    append_event(
        conn,
        path,
        att.run_id,
        "commit.made",
        item_id=item_id,
        data=_commit_record(
            root, item_id, info, spanned=spanned, span_from=head_before
        ),
    )
    # Writes that left the item's part directory: reported here because the
    # commit above could not take them and nothing else in the run will. The
    # pathspec is not widened to catch them, because `parts/<item_id>`
    # isolation is what makes a concurrent commit safe at all and widening it
    # reinstates the sibling interleaving `stage_all` documents. The honest
    # outcome is that the work is lost *and said to be lost*. `scope.exceeded` is the
    # event SCHEMA.md §3 admits for "the item's footprint left its scope", and
    # the part directory is precisely a parallel item's scope
    # (`isolation.scope_of`), so this is that event rather than a new type.
    # Emitted after commit.made, like the 1b-4 diff below: advisory, never
    # blocking, and the commit stands either way.
    if escaped_paths:
        append_event(
            conn,
            path,
            att.run_id,
            "scope.exceeded",
            item_id=item_id,
            data={
                "item_id": item_id,
                "patterns": [f"{isolation.part_pathspec(item_id)}/"],
                "files": list(escaped_paths),
                "detail": "written outside the item's part directory: not"
                " committed, and discarded by the next worktree reset",
            },
        )
    # Post-item scope diff (1b-4): advisory by construction — emitted after
    # commit.made, so the commit already stands whatever falls outside. An
    # unscoped item (no patterns declared) emits nothing.
    #
    # The harness's own four documents are not this item's overreach, and are
    # dropped from what is reported by the same predicate the part-directory
    # escape report above uses (`isolation.is_harness_document`, which carries
    # the argument and the measurements). They reach an item's footprint
    # routinely: an agent handed a worktree keeps the log in it, the diff lands
    # in the run root, and the render from the `devlog` table then replaces
    # whatever it wrote, several lines above this and before the commit. So the
    # file is in the footprint and its committed content is ours. Reporting it
    # fired this event on nearly every item of every parallel run, which is how
    # an advisory signal becomes wallpaper. Dropped from the report, not from
    # the diff: an item that strayed anywhere else is still named, and named
    # alone.
    patterns = scope.item_patterns(conn, item_id)
    if patterns:
        outside = tuple(
            p
            for p in scope.out_of_scope(staged_paths, patterns)
            if not isolation.is_harness_document(p)
        )
        if outside:
            append_event(
                conn,
                path,
                att.run_id,
                "scope.exceeded",
                item_id=item_id,
                data={
                    "item_id": item_id,
                    "patterns": list(patterns),
                    "files": list(outside),
                },
            )
    return "done"
