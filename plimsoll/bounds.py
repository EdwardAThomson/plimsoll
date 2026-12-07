"""Run bounds — SPEC.md §3 bounds table and §5 item cost caps (core-plan #14).

The §3 table, with its provenance:

| bound              | value                  | from                          |
| ------------------ | ---------------------- | ----------------------------- |
| tool calls / step  | 25                     | [NullClaw] per-turn loop bound|
| requeries / step   | 3, then autosubmit     | [SWE-agent]                   |
| attempts / item    | 2, then BLOCKED.md     | fractal had no bound here     |
| iterations / run   | ceil(1.5 × items)      | fractal ran 28 for 24 (1.17×) |

Attempts/item is enforced by ``queue.DEFAULT_MAX_RETRIES`` (item 10), not
here; the other three land in this module and ``loop``.

This module is a pure reader: it computes budgets and caps from the db and
raises typed exceptions; every write — state changes, attempt ends, events —
stays with the callers in ``loop``/``queue``. SCHEMA.md §3's event registry
has no bounds-specific type, deliberately: a tripped cost cap is recorded
through the ordinary ``attempt.ended``/``item.state_changed`` reasons, and an
exhausted iteration budget is a *refusal* (nothing started, nothing to log) —
the run driver that catches it owns the ``run.ended`` story.

Enforcement seams: ``loop.run_step`` applies the per-step bounds;
``loop.run_item`` applies the iteration budget (guard before ``queue.claim``)
and the item ceiling (checked after every step, SPEC.md §5: an item cap
"aborts cheaply", never winding down through the remaining steps).

The item ceiling is backend-aware (§5): on a metered backend it is dollars,
on a subscription backend it is wall-clock, because there the dollars the
transport reports are notional. ``item_ceiling`` is the one constructor;
``item_cost_cap`` stays the pure USD computation underneath it.

The *run* ceiling (§5's second level) lives here too, and is a different thing
from all of the above: it alerts and the run continues. ``run_ceiling`` reads
what the operator set, ``ceiling_observed`` counts the run so far in that
unit, and ``RunCeiling.multiple_reached`` does the arithmetic — no write, no
stop. ``lifecycle.check_run_ceiling`` owns the ``ceiling.alert`` it produces.

**Every bound here is about the work, and none of them is about the machine.**
Dollars, wall-clock, attempts, iterations: each is set or derived when the run
is created and each measures what the run is spending. What the box has is
`capacity.py`, it is a reading rather than a setting, and it is deliberately
not in this module and not in §3's table. The distinction is the one SPEC.md
§5 rests on: a ceiling is what makes an unbounded open run safe to walk away
from, and it does that by watching spend, which means it is silent about a run
that is inside its budget and about to be killed by the OOM killer. If a bound
in this file is ever made to read memory, or capacity ever grows the power to
end a run, the vocabulary has collapsed and the guarantee each one offers has
quietly become the weaker of the two.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass

from plimsoll import routes

MAX_TOOL_CALLS_PER_STEP = 25  # [NullClaw]'s per-turn loop bound
MAX_REQUERIES_PER_STEP = 3  # [SWE-agent]: 3 requeries, then autosubmit
MAX_TRANSPORT_RETRIES = 5  # §4 ladder rung 1: back off and retry, never an attempt
# §4 ladder rungs 2 and 4 (1b-14). Overflow gets exactly one condense-and-retry
# per send — a second overflow of an already-condensed history is deterministic
# and propagates. Fallback fires on the SECOND hard failure of one model within
# a send: "repeated", read at its cheapest — one same-model retry first.
CONDENSE_KEEP_RECENT = 8  # tail messages kept alongside the pinned payload
HARD_FAILURES_BEFORE_FALLBACK = 2

ITEM_COST_CAP_MULTIPLE = 3.0  # §5: max_item_cost trips at 3× the running median
COST_CAP_MIN_SAMPLES = 5  # §5: neither relative cap arms until 5 samples exist
# §5's "conservative absolute" before the relative cap arms. 1/10 of the $50
# open-run ceiling: generous against any sane per-item spend (fractal's whole
# 28-iteration run averaged well under this per item), tight enough that a
# single runaway item cannot eat a meaningful fraction of the run ceiling.
DEFAULT_ABS_ITEM_COST_USD = 5.0

# SPEC.md §5: "where dollars are not the currency, the ceiling is not dollars".
# The split is read off ``run.backend``, never ``run.executor``, and the two
# answer different questions (SCHEMA.md §1): ``executor`` says which side owned
# the tool loop, ``backend`` says what carried the bytes and therefore who is
# billed. They are not the same axis. A delegate executor could drive a metered
# API and the harness's own loop could drive a CLI on a subscription, so
# deciding the currency off ``executor`` would be reading the wrong column and
# would get both of those runs wrong.
#
# Membership is negative on purpose: a backend id this list does not know stays
# metered and keeps its dollar cap. Failing closed on spend is the safe
# direction, and it keeps the faux backend (which reports real, if fictional,
# per-response prices in tests) on the metered path it has always been on.
#
# The shipped routes declare this about themselves (`routes.Route.metered`) and
# are folded in below, so adding a route cannot leave this set behind, which
# is the failure this set was one edit away from: a second CLI subscription
# whose id nobody remembered to add here would have been handed a dollar cap
# it can never sanely trip, the "control that silently does not exist" §5 opens
# with. The literals that remain are ids §5's table names and this build has no
# route for; they stay so a database written by hand, or by a future route,
# still lands on the wall-clock ceiling.
_UNROUTED_SUBSCRIPTION_BACKENDS = frozenset({"codex", "gemini-cli"})
SUBSCRIPTION_BACKENDS = _UNROUTED_SUBSCRIPTION_BACKENDS | frozenset(
    route.id for route in routes.ROUTES.values() if not route.metered
)

# §5's substitute unit on a subscription backend, and a backstop everywhere.
# Deliberately generous: §5 says that on a subscription run "stall detection
# (§3) becomes the primary signal, not the ceiling", so this number exists to
# catch an item that is *wedged*, not one that is merely slow. It has to clear
# the slowest legitimate item by an order of magnitude rather than sit near it,
# because a bound that fires on normal operation is how fractal's caps became
# harmful (§5's opening). Sizing: the wc2 delegate runs took 26 minutes for a
# whole multi-item run, and one ``claude -p`` step is minutes. Four hours is
# roughly an order of magnitude above the slowest item anyone has observed, and
# well inside the open-run horizon that §1 wants to be safe to walk away from.
MAX_ITEM_WALL_CLOCK_S = 4 * 60 * 60


class BoundsError(Exception):
    """Base for bound refusals — always typed, never a silent fallback."""


class IterationBudgetExhausted(BoundsError):
    """The run has started ``ceil(1.5 × items)`` attempts; no more are granted."""


def iteration_budget(n_items: int) -> int:
    """SPEC.md §3: ``ceil(1.5 × items)`` iterations per run.

    A loop with only a money cap can spin; fractal ran 28 iterations for 24
    items (1.17×), so 1.5× is headroom over a real run, not a guess.
    """
    return math.ceil(1.5 * n_items)


def iterations_used(conn: sqlite3.Connection, run_id: str) -> int:
    """Started attempts for the run — one ``run_item`` call is one iteration."""
    (used,) = conn.execute(
        "SELECT COUNT(*) FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ?",
        (run_id,),
    ).fetchone()
    return used


def check_iteration_budget(conn: sqlite3.Connection, run_id: str) -> tuple[int, int]:
    """Return ``(used, budget)`` or raise ``IterationBudgetExhausted``.

    The budget is over the run's frozen item count; enforcement lives in
    ``loop.run_item`` *before* ``queue.claim``, so an exhausted run refuses to
    start work rather than discovering the fact mid-attempt.
    """
    (n_items,) = conn.execute(
        "SELECT COUNT(*) FROM item WHERE run_id = ?", (run_id,)
    ).fetchone()
    budget = iteration_budget(n_items)
    used = iterations_used(conn, run_id)
    if used >= budget:
        raise IterationBudgetExhausted(
            f"run {run_id!r}: {used} of {budget} iterations used"
            f" (ceil(1.5 × {n_items} items)); refusing another attempt"
        )
    return used, budget


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def item_cost_cap(conn: sqlite3.Connection, run_id: str) -> float:
    """The USD spend at which a running item aborts (SPEC.md §5).

    3× the running median cost of the run's ``done`` items (an item's cost is
    the sum over its attempts), armed only once ``COST_CAP_MIN_SAMPLES``
    metered samples exist; before that, the conservative absolute applies.
    A zero (or negative) median also falls back to the absolute: faux and
    subscription backends report $0, and §5 is explicit that where dollars
    are not the currency a dollar cap that can never sanely trip is a control
    that silently does not exist.
    """
    rows = conn.execute(
        "SELECT SUM(a.cost_usd) FROM item i JOIN attempt a ON a.item_id = i.id"
        " WHERE i.run_id = ? AND i.state = 'done' AND a.cost_usd IS NOT NULL"
        " GROUP BY i.id",
        (run_id,),
    ).fetchall()
    costs = [row[0] for row in rows if row[0] is not None]
    if len(costs) < COST_CAP_MIN_SAMPLES:
        return DEFAULT_ABS_ITEM_COST_USD
    median = _median(costs)
    if median <= 0.0:
        return DEFAULT_ABS_ITEM_COST_USD
    return ITEM_COST_CAP_MULTIPLE * median


def is_metered(backend: str | None) -> bool:
    """Does this backend charge in dollars? SPEC.md §5's currency question.

    Metered means the cost the transport reports is money actually spent on
    this run. A CLI backend on a subscription reports a number (``claude -p
    --output-format json`` returns ``total_cost_usd``) that is a notional API
    equivalent, not a charge: the subscription is paid either way. Unknown ids
    stay metered, per ``SUBSCRIPTION_BACKENDS``.

    A shipped route answers for itself (`routes.Route.metered`); the set is the
    fallback for ids no route claims.
    """
    route = routes.get(backend)
    if route is not None:
        return route.metered
    return backend not in SUBSCRIPTION_BACKENDS


def run_backend(conn: sqlite3.Connection, run_id: str) -> str | None:
    """The run's ``backend`` column (an llm-backends id), or ``None``."""
    row = conn.execute("SELECT backend FROM run WHERE id = ?", (run_id,)).fetchone()
    return None if row is None else row[0]


@dataclass(frozen=True)
class ItemCeiling:
    """SPEC.md §5's per-item ceiling, in whichever unit the backend charges in.

    Two bounds, and which of them can fire depends on the backend:

    - ``cost_usd`` is the §5 dollar cap (3× the running median once
      ``COST_CAP_MIN_SAMPLES`` samples exist, the conservative absolute before
      that). It is ``None`` on a subscription backend, where dollars are not
      the currency: an item there once aborted twice on "$5.6359 spent >
      $5.0000 cap" and produced nothing for roughly $11 of *notional* spend,
      which is a control firing on a number that meant nothing.
    - ``wall_clock_s`` is §5's substitute unit, and it is set on every backend.
      On a subscription run it is the ceiling; on a metered one it is a
      backstop, because a wedged item is a wedged item whoever is billing. It
      cannot make a metered run cheaper, only bounded.

    An ``iterations`` counter is not carried here even though §5 names it
    alongside wall-clock: the §3 table already bounds iterations twice over,
    per run (``ceil(1.5 × items)``) and per item (``queue.DEFAULT_MAX_RETRIES``
    attempts, then BLOCKED.md), and both are already backend-independent.
    """

    backend: str | None
    cost_usd: float | None
    wall_clock_s: int

    @property
    def metered(self) -> bool:
        return self.cost_usd is not None

    def trip_reason(self, *, spent_usd: float, elapsed_s: float) -> str | None:
        """The abort reason if this item is over its ceiling, else ``None``.

        The reason names the bound and the observation, because it becomes the
        item's sticky block reason and is the only thing an operator reading
        BLOCKED.md gets to work from.
        """
        if self.cost_usd is not None and spent_usd > self.cost_usd:
            return (
                f"item cost cap tripped: ${spent_usd:.4f} spent"
                f" > ${self.cost_usd:.4f} cap"
            )
        if elapsed_s > self.wall_clock_s:
            unit = "ceiling" if not self.metered else "backstop"
            return (
                f"item wall-clock cap tripped: {elapsed_s / 3600.0:.2f}h elapsed"
                f" > {self.wall_clock_s / 3600.0:.2f}h cap"
                f" (backend {self.backend!r}, §5 wall-clock {unit})"
            )
        return None


def item_ceiling(conn: sqlite3.Connection, run_id: str) -> ItemCeiling:
    """The run's per-item ceiling, in the unit its backend actually charges in.

    SPEC.md §5's table, implemented: API/metered → USD; CLI/subscription →
    wall-clock. The dollar cap is simply omitted in the second case rather
    than raised to some large number, so there is no threshold left to trip on
    a fictional figure and no arithmetic on notional dollars anywhere.
    """
    backend = run_backend(conn, run_id)
    cost_usd = item_cost_cap(conn, run_id) if is_metered(backend) else None
    return ItemCeiling(
        backend=backend, cost_usd=cost_usd, wall_clock_s=MAX_ITEM_WALL_CLOCK_S
    )


# --- what a run does about a commit the harness did not make -----------------
#
# ROADMAP.md #2. `loop._foreign_commit` is the detection; this is the run's
# recorded answer to it, read back here for the same reason every other
# run-level setting in this module is read back here rather than passed down a
# call chain: the database is the record, and a policy that rides on argv is a
# policy a resumed run cannot recover.

# SCHEMA.md §1's CHECK on `run.on_foreign_commit` (v25): the vocabulary.
FOREIGN_COMMIT_POLICIES = ("record", "refuse")

# **Why `record` and not `refuse`.** `refuse` is the stricter answer and the
# obviously safer-sounding one, and it is not the default, deliberately.
#
# There is exactly one measurement of how often a delegate commits on its own:
# six out of six items of ``r_bf597934b31e``. That run predates the work/land
# split, predates the step prompt that asks the delegate not to, and happened
# on a path where the COMMIT step held every tool the delegate has, which was
# never anybody's intention. Nothing about that number describes the code that
# runs today. Defaulting to `refuse` would set the harness to park every item
# of every run at a rate that has never been measured under the mechanism now
# in place, and the first operator to meet it would meet it as a run that
# built nothing.
#
# `record` is not "ignore it". The detection still happens, the event still
# carries the true span of the item's history and names the commits nobody
# asked for, and an operator reading a finished run can count them. So one
# live run turns the rate into a measurement, and the default becomes a
# decision with evidence under it rather than a guess made from a
# pre-stage-1 number. Flipping it later is a one-word change here and a line
# in `docs/SCHEMA.md`.
#
# **Flipped to `refuse` on 2026-08-06, and the paragraphs above are kept as
# written because they are the argument the measurement answered.** Three runs
# since `--tools ""` reached the COMMIT invocation: `r_96187080b710` (7 items),
# `r_4ee74497d0f8` (8 items), `r_82a8ccd47e77` (17 items, a pygame RPG). Zero
# `commit.made` events carried a `span` key across all thirty landings, and
# every commit in all three run roots is authored by the harness. Against six
# of six before the restriction, that is the rate the loose default was waiting
# on. `refuse` is the stronger guarantee and, at an observed rate of zero, it
# costs nothing an operator will meet.
#
# What would send it back to `record`: a run that meets a foreign commit for a
# reason nobody has anticipated, most plausibly a route whose CLI has no
# equivalent of `--tools ""` (`codex-cli`'s restriction is a different flag and
# `openrouter` has no subprocess at all). A run that parks its whole checklist
# on this is the failure the loose default existed to prevent, and it is now
# one word away again.
#
# What the setting deliberately cannot do is admit an *ancestry break*. That
# is not a strictness dial: it is history being rewritten under a run, which
# can discard a commit an already-earned receipt cites, and no value of this
# column reaches it. See `loop._foreign_commit`.
DEFAULT_FOREIGN_COMMIT_POLICY = "refuse"

# What a run that never recorded an answer is read as, which is **not** the
# same question as what a new run defaults to, and stopped being the same
# answer when the default flipped on 2026-08-06.
#
# A database written before v25 has no column because that run had no
# detection: it could not have refused a foreign commit, because nothing was
# looking for one. Reading such a row back as `refuse` would make a resumed
# run stricter than the run it is resuming ever was, and would park items on a
# rule that did not exist when their siblings ticked. `record` is what those
# runs actually did, so it is what they are read as.
#
# The same value answers a run id that is not in the table at all, which is
# every unit test that drives an item without inserting a run row. That is the
# conservative reading rather than the honest one, and it is deliberate: it
# keeps a policy read from becoming a precondition of running an item, and it
# keeps the flip from silently re-scoring tests that were never about this.
LEGACY_FOREIGN_COMMIT_POLICY = "record"


def foreign_commit_policy(conn: sqlite3.Connection, run_id: str) -> str:
    """This run's recorded answer to a commit the harness did not make.

    Falls back to `LEGACY_FOREIGN_COMMIT_POLICY`, not to the default a fresh
    run takes, for a row that has no such column and for a run id that is not
    there at all. See that constant for why those two are no longer the same
    answer.
    """
    try:
        row = conn.execute(
            "SELECT on_foreign_commit FROM run WHERE id = ?", (run_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        return LEGACY_FOREIGN_COMMIT_POLICY
    if row is None or row[0] not in FOREIGN_COMMIT_POLICIES:
        return LEGACY_FOREIGN_COMMIT_POLICY
    return row[0]


# --- repair steps (SPEC.md §3, `plimsoll/repair.py`) --------------------------

# How many repair steps one attempt may take after a failed verify, for a run
# that names no figure. One, because the case it exists for is one: finished
# work, one failing check, a small fix. A second repair of the same attempt is
# a model that has already misjudged the failure once being asked again with
# less tree to trust, and the §3 retry (a reset and a fresh attempt, told what
# failed) is the better instrument for that. Raising it is `--max-repairs`.
DEFAULT_MAX_REPAIRS = 1

# What a run that never recorded an answer is read as, on
# `LEGACY_FOREIGN_COMMIT_POLICY`'s reasoning: a row from before schema v32
# belongs to a run that had no repair step, and resuming it must not change
# what a failed verify does to its items halfway through. The same value
# answers a run id that is not in the table at all, which is every unit test
# that drives an item without a run row, so adding the step re-scored none of
# them. An operator who wants repairs on a resumed run says so
# (`plimsoll resume --max-repairs`), and the row then records it.
LEGACY_MAX_REPAIRS = 0


def repair_limit(conn: sqlite3.Connection, run_id: str) -> int:
    """This run's recorded bound on repair steps per attempt (schema v32)."""
    try:
        row = conn.execute(
            "SELECT max_repairs FROM run WHERE id = ?", (run_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        return LEGACY_MAX_REPAIRS
    if row is None or row[0] is None:
        return LEGACY_MAX_REPAIRS
    return max(0, int(row[0]))


# --- the run ceiling (SPEC.md §5) --------------------------------------------
#
# A different mechanism from the item cap above, and conflating the two is what
# §5 opens by warning against: the item cap aborts that item, the run ceiling
# "alerts loudly in `progress` and the event stream; **the run continues**".
# Nothing below can stop anything — the arithmetic is here, the one write
# (`ceiling.alert`) is `lifecycle.check_run_ceiling`, per this module's
# pure-reader rule.

# SCHEMA.md §1's CHECK on `run.ceiling_unit` — the vocabulary, not a default.
CEILING_UNITS = ("usd", "hours", "iterations")

# A quotient a hair under a whole number is float division, not an operator who
# set the ceiling a cent high: 3 × 0.1 is 0.30000000000000004 and 0.3 / 0.1 is
# 2.9999999999999996, which would silently defer the third alert forever.
_MULTIPLE_EPSILON = 1e-9


class CeilingUnitMismatch(BoundsError):
    """The operator's ceiling unit is not what this backend charges in."""


def ceiling_units_for(backend: str | None) -> tuple[str, ...]:
    """The units that mean anything on this backend — SPEC.md §5's table.

    API/metered charges in dollars; a CLI on a subscription charges in neither,
    so §5 substitutes wall-clock hours and iterations. Read off ``is_metered``
    so there is one authority on the currency question and not two.
    """
    return ("usd",) if is_metered(backend) else ("hours", "iterations")


def check_ceiling_unit(unit: str, backend: str | None) -> None:
    """Raise unless ``unit`` is what ``backend`` actually charges in.

    Called at run creation, before anything is written. §5's reason for the
    refusal is its own: "a dollar ceiling that can never trip is a control that
    silently does not exist". Coercing the unit to the backend's would hand the
    operator a ceiling they did not ask for and did not see, so the harness
    says which unit it got and which one this backend charges in, and stops.
    """
    if unit not in CEILING_UNITS:
        raise CeilingUnitMismatch(
            f"unknown ceiling unit {unit!r}; SCHEMA.md §1 admits"
            f" {', '.join(CEILING_UNITS)}"
        )
    allowed = ceiling_units_for(backend)
    if unit not in allowed:
        raise CeilingUnitMismatch(
            f"ceiling unit {unit!r} does not match backend {backend!r}, which"
            f" charges in {' or '.join(repr(u) for u in allowed)} (SPEC.md §5):"
            " a ceiling in the wrong unit measures nothing"
        )


@dataclass(frozen=True)
class RunCeiling:
    """SPEC.md §5's run ceiling: a unit, a value, and no power to stop a run.

    Both fields come from the operator (this run's recorded assumption: no
    default, supplied together or not at all), so a ``RunCeiling`` only exists
    where somebody chose one. A run without one is ``None``, not a ceiling of
    infinity, because the two want different code at the call site: nothing to
    check versus something that can never trip.
    """

    unit: str
    value: float

    def multiple_reached(self, observed: float | None) -> int:
        """How many whole multiples of the ceiling ``observed`` has reached.

        ``0`` means below the first multiple, and ``None`` observed — a usd
        ceiling on a run whose attempts all recorded NULL cost — is also 0
        rather than an alert at zero: SCHEMA.md §1 makes ``cost_usd`` nullable
        and ``progress`` renders NULL as ``UNMETERED``, so a NULL is "not
        counted", never "spent nothing".
        """
        if observed is None or self.value <= 0:
            return 0
        return int(math.floor(observed / self.value + _MULTIPLE_EPSILON))


def run_ceiling(conn: sqlite3.Connection, run_id: str) -> RunCeiling | None:
    """The run's ceiling as the operator set it, or ``None`` if they set none."""
    row = conn.execute(
        "SELECT ceiling_unit, ceiling_value FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    if row is None or row[0] is None or row[1] is None:
        return None
    return RunCeiling(unit=row[0], value=float(row[1]))


def run_spend_usd(conn: sqlite3.Connection, run_id: str) -> float | None:
    """The run's metered spend, or ``None`` when nothing metered was recorded.

    ``None`` and ``0.0`` are different answers and the difference is the whole
    point: SUM over an all-NULL column is NULL, and a subscription run's
    attempts are exactly that. Returning zero there would make a $50 ceiling
    read as "spent nothing" on a run that has spent all day.

    Two sources, added together. Item attempts are `attempt.cost_usd`, summed
    in SQL as before. `plan.consider_growth`'s billed model calls (schema
    v23's `growth.turn` event) are not an attempt and never were, so they
    live in the event stream rather than a column; each is read back and
    summed here in Python, the same way `progress.growth_so_far` already
    reads `plan.frozen`'s growth block. `None` still means "nothing metered
    anywhere," not "no attempts": a subscription run with a growth round
    that itself reported no cost is still all-NULL, and a metered run with
    zero attempts but one costed growth round is not "nothing spent."
    """
    (attempt_total,) = conn.execute(
        "SELECT SUM(a.cost_usd) FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ? AND a.cost_usd IS NOT NULL",
        (run_id,),
    ).fetchone()
    growth_total = 0.0
    growth_metered = False
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'growth.turn'",
        (run_id,),
    ):
        cost = json.loads(data).get("cost_usd")
        if cost is not None:
            growth_metered = True
            growth_total += cost
    if attempt_total is None and not growth_metered:
        return None
    return (attempt_total or 0.0) + growth_total


def run_elapsed_hours(
    conn: sqlite3.Connection, run_id: str, *, now: int
) -> float | None:
    """Wall-clock hours since the run row was written, or ``None`` if unknown.

    ``now`` is the caller's live clock, never a run-long frozen timestamp:
    ``lifecycle.run_loop`` documents why (two runs recorded
    ``started_at == ended_at`` across 26 real minutes), and §5 makes wall-clock
    the ceiling's unit on a subscription backend, so a frozen clock here is the
    one control over an unbounded run measuring nothing.
    """
    row = conn.execute(
        "SELECT started_at FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return max(0.0, (now - row[0]) / 3600.0)


def ceiling_observed(
    conn: sqlite3.Connection, run_id: str, unit: str, *, now: int
) -> float | None:
    """What the run has spent so far, counted in the ceiling's own unit."""
    if unit == "usd":
        return run_spend_usd(conn, run_id)
    if unit == "hours":
        return run_elapsed_hours(conn, run_id, now=now)
    if unit == "iterations":
        return float(iterations_used(conn, run_id))
    raise CeilingUnitMismatch(
        f"unknown ceiling unit {unit!r}; SCHEMA.md §1 admits"
        f" {', '.join(CEILING_UNITS)}"
    )
