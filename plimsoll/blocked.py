"""``BLOCKED.md`` — what a run is owed when it runs out of runnable work.

SPEC.md §3's bounds table ends every retry ladder with "2 attempts, then
BLOCKED.md", and ``lifecycle.run_loop`` has always had the exit that means it:
nothing is ready, not everything is done, so blocked items hold the queue and
the driver returns. What it did not have was any way of *saying so*. The
return value went to the caller and nowhere else: no run row, no event, no
file. ``audit.run_audit`` appends to BLOCKED.md, but only at ``goal_verified``,
which is precisely the ending an exhausted run never reaches.

Run ``r_f6dca96683df`` died into that silence on 2026-08-01. One item's frozen
verify was unsatisfiable, every remaining item depended on it, and the loop
exhausted the queue thirty-five minutes in. The process exited, the run row
kept ``ended_at IS NULL``, and for nine and a half hours the only trace was a
``progress`` report that looked quiet rather than dead.

The rendering is the FINDINGS.md discipline (SCHEMA.md §2): stamped,
regenerated whole from the item table, and refusing to overwrite an unstamped
file, because a hand-written BLOCKED.md is an operator's note and not ours to
destroy. Timestamps are parameters, never clocked here.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from plimsoll.findings import fence_for
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

BLOCKED_FILENAME = "BLOCKED.md"


def stamp_time(now: float) -> str:
    """Epoch → the §2 stamp's ``%Y-%m-%dT%H:%M:%SZ``.

    Public because there are now two callers on two different endings — the
    run's queue exhaustion in `lifecycle`, and the per-item parks in `loop` —
    and a third private copy of the same three lines is how two writers of one
    document come to stamp it two ways. `now` stays a parameter all the way
    down: nothing here reads a clock.
    """
    from datetime import UTC, datetime

    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rows(conn: sqlite3.Connection, sql: str, params: tuple) -> list[sqlite3.Row]:
    """Row access by name, whatever the caller's connection was configured for.

    `lifecycle` and the e2e drivers do not all hand in a `Row` connection, and
    a renderer that reads `item['ordinal']` on a plain tuple fails at the one
    moment it exists for: the run has just died and this is the report.
    """
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    return cur.execute(sql, params).fetchall()


def blocked_items(conn: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
    """Every parked item, in checklist order, with what parked it."""
    return _rows(
        conn,
        "SELECT ordinal, id, statement, state, block_kind, block_reason,"
        " consecutive_failures FROM item"
        " WHERE run_id = ? AND state IN ('blocked', 'failed')"
        " ORDER BY ordinal",
        (run_id,),
    )


def waiting_on_blocked(conn: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
    """Items that will never run while the parked ones stay parked.

    This is the part an operator cannot see from the item states alone. One
    blocked item reads as one problem; the dependents are what turn it into a
    dead run, and naming them is the difference between "fix this when you get
    to it" and "nothing else can happen until you do".
    """
    return _rows(
        conn,
        "SELECT DISTINCT i.ordinal, i.id, i.statement FROM item i"
        " JOIN item_dep d ON d.item_id = i.id"
        " JOIN item b ON b.id = d.depends_on"
        " WHERE i.run_id = ? AND i.state NOT IN ('done', 'abandoned')"
        " AND b.state IN ('blocked', 'failed')"
        " ORDER BY i.ordinal",
        (run_id,),
    )


def _last_failing_output(conn: sqlite3.Connection, run_id: str) -> list[tuple]:
    """The most recent failing verify per parked item, with what it said.

    This is the whole point of storing the output at all. A parked item's
    `block_reason` names the command that failed; until schema v15 nothing
    anywhere recorded its output, so BLOCKED.md could say what was run and
    never what went wrong. Item i_d425db3b8fee of run r_b2c588921361 failed
    four times in one afternoon and left no error message behind.

    A failing receipt that the same attempt ran again is not "what the verify
    said" any more (2026-12-07). An attempt may now verify twice, with a
    repair step between (`plimsoll/repair.py`), and the second run of a
    command is that attempt's answer for it: if it passed, the item parked
    for some other reason and the first run's output would send an operator
    after a check that is fine; if it failed, the second run is the newer
    failure and is the row this picks. Receipts of other attempts are read as
    they always were.
    """
    rows = _rows(
        conn,
        "SELECT r.item_id, r.command, r.output_tail, r.output_truncated,"
        "       MAX(r.ran_at) AS ran"
        " FROM receipt r JOIN item i ON i.id = r.item_id"
        " WHERE i.run_id = ? AND i.state IN ('blocked', 'failed')"
        "   AND r.exit_code <> 0"
        "   AND NOT EXISTS (SELECT 1 FROM receipt n"
        "                   WHERE n.attempt_id = r.attempt_id"
        "                     AND n.verify_cmd_id = r.verify_cmd_id"
        "                     AND n.rowid > r.rowid)"
        " GROUP BY r.item_id",
        (run_id,),
    )
    return [
        (r["item_id"], r["command"], r["output_tail"] or "", bool(r["output_truncated"]))
        for r in rows
        if r["output_tail"]
    ]


def render_blocked_body(conn: sqlite3.Connection, run_id: str) -> str:
    parked = blocked_items(conn, run_id)
    waiting = waiting_on_blocked(conn, run_id)

    lines = ["# Blocked", ""]
    if not parked:
        # An empty ledger is a statement, the same way an empty findings
        # section is: it says the queue emptied for some other reason.
        lines += ["Nothing is parked.", ""]
    else:
        lines += ["## Parked", ""]
        for item in parked:
            lines.append(f"### #{item['ordinal']} {item['statement']}")
            lines.append("")
            lines.append(f"- item: {item['id']}")
            lines.append(f"- state: {item['state']}")
            if item["block_kind"]:
                lines.append(f"- block_kind: {item['block_kind']}")
            lines.append(f"- consecutive_failures: {item['consecutive_failures']}")
            reason = (item["block_reason"] or "").strip()
            if reason:
                # Block reasons carry the failing verify verbatim, newlines and
                # all. Contained for the same reason finding evidence is: a
                # heredoc body in a reason must not become document structure.
                fence = fence_for(reason)
                lines += [
                    "- reason:",
                    "",
                    f"  {fence}",
                    *_indent(reason),
                    f"  {fence}",
                    "",
                ]
            else:
                lines.append("")

    lines += ["## What the verify said", ""]
    said = _last_failing_output(conn, run_id)
    if said:
        for item_id, command, tail, truncated in said:
            lines.append(f"### {item_id}")
            lines.append("")
            lines.append(f"- command: `{command}`")
            if truncated:
                lines.append("- (output truncated; the tail is what follows)")
            fence = fence_for(tail)
            lines += ["", f"  {fence}", *_indent(tail), f"  {fence}", ""]
    else:
        lines += ["No failing verify recorded output.", ""]

    lines += ["## Waiting on a parked item", ""]
    if waiting:
        for item in waiting:
            lines.append(f"- #{item['ordinal']} {item['statement']} ({item['id']})")
        lines.append("")
    else:
        lines += ["Nothing.", ""]

    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def _indent(text: str) -> list[str]:
    return [f"  {line}" if line else "" for line in text.split("\n")]


def foreign_report(root: str | Path, run_id: str) -> str | None:
    """Why ``<root>/BLOCKED.md`` is not this run's report, or None if it is.

    The writer below has always refused to overwrite a file it did not stamp;
    what nothing did was stop a *reader* offering that file as this run's.
    Every tree plimsoll drives is a clone of a repository that may already
    carry a BLOCKED.md, and this repository carries one. Run r_6323a6e98c87
    exhausted its queue and `progress` sent the operator to the inherited
    file: last written 2026-07-29, about a different run, on a different day,
    wanting an API key that had nothing to do with anything r_6323a6e98c87
    was doing. Nothing marked it stale and nothing said whose it was.
    Run r_8d33e3b4185c hit the same thing with a file dated four minutes
    before it started.

    The stamp is the whole mechanism (SCHEMA.md §2) and it is already written
    on everything we generate, so the check is: parse it, and require the run
    id in it to be ours. Absent stamp means human-authored, which means not
    ours; a stamp naming another run means not ours either, and both are
    reported with what they actually are rather than as one flat refusal,
    because "someone hand-wrote this" and "the previous run left this here"
    are different things for the operator to do something about.

    The reason is returned as prose rather than a flag, and it names the path,
    the same way `RefusingHumanOverwrite` does: the operator is about to be
    told not to trust a file, and which file, and why, is the message.

    Fails to "not ours" on every unreadable case. A monitor that cannot tell
    must not vouch (SPEC.md §7).
    """
    path = Path(root) / BLOCKED_FILENAME
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return f"this run wrote no {BLOCKED_FILENAME}; there is none at {path}"
    except (OSError, UnicodeDecodeError) as exc:
        return f"{path} could not be read ({exc.__class__.__name__}), so it is not ours"
    stamp = parse_stamp(text)
    if stamp is None:
        return (
            f"{path} carries no provenance stamp, so it is human-authored"
            " (SCHEMA.md §2) and not this run's report"
        )
    stamped = stamp.get("run_id")
    if stamped != run_id:
        return (
            f"{path} was written by run {stamped} at {stamp.get('generated_at')},"
            " not by this run"
        )
    return None


def write_blocked(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    root: str | Path,
    generated_at: str,
) -> Path:
    """Regenerate ``<root>/BLOCKED.md`` whole, under the §2 stamp discipline."""
    path = Path(root) / BLOCKED_FILENAME
    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
        raise RefusingHumanOverwrite(
            f"{path} exists without a valid provenance stamp — human-authored,"
            " read-only"
        )
    stamp = render_stamp(run_id, generated_at, regenerable=True)
    path.write_text(stamp + "\n" + render_blocked_body(conn, run_id), encoding="utf-8")
    return path
