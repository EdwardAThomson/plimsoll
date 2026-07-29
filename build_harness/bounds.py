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
and the item cost cap (checked after every step, SPEC.md §5: an item cap
"aborts cheaply", never winding down through the remaining steps).
"""

from __future__ import annotations

import math
import sqlite3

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
