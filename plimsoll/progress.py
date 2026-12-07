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

The probe then had two answers where the world has three. "No pid recorded"
was returned as *not alive*, and `_alarms` renders not-alive as "NO LOOP —
the run never recorded an ending and no process is behind it". That is what
every run printed for the whole of its foreground preamble, because
`cli.cmd_run` runs SURVEY, INTERPRET, PLAN, the freeze and the first commit
before it forks anything, and until 2026-08-02 nothing recorded a pid until
the fork. Run r_bf597934b31e spent eight minutes alive, mid-INTERPRET, under
a banner saying it had been interrupted. So the preamble records its own pid
(`detached.record_pid`), unknown is its own answer here, and a run with no
loop yet is rendered as what it is: `loop_started` and `_preamble_lines`.

The header names the harness for a related reason (``harness_line``). Every
tree this project drives is a clone of it, so "which plimsoll is executing"
is a real question with an expensive wrong answer, and until 2026-08-02 no
rendering anywhere answered it.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import textwrap
import time
from datetime import UTC, datetime
from pathlib import Path

from plimsoll import blocked, detached, notes, safety, tiering
from plimsoll.db import db_path, open_db
from plimsoll.events import events_path
from plimsoll.executor import DELEGATE_STEP_TIMEOUT_S

# Attempt costs are NULL on subscription backends (SCHEMA.md §1); a NULL cost
# renders as this marker, never as $0 — zero is a claim, absence is not.
UNMETERED = "unmetered"

_TERMINAL_STATES = ("done", "failed", "abandoned")

# States whose word implies something is happening *now*. When the loop is
# gone these are records of the past, and saying so is the whole point.
_LIVE_STATES = ("running", "verifying")

# How old the last `loop.heartbeat` may be before a live pid reads as hung.
#
# The old constant was 300s, justified as "the loop beats at startup and every
# control poll, so a gap this size is not a quiet moment". The premise was
# wrong. The polls are at the item boundary (`lifecycle.poll_control`) and
# between the steps of an item (`loop.run_item`'s `control` hook), never
# *inside* a step. So the budget is not a latency expectation, it is the
# longest a healthy step, plus the tail that follows the last poll, can take
# without beating. Measured against a real step it was far too small: a live
# delegate run (pid 49603) reported HUNG on a 5m-old heartbeat while it was
# working normally, on the same path where one item spent $5.63.
#
# It is per executor, because the cadence genuinely differs and SCHEMA.md §1
# says so outright: "a run's numbers are not comparable across executors".
#
# `loop`: a step is bounded turns over the API, and the unbeaten tail after
# the last poll is the verify (`verify_cmd.timeout_s` defaults to 600s per
# command, SCHEMA.md §1), then the gate, the commit and the periodic doc
# audit. 900s is that single-command budget plus a tail's worth of slack.
#
# `delegate`: one step is a whole `claude -p` session that plans, edits and
# runs tools before answering, and `executor.DELEGATE_STEP_TIMEOUT_S` is the
# harness's own "something is wedged" line for it. Crying hung before the
# executor's own timeout could even fire is crying wolf, so the delegate
# budget is that wedge line plus the same harness-side tail. Imported rather
# than copied: two numbers that must stay in step drift the moment one of them
# is edited alone.
#
# (2026-12-06: whether a step is wedged is now read off its stream,
# `plimsoll/supervise.py`, and the constant is the wall-clock backstop behind
# that. It is still the longest a live step can run without the loop beating,
# so it is still the right number to derive this from.)
#
# Not disabled and not unbounded: a beat older than this is a loop that is
# past even its own step timeout, which nothing else reports, and SPEC.md §7's
# rule is that a monitor fails loudly. A check that never fires is as broken
# as one that always does.
HEARTBEAT_TTL_S = 900
DELEGATE_HEARTBEAT_TTL_S = int(DELEGATE_STEP_TIMEOUT_S) + HEARTBEAT_TTL_S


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


def _transport_retry_summary(conn: sqlite3.Connection, run_id: str) -> str | None:
    """The rate-limit backoffs a run survived, counted apart from its attempts.

    SPEC §4 asks for these to be counted separately *and* surfaced separately,
    because a run that is slow from throttling and a run that is stuck look
    identical on every other line of this report. So the number gets a line of
    its own rather than a column in the cost series: folded in there it would
    read as part of what the run spent, which is the one thing it is not.

    Returns ``None`` when nothing was retried, and the callers print nothing.
    A zero on every healthy run is wallpaper within a day, and an operator who
    has learned to skip the line will skip it on the run that needed it.

    The wording never says "failure": a transport retry is explicitly not an
    item attempt (§4 exists so a rate limit cannot burn one), and a reader who
    took this for a failure count would be reading the opposite of the fact.
    """
    row = conn.execute(
        "SELECT COALESCE(SUM(a.transport_retries), 0), COUNT(*)"
        " FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ? AND a.transport_retries > 0",
        (run_id,),
    ).fetchone()
    retries, attempts = (row[0], row[1]) if row is not None else (0, 0)
    if not retries:
        return None
    # "across N attempts", never "N/M": the open rendering must not grow
    # anything that reads as a fraction of a total (SPEC §7).
    plural = "" if attempts == 1 else "s"
    return (
        f"{retries} across {attempts} attempt{plural}"
        " (backoffs survived, never item attempts)"
    )


def _latest_run(conn: sqlite3.Connection) -> sqlite3.Row:
    runs = _rows(conn, "SELECT * FROM run ORDER BY started_at DESC, id DESC LIMIT 1")
    if not runs:
        raise LookupError("state.db contains no run")
    return runs[0]


def run_executor(run: sqlite3.Row) -> str:
    """Which side owned the tool loop: ``'loop'`` or ``'delegate'``.

    Read defensively. A row assembled by a caller, or one from a database
    predating the ``executor`` column (db.py adds it by migration), has no
    such key, and the monitor's job is not to crash on it. Unknown takes the
    tighter budget below: a spurious HUNG is loud and an operator can check
    it in a second, whereas a hang that never reports is exactly the quiet
    failure SPEC.md §7 forbids.
    """
    try:
        value = run["executor"]
    except (IndexError, KeyError):
        return "loop"
    return value or "loop"


def route_line(run: sqlite3.Row) -> str:
    """Which route carried the bytes, on what model, under which tier policy.

    Two runs of the same prompt are only comparable if a reader can see what
    each one paid for, and there are now four routes and a per-step model
    policy. The run row records all of it and, until this line existed, nothing
    put any of it in front of the operator: the "unreachable machinery" failure
    LATER.md records, arriving at a new column. `step.model` carries what each
    step *actually* ran on; this is the intent, which is what a reader wants
    before the run has produced any steps at all.

    Read defensively for the same reason `run_executor` is: a row from a
    database predating a column, or one a caller assembled, must not crash the
    monitor.
    """

    def field(name: str, default: str = "") -> str:
        try:
            return run[name] or default
        except (IndexError, KeyError):
            return default

    parts = [
        f"  route: {field('backend', 'unknown')}",
        f"executor {run_executor(run)}",
        f"model {field('model', 'unknown')}",
    ]
    tiers = tiering.ModelPlan.from_json(field("model", ""), field("model_tiers") or None)
    overrides = tiers.as_mapping()
    if overrides:
        listed = ", ".join(f"{step} on {model}" for step, model in sorted(overrides.items()))
        parts.append(f"tiered: {listed}")
    return ", ".join(parts)


def heartbeat_ttl(run: sqlite3.Row) -> int:
    """How stale this run's last beat may be before it means hung, not quiet."""
    if run_executor(run) == "delegate":
        return DELEGATE_HEARTBEAT_TTL_S
    return HEARTBEAT_TTL_S


def loop_started(conn: sqlite3.Connection, run_id: str) -> bool:
    """Has this run's loop begun, or is the run still in its preamble?

    ``run.started`` is emitted once, by ``lifecycle.run_loop`` itself, at the
    top of the loop. Everything before it — SURVEY, INTERPRET, PLAN, the
    freeze, the preamble commit — runs in `cli.cmd_run`'s foreground, and on
    a delegate run that is minutes of real work. Read off the stream by type
    rather than inferred from item states, because item rows exist from the
    freeze onward and say nothing about whether anything is driving them.
    """
    (count,) = conn.execute(
        "SELECT COUNT(*) FROM event WHERE run_id = ? AND type = 'run.started'",
        (run_id,),
    ).fetchone()
    return bool(count)


def _preamble_lines(conn: sqlite3.Connection, run: sqlite3.Row) -> list[str]:
    """How far the foreground preamble has got, for a run with no loop yet.

    The whole of Defect 1's positive half. `progress` was not merely wrong
    about a preamble run, it had nothing to say about one: the report is built
    out of items, attempts and receipts, and during the preamble there are
    none of any. So it printed a run with no work and no loop, and the only
    line that spoke to that said the run had been interrupted.

    Every stage here is a fact already in the state, and each is named with
    the thing that carries it. `run.goal` is empty until INTERPRET's result is
    written back (`cli.cmd_run`), and ``plan.frozen`` is PLAN's own event, so
    neither is a guess about a phase in flight: a stage reads as reached or as
    not yet, never as an estimate of how far through it is. What the section
    does not claim is *why* a stage has not been reached — a preamble that is
    working and one that died in INTERPRET look identical from here, and the
    liveness line above is what separates them.
    """
    lines = [
        "PREAMBLE  (the loop has not started; these run in the foreground)",
        "  survey, and the run row: recorded",
    ]
    if run["goal"]:
        mode = run["mode"] or "unknown"
        lines.append(f"  interpret: goal recorded, {mode} run")
    else:
        lines.append("  interpret: no goal recorded yet")
    frozen = conn.execute(
        "SELECT COUNT(*) FROM event WHERE run_id = ? AND type = 'plan.frozen'",
        (run["id"],),
    ).fetchone()[0]
    if frozen:
        (items,) = conn.execute(
            "SELECT COUNT(*) FROM item WHERE run_id = ?", (run["id"],)
        ).fetchone()
        lines.append(f"  plan: {items} item(s), frozen")
    else:
        lines.append("  plan: no checklist frozen yet")
    return [*lines, ""]


def loop_liveness(
    run: sqlite3.Row,
    root: str,
    now: float,
    *,
    started: bool = True,
    conn: sqlite3.Connection | None = None,
) -> tuple[bool | None, str]:
    """``(alive, description)`` for the loop behind this run.

    Probed, never read off the run row: the row says what the loop last
    wrote, which is exactly what a dead loop leaves behind. ``alive`` is the
    pid answer alone — a hung loop is still a process, and the caller uses
    the flag to decide whether an item's ``running`` is news or residue.

    Three answers, not two. ``True`` is a live process, ``False`` is a
    recorded pid that is gone, and ``None`` is *unknown*: no pid was recorded,
    so there is nothing to probe. Collapsing unknown into ``False`` is what
    made the report say "no process is behind it" at eight minutes of a live
    run's most expensive stretch. Absence of evidence is the one thing this
    monitor is not allowed to render as evidence of absence (SPEC.md §7).

    ``started`` is `loop_started`'s answer, and it only changes the wording:
    before the loop exists, "running" and "not running" are both the wrong
    question, and the operator needs to be told which question they are in.

    **A halt is not a death**, and ``conn`` is what lets the two be told
    apart. An exhausted run deliberately does not call `lifecycle.end_run`: it
    writes ``run.exhausted``, leaves the run open so an operator can unblock an
    item and resume into it, and lets the loop process exit. Every condition of
    the DEAD branch below is then satisfied (a pid was recorded, it is gone,
    ``ended_at`` is NULL), so a clean stop was reported as *"stopped without
    saying so"* while `_alarms`, a few lines of the same report above it, was
    reading the very event that said so. The two verdicts are not shades of one
    another: a halted run is resumed, a crashed one is investigated, and the
    line is the operator's first instruction about which.

    The predicate is `_exhaustion_is_current`, which is the banner's, so this
    line and the banner cannot disagree. It answers "is the halt still the last
    thing that happened", so a run unblocked and resumed and *then* killed reads
    DEAD again, which is what it is. The boundary it leaves: between the unblock
    and the resume the halt is no longer current, and the line falls back to
    DEAD for a run that did say how it stopped. That window is one an operator
    is already inside and acting on, and buying it would cost the agreement with
    the banner, which is what made the report contradict itself in the first
    place.

    ``conn=None`` is *not asked* rather than *answered no*: without a database
    there is no event stream to read, and the unqualified reading stands. Every
    caller in this module passes one.
    """
    pid = detached.recorded_pid(root)
    ended = run["ended_at"] is not None
    if pid is None:
        if ended:
            return False, "not running (run ended)"
        # No pid file: an in-process run, one older than `record_pid`, or one
        # whose file was removed. Unknown, and guessing either way here is the
        # failure this function exists to prevent.
        line = "unknown — no pid recorded in .plimsoll/run.pid"
        if not started:
            line += (
                "; this run's loop has never started, so it is either still in"
                " the foreground preamble below or stopped during it"
            )
        return None, line
    if not detached.pid_alive(pid):
        if ended:
            return False, f"not running (run ended; pid {pid} gone)"
        if conn is not None and _exhaustion_is_current(conn, run["id"]):
            return False, (
                f"HALTED, not dead: pid {pid} exited after the run recorded"
                " run.exhausted, which leaves the run open on purpose. Unblock"
                " what it is waiting on (the banner above says what), then"
                f" resume with: plimsoll resume {root}"
            )
        return False, (
            f"DEAD — pid {pid} is gone and the run recorded no ending."
            " Whatever it was doing stopped without saying so"
        )
    if ended:
        return True, f"pid {pid} is still alive though the run recorded an ending"
    beat = detached.last_heartbeat(events_path(root), run["id"])
    if not started and beat is None:
        # A live process and no sign a loop has ever run: the foreground
        # preamble. Not "running" (nothing is being worked) and emphatically
        # not dead. The heartbeat budget below does not apply, because the
        # thing that beats has not been forked yet, and judging this window by
        # it would replace one false verdict with another.
        #
        # Both conditions, and the beat is the stronger of the two. A beat is
        # the loop's own signature: whatever the event table says, a run that
        # has beaten has a loop, and short-circuiting on the missing
        # `run.started` alone would send a live, hung run through this branch
        # and silence the one check written for it.
        return True, (
            f"pid {pid} is alive, in the run's foreground preamble: survey,"
            " interpret, plan, the freeze and the first commit all run before"
            " the loop starts"
        )
    if beat is None:
        return True, f"running (pid {pid}, no heartbeat yet)"
    age = now - datetime.fromisoformat(beat[0]).timestamp()
    ttl = heartbeat_ttl(run)
    if age > ttl:
        # The budget and the executor are named, not just the age: the number
        # only means "hung" relative to the cadence that executor beats at,
        # and an operator reading this is the one who has to judge it.
        return True, (
            f"HUNG — pid {pid} is alive but its last heartbeat was"
            f" {_fmt_duration(age)} ago, past the {_fmt_duration(ttl)}"
            f" budget for the {run_executor(run)} executor"
        )
    return True, f"running (pid {pid}, last heartbeat {_fmt_duration(age)} ago)"


def _alarms(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    alive: bool | None,
    root: str | None = None,
) -> list[str]:
    """The conditions that mean "stop reading and do something", first.

    Everything else in this report is a description. Exhaustion and a stall
    are states where the run needs the operator and cannot get them, and both
    were previously legible only by inference: a stall showed up as a long
    "since last established" window the reader had to judge for themselves,
    and an exhausted queue showed up as nothing whatsoever. A contradiction
    (below) is weaker than either: evidence the plan may rest on a stale
    fact, not necessarily an emergency, and unlike the other two it has no
    "current" state to fall out of, so it renders even once a run has ended
    (a finished run's plan having been built on a fact that later changed is
    still true after the run stops).

    Ordered by what has to be acted on: exhaustion is terminal without
    intervention, a stall may still resolve itself, a contradiction is
    evidence rather than either. A run with none of these prints nothing
    here, which is the point: an alarm that shows on healthy runs is
    wallpaper within a day.
    """
    action_lines: list[str] = []
    if run["ended_at"] is None:
        # The three checks below describe a run that is supposed to still be
        # going; a finished run's history is not an emergency.
        exhausted = conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'run.exhausted'"
            " ORDER BY seq DESC LIMIT 1",
            (run["id"],),
        ).fetchone()
        if exhausted is not None and _exhaustion_is_current(conn, run["id"]):
            data = json.loads(exhausted[0])
            names = ", ".join(data.get("blocked") or []) or "none recorded"
            action_lines.append(
                f"EXHAUSTED — the queue has nothing runnable: {data.get('items_done')}"
                f" of {data.get('items_total')} done, blocked on {names},"
                f" {data.get('waiting_on_blocked')} item(s) waiting on those."
            )
            action_lines += _what_is_owed(conn, run, root)

        stalled = conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'stall.detected'"
            " ORDER BY seq DESC LIMIT 1",
            (run["id"],),
        ).fetchone()
        if stalled is not None and _stall_is_current(conn, run["id"]):
            data = json.loads(stalled[0])
            action_lines.append(
                f"STALLED — {data.get('items_since_result')} attempt(s) since"
                f" anything was established (window {data.get('window')})."
            )
            tried = data.get("tried") or []
            if tried:
                action_lines.append(f"  Tried: {'; '.join(tried)}")

        if not action_lines and alive is False:
            # Weaker than the two above and deliberately last: the loop being
            # gone is only an alarm when the run did not end. It can be
            # legitimate (an operator pause), so it says what is known, not
            # what it means.
            action_lines.append(
                "NO LOOP — the run never recorded an ending and no process is"
                " behind it. It was interrupted rather than finished."
            )

    lines = action_lines + _contradiction_lines(conn, run["id"])
    return [*lines, ""] if lines else []


def _contradiction_lines(conn: sqlite3.Connection, run_id: str) -> list[str]:
    """Every ``memory.contradicted`` event, so it stops rendering nowhere.

    SCHEMA.md §3 rule 1: an alerting condition invisible in a rendering
    cannot be acted on, and this is the condition the memory store (schema
    v22, ``plimsoll/memory.py``) exists to make legible: the moment a probed
    fact stopped meaning what a plan was built on believing it meant.

    One line per event, oldest first, not only the newest: unlike a stall or
    an exhausted queue there is no single "current" contradiction to collapse
    to, since each names a different probe and none supersedes another. Also
    unlike those two, nothing here is gated on ``run["ended_at"]`` (see
    ``_alarms``'s docstring for why).
    """
    rows = conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'memory.contradicted'"
        " ORDER BY seq",
        (run_id,),
    ).fetchall()
    if not rows:
        return []
    lines = [f"CONTRADICTED — {len(rows)} probe(s) changed value mid-run:"]
    for (data,) in rows:
        d = json.loads(data)
        was = "absent" if d.get("was") is None else d["was"]
        now = "absent" if d.get("now") is None else d["now"]
        lines.append(f"  {d.get('probe')}: {was} → {now}")
    return lines


def _what_is_owed(
    conn: sqlite3.Connection, run: sqlite3.Row, root: str | None
) -> list[str]:
    """Where to read what the run is owed, or why the file at the root is not it.

    This line used to be one sentence: "Nothing further happens unaided. See
    BLOCKED.md." It named a path and vouched for nothing. Run r_6323a6e98c87
    exhausted its queue and was sent to the BLOCKED.md its clone inherited
    from this repository, written 2026-07-29, about a different run wanting an
    API key. The banner is the loudest thing this report prints, and it was
    pointing at someone else's problem.

    So the file is vouched for or it is not offered. `blocked.foreign_report`
    reads the §2 stamp, and when the answer is "not ours" the report says
    which file, why, and then the thing that was always available without any
    file at all: the parked items and their reasons, out of the database that
    is authoritative over BLOCKED.md anyway (SCHEMA.md §2: SQLite is
    authoritative and the file is a rendering).

    With no root there is nothing to probe, so nothing is vouched for. The
    same choice `_header` makes about the last-commit and liveness lines:
    omitted rather than guessed.
    """
    lines = ["  Nothing further happens unaided."]
    if root is None:
        why = (
            f"{blocked.BLOCKED_FILENAME} was not checked: no run root was given,"
            " so nothing here can say whether the file at one is this run's"
        )
    else:
        why = blocked.foreign_report(root, run["id"])
    if why is None:
        lines[0] += f" See {blocked.BLOCKED_FILENAME}."
        return lines
    lines += _wrap(f"{why}. What this run itself is owed:", "  ")
    parked = blocked.blocked_items(conn, run["id"])
    if not parked:
        # Not an omission: an exhausted queue with nothing parked is a real
        # and confusing state, and saying so beats printing an empty list.
        return [*lines, "    nothing is parked, the queue emptied some other way"]
    for item in parked:
        reason = _clip(item["block_reason"] or "no reason recorded", CLAIM_PREVIEW_CHARS, False)
        lines += _wrap(
            f"#{item['ordinal']} {item['statement']} ({item['state']}): {reason}",
            "    - ",
            "      ",
        )
    waiting = blocked.waiting_on_blocked(conn, run["id"])
    if waiting:
        lines.append(f"    {len(waiting)} item(s) wait on those.")
    return lines


def _stall_is_current(conn: sqlite3.Connection, run_id: str) -> bool:
    """Has anything landed since the stall fired?

    Without this the banner is permanent: a run that stalled once and then
    recovered would carry the alarm to its grave, and an alarm that stays on
    after the problem is gone teaches the operator to ignore it.
    """
    row = conn.execute(
        "SELECT"
        " (SELECT MAX(seq) FROM event WHERE run_id = ? AND type = 'stall.detected'),"
        " (SELECT MAX(seq) FROM event WHERE run_id = ? AND ("
        "   type = 'finding.recorded'"
        "   OR (type = 'item.state_changed' AND data LIKE '%\"to\": \"done\"%')))",
        (run_id, run_id),
    ).fetchone()
    stall_seq, result_seq = row
    return stall_seq is not None and (result_seq is None or result_seq < stall_seq)


def _exhaustion_is_current(conn: sqlite3.Connection, run_id: str) -> bool:
    """Has the queue found anything runnable since exhaustion fired?

    The question `_stall_is_current` above asks of a stall, asked of the other
    banner, which never asked it. Exhaustion had no currency check at all, so
    the first time a run ran out of runnable work was the last thing the
    operator's window ever said about it. Run r_b2c588921361 reported "5 of 17
    done, blocked on #5" for six hours while it was working through items 11
    to 16: unblocked, resumed, busy, and the whole time under a banner saying
    nothing further would happen unaided. An alarm that stays on after the
    problem is gone teaches the operator to ignore it, and the report was
    saying the run was dead while the run was fine.

    Runnable work is read off the stream by field match (SCHEMA.md §3 rule 3),
    never off a rendered line: an item entering `ready` is the queue gaining
    something to do, whatever put it there (a dependency landing, a retry, a
    reclaimed claim, an operator's unblock), and `blocked.cleared` is that
    operator act saying so in its own words. Either is enough.

    Neither can fire while the run is genuinely exhausted. `lifecycle` takes
    the exhaustion exit precisely when no item is `ready`, and then returns,
    so a still-stuck run emits nothing further and the banner stands. The
    comparison is on `MAX(seq)`, like the stall's, so a run that recovers and
    exhausts a second time is reported the second time too.

    Clearing this manufactures no calm. A run unblocked but never restarted
    has no loop behind it, and the NO LOOP line reports exactly that, which is
    the true thing to say about it.
    """
    row = conn.execute(
        "SELECT"
        " (SELECT MAX(seq) FROM event WHERE run_id = ? AND type = 'run.exhausted'),"
        " (SELECT MAX(seq) FROM event WHERE run_id = ? AND ("
        "   type = 'blocked.cleared'"
        "   OR (type = 'item.state_changed' AND data LIKE '%\"to\": \"ready\"%')))",
        (run_id, run_id),
    ).fetchone()
    exhausted_seq, runnable_seq = row
    return exhausted_seq is not None and (
        runnable_seq is None or runnable_seq < exhausted_seq
    )


GOAL_PREVIEW_CHARS = 240
STATEMENT_PREVIEW_CHARS = 110
CLAIM_PREVIEW_CHARS = 160
CRITERION_PREVIEW_CHARS = 160


WRAP_COLS = 88


def _wrap(text: str, indent: str, subsequent: str | None = None) -> list[str]:
    """Wrap prose to a readable column, hanging continuation lines by default.

    A 1,400-character single line is not a paragraph, it is a horizontal
    scroll. And a continuation line at the same indent as its bullet reads as
    a second bullet, so list items hang.
    """
    return textwrap.wrap(
        " ".join(text.split()),
        width=WRAP_COLS,
        initial_indent=indent,
        subsequent_indent=subsequent if subsequent is not None else indent,
    ) or [indent.rstrip()]


def _clip(text: str, limit: int, full: bool) -> str:
    """One line of it, or all of it under --full."""
    text = " ".join(text.split())
    if full or len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"

# How many findings the compact view shows. The recent ones are the ones that
# tell you whether the run is still moving; the whole ledger is what
# FINDINGS.md is for.
RECENT_FINDINGS = 5


def _tail(rows: list, full: bool) -> tuple[list, str | None]:
    """The last few rows and a note about what was dropped, or all of them.

    The note is returned rather than printed, so the caller can place it after
    the entries it summarises. It is never omitted: a silent cap reads as
    "that is everything", which is the same class of lie as a fabricated
    denominator, since the operator cannot tell a short list from a truncated
    one.
    """
    if full or len(rows) <= RECENT_FINDINGS:
        return rows, None
    dropped = len(rows) - RECENT_FINDINGS
    return rows[-RECENT_FINDINGS:], (
        f"    … and {dropped} earlier (--full, or read FINDINGS.md)"
    )


def _goal_line(goal: str, full: bool) -> tuple[str, str | None]:
    """The goal verbatim, or its first sentence-ish worth.

    An INTERPRET-written goal runs to a solid paragraph — the comparison run's
    is 1,400 characters — and it is identical every time you look. Printed in
    full on every check it drives the two things that actually change, the
    finding count and the frontier, off the top of the terminal.
    """
    goal = " ".join(goal.split())
    if full or len(goal) <= GOAL_PREVIEW_CHARS:
        return goal, None
    cut = goal[:GOAL_PREVIEW_CHARS].rsplit(" ", 1)[0]
    # The marker is its own line, not a tail on the prose: inline, the wrap
    # could break "--full" from "for all", and a truncation notice that only
    # survives at some terminal widths is not a notice.
    return cut + "…", f"  (clipped; --full shows all {len(goal)} characters)"


def harness_line(root: str | None) -> str:
    """Which copy of plimsoll rendered this report.

    Every tree this harness drives is a clone of this project, so every one of
    them contains a ``plimsoll/`` that a stray ``sys.path`` entry can pick up
    instead of the operator's. That has now cost hours five separate times,
    and each time the report on screen was silent about it: a run re-blocked
    on a parser it had already been given a fix for, and a subprocess refused
    a worktree with "state.db is schema v16, newer than supported v15" because
    it had resolved plimsoll from a different tree entirely. The path is one
    line and it settles the question in seconds.

    It is unconditional, unlike the liveness and last-commit lines, because
    the reason those are omitted does not apply: there is nothing to guess.
    The module doing the rendering knows exactly where it was imported from.
    The suffix is the part worth reading: when the harness lives inside the
    run's own root, the report is being written by the code under
    construction, which is the defect itself rather than a clue about it.
    """
    package = Path(__file__).resolve().parent
    line = f"  harness: {package}"
    if root is None:
        return line
    try:
        resolved = Path(root).resolve()
    except OSError:  # pragma: no cover - resolve() is strict=False
        return line
    if package.is_relative_to(resolved):
        line += " (inside this run's own root: the harness is the code being built)"
    return line


def _freeze_pass_lines(
    conn: sqlite3.Connection, run_id: str, full: bool = False
) -> list[str]:
    """Which of the criteria behind the verdict were already true at freeze.

    Under the verdict and never anywhere else, because it is a qualification
    of the verdict and means nothing apart from it. A criterion that passed
    before any item ran asserted nothing about the work the run then did
    (`interpret.freeze_baseline`), so a `goal_verified` standing on thirteen
    criteria one of which was true of an empty tree is thirteen criteria in
    the count and twelve in evidence, and the count is what an operator
    reads.

    That last sentence was the whole of what this rendered, and it was not
    enough: `r_82a8ccd47e77` printed the qualification under 22 of 22 and the
    22 stood. On a ``create`` run those criteria now leave the count as well
    (`lifecycle.discount_vacuous`), and this says which way round it went. Two
    renderings, driven by the ending's own payload:

    - ``vacuous`` present: they were discounted, the denominator is smaller
      than the number of criteria the run froze, and this is where a reader
      finds out why the two numbers differ.
    - ``vacuous`` absent, ``passed_at_freeze`` present: a run pointed at a tree
      that already held work, where passing at freeze is the ordinary case.
      Nothing was discounted and the wording does not claim it was; the footnote
      is what it always was. Usually ``adopt`` or ``extend``, and since
      2026-08-06 also a ``create`` run whose target already contained code, so
      the line says "on this run" rather than naming the disposition
      (`lifecycle.discounts_vacuous` is the rule, and it is not the disposition
      alone).

    The freeze baseline shipped saying this twice at the terminal and not
    once in a rendering: `cli.cmd_run` prints the baseline's own count at
    freeze, half an hour before the verdict and on the near side of
    ``--detach``, and `cli._report_unverified` prints the ending's copy of it
    only when the run ended `goal_unverified`. So the verdict this qualifies
    most, a `goal_verified` resting partly on a criterion that was already
    true, is the one ending that printed nothing about it at all. Run
    ``r_96187080b710`` is that run: 13 criteria, one vacuous, recorded on
    ``run.ended`` and reachable by no reader of ``plimsoll progress``.

    Read back from ``run.ended`` rather than recomputed from the baseline
    events, for `_report_unverified`'s reason: what is printed is then what
    the run recorded about itself, not a later opinion about the same rows.
    The criterion text is joined on from ``acceptance.baseline``, which is the
    only place it exists, and a criterion whose text cannot be found is still
    named by id rather than dropped.
    """
    row = conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'run.ended'"
        " ORDER BY seq DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    acceptance = (json.loads(row[0]).get("acceptance") or {}) if row else {}
    vacuous = acceptance.get("vacuous") or ()
    passed_at_freeze = acceptance.get("passed_at_freeze") or ()
    if not vacuous and not passed_at_freeze:
        # Silent on the healthy run and on every run frozen before schema v24,
        # which had no baseline pass to record.
        return []
    criteria = {}
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'acceptance.baseline'"
        " ORDER BY seq",
        (run_id,),
    ):
        entry = json.loads(data)
        criteria[entry.get("criterion_id")] = entry.get("criterion") or ""
    counted = acceptance.get("criteria") or 0
    if vacuous:
        # The recorded total is the two added, and it is said that way round
        # rather than carried as a fourth number: "6 of 22 left, 16 judged"
        # is the sentence, and a reader who checks the arithmetic can.
        named = [(e.get("criterion_id"), e.get("criterion") or "") for e in vacuous]
        head = (
            f"{len(named)} of {counted + len(named)} acceptance criteria passed"
            " at freeze, before any item ran, so they attest to nothing this run"
            f" built and are not counted: the verdict is the other {counted}."
        )
        if not counted:
            head = (
                f"all {len(named)} acceptance criteria passed at freeze, before"
                " any item ran, so none of them attests to anything this run"
                " built and there is nothing left to judge:"
            )
    else:
        named = [
            (cid, criteria.get(cid) or "(criterion text not recorded)")
            for cid in passed_at_freeze
        ]
        head = (
            f"{len(named)} of {counted} acceptance criteria also passed at"
            " freeze, against the tree this run was pointed at rather than"
            " what it built; on this run that is ordinary and they"
            " are counted:"
        )
    lines = _wrap(head, "    ")
    for criterion_id, text in named:
        text = text or criteria.get(criterion_id) or "(criterion text not recorded)"
        lines += _wrap(
            f"{criterion_id} : {_clip(text, CRITERION_PREVIEW_CHARS, full)}",
            "      ",
            "        ",
        )
    return lines


def _header(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    root: str | None,
    now: float,
    full: bool = True,
    started: bool = True,
) -> list[str]:
    """Run identity, then the goal under its own heading.

    Headings are upper case and the body is indented under them, because the
    old rendering was a wall of `label: value` at one indent level with the
    1,400-character goal in the middle of it, and nothing on screen told the
    eye where to land.
    """
    lines = [f"RUN {run['id']}  ({run['mode']} run)"]
    age = _fmt_duration(now - run["started_at"])
    lines.append(f"  started {_fmt_ts(run['started_at'])}, {age} ago")
    lines.append(route_line(run))
    if run["ended_at"] is not None:
        lines.append(f"  ended {_fmt_ts(run['ended_at'])} ({run['end_reason']})")
        lines += _freeze_pass_lines(conn, run["id"], full)
    if root is not None:
        # Omitted rather than guessed when there is no root to probe, the same
        # way the last-commit line is omitted without a repo.
        lines.append(
            "  loop: "
            + loop_liveness(run, root, now, started=started, conn=conn)[1]
        )
    lines.append(harness_line(root))
    lines.append("")
    lines.append("GOAL")
    goal, clipped = _goal_line(run["goal"], full)
    lines += _wrap(goal, "  ")
    if clipped:
        lines.append(clipped)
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


def last_established(conn: sqlite3.Connection, run_id: str) -> float | None:
    """When this run last established something, or None."""
    row = conn.execute(
        "SELECT MAX(recorded_at) FROM finding"
        " WHERE run_id = ? AND status = 'established'",
        (run_id,),
    ).fetchone()
    return row[0] if row else None


def _item_tally(conn: sqlite3.Connection, run_id: str, mode: str) -> str:
    """``5 of 10 checklist items done`` — for open runs too.

    Withholding this from open runs was an over-reading of SPEC.md §7. What
    §7 forbids is a fabricated *denominator for the goal*: an open run cannot
    say how close it is to finding out, because the thing being measured
    invents the measure. The checklist is a different object. It was frozen at
    PLAN, it has a count, and "5 of 10 items done" is an observation about it,
    not an estimate of the goal.

    The distinction is kept visible rather than smoothed over: an open run's
    frontier can grow, so the total is the checklist as it stands now, and
    `distance to goal: unknown` still sits below with its reason attached.
    """
    rows = _rows(
        conn,
        "SELECT state FROM item WHERE run_id = ?",
        (run_id,),
    )
    total = len(rows)
    done = sum(1 for r in rows if r["state"] == "done")
    running = sum(1 for r in rows if r["state"] in _LIVE_STATES)
    parked = sum(1 for r in rows if r["state"] in ("blocked", "failed"))
    parts = [f"{done} of {total} checklist items done"]
    if running:
        parts.append(f"{running} running")
    if parked:
        parts.append(f"{parked} parked")
    line = ", ".join(parts)
    if mode == "open":
        rounds, added = growth_so_far(conn, run_id)
        if rounds:
            # The denominator has moved, so the line says by how much and how
            # often. SPEC.md §1 freezes a closed run's checklist so that "22 of
            # 24 complete" keeps meaning something; an open run's frontier
            # legitimately grows, and the honest version of that is not to hide
            # the fraction but to show what it was before. A total that changes
            # while nobody says so is the exact harm the freeze exists to
            # prevent, arriving by the one door SPEC.md leaves open.
            line += (
                f" (frontier grown {rounds}x: {total - added} at PLAN,"
                f" {added} added since)"
            )
        else:
            line += " (an open run may still add items)"
    return line


def growth_so_far(conn: sqlite3.Connection, run_id: str) -> tuple[int, int]:
    """``(growth rounds, items added by them)`` for one run.

    Read from ``plan.frozen`` events carrying a ``growth`` block, which is
    where ``plan.grow_frontier`` records each extension: the item rows
    themselves cannot answer this, since a grown row and a planned row are the
    same shape by design.
    """
    rounds = 0
    added = 0
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'plan.frozen'"
        " ORDER BY seq",
        (run_id,),
    ):
        growth = json.loads(data).get("growth")
        if growth:
            rounds += 1
            added += len(growth.get("added", ()))
    return rounds, added


def landing_failures(conn: sqlite3.Connection, run_id: str) -> tuple[int, int]:
    """``(apply conflicts, post-apply verify failures)`` for this run.

    PARALLEL-BUILD.md §4.3's M1, which is a measurement rather than a test:
    *"a parallel build run whose conflict rate is high is a run whose checklist
    was wrong, and that is information for the operator and for PLAN, not a
    defect in the dispatcher. Without it, the first bad checklist will read as
    the feature being broken."*

    Read off the ``landing`` key on the ``item.state_changed`` events a failed
    landing emits. Matched on the field, never on the reason text (SCHEMA.md
    §3, rule 3).

    Counted per *attempt*, not per item: an item that conflicts twice conflicts
    twice, and averaging it away would hide exactly the checklist this is meant
    to expose.

    **The two halves have different reach, and this docstring used to claim
    they did not.** It said the key is *"present only for an item that failed
    while a sibling's work was genuinely concurrent"*, and SCHEMA.md's
    amendment says the same. `loop._land_phase` passes ``landing`` on a refused
    apply unconditionally, and only gates the ``verify`` half on the barrier,
    so the first number counts serial apply conflicts too. That is not a bug in
    either half: an apply cannot be refused unless the run root moved, which is
    a real event whether or not a sibling caused it, while a verify failing
    after a clean apply is indistinguishable from an ordinary defect unless the
    run was concurrent. Run ``r_136b30b1ef70`` is the evidence: a serial run,
    zero parallel build items, and one recorded apply conflict on item
    ``i_6713d33345d5`` (its FINDINGS.md F-73 is the diagnosis).
    """
    apply_conflicts = verify_failures = 0
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'item.state_changed'"
        " ORDER BY seq",
        (run_id,),
    ):
        landing = json.loads(data).get("landing")
        if not landing:
            continue
        if landing.get("phase") == "apply":
            apply_conflicts += 1
        else:
            verify_failures += 1
    return apply_conflicts, verify_failures


# How many conflicting paths the M1 line names before it stops. A conflict
# names the files git named, and git names the first few; a line that grew with
# the fault would stop being a line an operator reads.
CONFLICT_PATHS_SHOWN = 4


def conflicting_paths(conn: sqlite3.Connection, run_id: str) -> tuple[str, ...]:
    """Every distinct path a refused apply named this run, first seen first.

    PARALLEL-BUILD.md stage 3's operator half. The count on its own says a
    landing was refused and leaves the operator to go and find out where, which
    is the position run ``r_136b30b1ef70`` left one in: the paths were in the
    event stream and in the attempt row the whole time, and the report named
    neither. ``verify``-phase entries carry no files by construction
    (SCHEMA.md §3's amendment) and contribute nothing here.
    """
    seen: list[str] = []
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'item.state_changed'"
        " ORDER BY seq",
        (run_id,),
    ):
        landing = json.loads(data).get("landing")
        if not landing or landing.get("phase") != "apply":
            continue
        for name in landing.get("files") or ():
            if name not in seen:
                seen.append(name)
    return tuple(seen)


def _conflict_paths_note(conn: sqlite3.Connection, run_id: str) -> str:
    """``' (a.py, b.py)'``, or empty when git named nothing at all."""
    paths = conflicting_paths(conn, run_id)
    if not paths:
        return ""
    shown = ", ".join(paths[:CONFLICT_PATHS_SHOWN])
    rest = len(paths) - CONFLICT_PATHS_SHOWN
    return f" ({shown}{f', and {rest} more' if rest > 0 else ''})"


def landing_line(conn: sqlite3.Connection, run_id: str) -> str | None:
    """The M1 line, or ``None`` when there is structurally nothing to report.

    Silent on a serial run that had no refused apply, rather than reporting a
    zero, because a count that is structurally zero teaches an operator that
    the line means nothing. On a parallel run that had no conflicts it says so
    out loud, which is SCHEMA.md §3's second rule: a check that found nothing
    must say it found nothing.

    **A recorded conflict is reported whether or not the run was parallel**
    (PARALLEL-BUILD.md stage 3). The gate used to be the presence of a parallel
    build item and nothing else, which made the line unreachable on exactly the
    run that has already paid for it: ``r_136b30b1ef70`` recorded one refused
    apply against ``i_6713d33345d5``, had zero parallel build items, and
    therefore printed nothing at all. A count that cannot fire on a run where
    the thing it counts happened is `LATER.md`'s unreachable machinery wearing
    a monitor's hat, and the fix is a gate on whether anything was recorded
    rather than on whether it could have been.

    The two wordings are kept apart on purpose. *"A checklist that put
    colliding items in one batch"* is a diagnosis, and it is only available
    when there was a batch. On a serial run the harness knows the run root
    moved and does not know what moved it, so the line names the files and
    stops there. F-73 and F-58 of ``r_136b30b1ef70`` are both the item's own
    step writing at the run root, and neither would have been found faster by
    being told about a batch that did not exist.
    """
    conflicted, failed = landing_failures(conn, run_id)
    (gated,) = conn.execute(
        "SELECT COUNT(*) FROM item WHERE run_id = ? AND parallel = 1 AND kind = 'build'",
        (run_id,),
    ).fetchone()
    if not gated:
        if not (conflicted or failed):
            return None
        # ``failed`` is zero here by construction: `loop._land_phase` attaches
        # the ``verify`` half only when the landing held the barrier, and a
        # barrier needs a parallel build item, which ``gated`` has just counted
        # at zero. It is in the guard above so a future change that broke that
        # would leave the count visible rather than swallow it here.
        return (
            f"landings: {conflicted} would not apply to the run root, which had"
            " moved since the item's work began"
            f"{_conflict_paths_note(conn, run_id)}."
            " This run had no parallel build items, so nothing landed beside"
            " them: a step or a verify that writes at the run root does this on"
            " its own"
        )
    if not (conflicted or failed):
        return "parallel landings: none conflicted, none failed after applying"
    return (
        f"parallel landings: {conflicted} would not apply"
        f"{_conflict_paths_note(conn, run_id)},"
        f" {failed} failed their verify after applying"
        " (a high rate is a checklist that put colliding items in one batch)"
    )


def repair_line(conn: sqlite3.Connection, run_id: str) -> str | None:
    """How many failed verifies were handed back for a repair, and what came of it.

    `plimsoll/repair.py`. Read off the ``repair`` key on ``item.state_changed``
    (SCHEMA.md §3, amended 2026-12-07), matched on the field and never on the
    reason text, which is the rule ``landing`` is read by. Three counts, each
    one kind of edge: a ``started`` phase is a repair step taken; a ``done``
    edge carrying the key is an attempt that verified after one; a ``failed``
    edge carrying it is an attempt that fell back to the reset and retry it
    would have had anyway.

    Silent on a run that took none, for `landing_line`'s reason: on most runs
    the count is structurally zero, and a zero printed every time teaches an
    operator to read past the line. When it is not zero it is worth a line,
    because it changes how the attempt counts above it read: an item that
    shows one attempt may have been verified twice.

    Whatever is left over (a repair still running, a second repair of one
    attempt, or one whose attempt then parked or was paused) is said as a
    remainder and not folded into either outcome, so the two named counts
    stay exactly what they claim.
    """
    taken = verified = fell_back = 0
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'item.state_changed'"
        " ORDER BY seq",
        (run_id,),
    ):
        edge = json.loads(data)
        record = edge.get("repair")
        if not isinstance(record, dict):
            continue
        if record.get("phase") == "started":
            taken += 1
        elif edge.get("to") == "done":
            verified += 1
        elif edge.get("to") == "failed":
            fell_back += 1
    if not taken:
        return None
    line = (
        f"repairs: {taken} repair step(s) after a failed verify:"
        f" {verified} then verified, {fell_back} fell back to reset and retry"
    )
    other = taken - verified - fell_back
    if other > 0:
        line += f" ({other} more in flight, repeated, or ended by a park or a pause)"
    return line


def _repair_suffix(conn: sqlite3.Connection, item_id: str, state: str) -> str:
    """What a live item is doing, when what it is doing is a repair.

    ``running`` means PREPARE or EXECUTE to anyone reading the window, and
    ``verifying`` means the first verify. An item whose latest transition
    carries the ``repair`` key is in neither: it is fixing a verify that
    failed, or being verified again after doing so, and an operator watching
    a step that started an hour into an item is owed which.

    The latest edge only. An edge without the key (a fresh claim, a retry)
    means the item has moved on, and nothing is said.
    """
    if state not in _LIVE_STATES:
        return ""
    row = conn.execute(
        "SELECT data FROM event WHERE item_id = ? AND type = 'item.state_changed'"
        " ORDER BY seq DESC LIMIT 1",
        (item_id,),
    ).fetchone()
    record = json.loads(row[0]).get("repair") if row is not None else None
    if not isinstance(record, dict):
        return ""
    which = f"{record.get('round')}/{record.get('limit')}"
    if record.get("phase") == "started":
        return f" [repair {which} after a failed verify]"
    if record.get("phase") == "finished":
        return f" [verifying again after repair {which}]"
    return ""


def narrowings(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    """Every batch narrowing this run recorded, oldest first.

    Read off the ``narrowing`` field on the ``loop.heartbeat`` events
    `isolation._record_narrowing` writes, matched on the field's presence and
    never on anything else the beat carries, which is the rule ``landing`` is
    read by. Ordinary beats have no such key and are skipped.
    """
    found = []
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'loop.heartbeat'"
        " ORDER BY seq",
        (run_id,),
    ):
        narrowing = json.loads(data).get("narrowing")
        if isinstance(narrowing, dict):
            found.append(narrowing)
    return found


_BOUND_NAMES = {
    "operator": "--max-parallel",
    "capacity": "the machine's free memory",
    "both": "--max-parallel and the machine's free memory",
}


def narrowing_line(conn: sqlite3.Connection, run_id: str) -> str | None:
    """What the two bounds did to this run's batches, or None if nothing did.

    Silent when no batch was ever cut, for `landing_line`'s reason: absence is
    the signal, and a structural zero printed every run teaches an operator to
    read past the line that matters.

    The line leads with the narrowings to a single worker, because that is the
    one an operator misreads. A batch cut from four to two still ran in
    parallel and reads as one; a batch cut to one ran serially and reads as a
    run that never had parallel work in it at all.
    """
    recorded = narrowings(conn, run_id)
    if not recorded:
        return None
    serial = [n for n in recorded if n.get("workers") == 1]
    bounds_seen = sorted({str(n.get("bound")) for n in recorded})
    named = ", ".join(_BOUND_NAMES.get(b, b) for b in bounds_seen)
    line = f"batch narrowing: {len(recorded)} batch(es) cut by {named}"
    if serial:
        worst = serial[-1]
        line += (
            f"; {len(serial)} of them to a single worker, so"
            f" {worst.get('eligible')} items that could have run together ran"
            " one at a time"
        )
    reasons = [n.get("reason") for n in recorded if n.get("reason")]
    if reasons:
        line += f" (last reading: {reasons[-1]})"
    return line


def _stale_suffix(state: str, alive: bool | None) -> str:
    """Mark a live-sounding state that no live process stands behind."""
    if alive is False and state in _LIVE_STATES:
        return f" ({state} — stale: no loop is running)"
    return f" ({state})"


# How many of a progress note's last lines the window shows, and how wide.
# The note is the agent's running account and can be long; the end of it is
# "what I am doing now", which is the question an operator opens this to ask.
NOTE_LINES_SHOWN = 3
NOTE_LINE_CHARS = 160


def _note_lines(
    root: str | None, item_id: str, now: float, indent: str, full: bool
) -> list[str]:
    """The latest progress note for an item in flight, with its age.

    `plimsoll/notes.py`: a file the item's agent appends to as it works, read
    here straight off disk, so it is current while a step is still running,
    which nothing in the database is (a delegate step writes no row until it
    ends). Run ``r_21c46b3f3730`` is why: an operator watching a step fifty
    minutes old could not tell whether it was getting anywhere.

    Labelled as the agent's own account wherever it is shown, and shown with
    its age, because both are what stop it being read as more than it is. A
    note is evidence of nothing and moves no state; an old one beside a
    running step is itself worth seeing, which is why the age comes first.

    Nothing without a root (the renderer's own tests pass none), and nothing
    for an item that has written no note, which is every item on a route that
    is not asked to keep one.
    """
    if root is None:
        return []
    try:
        note = notes.latest(root, item_id)
    except OSError:
        return []
    if note is None:
        return []
    body = [line.strip() for line in note.text.splitlines() if line.strip()]
    shown = body if full else body[-NOTE_LINES_SHOWN:]
    kind = "note" if note.live else "note from an earlier attempt"
    age = _fmt_duration(max(0.0, now - note.mtime))
    lines = [f"{indent}{kind}, last written {age} ago (the agent's own account):"]
    if len(shown) < len(body):
        lines.append(f"{indent}  ... {len(body) - len(shown)} earlier line(s)")
    for line in shown:
        lines += _wrap(
            _clip(line, NOTE_LINE_CHARS, full), f"{indent}  ", f"{indent}    "
        )
    return lines


def _render_closed(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    now: float,
    git_root: str | None,
    alive: bool | None = None,
    full: bool = False,
    started: bool = True,
) -> str:
    run_id = run["id"]
    lines = _alarms(conn, run, alive, git_root) + _header(
        conn, run, git_root, now, full, started
    )
    lines.append("")
    if not started:
        lines += _preamble_lines(conn, run)

    items = _rows(
        conn,
        "SELECT id, ordinal, statement, state FROM item WHERE run_id = ?"
        " ORDER BY ordinal",
        (run_id,),
    )
    done = sum(1 for i in items if i["state"] == "done")
    lines.append(f"items done/total: {done}/{len(items)}")
    current = [i for i in items if i["state"] in _LIVE_STATES]
    if current:
        # Every live item, not the lowest-ordinal one. With a parallel batch
        # in flight there are up to `--max-parallel` of them, and naming one
        # tells an operator watching a four-worker run that three quarters of
        # what is happening is not happening. `_stale_suffix` is per item
        # because their states differ: one lands while the rest still work.
        for c in current:
            lines.append(
                f"current: #{c['ordinal']} {c['statement']}"
                f"{_stale_suffix(c['state'], alive)}"
                f"{_repair_suffix(conn, c['id'], c['state'])}"
            )
            lines += _note_lines(git_root, c["id"], now, "  ", full)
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

    retries = _transport_retry_summary(conn, run_id)
    if retries is not None:
        lines.append(f"transport retries: {retries}")
    landings = landing_line(conn, run_id)
    if landings is not None:
        lines.append(landings)
    repaired = repair_line(conn, run_id)
    if repaired is not None:
        lines.append(repaired)
    narrowed = narrowing_line(conn, run_id)
    if narrowed is not None:
        lines.append(narrowed)
    lines.append("")

    lines.extend(_last_commit_lines(git_root))
    lines.append(_last_verification_line(conn, run_id))

    # A closed run's currency is receipts, not findings, so there is no
    # findings section here. But a closed run *may* now record a finding, to
    # justify replacing a verify it proved wrong (`amend-verify`), and the
    # refusal that used to forbid it argued findings would be "stored where
    # nothing looks". Counting them is what makes that no longer true.
    (findings,) = conn.execute(
        "SELECT COUNT(*) FROM finding WHERE run_id = ?", (run_id,)
    ).fetchone()
    if findings:
        lines.append(
            f"findings: {findings} recorded (evidence for amendments; see"
            " FINDINGS.md)"
        )
    (amendments,) = conn.execute(
        "SELECT COUNT(*) FROM verify_cmd v JOIN item i ON i.id = v.item_id"
        " WHERE i.run_id = ? AND v.supersedes IS NOT NULL",
        (run_id,),
    ).fetchone()
    if amendments:
        lines.append(f"verifies amended: {amendments} (superseded ones kept)")
    lines.extend(_shadowed_oracle_lines(conn, run_id))
    lines.extend(_acceptance_correction_lines(conn, run_id))
    return "\n".join(lines) + "\n"


def _shadowed_oracle_lines(conn: sqlite3.Connection, run_id: str) -> list[str]:
    """Verifies whose ``-m NAME`` resolved to a file inside the run's own tree.

    Every verify in run ``r_82a8ccd47e77`` was ``./.venv/bin/python -m pytest``
    and every one of them executed ``pytest.py`` in the repository root, which
    an item of that run had written as a stand-in. It was recorded nowhere and
    the run read as 17 clean items.

    Grouped by module and file, with the number of executions that stood on
    it, because "how many ticks rested on this" is the size of the question and
    one line per execution would bury it. Silent when there is nothing to say,
    which on a target with no module of that name at its root is always.

    Not an alarm and not phrased as one (`verify.shadowed` is detection only):
    a project that ships its own runner is the ordinary case, and the line
    says which of the two this is by naming who wrote the file.
    """
    seen: dict[tuple[str, str, str | None], int] = {}
    for (data,) in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'verify.shadowed'"
        " ORDER BY seq",
        (run_id,),
    ):
        entry = json.loads(data)
        key = (entry.get("module") or "", entry.get("path") or "", entry.get("authored_by"))
        seen[key] = seen.get(key, 0) + 1
    if not seen:
        return []
    lines = _wrap(
        "verify oracles inside the tree: a verify's `-m NAME` resolves against"
        " the working directory before the interpreter's own packages, so these"
        " ran a file in the run root rather than the installed module.",
        "",
    )
    for (module, path, authored), count in seen.items():
        if authored is None:
            whose = "predates this run"
        elif authored == "uncommitted":
            whose = "written by this run, not yet committed"
        else:
            whose = f"written by this run, commit {authored[:7]}"
        lines.append(f"  -m {module} -> {path} ({whose}); {count} execution(s)")
    return lines


def _acceptance_correction_lines(
    conn: sqlite3.Connection, run_id: str
) -> list[str]:
    """A corrected criterion, and what the corrected set says now.

    SCHEMA.md §3's rule that an alerting condition invisible in a rendering
    cannot be acted on, applied to the opposite case: a run recorded
    `goal_unverified` whose criteria have since been corrected is a run whose
    row and whose truth have come apart, and the row is what every reader
    meets first. The recheck is deliberately not written into `end_reason`, so
    this is where the two are shown together, never one without the other,
    because the recheck alone would read as the run's own claim.
    """
    (corrections,) = conn.execute(
        "SELECT COUNT(*) FROM event WHERE run_id = ? AND type = 'acceptance.amended'",
        (run_id,),
    ).fetchone()
    if not corrections:
        return []
    lines = [
        f"acceptance criteria amended: {corrections} (superseded ones kept;"
        " the criterion text is unchanged)"
    ]
    row = conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'acceptance.rechecked'"
        " ORDER BY seq DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    if row is not None:
        data = json.loads(row[0])
        reason = conn.execute(
            "SELECT end_reason FROM run WHERE id = ?", (run_id,)
        ).fetchone()[0]
        lines.append(
            f"rechecked on the corrected criteria: {data['passed']} of"
            f" {data['criteria']} passed, which would be {data['would_be']}"
        )
        lines.append(
            f"  the run row still says {reason}, and that stays true of the"
            " moment it stopped"
        )
    return lines


def _render_open(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    now: float,
    root: str | None = None,
    alive: bool | None = None,
    full: bool = False,
    started: bool = True,
) -> str:
    # No done/total, no percentage, no estimate anywhere in this rendering:
    # the denominator is invented by the thing being measured (SPEC §7).
    run_id = run["id"]
    lines = _alarms(conn, run, alive, root) + _header(
        conn, run, root, now, full, started
    )
    if not started:
        lines.append("")
        lines += _preamble_lines(conn, run)[:-1]

    # Superseded findings are excluded from both lists rather than rendered
    # twice. The operator's window must show what the run currently holds
    # true, and a corrected claim shown beside its correction is worse than
    # not shown: it reads as two independent results that disagree. The count
    # is still reported, because silently dropping rows would make the window
    # disagree with the finding table for no visible reason.
    _NOT_SUPERSEDED = (
        " AND id NOT IN (SELECT supersedes FROM finding"
        " WHERE run_id = ? AND supersedes IS NOT NULL)"
    )
    established = _rows(
        conn,
        "SELECT claim, evidence, obtained_by FROM finding"
        " WHERE run_id = ? AND status = 'established'"
        + _NOT_SUPERSEDED
        + " ORDER BY recorded_at, id",
        (run_id, run_id),
    )
    ruled_out = _rows(
        conn,
        "SELECT claim, obstruction FROM finding"
        " WHERE run_id = ? AND status = 'ruled_out'"
        + _NOT_SUPERSEDED
        + " ORDER BY recorded_at, id",
        (run_id, run_id),
    )
    (superseded,) = conn.execute(
        "SELECT COUNT(*) FROM finding WHERE run_id = ? AND supersedes IS NOT NULL",
        (run_id,),
    ).fetchone()
    last_ts = last_established(conn, run_id)

    lines.append("")
    lines.append("PROGRESS")
    lines.append(f"  {_item_tally(conn, run_id, 'open')}")
    if last_ts is None:
        lines.append("  nothing established yet")
    else:
        lines.append(f"  last result {_fmt_duration(now - last_ts)} ago")
    landings = landing_line(conn, run_id)
    if landings is not None:
        lines.append(f"  {landings}")
    repaired = repair_line(conn, run_id)
    if repaired is not None:
        lines.append(f"  {repaired}")
    narrowed = narrowing_line(conn, run_id)
    if narrowed is not None:
        lines.append(f"  {narrowed}")
    lines.append("")

    tallies = [f"{len(established)} established", f"{len(ruled_out)} ruled out"]
    if superseded:
        tallies.append(f"{superseded} superseded")
    lines.append(f"FINDINGS  ({', '.join(tallies)})")
    if established:
        lines.append("  established:")
        shown, dropped = _tail(established, full)
        for f in shown:
            lines += _wrap(
                _clip(f["claim"], CLAIM_PREVIEW_CHARS, full), "    - ", "      "
            )
            if full:
                lines += _wrap(
                    f"obtained by: {f['obtained_by']}", "      ", "        "
                )
                lines += _wrap(f"evidence: {f['evidence']}", "      ", "        ")
        if dropped:
            lines.append(dropped)
    else:
        lines.append("  established: nothing yet")

    if ruled_out:
        lines.append("  ruled out:")
        shown, dropped = _tail(ruled_out, full)
        for f in shown:
            lines += _wrap(
                _clip(f["claim"], CLAIM_PREVIEW_CHARS, full), "    - ", "      "
            )
            if full:
                lines += _wrap(
                    f"obstruction: {f['obstruction']}", "      ", "        "
                )
        if dropped:
            lines.append(dropped)
    else:
        lines.append("  ruled out: nothing yet")
    if superseded:
        lines.append(f"  superseded: {superseded} corrected above, kept in FINDINGS.md")
    lines.append("")

    placeholders = ", ".join("?" * len(_TERMINAL_STATES))
    frontier = _rows(
        conn,
        "SELECT id, ordinal, statement, state, bears_on FROM item"
        f" WHERE run_id = ? AND state NOT IN ({placeholders}) ORDER BY ordinal",
        (run_id, *_TERMINAL_STATES),
    )
    if frontier:
        lines.append(f"FRONTIER  ({len(frontier)} not yet finished)")
        for i in frontier:
            statement = _clip(i["statement"], STATEMENT_PREVIEW_CHARS, full)
            lines += _wrap(
                f"#{i['ordinal']:<3}{statement}{_stale_suffix(i['state'], alive)}"
                f"{_repair_suffix(conn, i['id'], i['state'])}",
                "  ",
                "      ",
            )
            if full and i["bears_on"]:
                lines.append(f"      bears on goal: {i['bears_on']}")
            if i["state"] in _LIVE_STATES:
                lines += _note_lines(root, i["id"], now, "      ", full)
    else:
        lines.append("FRONTIER  (empty)")
    lines.append("")

    lines.append("COST")
    attempts = _rows(
        conn,
        "SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id"
        " WHERE i.run_id = ?",
        (run_id,),
    )
    lines.append(f"  total: {_cost_line(attempts)}")
    if last_ts is None:
        lines.append("  since last established: never — nothing established yet")
    else:
        since = _rows(
            conn,
            "SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id"
            " WHERE i.run_id = ? AND a.started_at > ?",
            (run_id, last_ts),
        )
        lines.append(f"  since last established: {_cost_line(since)}")
    lines.append("")

    retries = _transport_retry_summary(conn, run_id)
    if retries is not None:
        # Its own top-level line, in the DISTANCE TO GOAL idiom below: a fact
        # about the transport, not a reading of the cost block above it.
        lines.append(f"TRANSPORT RETRIES  {retries}")
        lines.append("")
    # The one number that stays absent, with its reason attached. The item
    # tally above is an observation about a frozen checklist; this would be an
    # estimate of an open question, invented by the thing being measured.
    shadowed = _shadowed_oracle_lines(conn, run_id)
    if shadowed:
        # Above DISTANCE TO GOAL rather than after it: that line is the
        # rendering's last word by design, and an open run's reader stops
        # there.
        lines.extend(shadowed)
        lines.append("")
    lines.append("DISTANCE TO GOAL  unknown (an open run has no denominator)")
    return "\n".join(lines) + "\n"


def render_progress(
    conn: sqlite3.Connection,
    *,
    now: float | None = None,
    git_root: str | None = None,
    full: bool = False,
) -> str:
    """Render the latest run's progress report, dispatching on ``run.mode``.

    ``now`` is injectable for window arithmetic in tests; ``git_root=None``
    omits the last-commit *and* the liveness line rather than probing a repo
    or a pid file that may not exist. It is the run root either way — the
    same directory holds ``.git`` and ``.plimsoll``.
    """
    if now is None:
        now = time.time()
    run = _latest_run(conn)
    # Either signal is enough, and neither is redundant: `run.started` is what
    # the loop declares, a heartbeat is what it leaves behind, and a run that
    # has produced one of them without the other still has a loop. The
    # preamble is the state with neither.
    started = loop_started(conn, run["id"]) or (
        git_root is not None
        and detached.last_heartbeat(events_path(git_root), run["id"]) is not None
    )
    alive = (
        None
        if git_root is None
        else loop_liveness(run, git_root, now, started=started, conn=conn)[0]
    )
    if run["mode"] == "open":
        return _render_open(conn, run, now, git_root, alive, full, started)
    return _render_closed(conn, run, now, git_root, alive, full, started)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    full = "--full" in argv
    positional = [a for a in argv if a != "--full"]
    if len(positional) != 1:
        print("usage: python -m plimsoll.progress <root> [--full]", file=sys.stderr)
        return 1
    root = positional[0]
    path = db_path(root)
    # Fail loudly (SPEC §7): a monitor that cannot reach the state it watches
    # is a failed monitor, not a quiet one.
    if not path.exists():
        print(f"progress: FAIL — no state database at {path}", file=sys.stderr)
        return 1
    conn = open_db(root)
    try:
        report = render_progress(conn, git_root=root, full=full)
    except LookupError as exc:
        print(f"progress: FAIL — {exc} ({path})", file=sys.stderr)
        return 1
    finally:
        conn.close()
    print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
