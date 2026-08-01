"""Assumptions: record + render ``ASSUMPTIONS.md`` (D8, SCHEMA.md §§1–2).

SCHEMA.md §2 says what this document is, in one sentence that covers both of
them: "``ASSUMPTIONS.md`` and ``FINDINGS.md`` — renderings of their tables,
regenerated whole. Never hand-edited by the loop — it inserts rows, the
harness renders." Only ``FINDINGS.md`` was that. The ``assumption`` table has
been in the DDL since v1 and no ``INSERT`` reached it from anywhere in the
tree; ``ASSUMPTIONS.md`` was rendered straight from the tuple INTERPRET
happened to be holding at the time. So the run's interpretive choices were
queryable by nothing, survived no resume, and never reached
``assumption.recorded``, a §3 event type registered and never emitted.

This module is ``findings.py`` for the other table, deliberately so: same
mechanical id, same validate-then-insert-then-emit-then-render order, same
§2 stamped-write discipline (``interpret.render_stamp`` plus the refuse-if-
human guard via ``survey.parse_stamp``), same field containment. The last of
those is not gold-plating. ``ambiguity``, ``choice`` and ``rejected`` are free
text a model wrote, and the tuple renderer interpolated them raw. That is the
exact shape of the bug that damaged the audit run ``r_5568723a3f33``, where a
``##`` heading inside a recorded value became a heading of the document
reporting it. ``findings.field_lines`` is the fix, and it is reused rather
than re-derived.

Two differences from findings, both forced by what an assumption is:

**The row order is insertion order, not id order.** Every assumption from one
INTERPRET carries the same ``recorded_at`` (they were decided in a single
turn), so ordering by ``(recorded_at, id)`` would sort a run's decisions by a
hash. ``rowid`` breaks the tie in the order the loop inserted them, which is
the order the model made them in.

**There is no ``supersedes``.** A finding can turn out to be wrong mid-run; an
assumption is a decision that was taken, and a run that reverses one has made
a second decision, not corrected the first. The column does not exist in §1
and this renderer invents nothing.

Timestamps are parameters, never clocked here (project convention).
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from plimsoll.events import append_event
from plimsoll.findings import field_lines
from plimsoll.interpret import REVERSAL_COSTS, RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

ASSUMPTIONS_FILENAME = "ASSUMPTIONS.md"


class AssumptionError(Exception):
    """Base for assumption failures: always typed, never a silent fallback."""


class UnknownReversalCost(AssumptionError):
    """``reversal_cost`` is not one of the SCHEMA.md §1 values."""


class EmptyAssumptionField(AssumptionError):
    """``ambiguity``/``choice``/``rejected`` must be non-empty strings."""


class MultilineAmbiguity(AssumptionError):
    """An ambiguity is rendered as a ``###`` heading, and a heading is one line."""


def assumption_id(run_id: str, seq: int) -> str:
    """Mechanical ``a_<12 hex>``: derived, deterministic, never model-chosen."""
    digest = hashlib.sha256(f"{run_id}:assumption:{seq}".encode()).hexdigest()
    return f"a_{digest[:12]}"


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EmptyAssumptionField(f"assumption {name} must be a non-empty string")
    return value.strip()


def record_assumption(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    ambiguity: str,
    choice: str,
    rejected: str,
    reversal_cost: str,
    root: str | Path,
    generated_at: str,
    recorded_at: int,
    item_id: str | None = None,
) -> str:
    """Insert one ``assumption`` row, emit ``assumption.recorded``, rewrite the file.

    Returns the mechanical assumption id. Validation happens before any side
    effect, so a refusal is a typed harness error rather than a sqlite
    constraint message; the event carries the SCHEMA.md §3 data shape
    ``{ambiguity, choice, reversal_cost}``; the rendering is regenerated whole
    afterwards.
    """
    ambiguity = _require_text(ambiguity, "ambiguity")
    if "\n" in ambiguity:
        # The ambiguity is the `###` heading of its block, and a heading is one
        # line: a second line would land at column 0 as document-level text.
        raise MultilineAmbiguity(
            "assumption ambiguity must be a single line (it is rendered as a"
            " heading); put the detail in choice"
        )
    choice = _require_text(choice, "choice")
    rejected = _require_text(rejected, "rejected")
    if reversal_cost not in REVERSAL_COSTS:
        raise UnknownReversalCost(
            f"reversal_cost must be one of {REVERSAL_COSTS}, got {reversal_cost!r}"
        )

    (seq,) = conn.execute(
        "SELECT COUNT(*) FROM assumption WHERE run_id = ?", (run_id,)
    ).fetchone()
    aid = assumption_id(run_id, seq)
    with conn:
        conn.execute(
            "INSERT INTO assumption (id, run_id, item_id, ambiguity, choice,"
            " rejected, reversal_cost, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (aid, run_id, item_id, ambiguity, choice, rejected, reversal_cost, recorded_at),
        )
    append_event(
        conn,
        path,
        run_id,
        "assumption.recorded",
        item_id=item_id,
        data={
            "ambiguity": ambiguity,
            "choice": choice,
            "reversal_cost": reversal_cost,
        },
    )
    write_assumptions(conn, run_id, root=root, generated_at=generated_at)
    return aid


def render_assumptions_body(conn: sqlite3.Connection, run_id: str) -> str:
    """The ASSUMPTIONS.md body: one ``###`` block per row, fields in table order.

    An empty table says so. A run that had nothing to decide is reporting
    that it had nothing to decide, which is a fact about the run and not an
    omission. It is the same rule the empty ``FINDINGS.md`` sections follow.
    """
    rows = conn.execute(
        # rowid, not id: one INTERPRET stamps every row with the same
        # recorded_at, so the tie-break decides the document's order and it
        # should be the order the decisions were made in, not hash order.
        "SELECT ambiguity, choice, rejected, reversal_cost FROM assumption"
        " WHERE run_id = ? ORDER BY recorded_at, rowid",
        (run_id,),
    ).fetchall()
    if not rows:
        return "# Assumptions\n\nNo ambiguities required a decision.\n"
    lines = ["# Assumptions", ""]
    for ambiguity, choice, rejected, reversal_cost in rows:
        lines += [f"### {ambiguity}", ""]
        lines += field_lines("choice", choice)
        lines += field_lines("rejected", rejected)
        lines += field_lines("reversal_cost", reversal_cost)
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def write_assumptions(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    root: str | Path,
    generated_at: str,
) -> Path:
    """Regenerate ``<root>/ASSUMPTIONS.md`` whole, under the §2 stamp discipline."""
    path = Path(root) / ASSUMPTIONS_FILENAME
    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
        raise RefusingHumanOverwrite(
            f"{path} exists without a valid provenance stamp — human-authored,"
            " read-only"
        )
    stamp = render_stamp(run_id, generated_at, regenerable=True)
    path.write_text(
        stamp + "\n" + render_assumptions_body(conn, run_id), encoding="utf-8"
    )
    return path
