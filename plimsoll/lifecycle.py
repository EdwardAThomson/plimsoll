"""Run lifecycle — ``stop`` / ``pause`` / ``resume`` / ``kill`` (core-plan #16).

SPEC.md §7's verb table, and the queue (§3) is what makes it nearly free: the
durable item state *is* the resume mechanism, so none of this needs a separate
checkpoint system.

| verb   | effect                                                              |
| ------ | ------------------------------------------------------------------- |
| stop   | finish the current item, commit it, exit. The clean one.            |
| pause  | abandon the in-flight step, release the claim, exit now.            |
| resume | reclaim from queue state and carry on. No arguments — the queue     |
|        | knows.                                                              |
| kill   | immediate. The claim expires and is reclaimed on next start (§3).   |

The cooperative half is a control file, ``.plimsoll/control``, holding one verb
— file-based so it works unchanged once the loop is detached from any terminal
(core-plan #16b) and an operator's ``stop`` needs no pipe to the process.
``kill`` deliberately has no request function: kill IS process death, and its
harness half is entirely the startup reclamation ``run_loop`` performs
(``queue.reclaim_stale`` ends the dead attempt ``outcome='reclaimed'`` and
returns the claim to ``ready``; the per-item loop resets the worktree to the
last item commit before the retry).

``run.end_reason`` admits ``goal_verified``, ``goal_unverified`` and
``operator_stopped`` (``db.END_REASONS``; SCHEMA.md §1: "a run that ends any
other way is a harness bug"). So pause, kill, an exhausted iteration budget,
and an all-blocked queue do NOT end the run — ``run_loop`` returns with the run
row still open, and the operator's later ``stop`` (or completion after their
intervention) is what closes it. A ``stop`` honored with no item in flight ends
the run immediately; that is also how a budget or blocked halt is resolved.

The third value is schema v21 and is not a third *kind* of ending: a run that
reaches the end of its queue is over either way. It is the verdict, which is
what this column has always been for, and it exists because the run used to
assert one it had not earned. ``goal_verdict`` decides it from what the
acceptance criteria did.

Timestamps are parameters, never clocked here (project convention).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from concurrent import futures
from pathlib import Path
from typing import TYPE_CHECKING

from plimsoll import (
    audit,
    blocked,
    bounds,
    capacity,
    db,
    interpret,
    isolation,
    loop,
    plan,
    presets,
    queue,
    stall,
)
from plimsoll import executor as executor_mod
from plimsoll.db import ensure_state_dir, state_dir
from plimsoll.events import append_event
from plimsoll.interpret import RefusingHumanOverwrite
from plimsoll.turn import Backend

if TYPE_CHECKING:
    from plimsoll.executor import Executor

CONTROL_FILENAME = "control"
CONTROL_VERBS = ("stop", "pause")

# Claim TTL for startup reclamation: how stale a claim's heartbeat may be
# before the claim is treated as abandoned and the item returned to `ready`.
#
# The old value, 300s flat, rested on "a live loop touches the heartbeat at
# least once per item claim". That premise is wrong in the same way
# `progress.HEARTBEAT_TTL_S`'s was, and for the same reason: beats happen at
# step boundaries (`loop.run_item`), never *inside* a step, and one delegate
# step is a whole `claude -p` session bounded by `DELEGATE_STEP_TIMEOUT_S`
# (3600s). A healthy delegate step could therefore go twelve times the claim
# TTL without beating.
#
# (2026-12-06: that constant is now the 14400 s backstop behind liveness
# supervision, `plimsoll/supervise.py`, so the multiple is forty-eight and the
# argument is unchanged. The supervisor could beat the claim from the step's
# own stream and let this come down; `docs/LATER.md` has that.)
#
# It has never bitten, and not because of the numbers. `queue.reclaim_stale`
# has exactly one caller — the startup sweep in `run_loop` — and `cli.py`
# refuses to start a second driver while a loop is alive, so the only thing
# that ever sweeps is a process starting when nothing is running. The safety
# was entirely in that call-site accident: add a periodic sweep, or dispatch
# more than one worker, and a healthy item gets reclaimed mid-step while its
# worker keeps going.
#
# So it is derived, not guessed: the longest a healthy step can take plus the
# harness-side tail after the last beat. Imported rather than copied, because
# two numbers that must stay in step drift the moment one is edited alone.
CLAIM_GRACE_S = 300
LOOP_CLAIM_TTL_S = CLAIM_GRACE_S
DELEGATE_CLAIM_TTL_S = int(executor_mod.DELEGATE_STEP_TIMEOUT_S) + CLAIM_GRACE_S

# Kept as the conservative default for callers that cannot say which executor
# a run used. Reclaiming too eagerly is the dangerous direction, so anything
# that knows the run should call `claim_ttl` instead.
CLAIM_TTL_S = LOOP_CLAIM_TTL_S


def claim_ttl(executor_kind: str | None) -> int:
    """How stale a claim may be, per executor (SCHEMA.md §1's comparability)."""
    return DELEGATE_CLAIM_TTL_S if executor_kind == "delegate" else LOOP_CLAIM_TTL_S


class LifecycleError(Exception):
    """Base for lifecycle failures — always typed, never a silent fallback."""


class UnknownRun(LifecycleError):
    """No run row with the given id."""


class RunAlreadyEnded(LifecycleError):
    """The run has ``ended_at`` set; drive it no further."""


class UnknownControlVerb(LifecycleError):
    """The control file holds something other than a known verb.

    Loud on purpose: a garbled operator request silently ignored would leave
    the operator believing a stop is pending when nothing is.
    """


# --- control plane ----------------------------------------------------------


def control_path(root: str | Path) -> Path:
    """The control file for the state dir rooted at ``root``."""
    return state_dir(root) / CONTROL_FILENAME


def _write_control(root: str | Path, verb: str) -> None:
    path = control_path(root)
    ensure_state_dir(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(verb + "\n", encoding="utf-8")
    os.replace(tmp, path)  # atomic: the loop never reads a half-written verb


def request_stop(root: str | Path) -> None:
    """Ask the loop to finish the current item, commit it, and end the run."""
    _write_control(root, "stop")


def request_pause(root: str | Path) -> None:
    """Ask the loop to abandon in-flight work, release the claim, and exit."""
    _write_control(root, "pause")


def read_control(root: str | Path) -> str | None:
    """The pending verb, or ``None``; unknown content raises, never ignores."""
    path = control_path(root)
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not text:
        return None
    if text not in CONTROL_VERBS:
        raise UnknownControlVerb(
            f"control file {path} holds {text!r}; expected one of {CONTROL_VERBS}"
        )
    return text


def clear_control(root: str | Path) -> None:
    """Consume the pending verb — the driver's acknowledgement."""
    control_path(root).unlink(missing_ok=True)


# --- run end ----------------------------------------------------------------


def _run_row(conn: sqlite3.Connection, run_id: str) -> tuple:
    row = conn.execute(
        "SELECT ended_at, mode, preset, model, backend, ceiling_unit,"
        " ceiling_value, executor FROM run WHERE id = ?",
        (run_id,),
    ).fetchone()
    if row is None:
        raise UnknownRun(f"no run {run_id!r}")
    return row


def _record_exhausted(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: str | Path,
    now: float,
) -> None:
    """Say, three ways, that the queue has nothing runnable left.

    Three because the operator may be reading any one of them and none is a
    superset of the others: the event stream is what a watcher tails, the run
    row is what `progress` reads, and BLOCKED.md is the only one that survives
    the database being unreadable and the only one that says *what is owed*.

    Writing BLOCKED.md must never be what stops this being recorded, so a
    refusal to overwrite an operator's own file is caught: the event is the
    durable record and the file is a rendering of it.
    """
    parked = blocked.blocked_items(conn, run_id)
    waiting = blocked.waiting_on_blocked(conn, run_id)
    done, total = _item_counts(conn, run_id)
    append_event(
        conn,
        path,
        run_id,
        "run.exhausted",
        data={
            "items_done": done,
            "items_total": total,
            "blocked": [f"#{item['ordinal']} {item['id']}" for item in parked],
            "waiting_on_blocked": len(waiting),
        },
    )
    try:
        blocked.write_blocked(
            conn,
            run_id,
            root=root,
            generated_at=_stamp_time(now),
        )
    except RefusingHumanOverwrite:
        pass


def _stamp_time(now: float) -> str:
    return blocked.stamp_time(now)


def _drive_batch(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    batch: list[str],
    drive: Callable[..., str],
    landing: isolation.LandingOrder | None = None,
    width: int | None = None,
    tick: Callable[[], object] | None = None,
) -> list[str]:
    """Run a parallel batch to completion; return every item's final state.

    Threads, not processes: every step is a subprocess or an HTTP call, so the
    GIL is not the constraint and a thread keeps the one sqlite connection and
    the one event stream shared, which is what makes seq allocation and the
    commit lock work at all.

    Nothing is cancelled when one item fails. Each item's failure is already
    recorded against itself — a failed attempt, a park, a block — and killing
    its siblings mid-step would abandon work that was going fine and leave
    their attempts open. The batch is a scheduling decision, not a
    transaction.

    ``landing`` is the barrier the batch's landings queue at, handed to every
    worker so they queue at the *same* one (PARALLEL-BUILD.md stage 2). ``None``
    keeps the pre-stage-2 behaviour for a batch of parallel inquiry items,
    whose isolation is a part directory and whose commits are already scoped to
    it: they have nothing to serialise, which is why they never needed a
    barrier and why a batch is all of one kind (`isolation.parallel_batch`).

    ``width`` is how many items run at once and ``batch`` is how many run at
    all; they were the same number until an item could hand its landing over
    (`isolation.LandingOrder.defer`) and give its slot to the next item in the
    checklist. The pool does the queuing: ``batch`` tasks are submitted to
    ``width`` threads, and a worker that defers returns, which is what frees
    the thread. ``None`` means the old arrangement, one worker per item.

    **This thread is the lander.** It was previously blocked in
    ``as_completed`` doing nothing while N workers each waited their turn; it
    now walks the barrier in ordinal order and performs the landings itself
    (`isolation.LandingOrder.drain`). Two things fall out of that and neither
    is incidental: one landing at a time is structural rather than derived, and
    a worker starting an item cannot seed its worktree mid-landing, because the
    thread that would do the landing is the thread taking the lock. ``tick`` is
    the driver's control poll, which is what keeps the loop's heartbeat alive
    while the lander waits on the slowest work phase in the batch.
    """
    # One connection per worker, opened here on the driver's thread rather
    # than inside the worker. `db.reconnect` reads `PRAGMA database_list` off
    # the *shared* connection to find the file, and N threads doing that at
    # once against one `sqlite3.Connection` intermittently read back each
    # other's statement: seen as ``cannot reconnect to an in-memory database``
    # raised against a database that is on disk. Serialised by construction,
    # since nothing is running yet when this line does, rather than by a lock,
    # because the shared connection has no other concurrent reader to keep in
    # step with once the reconnects are out of the workers.
    connections = {item_id: db.reconnect(conn) for item_id in batch}

    def in_own_connection(item_id: str) -> str:
        try:
            return drive(item_id, connections[item_id], landing)
        except BaseException:
            # A worker that dies before `run_item`'s own `finally` is reached —
            # an exhausted iteration budget, a refused claim — never released
            # the barrier, and the lander would then wait for it forever. The
            # release is idempotent and the item's failure is recorded below,
            # so this is a deadlock removed and nothing else.
            if landing is not None:
                landing.release(item_id)
            raise

    def crashed(item_id: str, exc: BaseException) -> None:
        # One worker's crash must not vanish into a future nobody reads.
        # Recorded against the run before it propagates, so the event stream
        # shows which item died even if the traceback only names the driver.
        append_event(
            conn,
            path,
            run_id,
            "item.state_changed",
            item_id=item_id,
            data={
                "from": "running",
                "to": "failed",
                "reason": f"worker raised: {type(exc).__name__}: {exc}",
            },
        )

    results: dict[str, str] = {}
    try:
        with futures.ThreadPoolExecutor(max_workers=width or len(batch)) as pool:
            submitted = {
                pool.submit(in_own_connection, item_id): item_id for item_id in batch
            }
            if landing is not None:
                # The landings, on this thread, in ordinal order, while the
                # workers work. Returns once every item in the batch has landed
                # or told the barrier it never will.
                landing.drain(tick=tick)
            for future in futures.as_completed(submitted):
                item_id = submitted[future]
                try:
                    results[item_id] = future.result()
                except bounds.IterationBudgetExhausted:
                    raise
                except Exception as exc:  # noqa: BLE001 - recorded, then re-raised
                    crashed(item_id, exc)
                    raise
        if landing is not None:
            # A deferred item's future returned `loop.LANDING_DEFERRED` the
            # moment it handed over; its real ending is what the landing
            # produced. Nothing above this function ever meets the sentinel.
            for item_id, outcome in landing.outcomes().items():
                results[item_id] = outcome
            for item_id, exc in landing.errors().items():
                crashed(item_id, exc)
                raise exc
    finally:
        # Including the path where one worker raised and the pool's exit
        # waited for the rest: every connection opened above is closed, or a
        # long run leaks one file handle per item it ever dispatched.
        for worker_conn in connections.values():
            worker_conn.close()
    return [results[item_id] for item_id in batch]


def _item_counts(conn: sqlite3.Connection, run_id: str) -> tuple[int, int]:
    done, total = conn.execute(
        "SELECT COALESCE(SUM(state = 'done'), 0), COUNT(*) FROM item"
        " WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    return done, total


def end_run(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    end_reason: str,
    now: int,
    detail: dict | None = None,
) -> None:
    """Close the run row and emit ``run.ended`` — the only path to an end.

    ``end_reason`` is constrained by the schema CHECK to the three legal
    reasons (``db.END_REASONS``); anything else is a harness bug and the
    INSERT-side constraint is allowed to say so.

    ``detail`` is merged into the event's ``data``. It carries the `growth`
    key on an open run, saying which bound stopped the frontier, and the
    `acceptance` key on every run that reached its ending through the queue,
    saying what the goal's own criteria did.

    The verdict itself is on the row and not in the payload. It used to be the
    other way about: the CHECK admitted two values, so an open run whose
    frontier stopped growing recorded ``goal_verified`` with the honest reason
    riding in this dict, and every reader of ``run.end_reason`` was told the
    goal had been verified by a run that had executed no criterion at all.
    Schema v21 widened the CHECK to three (``db.END_REASONS``) so the row can
    say which it was. The payload keeps what a verdict cannot hold: which
    criterion failed, and which could not be attempted.
    """
    ended_at = _run_row(conn, run_id)[0]
    if ended_at is not None:
        raise RunAlreadyEnded(f"run {run_id!r} already ended at {ended_at}")
    with conn:
        conn.execute(
            "UPDATE run SET ended_at = ?, end_reason = ? WHERE id = ?",
            (now, end_reason, run_id),
        )
    done, total = _item_counts(conn, run_id)
    data = {"end_reason": end_reason, "items_done": done, "items_total": total}
    if detail:
        data.update(detail)
    append_event(conn, path, run_id, "run.ended", data=data)


def goal_verdict(mode: str, verdict: interpret.AcceptanceVerdict) -> str:
    """The ``end_reason`` a run has earned, given what its criteria said.

    A tick is earned or it does not exist. That rule held at the item level,
    where a receipt gates every one of them, and did not hold at the run
    level, where ``goal_verified`` was written by arriving at an empty queue.
    This is the same rule applied to the run: the goal is verified when its
    acceptance criteria say so, and not otherwise.

    Three shapes of "otherwise", and they are deliberately one value:

    - A criterion executed and failed. The goal is not met.
    - A criterion could not be executed at all. Nothing was proved.
    - Every criterion was discounted (`discount_vacuous`), so the run has
      nothing left that says anything about what it built. Nothing was
      proved by a different route, and a verdict with an empty numerator
      and an empty denominator is not a verification.

    All three are ``goal_unverified``, because the row answers one question
    (was the goal verified) and the answer to it is no in all three. Which of
    them happened, and to which criterion, is on the ``run.ended`` payload and
    in one ``acceptance.ran`` event per criterion, where a diagnosis belongs.

    The third is `AcceptanceVerdict.verified`'s business and not a fourth
    branch here, because ``recheck_acceptance`` and ``cli`` derive the same
    answer from the same property and a rule written twice is two rules.

    A run with no criteria recorded is the only place ``mode`` matters, and it
    is SPEC.md §1's own distinction: a closed run "is done when every item
    ticks", so a closed run that ticked every item has met the definition it
    was frozen under and ends ``goal_verified``. An open run is done "when the
    goal verifies, or you stop it", and neither of those has happened: it ran
    out of frontier, which is not a verification of anything, so it ends
    ``goal_unverified``. That case is exactly the defect ROADMAP.md item 3
    names, and it is closed here even for the runs too old to carry criteria.

    In practice no run started after schema v21 lands in the no-criteria case:
    INTERPRET refuses an interpretation whose acceptance cannot fail, so every
    real run records at least one criterion. It is reachable by runs frozen
    before v21 and by any caller that builds a queue without INTERPRET.
    """
    if verdict.known:
        return "goal_verified" if verdict.verified else "goal_unverified"
    return "goal_verified" if mode == "closed" else "goal_unverified"


# Dispositions on which passing at freeze proves nothing, because there was
# nothing there to prove it against. Exactly one, and the shortness of this
# tuple is the whole safety argument: see `discount_vacuous`.
VACUITY_DISPOSITIONS = ("create",)


def discounts_vacuous(conn: sqlite3.Connection, run_id: str) -> bool:
    """Does a criterion that passed at freeze leave this run's verdict?

    Two conditions, and the second is the 2026-08-06 reconciliation.

    **The disposition.** ``create`` only (`VACUITY_DISPOSITIONS`). On ``adopt``
    and ``extend`` the run is pointed at a tree that already holds work, so a
    criterion passing at freeze is passing against something real and is
    frequently the point.

    **The tree, as measured when the criteria were written.**
    ``interpret.probes_the_tree`` asks whether the target directory held any
    work at the moment the model emitted its criteria, and INTERPRET records the
    answer as ``probed`` on ``interpret.completed``. It has to be read back from
    there rather than measured here: by the ending the tree is full of the run's
    own output and the question cannot be asked again.

    That second condition exists because the emission-time probe and this
    disagreed on one case, and disagreed in the direction that loses evidence. A
    ``create`` run against a directory that already contains code
    (``classify_decision`` reads documentation, so a package with no README
    classifies ``create``) is deliberately *not* probed at emission, on the
    argument that its criteria may perfectly well be true of the code already
    there and dropping them would be the ``adopt`` defect reached by another
    road. This discounted them anyway. Now both halves ask the same question of
    the same measurement.

    **Absent means "predates the measurement", not false.** A run interpreted
    before ``probed`` existed, and any run whose queue was built without
    INTERPRET at all, has no such key; those keep the disposition-only rule they
    ended under, so a database written yesterday reads today exactly as it did.
    The record cannot be reconstructed and inventing a False for it would
    silently uncount criteria on the very runs the discount was written for.
    """
    row = conn.execute(
        "SELECT disposition FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    if (row[0] if row else None) not in VACUITY_DISPOSITIONS:
        return False
    completed = conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'interpret.completed'"
        " ORDER BY seq DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    if completed is None:
        return True
    return bool(json.loads(completed[0]).get("probed", True))


def discount_vacuous(
    conn: sqlite3.Connection,
    run_id: str,
    verdict: interpret.AcceptanceVerdict,
) -> interpret.AcceptanceVerdict:
    """Take the criteria that attest to nothing out of the verdict.

    **The defect.** Run ``r_82a8ccd47e77`` ended ``goal_verified`` on 22 of 22,
    six of them criteria that had already passed at freeze, before any item did
    any work. The clearest of the six said in its own text that it could not
    check the thing it was for ("a human can actually see a window ... not
    commandable in this environment"), and commanded a dummy SDL surface that
    exits 0 just as happily against an empty directory. `passed_at_freeze`
    already named all six and `progress` already printed them, and they were
    counted anyway: a footnote under a number does not change the number.

    So they leave. Numerator, denominator and verdict, not annotated inside
    them. What is removed is only the arithmetic: every result is still
    executed, still one ``acceptance.ran`` event, still named in full under the
    summary's ``vacuous`` key and still amendable by id.

    **Only where `discounts_vacuous` says so**, which is a ``create`` run whose
    target directory held no work when its criteria were written. This is the
    whole of the safety argument and it is not a heuristic. On ``adopt`` and
    ``extend`` the run is pointed at a tree that already contains work, so a
    criterion that passes at freeze is passing against something real, and is
    frequently the point: half the criteria describe an end state that already
    holds and the run is responsible for it still holding at the end.
    Discounting there would empty the verdict of most of its content and turn a
    genuinely verified run vacuous, which is a worse defect than the one being
    fixed and in the same direction. `freeze_baseline`'s docstring made exactly
    this distinction when it refused to become a refusal, and this keeps it. A
    ``create`` run against a tree that already holds code is the same argument
    with a different label on it, which is why the disposition alone is not the
    test; `discounts_vacuous` has that history.

    **A pass, never a failure.** A criterion is discounted only if it passed at
    freeze *and* passed here. One that passed at freeze and failed at the end
    is the run breaking something it was handed, which is a real finding about
    real work, and it stays in the verdict as the failure it is. So this can
    only ever remove evidence *for* the goal, never evidence against it, and
    no discounting rule can turn an unverified run into a verified one.

    An amended criterion is not discounted, and needs no special case: the
    amendment mints a new id (`interpret.amended_criterion_id`) and the freeze
    baseline named the old one, so the corrected criterion has no baseline and
    is counted. That is right. It was never run against the unbuilt tree.

    Reads the freeze pass back out of the stream rather than taking it from
    the verdict, so a recheck weeks later gets the same answer as the ending
    did; `interpret.passed_at_freeze` says why that read is the durable one.
    """
    at_freeze = interpret.passed_at_freeze(conn, run_id)
    already = set(at_freeze)
    vacuous = (
        tuple(
            result.criterion_id
            for result in verdict.results
            if result.criterion_id in already and result.passed
        )
        if discounts_vacuous(conn, run_id)
        else ()
    )
    return interpret.AcceptanceVerdict(
        results=verdict.results,
        shell=verdict.shell,
        # Unchanged, and still recorded on every disposition: the footnote is
        # what an `adopt` run's reader gets, since nothing is discounted there.
        passed_at_freeze=at_freeze,
        vacuous=vacuous,
    )


def _emit_run_started_once(
    conn: sqlite3.Connection, path: str | Path, run_id: str
) -> None:
    """``run.started`` exactly once per run — a resume must not duplicate it.

    This is also where the machine's capacity is pinned, because it is the one
    place every entry into a run passes through exactly once. ``environment``
    probes the toolchain at run start and pins it into the prompt; memory and
    CPU are the same class of run-start fact and were recorded nowhere, so
    "what did the machine look like when this failed" could not be answered
    from run r_b2c588921361's own data. The pin goes in this event's ``data``
    and not on the ``run`` row: it is an observation of a moment, which is what
    the stream is for, and it needs no column.

    Pinned once, and only once: a resumed run keeps the reading its first start
    took rather than gaining a second, which is right, because a fact that
    changes every time it is read is not something a stream should overwrite.
    The narrowing decisions made later re-probe (``capacity.affordable_workers``
    says why), so nothing downstream reads this. It is a record for whoever
    asks afterwards why a run was slow, and it is deliberately not a §5
    ceiling: it bounds nothing and stops nothing.
    """
    (count,) = conn.execute(
        "SELECT COUNT(*) FROM event WHERE run_id = ? AND type = 'run.started'",
        (run_id,),
    ).fetchone()
    if count:
        return
    _, mode, preset, model, backend, ceiling_unit, ceiling_value, executor = (
        _run_row(conn, run_id)
    )
    ceiling = (
        {"unit": ceiling_unit, "value": ceiling_value}
        if ceiling_unit is not None
        else None
    )
    append_event(
        conn,
        path,
        run_id,
        "run.started",
        data={
            "mode": mode,
            "preset": preset,
            "model": model,
            "backend": backend,
            # 1b-5: a run's numbers are not comparable across executors, so
            # the stream states which one owned the tool loop.
            "executor": executor,
            "ceiling": ceiling,
            # What machine this ran on. A different question from `ceiling`
            # directly above it, and kept a separate key for that reason: the
            # ceiling is spend the operator chose, capacity is the machine
            # nobody chose, and a run can be well inside the first and out of
            # the second.
            # The reading is taken now; what a worker is assumed to want is
            # read from what earlier runs against this target measured
            # (`capacity.worker_memory`), excluding this run, which has
            # measured nothing yet and must not be able to move its own pin.
            # That exclusion is also what makes this pin true for the whole
            # run rather than only at the instant it was written.
            "capacity": capacity.probe().pinned(
                capacity.worker_memory(conn, exclude_run_id=run_id)
            ),
        },
    )


# --- the run driver ---------------------------------------------------------


def check_run_ceiling(
    conn: sqlite3.Connection, path: str | Path, run_id: str, *, now: int
) -> dict | None:
    """Emit ``ceiling.alert`` if the run has reached a new multiple (SPEC.md §5).

    Returns the event's data when it fired, else ``None``. It never ends a run,
    parks an item or raises: §5's two levels are the item cap, which "aborts
    *that item* immediately", and the run ceiling, which "alerts loudly ... and
    **the run continues**". The return value exists for tests and for a caller
    that wants to say so twice; the loop ignores it.

    "At each multiple, not once" (SCHEMA.md §3) is enforced against the stream
    rather than in memory, the way ``_emit_run_started_once`` decides its
    question: the highest multiple already alerted is read back from prior
    ``ceiling.alert`` events, so a resumed run does not re-alert multiples its
    predecessor already announced, and a step that jumps two multiples emits
    one alert naming the highest reached rather than one per multiple crossed.

    A run with no ceiling (both columns NULL — every run before this one, and
    every run whose operator named neither flag) returns ``None`` immediately:
    §5's ceiling has no default, and the absence of one is not a ceiling of
    zero.
    """
    ceiling = bounds.run_ceiling(conn, run_id)
    if ceiling is None:
        return None
    observed = bounds.ceiling_observed(conn, run_id, ceiling.unit, now=now)
    multiple = ceiling.multiple_reached(observed)
    if multiple < 1:
        return None
    alerted = max(
        (
            json.loads(data).get("multiple") or 0
            for (data,) in conn.execute(
                "SELECT data FROM event WHERE run_id = ? AND type = 'ceiling.alert'",
                (run_id,),
            )
        ),
        default=0,
    )
    if multiple <= alerted:
        return None
    data = {
        "unit": ceiling.unit,
        "value": ceiling.value,
        "multiple": multiple,
        # Beyond SCHEMA.md §3's three fields, and deliberately: an alert that
        # says "the third multiple" without saying of what leaves the operator
        # to recompute the run's own total before they can judge it.
        "observed": observed,
    }
    append_event(conn, path, run_id, "ceiling.alert", data=data)
    return data


def _beat(conn: sqlite3.Connection, path: str | Path, run_id: str) -> None:
    """``loop.heartbeat`` (core-plan #16b): the loop's own liveness signal.

    Emitted at startup and on every control poll — both the item boundary
    here and the per-step hook inside ``loop.run_item`` — so a long item
    still beats continuously. A stale last beat is how ``progress`` and the
    watcher (#17) tell a dead loop from a quiet one.
    """
    append_event(conn, path, run_id, "loop.heartbeat", data={"pid": os.getpid()})


def run_loop(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    backend: Backend,
    root: Path,
    *,
    now: int,
    model: str = "faux-1",
    # 1 keeps the pre-parallel behaviour exactly: one item at a time, whatever
    # the checklist declares. Raising it is the operator's decision, because
    # each concurrent item is a whole session being billed at once.
    max_parallel: int = 1,
    # None derives it from the run's own executor. An explicit value still
    # wins, because the tests that exercise reclamation need to name a TTL,
    # and a caller who says 60 means 60.
    ttl_s: int | None = None,
    control_root: str | Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
    stall_window: int = stall.DEFAULT_STALL_WINDOW,
    executor: Executor | None = None,
    clock: Callable[[], int] | None = None,
    # The backend frontier growth asks, which is a harness-side model call of
    # PLAN's shape rather than an item step. `None` means "the same one the
    # items use", which is right everywhere except the delegate path, where
    # `backend` is deliberately None because the delegate owns the tool loop
    # and `run_item` never touches it. There, `cli` and `detached` pass the
    # DelegateBackend they already build for INTERPRET and PLAN, so a delegate
    # run's frontier can grow like any other run's.
    planner: Backend | None = None,
) -> str:
    """Drive the run item by item until done, halted, or told otherwise.

    Startup: refuse an already-ended run, emit ``run.started`` if this run's
    stream lacks one, then ``queue.reclaim_stale`` — which IS the kill verb's
    recovery: a killed process's claim is reclaimed here on next start, its
    dead attempt recorded ``outcome='reclaimed'``.

    Then, per item boundary: honor the control file (``stop`` ends the run
    ``operator_stopped``; ``pause`` exits with the run open), promote ready
    items, claim the lowest-ordinal ``ready`` item and run it —
    ``loop.run_item`` polls the same control between steps so a pause does not
    wait for the item.

    Returns one of ``'goal_verified'`` / ``'goal_unverified'`` / ``'stopped'``
    / ``'paused'`` / ``'blocked'`` / ``'budget_exhausted'`` /
    ``'transport_exhausted'`` / ``'dry'``. Only the first three end the run
    row; the rest leave it open for a resume or an operator decision.
    Transport exhaustion (§4, 1b-8) exits like a pause —
    the backend outlived every backoff, so a tight re-claim here would spin
    against a dead backend; resuming when the weather clears is the
    supervisor's call (§7). What the abandoned attempt left is its written
    work, landed in the run root and uncommitted, which is what the next
    attempt seeds from; no worktree survives it (`repo.open_work_tree`).

    ``control_root`` is where ``.plimsoll/control`` lives — defaults to
    ``root``, the production layout; tests keep state beside the worktree.

    ``executor`` (SPEC.md §16) is forwarded to every ``run_item``; ``None``
    means each item builds the default ``LoopExecutor`` over ``backend`` —
    the pre-seam behaviour, unchanged. ``clock`` (1b-11) is forwarded too:
    the per-step heartbeat that keeps a live claim from being reclaimed by
    the next driver's startup sweep. ``None`` beats with the frozen ``now``.

    Open runs only: after every completed item attempt, ``stall.check_stall``
    compares the last ``stall_window`` attempts against what they yielded and
    emits ``stall.detected`` when they were dry — detection, never a stop
    (SPEC.md §3). The closed-run path is untouched.

    Open runs only, again: when the queue empties with every item done, the
    frontier gets a chance to grow (``plan.consider_growth``, SPEC.md §1's
    "the frontier grows and shrinks as the work demands"). A closed run
    reaches the same point and ends ``goal_verified``, because its checklist
    froze whole at PLAN; an open run asks whether what it has established
    opens the next sub-problem, and continues if it does. Bounded four ways:
    the ``auto_grow`` preset flag, ``plan.MAX_GROWTH_ROUNDS``, the dead-end
    ledger (a ruled-out statement is refused), and the planner's own answer,
    which is the intended terminator. Whichever of them stops the growth, the
    reason is on the ``run.ended`` event.

    Either mode, once there is nothing left to do: the run's acceptance
    criteria are executed (``interpret.run_acceptance``) and their result
    chooses the ``end_reason`` (``goal_verdict``). A failing criterion is not
    an item failure. No item is at fault, there is nothing for the retry
    ladder to retry, and nothing is parked: what has gone wrong is the run's
    claim about itself, so the run is what carries it. It ends either way,
    saying which, and ``cli`` returns non-zero on anything that is not
    ``goal_verified``.

    Autonomy (SPEC.md §1, 1b-12): ``run.preset`` is resolved here — the
    schema carries no CHECK, so ``presets.UnknownPreset`` at start IS the
    enforcement, before any state is touched. A ``dry`` run (``auto_exec``
    off) emits ``run.started`` and a heartbeat — the run is real and
    observable — then returns ``'dry'`` with nothing claimed and the run row
    open. With ``auto_continue`` off (supervised, review-gated), the driver
    completes at most one item per call: at the next boundary with work still
    remaining it returns ``'paused'``, and each fresh ``run_loop`` call is
    the operator's go-ahead for one more item. When nothing remains, the
    normal ``goal_verified`` path wins — a finished run never pauses.
    """
    root = Path(root)
    control_root = root if control_root is None else Path(control_root)
    run_row = _run_row(conn, run_id)
    if run_row[0] is not None:
        raise RunAlreadyEnded(f"run {run_id!r} already ended; use a new run")
    mode = run_row[1]
    preset = presets.resolve(run_row[2])
    _emit_run_started_once(conn, path, run_id)
    _beat(conn, path, run_id)
    if not preset.auto_exec:
        # Dry: never reclaims, promotes, or claims — a dry run has never
        # held a claim, so the startup sweep has nothing to sweep.
        return "dry"
    effective_ttl = claim_ttl(run_row[7]) if ttl_s is None else ttl_s
    queue.reclaim_stale(conn, path, run_id, now=now, ttl_s=effective_ttl)
    items_this_call = 0

    # `now` is frozen for the whole call, which is right for reproducible
    # sweeps and wrong for anything measuring elapsed time: run 2 of the wc2
    # runs recorded started_at == ended_at and wall_ms 0 on every attempt
    # while actually taking 26 minutes. Anything that closes a duration reads
    # the live clock instead. This is not cosmetic — SPEC.md §5 makes
    # wall-clock the ceiling's *unit* on a subscription backend, so a zero
    # here is the one control over an unbounded run measuring nothing.
    tick = clock if clock is not None else (lambda: now)

    # `poll_control` is handed to every worker in a parallel batch and is the
    # one thing inside a worker that touches the *driver's* connection rather
    # than its own. Two threads beating at once on one connection is not a
    # lock contention that a busy_timeout absorbs, it is
    # "cannot start a transaction within a transaction": python's sqlite3
    # opens an implicit transaction per connection, and `append_event` then
    # cannot BEGIN IMMEDIATE inside it. Found as a flaky failure in
    # test_parallel_items, which is exactly how it would have shown up in a
    # real run: intermittently, under load, in the heartbeat.
    beat_lock = threading.Lock()

    def poll_control() -> str | None:
        # Every control poll beats: polling IS the loop's proof of life.
        with beat_lock:
            _beat(conn, path, run_id)
            # The §5 run ceiling is checked wherever the loop already proves it
            # is alive, which is both the item boundary and the per-step hook
            # inside a long item. The boundary alone would not do: wall-clock
            # is the ceiling's unit on a subscription backend, and a run whose
            # single item takes sixty hours reaches no boundary at all — "a
            # single alert at hour two of a sixty-hour run is indistinguishable
            # from no alert" cuts both ways. Inside the lock for the same
            # reason the beat is: one connection, and workers poll too.
            check_run_ceiling(conn, path, run_id, now=tick())
        return read_control(control_root)

    while True:
        verb = poll_control()
        if verb == "stop":
            # No item in flight at a boundary, so stop ends the run now —
            # also how an operator resolves a budget/blocked halt. Run-end
            # audit first (SPEC.md §3): a stop is a legal end, and the last
            # unaudited commits must not slip out unexamined.
            clear_control(control_root)
            audit.run_audit(
                conn, path, run_id, root, backend=backend, model=model, now=tick()
            )
            end_run(conn, path, run_id, end_reason="operator_stopped", now=tick())
            return "stopped"
        if verb == "pause":
            clear_control(control_root)
            return "paused"

        queue.promote_ready(conn, path, run_id)
        row = conn.execute(
            "SELECT id FROM item WHERE run_id = ? AND state = 'ready'"
            " ORDER BY ordinal LIMIT 1",
            (run_id,),
        ).fetchone()
        if row is None:
            done, total = _item_counts(conn, run_id)
            if done == total:
                # Every item done. On a CLOSED run that is the goal reached:
                # the checklist was frozen whole at PLAN and ticking the last
                # box is what "done" means (SPEC.md §1).
                #
                # On an OPEN run it is not. §1's table says a closed run is
                # done "when every item ticks" and an open one "when the goal
                # verifies, or you stop it", and §1 again: "on an open run the
                # goal is frozen and the frontier is not ... sub-problems can
                # be added, split and abandoned freely". So an empty queue on
                # an open run is a question, not an ending: does what has been
                # established answer the goal, or does it open the next
                # sub-problem? Until this call existed, nothing asked it.
                # `plan.grow_frontier` had been written, validated, tested and
                # documented as core-plan #20, and its only callers were
                # `e2e_open` and the tests, so the checklist frozen at PLAN
                # was the checklist every real open run died with, and
                # `plan.ruled_out_ledger` was dead behind it.
                #
                # `consider_growth` never raises for anything the planner
                # does; a decision not to grow falls straight through to the
                # ending below, carrying the reason.
                growth_detail: dict | None = None
                if mode == "open":
                    decision = plan.consider_growth(
                        conn,
                        path,
                        run_id,
                        planner if planner is not None else backend,
                        root=root,
                        generated_at=_stamp_time(tick()),
                        created_at=tick(),
                        model=model,
                        preset=preset,
                    )
                    if decision.grew:
                        # Back to the top: the new rows are `pending`, and the
                        # next pass promotes whichever of them have their deps
                        # met. No audit here, because the run is not ending.
                        continue
                    growth_detail = {
                        "growth": {
                            "rounds": decision.round,
                            "declined": decision.declined,
                        }
                    }
                # The goal's own criteria, executed, at the one point in the
                # run where the answer decides anything. Both modes reach it:
                # a closed run has ticked every box its checklist froze, and
                # an open run has stopped growing, and neither of those is a
                # verification of the goal until something checks the goal.
                #
                # After growth on an open run, never before: a frontier that
                # is still growing has more work coming, and a criterion that
                # fails now may pass three items later. Once growth has
                # declined there is nothing further coming, so this is both
                # the first and the last honest moment to ask.
                #
                # Cheap, and shell rather than model: `run_acceptance` runs at
                # most one `<shell> -n` and one command per criterion, in the
                # same envelope as an item's verify. It calls no backend.
                verdict = discount_vacuous(
                    conn,
                    run_id,
                    interpret.run_acceptance(conn, path, run_id, root, now=tick()),
                )
                end_reason = goal_verdict(mode, verdict)
                # Run-end audit (SPEC.md §3, 1b-13) before the row closes.
                audit.run_audit(
                    conn, path, run_id, root, backend=backend, model=model, now=tick()
                )
                end_run(
                    conn,
                    path,
                    run_id,
                    end_reason=end_reason,
                    now=tick(),
                    detail={**(growth_detail or {}), "acceptance": verdict.summary()},
                )
                return end_reason
            # Nothing ready and not everything done: blocked items hold the
            # queue. The run stays open, because a parked item can be
            # unparked and the work resumed; what must not stay quiet is that
            # nothing further will happen unaided.
            #
            # This exit used to say so only through its return value, which
            # reached the caller and stopped there. Run r_f6dca96683df exited
            # here thirty-five minutes in and read as a healthy quiet run for
            # nine and a half hours: the process was gone, `ended_at` was
            # NULL, and no event, file or report distinguished "finished
            # early" from "cannot continue". Now the fact is written three
            # times over, because the operator may be reading any one of them.
            _record_exhausted(conn, path, run_id, root, tick())
            return "blocked"
        if not preset.auto_continue and items_this_call:
            # One item per go-ahead: work remains, but the boundary belongs
            # to the operator. Checked after the row fetch so a finished run
            # takes goal_verified above, never a pause.
            return "paused"
        def drive(
            item_id: str,
            worker_conn: sqlite3.Connection | None = None,
            landing: isolation.LandingOrder | None = None,
        ) -> str:
            return loop.run_item(
                worker_conn if worker_conn is not None else conn,
                path,
                item_id,
                backend,
                root,
                now=now,
                model=model,
                control=poll_control,
                sleep=sleep,
                executor=executor,
                clock=clock,
                landing=landing,
            )

        # `--max-parallel` is the operator's ceiling on the batch and
        # `capacity.affordable_workers`, inside `parallel_batch`, is the
        # machine's; they compose by taking the smaller, and the machine's
        # answer is re-read here rather than at run start because a box that
        # had room an hour ago may not now. The two never disagree in the sense
        # of contradicting: the operator names a maximum, the machine names a
        # maximum, and a batch that is under both is dispatched. What an
        # operator does see is a narrowing they did not ask for, which is why
        # `parallel_batch` logs it with the reading that caused it.
        batch = (
            isolation.parallel_batch(conn, run_id, limit=max_parallel)
            if max_parallel > 1
            else []
        )
        # The barrier is per batch and belongs to the driver, not to an item:
        # its whole content is who is ahead of whom, which is a fact about the
        # batch. Build items land through it; parallel inquiry items are
        # already confined to their own directories and land nothing.
        gated = bool(batch) and not isolation.is_parallel(conn, batch[0])
        # `batch` is the width — how many model sessions run at once, which is
        # what --max-parallel and the machine's memory both bound. `dispatched`
        # is which items this call runs, and since `LandingOrder.defer` those
        # stopped being the same list: an item that hands its landing over frees
        # its worker for the next item in the checklist, and there is no reason
        # to make the sixth item of an eligible six wait for a whole batch to
        # end before it may start. Only for a gated batch, because only a
        # deferred landing frees anything; an inquiry batch is unchanged.
        dispatched = isolation.eligible_run(conn, run_id) if gated else batch
        order = isolation.LandingOrder(dispatched) if gated else None
        if order is not None:
            # Once, here, with nothing else running, and over everything this
            # call will dispatch rather than over the first `width` of it. See
            # `loop.reset_batch_base` for why this cannot be each worker's own
            # business any more.
            loop.reset_batch_base(conn, root, dispatched)
        try:
            if batch:
                states = _drive_batch(
                    conn, path, run_id, dispatched, drive, order,
                    width=len(batch), tick=poll_control,
                )
            else:
                states = [drive(row[0])]
        except bounds.IterationBudgetExhausted:
            # A refusal, not an ending: nothing was claimed, and the run row
            # stays open for the operator's stop (or raised budget).
            return "budget_exhausted"
        # A control verb answered by any worker ends the whole call: `pause`
        # means stop now, and honouring it for one item while others carry on
        # would be a pause that does not pause.
        if "paused" in states:
            clear_control(control_root)
            return "paused"
        if "transport_exhausted" in states:
            return "transport_exhausted"
        items_this_call += len(states)
        # DOC AUDIT every N items (SPEC.md §3, 1b-13): the window is derived
        # from the event stream, so a resumed run picks up its predecessor's
        # unaudited commits rather than restarting the count.
        if len(audit.commits_since_audit(conn, run_id)) >= audit.AUDIT_EVERY_ITEMS:
            audit.run_audit(
                conn, path, run_id, root, backend=backend, model=model, now=tick()
            )
        if mode == "open":
            stall.check_stall(conn, path, run_id, window=stall_window)


def resume(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    backend: Backend,
    root: Path,
    *,
    now: int,
    model: str = "faux-1",
    ttl_s: int | None = None,   # None: derived from the run's executor
    control_root: str | Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
    executor: Executor | None = None,
    clock: Callable[[], int] | None = None,
    planner: Backend | None = None,
) -> str:
    """Carry on from queue state. No item or step arguments — the queue knows.

    Deliberately nothing but a named delegation to ``run_loop``: per-item
    resume needs no checkpoint beyond the queue (SPEC.md §7, §13 Q4), and any
    stale claim a pause or kill left behind is reclaimed by the driver's own
    startup. ``run_loop`` refuses an ended run, so resuming a stopped run is
    a typed error, not a silent restart.
    """
    return run_loop(
        conn,
        path,
        run_id,
        backend,
        root,
        now=now,
        model=model,
        ttl_s=ttl_s,
        control_root=control_root,
        sleep=sleep,
        executor=executor,
        clock=clock,
        planner=planner,
    )
