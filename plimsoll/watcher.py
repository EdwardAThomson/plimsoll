"""Watcher — a separate process over the event stream (core-plan #17).

The watcher is the harness's monitor, not a participant: it holds no database
handle (SCHEMA.md §3 — the events file exists precisely so consumers need
none) and never writes run state. Everything it reports derives from
``.plimsoll/events.jsonl``, including BLOCKED(sticky), which is reconstructed
as ``blocked.raised`` with ``data.block_kind == "sticky"`` minus a later
``blocked.cleared`` for the same item — a field match, per §3 rule 3, never a
comparison against a rendered status string.

Alert kinds: ``FAIL`` (an item entered ``failed``), ``STALL``
(``stall.detected``), ``BLOCKED`` (a sticky block still standing),
``EXHAUSTED`` (``run.exhausted``: the queue has nothing runnable and will not
have, unaided), ``ENDED`` (``run.ended``, detail from the parsed
``end_reason`` field), ``SILENT`` (no event — ``loop.heartbeat`` included —
within the TTL for a run that has not ended), and ``UNREADABLE``: the negative
control. A watcher that cannot read the stream — malformed line, truncated
tail, a ``seq`` gap, a permission error — alerts on the same channel as
everything else; it never resolves damage to quiet, and it does not trust a
damaged stream's partial contents for quiet-vs-alive judgments.

``EXHAUSTED`` is the alert run ``r_8d33e3b4185c`` needed and nothing had.
That run parked one item at 01:40, twenty-one minutes in, with five behind
it, and `lifecycle._record_exhausted` recorded it correctly three ways; the
operator read it at 11:00 because no alert kind matched. ``SILENT`` would
have fired eventually, on the accident of the heartbeat stopping and only
after a TTL, which is the right answer by the wrong route.

``QUIET`` and ``STOPPED`` (2026-12-06, schema v31) are the two alerts about
the inside of a step, which until then the stream could not see at all:
between two step boundaries it carried a heartbeat and nothing else, so a step
wedged on one command for fifteen minutes and a step working normally for
fifty looked the same from here. ``QUIET`` is ``step.quiet``: a running
delegate step whose stream has gone silent, or which has been inside one tool
call too long (`plimsoll/supervise.py` holds both thresholds). The step is
still running when it fires, which is the point: it is the alert that lets an
operator look before the harness has to act. ``STOPPED`` is ``step.stopped``:
the harness did act. Both are raised once per event and not once per item,
because a second quiet stretch in the same item is new information and the
first alert's key would swallow it (`_key`).

There is deliberately no standing alert for ``blocked(dependency)``, and
SPEC.md §7's alert set (``BLOCKED(sticky)``) still says what it means. A
dependency block is the recoverable class: `queue.promote_ready` clears it as
soon as the dependency lands, so alerting on each one would fire on healthy
runs, and "an alarm that shows on healthy runs is wallpaper within a day"
(`progress._alarms`). The dependency block that is *not* recoverable, the
breaker's park at the retry limit (`queue.record_failure`) which
`promote_ready` refuses to promote while the counter is at the limit, is
already alerted twice over without a new kind: at its cause, because the item
passes through ``failed`` first and that is ``FAIL``; and at its consequence,
because a park that leaves nothing runnable is exactly what emits
``run.exhausted``. The condition that matters is a block still standing when
the queue has nothing else to do, and that condition has its own event.

The watcher emits its own liveness proof so something can watch the watcher.
It cannot use ``append_event`` (that needs the database connection it is
forbidden, and a second writer on the run's seq counter is exactly the
interleaving the run lock exists to prevent), so it appends
``watcher.heartbeat`` envelopes to its own stream, ``.plimsoll/watcher.jsonl``
— same envelope shape, stream id ``watcher``, its own contiguous ``seq`` from
0, readable and validated by the same ``read_events``. Absence or staleness
of that file is itself an alerting condition for whoever supervises the
watcher (``watcher_heartbeat_status``).

Delivery is pluggable: ``--notify-cmd`` gets each alert as one JSON line on
stdin, so a log file, ntfy, or email is a shell snippet away and the harness
knows nothing about any of them. A notify command that itself fails is
reported and skipped — the watcher keeps watching.

Delivery is also, always, durable. Every alert is appended to
``.plimsoll/alerts.jsonl`` (``--alert-log``) before it is handed onward, so
an operator who configured nothing still has the record in the morning and a
``--notify-cmd`` that silently drops its input cannot lose it. An unwritable
alert log is itself a delivery problem, reported on stderr like any other.

``--until-pid`` is how a watcher spawned beside a run stops when the run
does. Loop mode ends on an ``ENDED`` alert, but a run can end without ever
writing ``run.ended``: an exhausted run stays open by design and its loop
process simply exits, as do ``paused``, ``budget_exhausted`` and a SIGKILL.
So the watcher also watches the loop's pid (``detached.pid_alive``, which
counts a zombie as dead) and, on the first pass where it is gone, scans once
more (the loop is dead, so the stream is final), delivers, and exits. A
supervisor left running for days against a corpse is its own false signal.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from plimsoll.db import ensure_state_dir, state_dir
from plimsoll.events import CorruptStream, events_path, read_events

__all__ = [
    "ALERTS_FILENAME",
    "ALERT_KINDS",
    "WATCHER_FILENAME",
    "WATCHER_STREAM_ID",
    "alerts_path",
    "beat",
    "deliver",
    "scan",
    "watcher_heartbeat_status",
    "watcher_path",
]

ALERT_KINDS = (
    "FAIL",
    "STALL",
    "BLOCKED",
    "EXHAUSTED",
    "ENDED",
    "SILENT",
    "UNREADABLE",
    "QUIET",
    "STOPPED",
)

WATCHER_FILENAME = "watcher.jsonl"
WATCHER_STREAM_ID = "watcher"

# One alert per line, the same JSONL the two event streams use, and named for
# what it holds rather than for who wrote it: `events.jsonl` is the run's,
# `watcher.jsonl` is the watcher's liveness, `alerts.jsonl` is what was
# raised. It is deliberately not an event stream: an alert has no `seq` and
# no place in the run's ordering, and `read_events` would rightly refuse it,
# so it does not join `.plimsoll/`'s two validated streams.
ALERTS_FILENAME = "alerts.jsonl"


def watcher_path(root: str | Path) -> Path:
    """The watcher's own heartbeat stream for a worktree rooted at ``root``."""
    return state_dir(root) / WATCHER_FILENAME


def alerts_path(root: str | Path) -> Path:
    """Where every alert lands by default, whatever else it is delivered to."""
    return state_dir(root) / ALERTS_FILENAME


def _iso(now: float) -> str:
    return (
        datetime.fromtimestamp(now, UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _ts_epoch(event: dict) -> float:
    return datetime.fromisoformat(event["ts"]).timestamp()


def _alert(
    kind: str,
    run_id: str | None,
    item_id: str | None,
    detail: str,
    data: dict,
) -> dict:
    return {
        "kind": kind,
        "run_id": run_id,
        "item_id": item_id,
        "detail": detail,
        "data": data,
    }


def _key(alert: dict) -> tuple:
    """What makes two alerts the same alert, for raising each one once.

    Kind, run and item, which is what it always was, plus the ``seq`` of the
    event behind it for the kinds that carry one. Only ``QUIET`` and
    ``STOPPED`` do. The others are standing conditions and one alert per item
    is right for them; those two are occurrences, and an item whose EXECUTE
    goes quiet after its PREPARE already did is not repeating itself.
    """
    return (alert["kind"], alert["run_id"], alert["item_id"], alert.get("seq"))


def _quiet_detail(item_id: str | None, data: dict) -> str:
    """One line an operator can act on, from the parsed ``step.quiet`` fields."""
    step = data.get("step")
    if data.get("signal") == "tool_call":
        tool = data.get("tool") or "a tool"
        what = f" ({data['tool_input']})" if data.get("tool_input") else ""
        return (
            f"item {item_id} {step}: one {tool} call has been running for"
            f" {data.get('tool_running_s')}s{what}. The step is still running"
        )
    return (
        f"item {item_id} {step}: no stream event for {data.get('quiet_s')}s and"
        " no tool call in flight. The step is still running"
    )


# --- scanning ---------------------------------------------------------------


def scan(
    root: str | Path,
    *,
    run_id: str | None = None,
    now: float,
    silent_ttl_s: float,
) -> list[dict]:
    """One pass over the event stream; returns the standing alerts.

    Pure over its inputs — ``now`` is injected, nothing is written. A stream
    the watcher cannot read or cannot trust (``CorruptStream`` covers the
    ``seq``-gap case; ``OSError`` the permission case) yields a single
    ``UNREADABLE`` alert and the scan stops there: partial contents of a
    damaged stream must not be used to conclude a run is quiet or alive.
    """
    path = events_path(root)
    try:
        events = read_events(path)
    except CorruptStream as exc:
        return [
            _alert(
                "UNREADABLE",
                None,
                None,
                f"event stream damaged: {'; '.join(exc.problems)}",
                {"problems": exc.problems},
            )
        ]
    except OSError as exc:
        return [
            _alert(
                "UNREADABLE",
                None,
                None,
                f"cannot read {path}: {exc}",
                {"error": str(exc)},
            )
        ]

    by_run: dict[str, list[dict]] = {}
    for event in events:
        if run_id is not None and event["run_id"] != run_id:
            continue
        by_run.setdefault(event["run_id"], []).append(event)

    alerts: list[dict] = []
    for rid, run_events in by_run.items():
        ended: dict | None = None
        exhausted: dict | None = None
        sticky: dict[str, dict] = {}
        for event in run_events:
            etype, data = event["type"], event["data"]
            if etype == "item.state_changed" and data.get("to") == "failed":
                # Field match on the parsed ``to`` — a free-text reason that
                # happens to contain "failed" (or parens) must not matter.
                alerts.append(
                    _alert(
                        "FAIL",
                        rid,
                        event["item_id"],
                        f"item {event['item_id']} failed: {data.get('reason', '')}",
                        data,
                    )
                )
            elif etype == "stall.detected":
                alerts.append(
                    _alert("STALL", rid, event["item_id"], "stall detected", data)
                )
            elif etype == "step.quiet":
                # Not suppressed when the step later ends: by then the
                # operator's chance to look has passed either way, and the
                # alert is the record that there was one.
                alert = _alert(
                    "QUIET",
                    rid,
                    event["item_id"],
                    _quiet_detail(event["item_id"], data),
                    data,
                )
                alert["seq"] = event["seq"]
                alerts.append(alert)
            elif etype == "step.stopped":
                alert = _alert(
                    "STOPPED",
                    rid,
                    event["item_id"],
                    f"item {event['item_id']} {data.get('step')} was stopped by"
                    f" the harness: {data.get('reason', '')}",
                    data,
                )
                alert["seq"] = event["seq"]
                alerts.append(alert)
            elif etype == "blocked.raised" and data.get("block_kind") == "sticky":
                sticky[event["item_id"]] = data
            elif etype == "blocked.cleared":
                sticky.pop(event["item_id"], None)
            elif etype == "run.exhausted":
                # The last one, not the first: an operator who unblocked and
                # resumed can exhaust the queue again, and the alert must
                # carry the current parked set rather than the first one.
                exhausted = event
            elif etype == "run.ended":
                ended = event
        for item_id, data in sticky.items():
            alerts.append(
                _alert(
                    "BLOCKED",
                    rid,
                    item_id,
                    f"item {item_id} blocked (sticky): {data.get('reason', '')}",
                    data,
                )
            )
        if exhausted is not None and ended is None:
            # Suppressed once the run has ended, on `progress._alarms`'
            # reasoning: a finished run's history is not an emergency, and the
            # ending (operator_stopped, most often, resolving the halt) is
            # itself an alert. Every field comes off the parsed event, which
            # already carries what an operator has to act on: which items are
            # parked, with their ordinals, how many wait behind them, and the
            # done/total the halt froze.
            data = exhausted["data"]
            parked = data.get("blocked") or []
            names = ", ".join(parked) or "none recorded"
            alerts.append(
                _alert(
                    "EXHAUSTED",
                    rid,
                    None,
                    f"queue exhausted: {data.get('items_done')} of"
                    f" {data.get('items_total')} done, blocked on {names},"
                    f" {data.get('waiting_on_blocked')} item(s) waiting behind"
                    " them. Nothing further happens unaided; see BLOCKED.md",
                    data,
                )
            )
        if ended is not None:
            # The parsed field, never the rendered string: a decorated
            # free-text elsewhere in data must not change what ENDED reports.
            alerts.append(
                _alert(
                    "ENDED",
                    rid,
                    None,
                    f"run ended: {ended['data'].get('end_reason')}",
                    ended["data"],
                )
            )
        else:
            newest = max(_ts_epoch(event) for event in run_events)
            if now - newest > silent_ttl_s:
                alerts.append(
                    _alert(
                        "SILENT",
                        rid,
                        None,
                        f"no events for {int(now - newest)}s"
                        f" (ttl {int(silent_ttl_s)}s)",
                        {
                            "last_event_ts": _iso(newest),
                            "silent_for_s": int(now - newest),
                        },
                    )
                )

    seen: set[tuple] = set()
    deduped: list[dict] = []
    for alert in alerts:
        key = _key(alert)
        if key not in seen:
            seen.add(key)
            deduped.append(alert)
    return deduped


# --- delivery ---------------------------------------------------------------


def deliver(
    alerts: list[dict],
    notify_cmd: str | None = None,
    *,
    alert_log: str | Path | None = None,
) -> list[str]:
    """Hand each alert onward; return the delivery problems (empty = clean).

    With ``notify_cmd``, each alert goes as one JSON line on the command's
    stdin — the command decides what an alert becomes. Without one, alerts
    print to stdout. A notify command that exits nonzero or cannot be run is
    recorded and skipped: the monitor fails loudly but keeps watching.

    ``alert_log`` is written first and regardless, because it is the only
    delivery that survives the operator being asleep, the notify command
    being misconfigured, and this process exiting. A log that cannot be
    written is a delivery problem like any other, never a silent one.
    """
    problems: list[str] = []
    for alert in alerts:
        line = json.dumps(alert, sort_keys=True) + "\n"
        if alert_log is not None:
            try:
                _append_line(alert_log, line)
            except OSError as exc:
                problems.append(f"alert log {alert_log} unwritable: {exc}")
        if notify_cmd is None:
            sys.stdout.write(line)
            continue
        try:
            result = subprocess.run(notify_cmd, shell=True, input=line.encode())
        except OSError as exc:
            problems.append(f"notify-cmd failed to run: {exc}")
            continue
        if result.returncode != 0:
            problems.append(
                f"notify-cmd exited {result.returncode}"
                f" for {alert['kind']} alert"
            )
    for problem in problems:
        print(f"watcher: {problem}", file=sys.stderr)
    return problems


# --- the watcher's own heartbeat --------------------------------------------


def _append_line(path: str | Path, line: str) -> None:
    """One ``O_APPEND`` write of one line: the only writing this module does.

    ``O_APPEND`` because two watchers (or a watcher and a rotating reader)
    must not be able to interleave half-lines, and because the file has to be
    tailable while it is being written.
    """
    path = Path(path)
    ensure_state_dir(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode())
    finally:
        os.close(fd)


def beat(root: str | Path, *, now: float, pid: int | None = None) -> int:
    """Append one ``watcher.heartbeat`` to the watcher's stream; return its seq.

    The stream reuses the common envelope with stream id ``watcher`` and its
    own contiguous ``seq`` from 0, so ``read_events`` validates it exactly
    like the run stream. One watcher per worktree is the operator's rule;
    this module does not arbitrate concurrent watchers.
    """
    path = watcher_path(root)
    beats = [
        event
        for event in read_events(path)
        if event["run_id"] == WATCHER_STREAM_ID
    ]
    seq = beats[-1]["seq"] + 1 if beats else 0
    envelope = {
        "ts": _iso(now),
        "run_id": WATCHER_STREAM_ID,
        "seq": seq,
        "type": "watcher.heartbeat",
        "item_id": None,
        "data": {"pid": pid if pid is not None else os.getpid()},
    }
    _append_line(path, json.dumps(envelope, separators=(",", ":")) + "\n")
    return seq


def watcher_heartbeat_status(
    root: str | Path, *, now: float, ttl_s: float
) -> str:
    """``'fresh'`` / ``'stale'`` / ``'missing'`` — the watch-the-watcher probe.

    Mirrors ``detached.heartbeat_status``: a watcher whose last beat aged past
    ``ttl_s`` is *stale*, never quiet; one that never beat is ``'missing'``.
    A corrupt watcher stream raises rather than passing as quiet.
    """
    beats = [
        event
        for event in read_events(watcher_path(root))
        if event["run_id"] == WATCHER_STREAM_ID
    ]
    if not beats:
        return "missing"
    return "fresh" if now - _ts_epoch(beats[-1]) <= ttl_s else "stale"


# --- CLI --------------------------------------------------------------------


def _pid_alive(pid: int) -> bool:
    """``detached.pid_alive``, imported here rather than at module scope.

    Function-level because ``detached`` pulls in the loop's whole module
    graph (lifecycle, the executors, the backends) and the watcher is a
    monitor, not a participant: it keeps the two-module surface its docstring
    claims and takes the weight only on the one path that probes a pid.

    Reused rather than reimplemented because the zombie case is the whole
    subtlety: ``kill(pid, 0)`` succeeds on a process that has exited and not
    been reaped, and a watcher that read that as "still running" would sit
    through exactly the ending it exists to report.
    """
    from plimsoll.detached import pid_alive

    return pid_alive(pid)


def main(argv: list[str] | None = None) -> int:
    """Beat, scan, deliver — once or on an interval.

    Exits 0 even when the scan alerts: an alerting scan is a working watcher,
    not a failed one. In loop mode an alert fires once per standing condition
    (keyed by kind/run/item), not once per poll, and an ``ENDED`` alert ends
    the watch, as does the death of ``--until-pid``'s process. The process
    boundary is where wall-clock time is read, and where the pid is probed;
    ``scan`` itself stays parameterized on ``now``.
    """
    parser = argparse.ArgumentParser(prog="python -m plimsoll.watcher")
    parser.add_argument("root", help="worktree root whose .plimsoll/ to watch")
    parser.add_argument("--run-id", default=None, help="watch one run only")
    parser.add_argument(
        "--notify-cmd",
        default=None,
        help="shell command fed each alert as one JSON line on stdin",
    )
    parser.add_argument(
        "--ttl-s",
        type=float,
        default=900.0,
        help="SILENT threshold: max quiet seconds before a live run alerts",
    )
    parser.add_argument(
        "--alert-log",
        default=None,
        help="append every alert here as one JSON line. Default:"
        f" .plimsoll/{ALERTS_FILENAME} under the watched root, so an operator"
        " who configured nothing still has the record. Pass an empty string"
        " to write no log at all",
    )
    parser.add_argument(
        "--interval-s", type=float, default=60.0, help="poll interval (loop mode)"
    )
    parser.add_argument(
        "--until-pid",
        type=int,
        default=None,
        help="the loop process to outlive by exactly one scan: when it is"
        " gone, scan a final time (the stream is now final), deliver, and"
        " exit. A run can end without writing run.ended (an exhausted run"
        " stays open by design), so ENDED alone would leave a watcher"
        " running for days against a dead run",
    )
    parser.add_argument(
        "--once", action="store_true", help="one beat + scan + deliver, then exit"
    )
    args = parser.parse_args(argv)

    alert_log: str | Path | None = (
        alerts_path(args.root) if args.alert_log is None else args.alert_log or None
    )

    delivered: set[tuple] = set()
    while True:
        now = time.time()
        # Probed before the scan, never after: a loop that dies between the
        # two would otherwise have its last events read by a pass that then
        # decides to keep going, and the pass that finally saw it gone would
        # be a second scan of the same final stream. Gone first, then the
        # scan that follows is the last one and has everything.
        final = args.until_pid is not None and not _pid_alive(args.until_pid)
        beat(args.root, now=now)
        alerts = scan(
            args.root, run_id=args.run_id, now=now, silent_ttl_s=args.ttl_s
        )
        fresh = [a for a in alerts if _key(a) not in delivered]
        delivered.update(_key(a) for a in fresh)
        deliver(fresh, args.notify_cmd, alert_log=alert_log)
        if args.once or final or any(a["kind"] == "ENDED" for a in alerts):
            return 0
        time.sleep(args.interval_s)


if __name__ == "__main__":
    raise SystemExit(main())
