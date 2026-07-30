"""``progress`` — the two SPEC.md §7 renderings (core-plan #15).

Closed runs render done/total, the current and next item, the per-iteration
cost series, cost per *shipped* item, the last commit and the last
verification. Open runs render none of that arithmetic: the frozen goal
verbatim, what is established (each with the verification that carries it),
what is ruled out (each with its obstruction), the frontier and why each item
bears on the goal, the window since anything was last established, cost since
the last established result — and distance to the goal reported as unknown,
never estimated. A fabricated percentage in the one place the operator looks
is worse than no number at all, so an open rendering never contains one.

Every monitor fails loudly (SPEC §7): a missing or empty state database is an
explicit error and a non-zero exit, never an empty-looking report.

That rule covered the database and not the loop. Every line here is read out
of SQLite, and SQLite records what the loop last *wrote* — so a run whose
process is gone rendered exactly as a working one, down to
``current: #0 … (running)``. A power cut proved it: the report went on
describing a run with no process behind it. "The loop wrote 'running' at some
point" and "the loop is running" are different claims, and only the second is
what an operator reads this for. So liveness is probed — pid and heartbeat,
not the database — and a state word that the process contradicts is marked
stale rather than printed as news.
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime

from build_harness import detached, safety
from build_harness.db import db_path, open_db
from build_harness.events import events_path

# Attempt costs are NULL on subscription backends (SCHEMA.md §1); a NULL cost
# renders as this marker, never as $0 — zero is a claim, absence is not.
UNMETERED = "unmetered"

_TERMINAL_STATES = ("done", "failed", "abandoned")

# States whose word implies something is happening *now*. When the loop is
# gone these are records of the past, and saying so is the whole point.
_LIVE_STATES = ("running", "verifying")

# How old the last `loop.heartbeat` may be before a live pid reads as hung.
# The loop beats at startup and every control poll, so a gap this size is not
# a quiet moment. Matches lifecycle.CLAIM_TTL_S, the window after which the
# loop's own startup reclaims a claim it assumes was abandoned.
HEARTBEAT_TTL_S = 300


def _rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    return cur.execute(sql, params).fetchall()


def _fmt_ts(epoch: int | float) -> str:
    return datetime.fromtimestamp(int(epoch), tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fmt_duration(seconds: int | float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60}m"


def _fmt_cost(value: float) -> str:
    return f"${value:.4f}"


def _sum_costs(rows: list[sqlite3.Row]) -> tuple[float, int]:
    """Sum metered attempt costs; return (total, unmetered_count)."""
    total = 0.0
    unmetered = 0
    for row in rows:
        if row["cost_usd"] is None:
            unmetered += 1
        else:
            total += row["cost_usd"]
    return total, unmetered


def _cost_line(rows: list[sqlite3.Row]) -> str:
    total, unmetered = _sum_costs(rows)
    if not rows:
        return "none yet"
    if unmetered == len(rows):
        return f"metered cost unavailable ({unmetered} {UNMETERED} attempts)"
    line = _fmt_cost(total)
    if unmetered:
        line += f" (+{unmetered} {UNMETERED} attempts)"
    return line


def _latest_run(conn: sqlite3.Connection) -> sqlite3.Row:
    runs = _rows(conn, "SELECT * FROM run ORDER BY started_at DESC, id DESC LIMIT 1")
    if not runs:
        raise LookupError("state.db contains no run")
    return runs[0]


def loop_liveness(run: sqlite3.Row, root: str, now: float) -> tuple[bool, str]:
    """``(alive, description)`` for the loop behind this run.

    Probed, never read off the run row: the row says what the loop last
    wrote, which is exactly what a dead loop leaves behind. ``alive`` is the
    pid answer alone — a hung loop is still a process, and the caller uses
    the flag to decide whether an item's ``running`` is news or residue.
    """
    pid = detached.recorded_pid(root)
    ended = run["ended_at"] is not None
    if pid is None:
        if ended:
            return False, "not running (run ended)"
        # No pid file: an in-process run, or a detached one that never got
        # far enough to record. Either way we do not know, and guessing
        # "running" here is the failure this function exists to prevent.
        return False, "unknown — no pid recorded in .harness/run.pid"
    if not detached.pid_alive(pid):
        if ended:
            return False, f"not running (run ended; pid {pid} gone)"
        return False, (
            f"DEAD — pid {pid} is gone and the run recorded no ending."
            " Whatever it was doing stopped without saying so"
        )
    if ended:
        return True, f"pid {pid} is still alive though the run recorded an ending"
    beat = detached.last_heartbeat(events_path(root), run["id"])
    if beat is None:
        return True, f"running (pid {pid}, no heartbeat yet)"
    age = now - datetime.fromisoformat(beat[0]).timestamp()
    if age > HEARTBEAT_TTL_S:
        return True, (
            f"HUNG — pid {pid} is alive but its last heartbeat was"
            f" {_fmt_duration(age)} ago"
        )
    return True, f"running (pid {pid}, last heartbeat {_fmt_duration(age)} ago)"


def _header(run: sqlite3.Row, root: str | None, now: float) -> list[str]:
    lines = [f"run {run['id']} ({run['mode']})", f"goal: {run['goal']}"]
    lines.append(f"started: {_fmt_ts(run['started_at'])}")
    if run["ended_at"] is not None:
        lines.append(f"ended: {_fmt_ts(run['ended_at'])} ({run['end_reason']})")
    if root is not None:
        # Omitted rather than guessed when there is no root to probe, the same
        # way the last-commit line is omitted without a repo.
        lines.append(f"loop: {loop_liveness(run, root, now)[1]}")
    return lines


def _last_commit_lines(git_root: str | None) -> list[str]:
    """The last-commit line, omitted (not faked) when there is no repo/commit."""
    if git_root is None:
        return []
    try:
        proc = subprocess.run(
            ["git", "log", "-1", "--format=%h %s"],
            cwd=git_root,
            capture_output=True,
            text=True,
            timeout=10,
            env=safety.agent_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    return [f"last commit: {proc.stdout.strip()}"]


def _last_verification_line(conn: sqlite3.Connection, run_id: str) -> str:
    rows = _rows(
        conn,
        "SELECT r.command, r.exit_code, r.ran_at FROM receipt r"
        " JOIN item i ON i.id = r.item_id WHERE i.run_id = ?"
        " ORDER BY r.ran_at DESC, r.id DESC LIMIT 1",
        (run_id,),
    )
    if not rows:
        return "last verification: none yet"
    r = rows[0]
    return (
        f"last verification: exit {r['exit_code']} — `{r['command']}`"
        f" at {_fmt_ts(r['ran_at'])}"
    )


def _stale_suffix(state: str, alive: bool | None) -> str:
    """Mark a live-sounding state that no live process stands behind."""
    if alive is False and state in _LIVE_STATES:
        return f" ({state} — stale: no loop is running)"
    return f" ({state})"


def _render_closed(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    now: float,
    git_root: str | None,
    alive: bool | None = None,
) -> str:
    run_id = run["id"]
    lines = _header(run, git_root, now)
    lines.append("")

    items = _rows(
        conn,
        "SELECT ordinal, statement, state FROM item WHERE run_id = ? ORDER BY ordinal",
        (run_id,),
    )
    done = sum(1 for i in items if i["state"] == "done")
    lines.append(f"items done/total: {done}/{len(items)}")
    current = [i for i in items if i["state"] in _LIVE_STATES]
    if current:
        c = current[0]
        lines.append(
            f"current: #{c['ordinal']} {c['statement']}"
            f"{_stale_suffix(c['state'], alive)}"
        )
    else:
        lines.append("current: none")
    nxt = [i for i in items if i["state"] == "ready"] or [
        i for i in items if i["state"] == "pending"
    ]
    if nxt:
        lines.append(f"next: #{nxt[0]['ordinal']} {nxt[0]['statement']}")
    else:
        lines.append("next: none")
    lines.append("")

    attempts = _rows(
        conn,
        "SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ? ORDER BY a.started_at, a.seq",
        (run_id,),
    )
    series = ", ".join(
        UNMETERED if a["cost_usd"] is None else _fmt_cost(a["cost_usd"])
        for a in attempts
    )
    lines.append(f"iteration costs: {series or 'none yet'}")

    shipped_attempts = _rows(
        conn,
        "SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ? AND i.state = 'done'",
        (run_id,),
    )
    if not done:
        lines.append("cost per shipped item: none shipped yet")
    elif not shipped_attempts:
        # Shipped items with no attempt rows (operator-built, adopted runs):
        # absent data is not $0.
        lines.append("cost per shipped item: metered cost unavailable (no attempts)")
    else:
        total, unmetered = _sum_costs(shipped_attempts)
        if unmetered:
            lines.append(
                "cost per shipped item: metered cost unavailable"
                f" ({unmetered} {UNMETERED} attempts)"
            )
        else:
            lines.append(f"cost per shipped item: {_fmt_cost(total / done)}")
    lines.append("")

    lines.extend(_last_commit_lines(git_root))
    lines.append(_last_verification_line(conn, run_id))
    return "\n".join(lines) + "\n"


def _render_open(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    now: float,
    root: str | None = None,
    alive: bool | None = None,
) -> str:
    # No done/total, no percentage, no estimate anywhere in this rendering:
    # the denominator is invented by the thing being measured (SPEC §7).
    run_id = run["id"]
    lines = _header(run, root, now)
    lines.append("")

    established = _rows(
        conn,
        "SELECT claim, evidence, obtained_by FROM finding"
        " WHERE run_id = ? AND status = 'established' ORDER BY recorded_at, id",
        (run_id,),
    )
    if established:
        lines.append("established:")
        for f in established:
            lines.append(f"  - {f['claim']}")
            lines.append(f"    obtained by: {f['obtained_by']}")
            lines.append(f"    evidence: {f['evidence']}")
    else:
        lines.append("established: nothing yet")

    ruled_out = _rows(
        conn,
        "SELECT claim, obstruction FROM finding"
        " WHERE run_id = ? AND status = 'ruled_out' ORDER BY recorded_at, id",
        (run_id,),
    )
    if ruled_out:
        lines.append("ruled out:")
        for f in ruled_out:
            lines.append(f"  - {f['claim']}")
            lines.append(f"    obstruction: {f['obstruction']}")
    else:
        lines.append("ruled out: nothing yet")
    lines.append("")

    placeholders = ", ".join("?" * len(_TERMINAL_STATES))
    frontier = _rows(
        conn,
        "SELECT ordinal, statement, state, bears_on FROM item"
        f" WHERE run_id = ? AND state NOT IN ({placeholders}) ORDER BY ordinal",
        (run_id, *_TERMINAL_STATES),
    )
    if frontier:
        lines.append("frontier:")
        for i in frontier:
            lines.append(
                f"  - #{i['ordinal']} {i['statement']}"
                f"{_stale_suffix(i['state'], alive)}"
            )
            if i["bears_on"]:
                lines.append(f"    bears on goal: {i['bears_on']}")
    else:
        lines.append("frontier: empty")
    lines.append("")

    last = _rows(
        conn,
        "SELECT MAX(recorded_at) AS ts FROM finding"
        " WHERE run_id = ? AND status = 'established'",
        (run_id,),
    )
    last_ts = last[0]["ts"] if last else None
    if last_ts is None:
        lines.append("since last established: never — nothing established yet")
    else:
        lines.append(f"since last established: {_fmt_duration(now - last_ts)}")

    attempts = _rows(
        conn,
        "SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ?",
        (run_id,),
    )
    lines.append(f"cost: {_cost_line(attempts)}")
    if last_ts is not None:
        since = _rows(
            conn,
            "SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id"
            " WHERE i.run_id = ? AND a.started_at > ?",
            (run_id, last_ts),
        )
        lines.append(f"cost since last established: {_cost_line(since)}")

    lines.append("distance to goal: unknown")
    return "\n".join(lines) + "\n"


def render_progress(
    conn: sqlite3.Connection,
    *,
    now: float | None = None,
    git_root: str | None = None,
) -> str:
    """Render the latest run's progress report, dispatching on ``run.mode``.

    ``now`` is injectable for window arithmetic in tests; ``git_root=None``
    omits the last-commit *and* the liveness line rather than probing a repo
    or a pid file that may not exist. It is the run root either way — the
    same directory holds ``.git`` and ``.harness``.
    """
    if now is None:
        now = time.time()
    run = _latest_run(conn)
    alive = None if git_root is None else loop_liveness(run, git_root, now)[0]
    if run["mode"] == "open":
        return _render_open(conn, run, now, git_root, alive)
    return _render_closed(conn, run, now, git_root, alive)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python -m build_harness.progress <root>", file=sys.stderr)
        return 1
    root = argv[0]
    path = db_path(root)
    # Fail loudly (SPEC §7): a monitor that cannot reach the state it watches
    # is a failed monitor, not a quiet one.
    if not path.exists():
        print(f"progress: FAIL — no state database at {path}", file=sys.stderr)
        return 1
    conn = open_db(root)
    try:
        report = render_progress(conn, git_root=root)
    except LookupError as exc:
        print(f"progress: FAIL — {exc} ({path})", file=sys.stderr)
        return 1
    finally:
        conn.close()
    print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
