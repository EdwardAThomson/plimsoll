"""The REPAIR step: one bounded chance to fix a failed verify in place.

**The failure this answers.** Run ``r_dfba67967637``, item ``i_6c033a203b4d``:
an hour of work, 843 lines across 16 files, five verify commands passed and
the sixth failed one line of a self-test (a counter that no longer matched).
`attempt.ItemAttempt.record_failure` did what SPEC.md §3 says: the attempt
failed, the tree was reset to the last commit, and the item started again from
nothing. About an hour and eight dollars to redo work that needed a small fix.
SPEC.md §4 already has the sentence for it, written about transport: *"a retry
that discards finished work is worse than no retry, because it spends again to
reach a state it already had."*

**What a repair is.** A fourth step, run only when the work phase finished by
itself and the harness's verify then failed. The item goes back from
``verifying`` to ``running``, the model is handed the failing command, what it
printed, which commands passed, and its own notes, and it edits the tree it
already built. Then the item returns to ``verifying`` and the **whole** verify
sequence runs again from the first command. A pass is an ordinary pass: gate,
COMMIT, tick, commit. A failure is an ordinary failure: `record_failure`, the
§3 breaker, a reset and a retry, exactly as before this module existed.

**Why the tree is reset on failure, and why this does not defeat it.** The
project gives three reasons for the reset, in three places:

- SPEC.md §3, claim expiry: *"a half-finished item's tree is not a state the
  loop reasoned about."*
- `loop.run_item`: *"Pause and every other abandon still reset: their debris
  could make the retry's verify pass spuriously."*
- SPEC.md §3, receipts: a tick is bound to the tree its verify ran against.

None of them is a distrust of work that finished and was then judged. The
first two are about a tree nobody finished: a killed process, a paused step, a
step the harness stopped. A repair is refused for every one of those
(`refusal`), so an interrupted tree is still never built on. The third is kept
whole: a repair never ticks anything. It changes the tree, and the tick is
then earned the only way a tick is ever earned, by a fresh verify window whose
receipts were all written after the repair and whose closing SHA is the tree
about to be committed (`receipts.VerifyWindow.opened_after`). The receipts of
the failed sequence stay on the attempt as history and can tick nothing.

What a repair does add is a new way to cheat, and it is the obvious one: a
model told "this check fails" can make the check pass without making the work
right. `payload.RepairBrief.render` says not to. What does not depend on the
model agreeing:

- **The verify commands are not in the tree.** They are rows, frozen with the
  checklist, and no step can edit them. The one door (`plimsoll amend-verify`,
  evidence-gated) stays shut for this step: `run_round` compares the item's
  live verify set before and after, and a repair during which it changed is
  refused and falls back. That is stricter than EXECUTE, which is offered the
  door on a retry.
- **The full sequence runs again**, not only the command that failed, so a fix
  that breaks an earlier check is caught by that check.
- **The assertion-count rule still compares against the previous receipt**
  (`receipts.check_gate`), and the previous receipt is now the pre-repair one.
  A repair that makes a suite pass by running less of it is a ``drop``, which
  parks the item as a lying verify.
- **Negative controls run again** with their commands.
- **A repair that changed nothing is not re-verified.** A second run of the
  same commands over the same tree can only pass by being flaky, and a tick
  earned by re-rolling is not a tick.
- **What the repair touched is on the record**: the files are named on the
  ``item.state_changed`` edge that ends the step, so an operator can see a
  repair that edited a test file without reading a diff.
- **A repair step that did not run to its own answer earns nothing.** A
  delegate that crashed, a step the harness stopped, a call that reached
  outside the worktree: whatever it had written is a half-finished tree, and
  it is recorded as abandoned and not verified.

**Where it runs.** In the tree the work phase ran in (`repo.WorkTree.path`):
the item's own worktree for a serial item, the run root for an item confined
to a part directory. Never the run root for a serial item, for the reason
PARALLEL-BUILD.md stage 1 gives for PREPARE and EXECUTE. The repair's own
delta is then carried into the run root as one all-or-nothing patch
(`repo.transfer`), which touches only the files the repair touched, so an
incremental build in the run root rebuilds only those. When that patch is
refused, usually because a verify command rewrote a file the repair also
edited, the first landing is taken back out and the worktree is landed again
whole (`_carry`).

**Where it does not run: a gated landing.** An item landing through
`isolation.LandingOrder` holds the barrier every sibling is waiting behind,
and a model session inside it would stall the whole batch for as long as the
session took. Its worktree is also not the tree that failed: a verify that
fails after a clean apply in a batch may be a semantic conflict with a sibling
that landed first (PARALLEL-BUILD.md §4.4), and the sibling's work is in the
run root, not in this item's worktree. So a gated landing fails exactly as it
did, and says so in ``run.log``.

**Bounded.** At most `bounds.repair_limit` repairs per attempt (one, for a run
started since schema v32; none for a run that predates it). The step's spend
is folded into the attempt like any other step's (`ItemAttempt.step_done`),
the §5 item ceiling is checked after it, and it starts no new attempt, so it
consumes no iteration of the run's budget and no rung of the §3 retry ladder.

Nothing here commits, ticks or resets. Those stay where they were.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from plimsoll import isolation, notes, receipts, repo
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.loop_errors import EmptyExtraction, PathEscapesRoot
from plimsoll.payload import (
    REPAIR_STEP,
    RETRY_OUTPUT_CHARS,
    PinnedContext,
    RepairBrief,
    StepPayload,
    assemble_payload,
)
from plimsoll.step import StepResult
from plimsoll.turn import AuthFailure, TransientBackendError

if TYPE_CHECKING:
    from plimsoll.attempt import ItemAttempt

# A verify exit that is not "the work was run and found wanting", so there is
# nothing for a repair to fix. 0 passed. 2 is SPEC.md §3 rule 1, preconditions
# unmet, and parks. 124 is `verify._run_shell`'s word for a command that hung:
# what it printed is whatever it had got to, no judgement was reached, and the
# likeliest causes (a slow machine, a process waiting on a display) are not in
# the tree. A hang keeps the behaviour it had.
NOT_A_JUDGEMENT = (0, 2, 124)

# How many of the files a repair changed are named on the event. The count is
# always exact (`files_total`); the list is for reading.
FILES_NAMED = 20


def refusal(att: ItemAttempt, *, gated: bool, exit_code: int) -> str | None:
    """Why this failed verify gets no repair step, or ``None`` when it gets one.

    Every reason here is a case the task of repairing does not fit, and each
    keeps exactly the ending it had before repairs existed. The sentence is
    for ``run.log``; nothing matches on it.
    """
    if att.repair_limit <= 0:
        return "this run takes no repair steps"
    if exit_code in NOT_A_JUDGEMENT:
        return f"exit {exit_code} is not a judgement of the work"
    if att.repairs >= att.repair_limit:
        return f"the attempt has used its {att.repair_limit} repair step(s)"
    if gated:
        return (
            "the landing holds the batch's barrier, and this item's worktree"
            " does not contain what its siblings landed"
        )
    if not att.work_finished():
        return "a step of this attempt did not run to its own end"
    if att.pause_requested():
        return "a pause was requested"
    return None


def verify_set(conn: sqlite3.Connection, item_id: str) -> tuple[tuple, ...]:
    """The item's live verify commands, as the gate will read them.

    Taken before a repair step and again after it. The rows are frozen and no
    step can write them, but ``plimsoll amend-verify`` can supersede one, and
    a repair is the one step that may not use that door: it has just been told
    which check stands between it and a commit.
    """
    return tuple(
        conn.execute(
            "SELECT id, command, negative_control, assertion_regex FROM verify_cmd"
            f" WHERE item_id = ? AND {LIVE_VERIFY_SQL} ORDER BY rowid",
            (item_id, item_id),
        ).fetchall()
    )


def brief(
    att: ItemAttempt,
    *,
    window: receipts.VerifyWindow,
    work: repo.WorkTree,
    runs_commands: bool = False,
) -> RepairBrief | None:
    """What the verify sequence that just closed found, for the step fixing it.

    Read from the receipts that sequence wrote and from nothing else, which is
    `attempt._prior_attempt`'s rule: `verify.run_verify` writes a receipt for
    every completed execution before it breaks on a non-zero exit, so the
    failing command's own output is there, and the commands that passed are
    the receipts before it. Commands after the failure were never run and are
    named as such, because "five passed" would otherwise read as "five of
    five".

    ``None`` when the window holds no failing receipt. That should not happen
    for a sequence that returned non-zero, and a repair with nothing to point
    at is not started.

    ``runs_commands`` is whether the step's executor owns its tool loop. Only
    such a step is told where the verify ran and that it may run the command
    itself: the harness-owned loop's REPAIR can do neither, and a brief that
    named the run root to it was an invitation to `PathEscapesRoot`
    (`payload.RepairBrief.runs_commands`).
    """
    conn, item_id = att.conn, att.item_id
    rows = conn.execute(
        "SELECT verify_cmd_id, command, exit_code, output_tail, output_truncated"
        " FROM receipt WHERE attempt_id = ? AND rowid > ? ORDER BY rowid",
        (window.attempt_id, window.opened_after),
    ).fetchall()
    failing = [row for row in rows if row[2] != 0]
    if not failing:
        return None
    verify_id, command, exit_code, output_tail, output_truncated = failing[-1]
    ran = {row[0] for row in rows}
    recorded = output_tail or ""
    shown, _ = receipts.output_tail(recorded, RETRY_OUTPUT_CHARS)
    return RepairBrief(
        round=att.repairs + 1,
        limit=att.repair_limit,
        verify_id=verify_id,
        command=command,
        exit_code=exit_code,
        output=shown,
        output_chars=len(recorded),
        output_truncated=bool(output_truncated),
        passed=tuple((row[0], row[1]) for row in rows if row[2] == 0),
        not_run=tuple(
            (vid, cmd) for vid, cmd, _, _ in verify_set(conn, item_id) if vid not in ran
        ),
        execute_note=att.execute_note,
        progress_note=notes.of_attempt(att.root, item_id, att.attempt),
        # Only where the two differ, and only to a step that can go and
        # look. An item confined to a part directory works in the run root,
        # and telling it the verify ran "elsewhere" would send it looking for
        # a second tree.
        verify_root=str(att.root) if work.isolated and runs_commands else "",
        runs_commands=runs_commands,
    )


def _tree(work: repo.WorkTree, item_scope: Path | None) -> str:
    """The tree a repair step is about to change, or has just changed.

    The whole worktree for a serial item and the item's part directory for a
    confined one, which is the same split `receipts.worktree_sha` makes for
    the gate: a confined item shares the run root with siblings that are
    writing at this moment, and their files are not this repair's doing.
    """
    if item_scope is None:
        return repo.content_tree(work.path)
    return receipts.worktree_sha(work.path, item_scope)


def run_round(
    att: ItemAttempt,
    *,
    work: repo.WorkTree,
    pinned: PinnedContext,
    item_scope: Path | None,
    window: receipts.VerifyWindow,
    error: str,
    run_step: Callable[[StepPayload], StepResult],
    land: Callable[[], None],
) -> str | None:
    """One repair step. ``None`` means verify again; a string is how it ended.

    Called by `loop._land_phase` with the item in ``verifying``, a verify
    sequence just closed on a failure, and `refusal` having said yes.
    ``error`` is the sentence that failure would have been recorded under, and
    is what every fall-back below records, so an attempt whose repair did not
    work out reads in the attempt row exactly as it would have read without
    one. What became of the repair, and what the step reported, go on the
    ``failed`` edge beside it (`ItemAttempt.repair_ending`).

    On ``None`` the item is back in ``verifying``, the run root holds the
    repaired tree, and the caller runs the full verify sequence again. That
    is the only path on which anything new can be earned.

    Every other return has already recorded its ending:

    - the step could not be run to its end (transport exhausted, credential
      refused, an empty reply twice): the repair did not happen, so the failed
      verify stands and is recorded as the failure it was. Not a release: the
      attempt was consumed by a verify that judged finished work, not by
      weather, and a retry is what that has always earned;
    - the §5 ceiling tripped during the step: `abort_over_cap`, as after any
      step;
    - a pause arrived during the step: `pause_item`, as after any step;
    - the step changed nothing, or changed the item's verify set, or its
      changes would not apply to the run root: the failed verify stands.

    ``run_step`` is `loop._run_step` bound to this attempt, its executor and
    the tree the work phase ran in, and ``land`` is `loop.land_work` bound to
    this item's worktree. Both are passed in rather than imported because
    `plimsoll.loop` imports this module.
    """
    conn, item_id, root = att.conn, att.item_id, att.root
    facts = brief(att, window=window, work=work, runs_commands=pinned.owns_tool_loop)
    if facts is None:
        return att.record_failure(error)
    before_set = verify_set(conn, item_id)
    before_tree = _tree(work, item_scope)
    keeps_note = pinned.owns_tool_loop
    if keeps_note:
        # `loop.run_item` archived this attempt's note when the work phase
        # ended. Put back, so the step continues the note it was keeping and
        # the harvest below archives one account of the attempt, not two.
        notes.reopen(root, work.path, item_id, att.attempt)

    att.begin_repair(
        reason=f"repair {facts.round}/{facts.limit}: {error}",
        record={
            "phase": "started",
            "verify_cmd_id": facts.verify_id,
            "command": facts.command,
            "exit_code": facts.exit_code,
            "passed": [vid for vid, _ in facts.passed],
            "not_run": [vid for vid, _ in facts.not_run],
        },
    )
    isolation.log(
        f"{item_id}: {error}; the work phase had finished, so a repair step"
        f" ({facts.round} of {facts.limit}) gets the tree before it is reset"
    )
    try:
        try:
            result = run_step(
                assemble_payload(REPAIR_STEP, pinned, carry=facts.render())
            )
        finally:
            if keeps_note:
                notes.harvest(root, work.path, item_id, att.attempt)
    except (
        TransientBackendError,
        AuthFailure,
        EmptyExtraction,
        PathEscapesRoot,
    ) as exc:
        # `PathEscapesRoot` with the other three, and only here. In PREPARE
        # and EXECUTE it stays the hard raise SPEC.md §8 makes it. Here the
        # item already has a failure to record, the refused call was never
        # performed, and letting the raise out of `run_item` would trade a
        # recorded failure and a retry for a dead run with the item stranded
        # in ``running``. The escape is named on the record either way.
        return _fall_back(
            att,
            error,
            phase="abandoned",
            why=f"the repair step did not run to its end ({type(exc).__name__}: {exc})",
        )
    att.step_done(result)
    if result.failed or result.stopped is not None:
        # The step ended without an answer of its own: the executor could not
        # run it, or the harness stopped it. ``text`` is then the executor's
        # account of that, not a repair's closing note, and whatever the step
        # had written is the half-finished tree a repair is never offered to
        # (`refusal`), so it is not verified. Said as what it was, with the
        # executor's reason, and not as a repair that "changed nothing".
        reason = result.stopped.reason if result.stopped is not None else result.text
        return _fall_back(
            att,
            error,
            phase="abandoned",
            why=f"the repair step did not run to an answer ({reason})",
        )
    att.repair_notes.append(result.text)
    att.repair_note = result.text
    tripped = att.over_ceiling()
    if tripped:
        att.end_repair(reason=tripped, record={"phase": "abandoned", "detail": tripped})
        return att.abort_over_cap(tripped, from_running=False)
    if att.pause_requested():
        return att.pause_item()

    if verify_set(conn, item_id) != before_set:
        return _fall_back(
            att,
            error,
            phase="refused",
            why=(
                "the item's verify commands changed during the repair step,"
                " which is the one step that may not amend them"
            ),
        )
    after_tree = _tree(work, item_scope)
    if after_tree == before_tree:
        return _fall_back(
            att,
            error,
            phase="unchanged",
            why=(
                "the repair step changed nothing in the tree, and the same"
                " commands over the same tree are not run again for a"
                " different answer"
            ),
        )
    changed = receipts.tree_diff(work.path, before_tree, after_tree)
    if work.isolated:
        refused = _carry(att, work, before_tree, after_tree, land)
        if refused is not None:
            paths = ", ".join(refused.paths) or "no file named by git"
            return _fall_back(
                att,
                error,
                phase="conflicted",
                why=(
                    "the repair step's changes could not be applied to the run"
                    f" root ({paths}), either as the repair's own patch or by"
                    " landing the worktree again whole"
                ),
            )
    att.end_repair(
        reason="REPAIR finished",
        record={
            "phase": "finished",
            "files": list(changed[:FILES_NAMED]),
            "files_total": len(changed),
        },
    )
    return None


def _carry(
    att: ItemAttempt,
    work: repo.WorkTree,
    before_tree: str,
    after_tree: str,
    land: Callable[[], None],
) -> repo.TransferConflict | None:
    """Put the repaired worktree's content into the run root. None when done.

    Two ways, the cheap one first, which is `loop.land_work`'s own shape (the
    seed first, a reconciled base only on a refusal).

    **The repair's own delta.** The run root already holds everything the
    work phase wrote, applied by the landing this attempt made before its
    first verify, so the patch from the worktree before the repair to the
    worktree after it is all that is missing. It touches only the files the
    repair touched, which is what keeps an incremental build in the run root
    from recompiling the whole item.

    **The whole landing again**, when that patch is refused. It is refused
    when something in the run root no longer matches the worktree at a file
    the repair edited, and the usual cause is the verify itself: a command
    that rewrites a report, a snapshot or a build product the repair also
    touched. That is not a conflict between two pieces of work, and
    discarding a good repair over it was the first version's mistake. So the
    first landing is taken back out (the exact inverse `loop._roll_back_landing`
    uses, which also removes what the verify wrote into tracked files) and the
    worktree is landed whole through ``land``, concessions included. The run
    root is then what a first landing of the repaired tree would have made
    it, and the verify that follows writes its own files afresh.

    ``att.landed_from`` is kept true throughout, because `loop.run_item`'s
    rollback reads it on every ending: unchanged by the delta, cleared once
    the first landing is out, and set again only when the second is in. A
    refusal of both leaves it cleared with the run root at its pre-landing
    content, so there is nothing left for that rollback to undo.
    """
    root = att.root
    try:
        repo.transfer(root, root, before_tree, after_tree)
        return None
    except repo.TransferConflict:
        pass
    try:
        if att.landed_from is not None:
            repo.transfer(root, root, repo.content_tree(root), att.landed_from)
            att.landed_from = None
        pre_landing = repo.content_tree(root)
        land()
    except repo.TransferConflict as exc:
        return exc
    att.landed_from = pre_landing
    isolation.log(
        f"{att.item_id}: the repair's own patch would not apply to the run"
        " root, which a verify command had rewritten; the worktree was landed"
        " again whole instead"
    )
    return None


def _fall_back(att: ItemAttempt, error: str, *, phase: str, why: str) -> str:
    """The repair came to nothing: the failed verify stands, recorded as it was.

    Back to ``verifying`` first, because that is where `queue.record_failure`
    records from and because it is the truth: the item is the harness's again.
    The ``failed`` edge that follows carries the same phase, so the two
    records agree about what became of the repair.
    """
    isolation.log(f"{att.item_id}: {why}; falling back to the recorded failure")
    att.repair_phase = phase
    att.repair_detail = why
    att.end_repair(reason=f"repair {phase}: {why}", record={"phase": phase, "detail": why})
    return att.record_failure(error)
