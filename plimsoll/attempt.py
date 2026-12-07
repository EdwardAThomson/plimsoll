"""One item attempt: what it spent, and every recorded way it can end.

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). ``run_item`` is a
narrative — claim, three steps, verify, gate, commit — and almost every line of
it that was not that narrative was one of these: fold a step's usage into the
running totals, ask whether the §5 ceiling has tripped, or end the attempt in
one of the seven recorded ways SCHEMA.md admits. They were closures over
``run_item``'s locals, which is why they could not be read without reading the
whole function and why every new failure path was written inside it.

``ItemAttempt`` holds exactly the state those closures shared — the accumulated
spend, the transport-retry count, the step results, and the identifiers each
recorder needs — so the endings can be read as a set. What they have in common
is worth seeing together: which of them park sticky and which ride the §3
breaker, which re-render BLOCKED.md, and which pass through ``start_verifying``
first because the recorder they call requires that state.

Also here: what the *previous* attempt left behind (``_prior_attempt``), which
is a read of the same two tables the recorders write, and the cost and served-
model arithmetic the endings all share.

Timestamps are parameters, never clocked here (project convention).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from plimsoll import blocked, bounds, footprint, isolation, notes, queue, receipts
from plimsoll.events import append_event
from plimsoll.interpret import RefusingHumanOverwrite
from plimsoll.loop_errors import EmptyExtraction
from plimsoll.payload import RETRY_OUTPUT_CHARS, PriorAttempt
from plimsoll.step import StepResult
from plimsoll.turn import AuthFailure, TransientBackendError, Usage

# SPEC.md §4: past the bounded in-conversation backoff, transport exhaustion
# abandons the attempt (release semantics — nothing failed) with this reason
# prefix. The retry reads the prefix back to skip the worktree reset, so work
# the model already wrote survives; SCHEMA.md pins the attempt outcomes, and
# 'abandoned' + this prefix is how exhaustion rides them without a migration.
TRANSPORT_EXHAUSTED = "transport exhausted"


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


def _reported_tokens(usages: list[Usage], field_name: str) -> int | None:
    """A token total, or ``None`` when no usage was reported at all.

    The same rule as `_attempt_cost` and `_served_model`, for the two columns
    that did not follow it: an empty sum is 0, and 0 reads as a measurement.
    Nothing reported is NULL. Where some steps reported and one did not, the
    sum of what was reported is a floor, as it is for cost.
    """
    if not usages:
        return None
    return sum(getattr(u, field_name) for u in usages)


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
    stopped: list[dict] | None = None,
    repair: dict | None = None,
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
        stopped=stopped,
        repair=repair,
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


def _last_landing(conn: sqlite3.Connection, item_id: str) -> dict | None:
    """The ``landing`` detail on this item's most recent failure, if it has one.

    PARALLEL-BUILD.md stage 3's discriminator. SCHEMA.md §3's 2026-08-02
    amendment puts a ``landing`` key of ``{phase, files, detail}`` on the
    ``verifying`` to ``failed`` edge of a landing that did not land, and says
    plainly that *"the key is absent on a serial run's failures, so its
    presence is what a reader matches on"*. So this reads the field, and never
    the reason text, which is the same rule `progress.landing_failures` follows
    and the reason a new event type is neither needed nor available (the
    ``type`` CHECK is generated from ``db.EVENT_TYPES``).

    **The most recent ``failed`` edge, not the most recent one carrying a
    ``landing``.** Those differ for an item that conflicted once and then
    failed a verify: searching backwards for a landing key would hand the
    second retry the first attempt's conflict and tell it the tree had moved
    when it had not. The caller has already established that the last *ended*
    attempt failed, and `queue.record_failure` ends the attempt and emits this
    edge together, so the newest ``failed`` edge is that attempt's and no
    correlation column is needed to know it. The cursor is walked lazily and
    broken at the first match, so this reads one row in the ordinary case.
    """
    landing = _last_failed_edge(conn, item_id).get("landing")
    return landing if isinstance(landing, dict) else None


def _last_failed_edge(conn: sqlite3.Connection, item_id: str) -> dict:
    """The ``data`` of this item's most recent move to ``failed``; ``{}`` if none.

    `_last_landing`'s read, shared since 2026-12-06 with the second key a
    failed edge can carry: ``stopped`` (SCHEMA.md §3, schema v31). Both are
    matched on as fields, and both belong to the same edge for the reason
    that docstring gives, so there is one walk and two readers of it.
    """
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE item_id = ? AND type = 'item.state_changed'"
        " ORDER BY seq DESC",
        (item_id,),
    ):
        recorded = json.loads(data)
        if recorded.get("to") == "failed":
            return recorded
    return {}


def _stopped_sentence(stopped: object) -> str:
    """A failed edge's ``stopped`` key as one sentence for the retry's prompt."""
    if not isinstance(stopped, list):
        return ""
    parts = [
        f"{entry.get('step')} ({entry.get('reason')})"
        for entry in stopped
        if isinstance(entry, dict)
    ]
    return "; ".join(parts)


# What each way a repair step can end means, for the retry that follows it.
# Keyed by the ``phase`` on the ``failed`` edge (SCHEMA.md §3).
_REPAIR_ENDINGS = {
    "failed": "it changed the tree and the verify still failed",
    "unchanged": "it changed nothing",
    "refused": "it was refused",
    "conflicted": "its changes could not be applied to the run root",
    "abandoned": "it did not run to its end",
}


def _repair_account(record: object) -> tuple[str, str]:
    """A failed edge's ``repair`` key as ``(sentence, the step's note)``.

    ``("", "")`` for an attempt that took no repair step, which is every
    attempt before 2026-12-07 and most since.
    """
    if not isinstance(record, dict):
        return "", ""
    phase = str(record.get("phase") or "failed")
    # The edge's own sentence where it has one, which is every ending but a
    # second verify that failed; the table is for that one and for a phase
    # this build does not know.
    sentence = str(record.get("detail") or _REPAIR_ENDINGS.get(phase, phase))
    return sentence, str(record.get("note") or "")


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

    A recorded failure whose landing's *apply* was refused returns
    ``kind='conflicted'`` instead (PARALLEL-BUILD.md stage 3), read off the
    event's ``landing`` field by `_last_landing`. It is the same failure to the
    breaker and a different thing to the agent, and the receipt lookup below is
    skipped for it because a refused apply happens before any verify runs.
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
    landing = _last_landing(conn, item_id)
    # Which of that attempt's steps the harness ended from outside, if any.
    # Rendered for the retry because a verify that failed against work that
    # was cut off says the work was unfinished, not that it was wrong, and
    # the failed block's opening advice assumes the second.
    edge = _last_failed_edge(conn, item_id)
    stopped = _stopped_sentence(edge.get("stopped"))
    # What became of that attempt's repair step, if it took one, and what the
    # step itself reported (`plimsoll/repair.py`). Read off the edge's
    # ``repair`` key, like ``landing`` and ``stopped``.
    repair, repair_note = _repair_account(edge.get("repair"))
    if landing is not None and landing.get("phase") == "apply":
        # PARALLEL-BUILD.md stage 3. The apply is the landing's first act, so
        # this attempt never reached its verify: there is no receipt to read,
        # no verify to name, and no correction path to offer. The ladder
        # position is real, because a refused apply rides `record_failure` onto
        # the §3 breaker exactly as a failed verify does.
        #
        # Only ``phase == 'apply'``. The other half of M1's count is a verify
        # that failed *after* a clean apply, and SCHEMA.md's amendment is
        # explicit about why the two are kept apart: *"a post-apply verify
        # failure may equally be an ordinary defect and nothing in the tree
        # distinguishes them"*. That one keeps the ordinary failed rendering,
        # including the correction path, because for it that advice is right.
        return PriorAttempt(
            kind="conflicted",
            attempt_no=failures + 1,
            limit=queue.effective_max_retries(max_retries),
            error=error or "",
            conflict_files=tuple(landing.get("files") or ()),
        )
    # The attempt's newest receipt, and only if it failed. `verify.run_verify`
    # stops at the first non-zero exit, so the last receipt of a sequence that
    # failed is the failing one, and the last receipt of a sequence that
    # passed is a pass. This used to ask for the newest *failing* receipt,
    # which was the same row while an attempt verified once. After a repair
    # step it is not: an attempt whose second sequence passed and which then
    # failed for another reason (a doc-audit miss, a refused tick, a mute
    # COMMIT) still holds the first sequence's failing receipt, and the retry
    # was told that check had failed and offered `amend-verify` against a
    # check that passes.
    receipt = conn.execute(
        "SELECT verify_cmd_id, command, exit_code, output_tail, output_truncated"
        " FROM receipt WHERE attempt_id = ?"
        " ORDER BY rowid DESC LIMIT 1",
        (attempt_id,),
    ).fetchone()
    if receipt is not None and receipt[2] == 0:
        receipt = None
    if receipt is None:
        # A failure with no failing receipt: an empty extraction, a doc-audit
        # miss, a refused tick. The recorded error is then the whole of what
        # is known, and there is no verify to name or to offer to amend.
        return PriorAttempt(
            kind="failed",
            attempt_no=failures + 1,
            limit=queue.effective_max_retries(max_retries),
            error=error or "",
            stopped=stopped,
            repair=repair,
            repair_note=repair_note,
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
        stopped=stopped,
        repair=repair,
        repair_note=repair_note,
    )


@dataclass
class ItemAttempt:
    """The open attempt's running accounts, and the recorders that end it.

    One instance per ``run_item`` call, built after ``queue.start_attempt``.
    ``spent``, ``transport`` and ``results`` accumulate across the three steps
    (``step_done``); every ending below reads them, which is precisely why
    these were closures and why they are one object now rather than eight
    functions taking eleven arguments each.

    The endings, and what distinguishes them: ``pause_item`` and
    ``release_exhausted`` are releases — nothing failed and no attempt was
    consumed. ``record_failure`` and ``record_empty`` ride the §3 breaker.
    ``abort_over_cap``, ``park_auth`` and ``record_gate_halt`` park sticky
    without touching the failure counter, because a retry into the same bound,
    the same rejected credential or the same lying verify is the one response
    guaranteed not to work.

    Every ending that parks goes through ``park_recorded``, so the set of
    endings that re-render BLOCKED.md is now the same set as the endings that
    park. See that method for why the three sticky parks joined the two SPEC.md
    §7 names.
    """

    conn: sqlite3.Connection
    path: str | Path
    run_id: str
    item_id: str
    attempt: str
    root: Path
    # The run's configured model, for the ``transport.retry`` events below.
    # What actually served is `_served_model`'s question, not this one.
    model: str
    claim_id: str
    ceiling: bounds.ItemCeiling
    # The item's wall-clock zero, on the same clock ``beat_now`` reads.
    started_at: int
    beat_now: Callable[[], int]
    control: Callable[[], str | None] | None = None
    spent: float = 0.0
    transport: int = 0
    results: list[StepResult] = field(default_factory=list)
    # The run root's content tree the instant before ``_land_phase`` applied
    # this attempt's diff into it, and ``None`` until it does. Two questions
    # in one field, because they have one answer: *whether* this attempt
    # touched the run root, and *what to put back* if it did not go on to earn
    # a commit. ``run_item``'s `finally` reads both; see `_roll_back_landing`.
    #
    # Recorded at the apply rather than inferred from the outcome, because
    # the outcomes that land and the outcomes that do not are not
    # distinguishable from the returned state: a transport-exhausted abandon
    # lands deliberately (§4) and must never be rolled back, and it returns
    # from the work phase, where this stays ``None``.
    landed_from: str | None = None
    # What the EXECUTE step reported, for the COMMIT step that no longer shares
    # a session with it (`step_tools.CONTINUES_SESSION`). ``""`` until the work
    # phase sets it, which is also what an ending before EXECUTE leaves and
    # what a hand-built attempt in a test renders: nothing at all.
    #
    # Here rather than as an argument to `loop._land_phase` because the landing
    # has two call sites, one of them a closure run later on another thread
    # (`loop._deferred_landing`), and a second parameter to keep in step across
    # both is precisely how the deferred path comes to quietly carry less than
    # the serial one. ``landed_from`` above is the same pattern for the same
    # reason: written where the fact happens, read where it is needed, on the
    # one object both phases already hold.
    execute_note: str = ""
    # The steps of this attempt the harness ended from outside, in order, as
    # ``{step, kind, reason}``. Filled by `step_done` and read by every ending
    # that moves the item: it is the ``stopped`` key on ``item.state_changed``
    # (SCHEMA.md §3, schema v31). Empty for an attempt whose steps all ran to
    # their own end, which is every attempt before 2026-12-06 and nearly all
    # since.
    stopped: list[dict] = field(default_factory=list)
    # The repair step (`plimsoll/repair.py`). ``repair_limit`` is the run's
    # recorded bound, read once by `loop.run_item` (`bounds.repair_limit`); 0,
    # the default, is a run that takes none and every attempt built by hand in
    # a test. ``repairs`` counts the steps this attempt has started, which is
    # also the number of the verify sequence that follows the latest one.
    # ``repair_notes`` are what those steps reported, for the COMMIT step.
    # ``repair_phase`` and ``repair_detail`` say how the last one ended when it
    # did not end in a second verify, and ``repair_note`` is what that last
    # step itself reported (``""`` when it never produced an answer). All
    # three go on the ``failed`` edge, where the retry reads them back
    # (`_repair_account`); `record_failure` puts them there.
    repair_limit: int = 0
    repairs: int = 0
    repair_notes: list[str] = field(default_factory=list)
    repair_phase: str = ""
    repair_detail: str = ""
    repair_note: str = ""

    @property
    def usages(self) -> list[Usage]:
        """Every usage this attempt has accumulated, across all steps so far."""
        return [u for r in self.results for u in r.usages]

    @property
    def spend(self) -> queue.AttemptSpend:
        """This attempt's accounting, for whichever ending is about to write it.

        ``tick``, ``pause_item`` and ``release_exhausted`` each computed these
        four values inline and the parking recorders computed none of them,
        which is how run ``r_d8fd827fa511`` came to record three parked
        attempts with NULL cost and NULL tokens against roughly thirty-five
        minutes of opus. An attempt that parks has spent every dollar an
        attempt that ticks has spent; the only thing it has not done is earn
        a tick. One property, read by every ending, so the next ending added
        cannot be the one that forgets.
        """
        usages = self.usages
        return queue.AttemptSpend(
            cost_usd=_attempt_cost(usages),
            input_tokens=_reported_tokens(usages, "prompt_tokens"),
            output_tokens=_reported_tokens(usages, "completion_tokens"),
            model_served=_served_model(usages),
        )

    def step_done(self, result: StepResult, *, beat: bool = True) -> None:
        """Fold one step into the item's running spend and transport record.

        ``beat`` refreshes the claim's heartbeat (1b-11): a surviving step is
        this worker's proof of life, so ``reclaim_stale`` on a restarted
        driver never steals a claim that is still being worked. COMMIT sets
        it False — that step runs in ``verifying``, which the reclaim scan
        never touches and ``queue.heartbeat`` rejects.
        """
        if beat:
            queue.heartbeat(
                self.conn, self.item_id, claim_id=self.claim_id, now=self.beat_now()
            )
        self.results.append(result)
        # None is unmetered: it cannot count toward a dollar cap (consistent
        # with bounds.py's IS NOT NULL sums), so the cap sees the metered
        # floor of real spend, never an invented figure.
        self.spent += sum(u.cost_usd for u in result.usages if u.cost_usd is not None)
        self.transport += result.transport_retries
        self._record_step_model(result)
        self._record_stopped(result)
        self._record_footprint(result)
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
                self.conn,
                self.path,
                self.run_id,
                "pricing.unknown_model",
                item_id=self.item_id,
                data={
                    "model": unpriced_model,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                },
            )
        for _ in range(result.transport_retries):
            append_event(
                self.conn,
                self.path,
                self.run_id,
                "transport.retry",
                item_id=self.item_id,
                data={
                    "condition": "rate limit / transient 5xx",
                    "action": "backed off and retried",
                    "model_before": self.model,
                    "model_after": self.model,
                },
            )
        # Rungs 2–4 (1b-14): one event per ladder action, the record's own
        # fields — a fallback that changed the model is visible in the stream,
        # never inferred from confusing output (§4).
        for record in result.ladder:
            append_event(
                self.conn,
                self.path,
                self.run_id,
                "transport.retry",
                item_id=self.item_id,
                data={
                    "condition": record.condition,
                    "action": record.action,
                    "model_before": record.model_before,
                    "model_after": record.model_after,
                },
            )

    def _record_step_model(self, result: StepResult) -> None:
        """`step.model` (schema v26): which model produced this step.

        Emitted here rather than in each executor, so an executor added later
        reports it without anyone remembering to, which is exactly the
        "unreachable machinery" failure LATER.md records, arriving at a new
        call site. Silent for a result that names no step: every executor in
        this tree names one, and a caller-supplied `StepResult` in a unit test
        must not have to.

        ``model_served`` is what the route actually reported, comma-joined
        where a step crossed models (a §4 rung-4 fallback), on the same rule
        ``attempt.model_served`` follows. NULL where nothing was reported,
        never backfilled from intent, because a guess that agrees with the
        request erases the only signal a substitution could produce.

        The token counts follow the same rule (`_reported_tokens`): a step
        whose route reported no usage at all records NULL, not 0. The case
        that taught this is a delegate EXECUTE killed at
        `executor.DELEGATE_STEP_TIMEOUT_S` while that was an hour and the step
        ran under ``--output-format json``, which prints its one report at
        exit: the killed session reported nothing, and an hour of model work
        was written down as zero tokens. The rule outlived the cause. NULL is
        still what a step records when it ended before its first reply.

        ``usage_partial`` (2026-12-06) is present, and true, only when the
        counts are what a stream had shown before the step was cut off
        (`turn.Usage.partial`): a floor, with no cost beside it. Absent on
        every step that totalled its own usage, so a reader matches on the
        key's presence and every earlier event reads as it did.
        """
        if not result.step:
            return
        usages = list(result.usages)
        costs = [u.cost_usd for u in result.usages if u.cost_usd is not None]
        data = {
            "step": result.step,
            "model_requested": result.model_requested or self.model,
            "model_served": _served_model(usages),
            "input_tokens": _reported_tokens(usages, "prompt_tokens"),
            "output_tokens": _reported_tokens(usages, "completion_tokens"),
            "cost_usd": sum(costs) if costs else None,
        }
        if any(u.partial for u in usages):
            data["usage_partial"] = True
        append_event(
            self.conn,
            self.path,
            self.run_id,
            "step.model",
            item_id=self.item_id,
            data=data,
        )

    def _record_stopped(self, result: StepResult) -> None:
        """`step.stopped` (schema v31): the harness ended this step from outside.

        Beside `_record_step_model` and for its reason: every executor's every
        result passes through `step_done`, so an executor that learns to stop
        a step later reports it without a second wiring.

        Two records, because two readers. The event is the stream's: the
        watcher turns it into a ``STOPPED`` alert, and it carries what the
        step had spent and what it was inside. ``self.stopped`` is the
        attempt's: every ending that moves the item reads it, so the
        ``verifying``, ``done`` and ``failed`` edges all say the attempt rests
        on a step that was cut off (`verifying_reason`, `stopped_steps`).

        Also where a step that left processes running is said out loud. The
        processes are already dead (`supervise.reap_tree` ran before the
        executor returned), and an operator reading ``run.log`` is owed the
        sentence, because the alternative is finding out from a verify that
        behaved differently for no visible reason.
        """
        if result.reaped and result.step:
            isolation.log(
                f"{self.item_id}: {result.step} left {result.reaped} process(es)"
                " running when it ended; they were killed before anything else"
                " ran in the tree"
            )
        stop = result.stopped
        if stop is None or not result.step:
            return
        self.stopped.append(
            {"step": result.step, "kind": stop.kind, "reason": stop.reason}
        )
        usages = list(result.usages)
        isolation.log(
            f"{self.item_id}: {result.step} stopped by the harness: {stop.reason}"
        )
        append_event(
            self.conn,
            self.path,
            self.run_id,
            "step.stopped",
            item_id=self.item_id,
            data={
                "step": result.step,
                "kind": stop.kind,
                "reason": stop.reason,
                "quiet_s": stop.quiet_s,
                "elapsed_s": stop.elapsed_s,
                "tool": stop.tool,
                "usage_partial": any(u.partial for u in usages),
                "input_tokens": _reported_tokens(usages, "prompt_tokens"),
                "output_tokens": _reported_tokens(usages, "completion_tokens"),
                "reaped": result.reaped,
            },
        )

    def record_quiet(self, step: str, signal: object) -> None:
        """`step.quiet` (schema v31): a running step has stopped showing progress.

        Called by the executor, mid-step, on this attempt's own thread
        (`loop._run_step` registers it; `supervise.run_supervised` says why
        the thread matters). ``signal`` is a `supervise.Liveness`, taken as an
        object so this module does not import the supervisor for one method.

        An alert and nothing else. No state moves, the step keeps running,
        and whatever goes wrong in here is swallowed: this is a watcher's
        write, and a watcher that could end the step it watches would be the
        blunt timeout again by another route.
        """
        try:
            data = {"step": step, **signal.data()}  # type: ignore[attr-defined]
            append_event(
                self.conn,
                self.path,
                self.run_id,
                "step.quiet",
                item_id=self.item_id,
                data=data,
            )
        except Exception:  # noqa: BLE001 - a watcher never decides anything
            return

    def stopped_steps(self) -> list[dict] | None:
        """The ``stopped`` key for this attempt's transitions, or None."""
        return list(self.stopped) or None

    def work_finished(self) -> bool:
        """Did every step of this attempt so far run to its own end?

        The question `repair.refusal` asks before a failed verify is handed
        back to be fixed. False when the harness stopped a step from outside
        (``stopped``), an executor reported that a step never produced an
        answer (`step.StepResult.failed`), or a step ran into its own
        tool-call or requery bound and was autosubmitted
        (`step.StepResult.autosubmitted`), which is the harness-owned loop's
        way of being cut off. A verify that fails against such a tree has
        found the work unfinished, which is not a defect to repair, and an
        interrupted tree is the one SPEC.md §3 says the loop never reasoned
        about: it keeps the reset it always had.
        """
        return not self.stopped and not any(
            r.failed or r.autosubmitted for r in self.results
        )

    def repair_record(self, phase: str, **more: object) -> dict | None:
        """The ``repair`` key for an edge of this attempt; None before any repair.

        ``{round, limit, phase}`` on every edge that carries it, so a reader
        never has to join two events to learn which repair of how many this
        was (`queue._repair_extra`).
        """
        if not self.repairs:
            return None
        return {
            "round": self.repairs,
            "limit": self.repair_limit,
            "phase": phase,
            **more,
        }

    def begin_repair(self, *, reason: str, record: dict) -> None:
        """``verifying`` to ``running`` for one repair step (`queue.start_repair`).

        Counted here, at the start, so a step that is abandoned half way has
        still used the attempt's allowance: the bound is on how many times a
        failed tree is handed back, not on how many times that went well.
        """
        self.repairs += 1
        self.repair_phase = ""
        self.repair_detail = ""
        self.repair_note = ""
        queue.start_repair(
            self.conn,
            self.path,
            self.item_id,
            claim_id=self.claim_id,
            now=self.beat_now(),
            reason=reason,
            repair=self.repair_record(**record),
        )

    def end_repair(self, *, reason: str, record: dict) -> None:
        """Back to ``verifying`` after a repair step, however the step went."""
        queue.start_verifying(
            self.conn,
            self.path,
            self.item_id,
            reason=reason,
            stopped=self.stopped_steps(),
            repair=self.repair_record(**record),
        )

    def repair_ending(self) -> dict | None:
        """The ``repair`` key for the ``failed`` edge; None when none was taken.

        The phase the last repair step ended in (``failed`` when it ended in a
        second verify that still failed), the sentence saying why when it
        ended any other way, and the step's own closing note when it produced
        one, cut to what a prompt should carry.

        **This is where the repair goes, and the attempt's ``error`` is where
        it does not.** The first version appended it to the error text, and
        that broke `queue.verify_looks_suspect`, which reads identical error
        text across attempts as a sign the verify is wrong: an item whose
        repairs ended two different ways stopped looking like an item that
        failed one check twice. The error is the failed verify's own sentence
        again, with or without a repair, and what became of the repair is a
        field (SCHEMA.md §3 rule 3).

        **The note is the part worth keeping.** A repair that concludes the
        check itself is wrong is told to change nothing and say so, and that
        conclusion used to live in ``repair_notes`` alone, which only a COMMIT
        step on a passing attempt ever read. On the edge it survives the
        attempt, and `_prior_attempt` hands it to the retry, which is the
        session that is offered the correction path.
        """
        more: dict = {}
        if self.repair_detail:
            more["detail"] = self.repair_detail
        if self.repair_note.strip():
            more["note"] = notes.tail(self.repair_note, notes.NOTE_PAYLOAD_CHARS)
        return self.repair_record(self.repair_phase or "failed", **more)

    def verifying_reason(self) -> str:
        """Why the item is moving to ``verifying``: never "finished" for a stop.

        ``EXECUTE finished`` was the reason on every such move, including the
        two in run ``r_21c46b3f3730`` whose EXECUTE had been killed at the
        hour. What is on disk is still verified, because the verify commands
        are the judge and a stopped step may well have done the work. The
        record just stops saying something that did not happen.
        """
        by_step = {entry["step"]: entry for entry in self.stopped}
        if "EXECUTE" in by_step:
            return (
                "EXECUTE stopped by the harness"
                f" ({by_step['EXECUTE']['reason']}); verifying what it left"
            )
        if by_step:
            names = ", ".join(by_step)
            return f"EXECUTE finished, after {names} was stopped by the harness"
        return "EXECUTE finished"

    def _with_stop(self, error: str) -> str:
        """``error``, saying so when this attempt's work was cut off.

        On the attempt row and in the ``failed`` edge's reason, so a failure
        after a stop cannot be read as the work having been judged wrong. It
        also keeps `queue.verify_looks_suspect` honest: that heuristic reads
        two identical errors as a sign the *verify* is wrong, and two attempts
        that were both stopped are evidence of nothing about the verify.
        """
        if not self.stopped:
            return error
        steps = "; ".join(f"{e['step']}: {e['reason']}" for e in self.stopped)
        return f"{error} [this attempt was cut off by the harness: {steps}]"

    def _record_footprint(self, result: StepResult) -> None:
        """`worker_footprint` (schema v28): what this step's process tree cost.

        Beside `_record_step_model` and for the identical reason. Every
        executor's every step result passes through `step_done`, so a route
        that starts sampling gets recorded without a second wiring, and a route
        that samples nothing writes nothing. That is the difference between
        this and the machinery LATER.md keeps having to describe: the recorder
        is on the path the run already takes, not on a path a caller must
        remember to take.

        Silent in three cases and each is a true statement. A result with no
        step names nothing to key the row on. A result with no footprint was
        produced by a route that forks no delegate session, or on a platform
        with no readable `/proc`. And `footprint.record` refuses a footprint
        with too few samples behind it, because that is one instant of a
        step rather than that step's peak.

        Nothing here may end an item. `footprint.record` swallows its own
        database errors; this adds the one thing it cannot see, which is a
        `beat_now` clock or an attribute access going wrong on a hand-built
        result in a test. A watcher that can fail the thing it watches has
        made a worse run, not a better record.
        """
        if not result.step or result.footprint is None:
            return
        try:
            footprint.record(
                self.conn,
                self.run_id,
                self.item_id,
                self.attempt,
                result.footprint,
                step=result.step,
                now=self.beat_now(),
            )
        except Exception:  # noqa: BLE001 - a watcher never decides anything
            return

    def over_ceiling(self) -> str | None:
        """The §5 ceiling check, in the unit this run's backend charges in.

        Called after every step: the cap "aborts cheaply", never winding down
        through the remaining, more expensive steps. Elapsed is measured at
        step boundaries only, which is the finest granularity the executor
        seam allows (§16 gives a delegate step its own interior) — and why §5
        makes stall detection, not this, the primary signal on a subscription
        run.
        """
        return self.ceiling.trip_reason(
            spent_usd=self.spent, elapsed_s=self.beat_now() - self.started_at
        )

    def park_recorded(self, state: str, *, at: float) -> str:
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

        **Every sticky park now comes through here, not only §7's two names.**
        D6 stopped at exit 2 and attempt exhaustion deliberately, on the
        grounds that the audit named those two and that widening a trigger
        silently is how a rule stops meaning what it says. That reasoning was
        right for the change D6 was making and does not survive the change it
        made. Before D6 no BLOCKED.md existed mid-run, so a park that did not
        write one left an absence. After D6 the file exists and is a whole-file
        rendering of current state, so a park that does not re-render leaves a
        *wrong* file: a "Parked" ledger that presents itself as complete and
        omits the item that just parked. That is §7's own opening failure
        ("the check reported nothing and that looked like all-clear"), and it
        is invisible to the one guard the project has, because
        ``blocked.foreign_report`` catches a file belonging to another run and
        a stale file of our own carries this run's id in its stamp and passes.
        The three that joined are ``abort_over_cap`` (the §5 ceiling),
        ``park_auth`` (§4 rung 3, rotations exhausted) and ``record_gate_halt``
        (a verify that lied). All three leave ``blocked(sticky)``, which is a
        watcher alert condition in §7 and, by their own docstrings, a state
        only an operator can clear, which is exactly what §7 says BLOCKED.md
        is for. Not widened silently: the widening is stated here, pinned by
        ``tests/test_exhausted.py``, and filed against SPEC.md §7 and
        DIVERGENCES.md D6.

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
                self.conn, self.run_id, root=self.root, generated_at=blocked.stamp_time(at)
            )
        except RefusingHumanOverwrite:
            pass
        return state

    def record_failure(self, error: str, *, landing: dict | None = None) -> str:
        """An ordinary recorded failure, on the §3 breaker: retry from the last
        commit, then ``blocked`` with this error on the attempt row.

        The callers (a non-zero verify, a refused tick, both halves of the doc
        audit, and a landing that would not apply) differ only in what they
        put in ``error``, and all of them park through ``park_recorded`` at the
        same instant they record, so the stamp on BLOCKED.md is the one the
        attempt row carries.

        ``landing`` is PARALLEL-BUILD.md stage 2's M1 detail, passed straight
        through to the ``item.state_changed`` event; see `queue.record_failure`
        for why it is a field on an existing type rather than a type of its
        own. It changes nothing about how the failure is treated: a conflicted
        landing rides the same §3 breaker as any other failed verify, which is
        the whole reason design C could be built without inventing a state.
        """
        at = self.beat_now()
        return self.park_recorded(
            queue.record_failure(
                self.conn,
                self.path,
                self.item_id,
                self.attempt,
                now=at,
                error=self._with_stop(error),
                transport_retries=self.transport,
                landing=landing,
                spend=self.spend,
                stopped=self.stopped_steps(),
                repair=self.repair_ending(),
            ),
            at=at,
        )

    def abort_over_cap(self, reason: str, *, from_running: bool) -> str:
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
        Both of those decisions need the park to be legible, which is why this
        re-renders BLOCKED.md through ``park_recorded``: an operator whose item
        parked on a cost cap was reading a file that did not mention it.
        """
        if from_running:
            queue.start_verifying(self.conn, self.path, self.item_id, reason=reason)
        return self._halt(reason, at=self.beat_now())

    def record_gate_halt(self, reason: str) -> str:
        """The gate said the verify is lying: ``verifying`` → ``blocked(sticky)``.

        A receipt whose assertion count dropped, or whose negative control
        passed. A retry would re-run the same lying verify, so this parks for
        an operator rather than riding the §3 breaker (#28712). Already in
        ``verifying`` when it is reached, so unlike the two parks either side of
        it there is no state to move first.

        Lives here rather than inline in ``run_item`` for the reason the rest of
        this class does: it is one of the recorded ways an attempt ends, and it
        parks, so it owes BLOCKED.md the same re-render they do.

        Took its instant as a parameter until the park-clock fix, and
        ``run_item`` passed the run-level frozen ``now``: see
        ``park_precondition_unmet`` for what that cost. Every ending in this
        class now reads ``beat_now`` and none of them accepts an instant.
        """
        return self._halt(reason, at=self.beat_now())

    def record_history_halt(self, reason: str) -> str:
        """History was rewritten under the run: ``verifying`` → ``blocked(sticky)``.

        The run root's HEAD moved during this item's landing to a commit that
        no longer reaches the one the landing started from (`repo.
        head_still_reaches`). Something amended, reset or moved the branch
        while the harness held it, and what that can destroy is not this
        item's work but an *earlier* item's: a commit an already-granted
        receipt cites. Nothing in a run legitimately produces it.

        `_halt`, and so the same mechanism `record_gate_halt` uses, for the
        same #28712 reason applied to a different fact: a retry cannot repair
        it. A failed verify can be re-earned by doing the work again; a
        rewritten history cannot be un-rewritten by running the item a second
        time, and spending an attempt to find that out is spending an attempt
        on the one response certain not to work.

        A separate method rather than a call to `record_gate_halt` because
        that method's name and docstring assert something specific and false
        here, that a verify is lying. The two share `_halt` and share nothing
        else, which is exactly the relationship `abort_over_cap` already has
        with both.

        Deliberately not governed by ``run.on_foreign_commit``. That column
        chooses between refusing and recording an *additive* commit, which is
        a judgement about attribution; this is history being unmade under a
        live run, and a setting that let an operator wave it through would
        turn off the property the receipt gate exists to provide. See
        `bounds.foreign_commit_policy`.
        """
        return self._halt(reason, at=self.beat_now())

    def park_precondition_unmet(self, command: str) -> str:
        """SPEC.md §3 rule 1: exit 2, and the command is genuinely dischargeable.

        Moved out of ``run_item`` for the clock. ``run_item`` called
        ``queue.record_precondition_unmet(now=now)`` and ``park_recorded(at=now)``
        with the *run-level* ``now``, bound once in ``lifecycle`` and threaded
        down, while ``started_at`` came from the live ``beat_now``. In run
        ``r_d8fd827fa511`` all three parked attempts therefore recorded an
        ``ended_at`` of 1785769543, which is item 0's ``started_at``, the
        moment the run began, and ``end_attempt`` derived ``wall_ms`` of
        -83000, -949000
        and -1531000. Three attempts that took a quarter of an hour each are
        on record as having finished before they started.

        The hazard was already named in ``run_item``'s comment above
        ``item_started`` and fixed there for ``started_at``. This is the same
        bug's second instance, and the fix is structural rather than local:
        the park now reads the clock here, where every other ending in this
        class reads it, so there is no longer a ``now`` for a caller to hand
        in wrong.

        A closed replay (``clock=None``) still measures zero. There
        ``beat_now`` *is* the frozen ``now``, both ends of the subtraction move
        together, and nothing in a replay is actually elapsing.
        """
        at = self.beat_now()
        return self.park_recorded(
            queue.record_precondition_unmet(
                self.conn,
                self.path,
                self.item_id,
                self.attempt,
                now=at,
                command=command,
                transport_retries=self.transport,
                spend=self.spend,
            ),
            at=at,
        )

    def park_unrunnable(self, command: str, diagnostic: str) -> str:
        """The verify shell could not run the command: park sticky, owe nothing.

        The defence in depth behind the freeze-time check on the verify shell.
        That check refuses a command the harness knows it cannot run before
        the checklist freezes; this one catches what reaches the verify anyway
        (a construct the check does not model, a shell that differs from the
        one the check consulted, a command that parses and still cannot be
        run at all. Both exist because the failure they prevent is not "an
        item parks" but "an item parks pretending an operator can fix it".

        Said out loud on the way past. The park is durable in the item row,
        the ``blocked.raised`` event and BLOCKED.md, but an operator watching
        ``run.log`` while a run parks item after item on the same broken
        construct is owed the sentence at the moment it happens, not on the
        next read of a document. This is the one park where the reason is a
        defect in the checklist rather than a fact about the world, which is
        the thing worth interrupting for.
        """
        isolation.log(
            f"{self.item_id}: verify unrunnable, parking with nothing owed:"
            f" the shell said {diagnostic!r} for: {command}"
        )
        at = self.beat_now()
        return self.park_recorded(
            queue.record_unrunnable_verify(
                self.conn,
                self.path,
                self.item_id,
                self.attempt,
                now=at,
                command=command,
                diagnostic=diagnostic,
                transport_retries=self.transport,
                spend=self.spend,
            ),
            at=at,
        )

    def _halt(self, reason: str, *, at: int) -> str:
        """The shared tail of the two halts: record, then re-render the report."""
        return self.park_recorded(
            queue.record_halt(
                self.conn,
                self.path,
                self.item_id,
                self.attempt,
                now=at,
                reason=reason,
                transport_retries=self.transport,
                spend=self.spend,
            ),
            at=at,
        )

    def pause_requested(self) -> bool:
        return self.control is not None and self.control() == "pause"

    def pause_item(self) -> str:
        """SPEC.md §7 pause: abandon the attempt with its usage, release the claim."""
        spend = self.spend
        queue.release(
            self.conn,
            self.path,
            self.item_id,
            now=self.beat_now(),
            reason="pause requested",
            cost_usd=spend.cost_usd,
            input_tokens=spend.input_tokens,
            output_tokens=spend.output_tokens,
            transport_retries=self.transport,
            model_served=spend.model_served,
        )
        return "paused"

    def release_exhausted(self, exc: TransientBackendError) -> str:
        """§4 past the ladder's cheapest rung: the step's bounded backoff is
        spent and the backend is still down. Nothing failed — abandon the
        attempt with the completed steps' usage, release the claim, and leave
        the worktree exactly as the model left it: the transport reason prefix
        tells the retry to skip the reset and resume from the written state."""
        spend = self.spend
        queue.release(
            self.conn,
            self.path,
            self.item_id,
            now=self.beat_now(),
            reason=f"{TRANSPORT_EXHAUSTED}: {exc}",
            cost_usd=spend.cost_usd,
            input_tokens=spend.input_tokens,
            output_tokens=spend.output_tokens,
            transport_retries=self.transport,
            model_served=spend.model_served,
        )
        return "transport_exhausted"

    def record_empty(self, exc: EmptyExtraction, *, from_running: bool) -> str:
        """SPEC.md §3 (1b-9): the step's second modality miss in a row. The
        requery already happened inside the step; recording rides the §3
        breaker — retry from the last commit, then ``blocked`` — with the raw
        response logged in the attempt's error field."""
        if from_running:
            queue.start_verifying(
                self.conn, self.path, self.item_id, reason="empty extraction"
            )
        return self.record_failure(f"empty extraction: {exc.raw}")

    def park_auth(self, exc: AuthFailure, *, from_running: bool) -> str:
        """§4 rung 3, rotations exhausted: the credential is rejected and no
        replacement exists. "If none left, ``blocked`` with the reason" — a
        sticky park waiting on a credential, not a failure the counter sees:
        a retry re-presents the same rejected key.

        The credential is the operator's to replace and nothing else in the run
        will ask for it, so the park is re-rendered into BLOCKED.md through
        ``park_recorded`` like every other sticky park."""
        if from_running:
            queue.start_verifying(self.conn, self.path, self.item_id, reason="auth failure")
        at = self.beat_now()
        return self.park_recorded(
            queue.record_auth_blocked(
                self.conn,
                self.path,
                self.item_id,
                self.attempt,
                now=at,
                reason=str(exc),
                transport_retries=self.transport,
                spend=self.spend,
            ),
            at=at,
        )

    def tick(self) -> None:
        """The verify passed and the gate said ``ok``: record the success with
        everything this attempt spent getting there."""
        spend = self.spend
        _tick(
            self.conn,
            self.path,
            self.item_id,
            self.attempt,
            now=self.beat_now(),
            cost_usd=spend.cost_usd,
            input_tokens=spend.input_tokens,
            output_tokens=spend.output_tokens,
            transport_retries=self.transport,
            model_served=spend.model_served,
            stopped=self.stopped_steps(),
            repair=self.repair_record("passed"),
        )
