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
note, never its transcript; COMMIT gets the staged diff stat and verify
outcome only.

No REVIEW step: PLAN.md §5 ships three steps in 1a, deliberately. The COMMIT
session summarizes for the commit body; the git commit itself is made
mechanically by the harness, citing the item id, as ``plimsoll <noreply>``
and never signed (SPEC.md §9, core-plan #13).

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
``check_gate`` verdict of ``ok`` — exit 0 with a current ``tree_sha`` and,
where defined, a failing negative control. Exit 2 routes to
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

``plimsoll.loop`` remains the address: every name those modules define is
re-exported below, so no caller and no test had to change. ``run_item`` — the
narrative that claims an item, drives the three steps, verifies, gates, ticks
and commits — stays here, because that narrative *is* this module.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from plimsoll import (
    audit,
    blocked,
    bounds,
    isolation,
    queue,
    receipts,
    safety,  # noqa: F401 — re-export
    scope,
    toolchain,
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
    RETRY_OUTPUT_CHARS,
    STEPS,  # noqa: F401 — re-export
    BlockedEntry,  # noqa: F401 — re-export
    PinnedContext,  # noqa: F401 — re-export
    PriorAttempt,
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
    out_of_part_changes,
    reset_worktree,
    stage_all,
)
from plimsoll.step import (
    _CONDENSE_MARKER,  # noqa: F401 — re-export
    LadderRecord,  # noqa: F401 — re-export
    StepResult,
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
    Usage,
)
from plimsoll.verify import (
    _run_shell,  # noqa: F401 — re-export
    _text,  # noqa: F401 — re-export
    run_verify,
)

if TYPE_CHECKING:
    from plimsoll.executor import Executor


# SPEC.md §4: past the bounded in-conversation backoff, transport exhaustion
# abandons the attempt (release semantics — nothing failed) with this reason
# prefix. The retry reads the prefix back to skip the worktree reset, so work
# the model already wrote survives; SCHEMA.md pins the attempt outcomes, and
# 'abandoned' + this prefix is how exhaustion rides them without a migration.
TRANSPORT_EXHAUSTED = "transport exhausted"


# --- the per-item loop ------------------------------------------------------


def _attempt_cost(usages: list[Usage]) -> float | None:
    """Attempt-level ``cost_usd``: sum of the metered usages, or ``None``.

    ``None`` when *no* usage carries a cost — the CLI/subscription path,
    where the attempt row stays NULL per SCHEMA.md. When priced and unpriced
    usages mix (a rung-4 fallback crossing models), the sum of the known
    costs is a floor on real spend, and a floor must still reach the cost
    cap — so partial knowledge sums rather than degrading to NULL (1b-15).
    """
    metered = [u.cost_usd for u in usages if u.cost_usd is not None]
    if not metered:
        return None
    return sum(metered)


def _served_model(usages: list[Usage]) -> str | None:
    """What actually answered, as opposed to what was asked for.

    ``attempt.model`` is written at attempt start from the configured value,
    before any call happens, so on the delegate path it held the CLI alias
    ('opus') and nothing recorded the id that served. A model silently
    resolving elsewhere left no trace, in the column whose whole purpose is
    making runs comparable.

    ``None`` when nothing reported one: an unreported model is not evidence
    that the requested one served, and filling intent in here would erase the
    only signal a substitution could ever produce.

    Where an attempt crossed models (a §4 rung-4 fallback), every distinct id
    is kept, comma separated, rather than one winning. "Which model did this
    attempt use" has more than one true answer there, and picking a favourite
    would hide exactly the event the fallback exists to survive.
    """
    seen = dict.fromkeys(u.model for u in usages if u.model)
    return ", ".join(seen) or None


def _tick(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    cost_usd: float | None,
    input_tokens: int,
    output_tokens: int,
    transport_retries: int = 0,
    model_served: str | None = None,
) -> None:
    """The single path from verify-passed to done; runs only behind a gate
    verdict of ``ok`` (core-plan #12)."""
    queue.record_success(
        conn,
        path,
        item_id,
        attempt_id,
        now=now,
        cost_usd=cost_usd,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        transport_retries=transport_retries,
        model_served=model_served,
    )


def _is_transport_abandon(outcome: str, error: str | None) -> bool:
    """SPEC.md §4's one release-semantics abandon, told apart by its prefix.

    Two readers need this and they must never disagree: ``run_item`` skips the
    worktree reset for it (a retry resumes, never restarts), and
    ``_prior_attempt`` must not render it as a failure. SCHEMA.md pins the
    attempt outcomes, so the reason prefix is the entire discriminator between
    a transport abandon and a paused or reclaimed one.
    """
    return outcome == "abandoned" and (error or "").startswith(TRANSPORT_EXHAUSTED)


def _prior_attempt(conn: sqlite3.Connection, item_id: str) -> PriorAttempt | None:
    """The last ended attempt, as much of it as the retry needs to be told.

    Reads the failing verify's output out of the ``receipt`` row for that
    attempt. It is there for every completed execution, pass or fail:
    ``run_verify`` writes the receipt *before* it breaks on a non-zero exit,
    and schema v15 gave the row ``output_tail``/``output_truncated``
    (`240b10a`). Only the ``receipt.written`` *event* is gated on exit 0, which
    is why an event stream shows receipts for the passing verifies of a failed
    item and none for the failing one, and why it looked as though nothing kept
    what a failing verify said. ``blocked._last_failing_output`` has read the
    same rows since v15.

    ``None`` for an attempt that is neither a recorded failure nor a transport
    abandon (a pause, a claim expiry). Nothing failed there and the worktree
    was reset, so the retry is starting from the last commit with nothing to
    be told; saying "attempt 2 of 2" would be wrong besides, since neither
    outcome touches ``consecutive_failures``.
    """
    row = conn.execute(
        "SELECT id, outcome, error FROM attempt WHERE item_id = ? AND ended_at IS NOT NULL"
        " ORDER BY seq DESC LIMIT 1",
        (item_id,),
    ).fetchone()
    if row is None:
        return None
    attempt_id, outcome, error = row
    if _is_transport_abandon(outcome, error):
        return PriorAttempt(kind="interrupted")
    if outcome != "failed":
        return None
    failures, max_retries = conn.execute(
        "SELECT consecutive_failures, max_retries FROM item WHERE id = ?",
        (item_id,),
    ).fetchone()
    # `consecutive_failures` is what the breaker counts and what
    # `effective_max_retries` is compared against, so the attempt number is
    # derived from the same pair `record_failure` will judge this attempt on.
    receipt = conn.execute(
        "SELECT verify_cmd_id, command, exit_code, output_tail, output_truncated"
        " FROM receipt WHERE attempt_id = ? AND exit_code <> 0"
        " ORDER BY ran_at DESC, rowid DESC LIMIT 1",
        (attempt_id,),
    ).fetchone()
    if receipt is None:
        # A failure with no failing receipt: an empty extraction, a doc-audit
        # miss, a refused tick. The recorded error is then the whole of what
        # is known, and there is no verify to name or to offer to amend.
        return PriorAttempt(
            kind="failed",
            attempt_no=failures + 1,
            limit=queue.effective_max_retries(max_retries),
            error=error or "",
        )
    verify_cmd_id, command, exit_code, output_tail, output_truncated = receipt
    recorded = output_tail or ""
    shown, _ = receipts.output_tail(recorded, RETRY_OUTPUT_CHARS)
    return PriorAttempt(
        kind="failed",
        attempt_no=failures + 1,
        limit=queue.effective_max_retries(max_retries),
        error=error or "",
        verify_id=verify_cmd_id,
        command=command,
        exit_code=exit_code,
        output=shown,
        output_chars=len(recorded),
        output_truncated=bool(output_truncated),
        suspect=queue.verify_looks_suspect(conn, item_id),
    )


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
    else non-zero (or a stale receipt) → ``record_failure``.

    The two of those that SPEC.md §7 names — exit 2, and ``record_failure``
    reaching the §3 ladder's limit — re-render BLOCKED.md through
    ``park_recorded`` before returning, so what an item is owed is legible
    while the run carries on rather than only when the queue runs dry.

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
    """
    root = Path(root)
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
    if prior is not None:
        # Any ended attempt makes this a retry — reset, reclaimed or failed —
        # EXCEPT a transport-exhausted abandon: §4, a retry resumes, never
        # restarts. The model's written work is the state being resumed;
        # wiping it is NullClaw's bug. Pause and every other abandon still
        # reset — their debris could make the retry's verify pass spuriously.
        outcome, error = prior
        if not _is_transport_abandon(outcome, error):
            # Scoped for a parallel item: `git reset --hard` here would delete
            # a sibling's in-flight work with no record it ever existed.
            if item_scope is None:
                reset_worktree(root)
            else:
                isolation.reset_part(root, item_id)

    def park_recorded(state: str, *, at: float) -> str:
        """Re-render BLOCKED.md whenever a recorder parked this item (D6).

        SPEC.md §7's artifact table makes the harness write BLOCKED.md "on
        exit 2 or attempt exhaustion", and the §3 bounds table ends every
        retry ladder with "2 attempts, then BLOCKED.md". Only the queue's own
        exhaustion ever wrote it, so an item could park on either of the two
        named paths and the file would say nothing until the run ended —
        which on an open run is never. The recorders are the only things that
        know a park happened (``record_failure`` returns ``'blocked'`` only at
        the limit, ``'ready'`` on the way there), so the write hangs off their
        return value rather than off a second reading of the item row.

        Whole-file from the item table, through the one writer the
        queue-exhaustion path already uses: the document is a rendering of
        current state and never an accreted history, so two parks in one run
        leave one file rather than two halves that disagree.

        ``RefusingHumanOverwrite`` is swallowed for the reason
        ``lifecycle._record_exhausted`` swallows it: the park is already
        durable in the item row and the ``blocked.raised`` event, and writing
        a file must never be what stops an item being parked. It is a live
        path, not a defensive one — ``audit._append_blocked`` appends doc-audit
        findings to this same file unstamped, so any audited run reaches here
        with a file this writer is obliged to refuse.
        """
        if state != "blocked":
            return state
        try:
            blocked.write_blocked(
                conn, run_id, root=root, generated_at=blocked.stamp_time(at)
            )
        except RefusingHumanOverwrite:
            pass
        return state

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
        queue.start_verifying(
            conn,
            path,
            item_id,
            reason=f"toolchain preflight: missing {', '.join(absent)}",
        )
        return park_recorded(
            queue.record_precondition_unmet(
                conn,
                path,
                item_id,
                attempt,
                now=now,
                command=toolchain.discharge_command(absent),
            ),
            at=now,
        )

    spent = 0.0
    transport = 0
    results: list[StepResult] = []

    def step_done(result: StepResult, *, beat: bool = True) -> None:
        """Fold one step into the item's running spend and transport record.

        ``beat`` refreshes the claim's heartbeat (1b-11): a surviving step is
        this worker's proof of life, so ``reclaim_stale`` on a restarted
        driver never steals a claim that is still being worked. COMMIT sets
        it False — that step runs in ``verifying``, which the reclaim scan
        never touches and ``queue.heartbeat`` rejects.
        """
        nonlocal spent, transport
        if beat:
            queue.heartbeat(conn, item_id, claim_id=cid, now=beat_now())
        results.append(result)
        # None is unmetered: it cannot count toward a dollar cap (consistent
        # with bounds.py's IS NOT NULL sums), so the cap sees the metered
        # floor of real spend, never an invented figure.
        spent += sum(u.cost_usd for u in result.usages if u.cost_usd is not None)
        transport += result.transport_retries
        # 1b-15: a metering backend that missed its price table announces the
        # gap in the event stream — once per distinct model per step — so an
        # unmetered attempt on a metered backend is visible, never a silent
        # zero. The purely unmetered path (CLI/delegate) emits nothing.
        unpriced: dict[str, tuple[int, int]] = {}
        for u in result.usages:
            if u.unpriced_model:
                prompt, completion = unpriced.get(u.model, (0, 0))
                unpriced[u.model] = (
                    prompt + u.prompt_tokens,
                    completion + u.completion_tokens,
                )
        for unpriced_model, (prompt, completion) in unpriced.items():
            append_event(
                conn,
                path,
                run_id,
                "pricing.unknown_model",
                item_id=item_id,
                data={
                    "model": unpriced_model,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                },
            )
        for _ in range(result.transport_retries):
            append_event(
                conn,
                path,
                run_id,
                "transport.retry",
                item_id=item_id,
                data={
                    "condition": "rate limit / transient 5xx",
                    "action": "backed off and retried",
                    "model_before": model,
                    "model_after": model,
                },
            )
        # Rungs 2–4 (1b-14): one event per ladder action, the record's own
        # fields — a fallback that changed the model is visible in the stream,
        # never inferred from confusing output (§4).
        for record in result.ladder:
            append_event(
                conn,
                path,
                run_id,
                "transport.retry",
                item_id=item_id,
                data={
                    "condition": record.condition,
                    "action": record.action,
                    "model_before": record.model_before,
                    "model_after": record.model_after,
                },
            )

    def over_ceiling() -> str | None:
        """The §5 ceiling check, in the unit this run's backend charges in.

        Called after every step: the cap "aborts cheaply", never winding down
        through the remaining, more expensive steps. Elapsed is measured at
        step boundaries only, which is the finest granularity the executor
        seam allows (§16 gives a delegate step its own interior) — and why §5
        makes stall detection, not this, the primary signal on a subscription
        run.
        """
        return ceiling.trip_reason(
            spent_usd=spent, elapsed_s=beat_now() - item_started
        )

    def abort_over_cap(reason: str, *, from_running: bool) -> str:
        """SPEC.md §5: the item cap aborts *that item*, records it, the loop
        continues — and the item parks ``blocked(sticky)``, not ``ready``.

        This used to go through ``record_failure``, which made the abort an
        ordinary retryable failure. In production item #3 of an open delegate
        run therefore aborted on the cost cap, was retried byte-identically,
        and aborted again at the same figure: two attempts and roughly $11 of
        notional spend for nothing. A ceiling trip is not transient. The next
        attempt would run the same item, the same way, into the same bound, so
        retrying is the one response guaranteed not to work — the same
        reasoning #28712 and ``record_halt`` already apply to a lying verify.
        Sticky and immediate: the failure counter is untouched (no attempt is
        consumed on the way to a park that was never going to clear itself),
        and clearing it takes an operator raising the cap or unblocking, both
        of which are decisions the harness does not have the standing to make.
        """
        if from_running:
            queue.start_verifying(conn, path, item_id, reason=reason)
        return queue.record_halt(
            conn,
            path,
            item_id,
            attempt,
            now=beat_now(),
            reason=reason,
            transport_retries=transport,
        )

    def pause_requested() -> bool:
        return control is not None and control() == "pause"

    def pause_item() -> str:
        """SPEC.md §7 pause: abandon the attempt with its usage, release the claim."""
        usages = [u for r in results for u in r.usages]
        queue.release(
            conn,
            path,
            item_id,
            now=beat_now(),
            reason="pause requested",
            cost_usd=_attempt_cost(usages),
            input_tokens=sum(u.prompt_tokens for u in usages),
            output_tokens=sum(u.completion_tokens for u in usages),
            transport_retries=transport,
            model_served=_served_model(usages),
        )
        return "paused"

    def release_exhausted(exc: TransientBackendError) -> str:
        """§4 past the ladder's cheapest rung: the step's bounded backoff is
        spent and the backend is still down. Nothing failed — abandon the
        attempt with the completed steps' usage, release the claim, and leave
        the worktree exactly as the model left it: the transport reason prefix
        tells the retry to skip the reset and resume from the written state."""
        usages = [u for r in results for u in r.usages]
        queue.release(
            conn,
            path,
            item_id,
            now=beat_now(),
            reason=f"{TRANSPORT_EXHAUSTED}: {exc}",
            cost_usd=_attempt_cost(usages),
            input_tokens=sum(u.prompt_tokens for u in usages),
            output_tokens=sum(u.completion_tokens for u in usages),
            transport_retries=transport,
            model_served=_served_model(usages),
        )
        return "transport_exhausted"

    def record_empty(exc: EmptyExtraction, *, from_running: bool) -> str:
        """SPEC.md §3 (1b-9): the step's second modality miss in a row. The
        requery already happened inside the step; recording rides the §3
        breaker — retry from the last commit, then ``blocked`` — with the raw
        response logged in the attempt's error field."""
        if from_running:
            queue.start_verifying(conn, path, item_id, reason="empty extraction")
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"empty extraction: {exc.raw}",
                transport_retries=transport,
            ),
            at=at,
        )

    def park_auth(exc: AuthFailure, *, from_running: bool) -> str:
        """§4 rung 3, rotations exhausted: the credential is rejected and no
        replacement exists. "If none left, ``blocked`` with the reason" — a
        sticky park waiting on a credential, not a failure the counter sees:
        a retry re-presents the same rejected key."""
        if from_running:
            queue.start_verifying(conn, path, item_id, reason="auth failure")
        return queue.record_auth_blocked(
            conn,
            path,
            item_id,
            attempt,
            now=beat_now(),
            reason=str(exc),
            transport_retries=transport,
        )

    if pause_requested():
        return pause_item()
    # Read after `start_attempt` only because it reads nothing that call
    # writes: the new attempt row has `ended_at IS NULL` and is excluded, and
    # `consecutive_failures` was last moved by the previous attempt's
    # recorder. PREPARE and EXECUTE share this context; COMMIT gets its own
    # `_pinned` below, without it.
    pinned = _pinned(conn, run_id, item_id, root, _prior_attempt(conn, item_id))
    try:
        prepare = executor.run_step(
            item_id, root, assemble_payload("PREPARE", pinned, carry=_orientation(root))
        )
    except TransientBackendError as exc:
        return release_exhausted(exc)
    except AuthFailure as exc:
        return park_auth(exc, from_running=True)
    except EmptyExtraction as exc:
        return record_empty(exc, from_running=True)
    step_done(prepare)
    tripped = over_ceiling()
    if tripped:
        return abort_over_cap(tripped, from_running=True)
    if pause_requested():
        return pause_item()
    try:
        execute = executor.run_step(
            item_id, root, assemble_payload("EXECUTE", pinned, carry=prepare.text)
        )
    except TransientBackendError as exc:
        return release_exhausted(exc)
    except AuthFailure as exc:
        return park_auth(exc, from_running=True)
    except EmptyExtraction as exc:
        return record_empty(exc, from_running=True)
    step_done(execute)
    tripped = over_ceiling()
    if tripped:
        return abort_over_cap(tripped, from_running=True)
    if pause_requested():
        return pause_item()

    queue.start_verifying(conn, path, item_id, reason="EXECUTE finished")
    command, exit_code = run_verify(
        conn, path, run_id, item_id, attempt, root, now=now, item_scope=item_scope
    )

    if exit_code == 2:
        # SPEC.md §3 on-verify rule 1: preconditions unmet, nothing asserted —
        # neither pass nor fail. Parks sticky with the command as what is owed.
        return park_recorded(
            queue.record_precondition_unmet(
                conn,
                path,
                item_id,
                attempt,
                now=now,
                command=command,
                transport_retries=transport,
            ),
            at=now,
        )
    if exit_code != 0:
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"verify failed ({exit_code}): {command}",
                transport_retries=transport,
            ),
            at=at,
        )

    verdict = receipts.check_gate(
        conn, item_id, tree_sha=receipts.worktree_sha(root, item_scope)
    )
    if verdict.status in ("drop", "control_passed"):
        # The verify itself is lying; a retry re-runs the same lie. Halt.
        return queue.record_halt(
            conn,
            path,
            item_id,
            attempt,
            now=now,
            reason=verdict.detail,
            transport_retries=transport,
        )
    if verdict.status != "ok":
        # 'stale' (tree changed under a passing verify) or a missing/failed
        # receipt: suspicious on an unattended run, but a retry from the last
        # commit can legitimately re-earn the tick — a failure, not a halt.
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"tick refused ({verdict.status}): {verdict.detail}",
                transport_retries=transport,
            ),
            at=at,
        )

    files, insertions, deletions, staged_paths = stage_all(
        root, None if item_scope is None else isolation.part_pathspec(item_id)
    )
    # The other half of that scope: what the item wrote *outside* its part
    # directory, which the line above cannot see and no commit will take.
    # Captured at the same moment as the footprint, for the same reason (the
    # tree is this item's own writing and COMMIT has no tools to change it)
    # and reported after the commit, below. Serial items are not scanned at
    # all: `stage_all` above already took the whole tree, so there is nothing
    # outside it to lose.
    escaped_paths = () if item_scope is None else out_of_part_changes(root)
    # The item's whole footprint (1b-4): the worktree was reset to the last
    # commit at attempt start (or resumed from a transport-abandoned attempt's
    # tree — still this item's own writing), so the staged name-list at this
    # moment is exactly what this item touched. Captured here — COMMIT has no
    # tools and cannot change the tree. -z: raw NUL-separated names, so
    # core.quotepath never octal-escapes a non-ASCII path into a spurious
    # mismatch.

    commit_payload = assemble_payload(
        "COMMIT",
        _pinned(conn, run_id, item_id, root),
        carry=(
            f"verify: exit 0 — all {len(pinned.verify_commands)} command(s)"
            " passed\n"
            f"staged diff: {files} file(s), +{insertions} -{deletions}"
        ),
    )
    try:
        commit_step = executor.run_step(item_id, root, commit_payload)
    except TransientBackendError as exc:
        # Still in 'verifying' — release accepts that too (the COMMIT step
        # runs there), and the passed verify's receipt survives the abandon.
        return release_exhausted(exc)
    except AuthFailure as exc:
        # Also still in 'verifying' — the park's recorder requires it, and
        # the tick was never granted, so this is a park, not a retraction.
        return park_auth(exc, from_running=False)
    except EmptyExtraction as exc:
        # Also still in 'verifying': the tick was never granted, so a mute
        # COMMIT step is an ordinary recorded failure, not a retraction.
        return record_empty(exc, from_running=False)
    step_done(commit_step, beat=False)
    tripped = over_ceiling()
    if tripped:
        # Still in 'verifying' — the tick was never granted, so the abort is
        # a recorded park, not a retraction.
        return abort_over_cap(tripped, from_running=False)

    # DOC AUDIT, per-item half (SPEC.md §3, 1b-13): the loop writes the dated
    # DEVLOG entry itself — after the staged footprint was captured, so the
    # log never enters a scope diff — and COMMIT will not complete unless the
    # item id appears in it. The grep is a structural obligation; a miss is
    # an ordinary recorded failure riding the §3 breaker, still in
    # 'verifying' with the tick never granted.
    # A DEVLOG.md the §2 parser does not accept is human-authored and
    # read-only (D7), which is a fact about the project, not a crash: the
    # refusal joins the same recorded-failure ladder as a missing entry,
    # naming the refusal so the operator is not sent looking for an id that
    # was never allowed to be written.
    try:
        audit.append_devlog(
            root, item_id, statement, commit_step.text, run_id=run_id, now=now
        )
    except RefusingHumanOverwrite as exc:
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"doc audit: {exc}",
                transport_retries=transport,
            ),
            at=at,
        )
    if not audit.devlog_mentions(root, item_id):
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"doc audit: item id missing from {audit.DEVLOG}",
                transport_retries=transport,
            ),
            at=at,
        )

    usages = [u for r in results for u in r.usages]
    _tick(
        conn,
        path,
        item_id,
        attempt,
        now=beat_now(),
        cost_usd=_attempt_cost(usages),
        input_tokens=sum(u.prompt_tokens for u in usages),
        output_tokens=sum(u.completion_tokens for u in usages),
        transport_retries=transport,
        model_served=_served_model(usages),
    )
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
        run_id,
        "commit.made",
        item_id=item_id,
        data={
            "sha": info.sha,
            "item_id": item_id,
            "files": info.files,
            "insertions": info.insertions,
            "deletions": info.deletions,
        },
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
            run_id,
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
    patterns = scope.item_patterns(conn, item_id)
    if patterns:
        outside = scope.out_of_scope(staged_paths, patterns)
        if outside:
            append_event(
                conn,
                path,
                run_id,
                "scope.exceeded",
                item_id=item_id,
                data={
                    "item_id": item_id,
                    "patterns": list(patterns),
                    "files": list(outside),
                },
            )
    return "done"
