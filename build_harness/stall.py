"""Stall detection — the SPEC.md §3 signal, never a stop (core-plan #20).

An unbounded open run needs an honest answer to *is this going anywhere?*
SPEC.md §3's window rule: over the last N completed attempts, "nothing
established, no approach ruled out, frontier not narrowed → stalled". Here
that reads, over the event stream (the only record whose ordering survives a
fixed test clock):

- **a result** is a ``finding.recorded`` event (either status — ruling an
  approach out IS progress; it narrows the search), or an
  ``item.state_changed`` whose parsed ``to`` is ``done`` or ``abandoned``
  (the frontier narrowed: the open-item count dropped);
- the run is **stalled** when at least ``window`` attempts have completed
  and no result landed since the first attempt of that window completed.

Detection, not stopping (SPEC.md §3): ``check_stall`` emits
``stall.detected`` with what was tried and returns; it never ends the run.
Whether "three stalled windows and $400" means keep going is the operator's
judgement — the harness owes only that the judgement is possible. The check
runs after every completed attempt, so a run that stays dry keeps saying so
— the loudest form available; the watcher (#17) dedupes its STALL alert per
run, so repetition costs nothing downstream.

Reads the event table, writes one event; no clock — ordering comes from
``seq``, which is what makes the faux-backend runs (fixed timestamp
everywhere) still able to tell "before" from "after".
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from build_harness.events import append_event

# SPEC.md §3 leaves N to the loop; three dry attempts is the smallest window
# that cannot be a single unlucky probe plus its retry.
DEFAULT_STALL_WINDOW = 3

_NARROWING_STATES = ("done", "abandoned")


def _is_result(event: dict) -> bool:
    """A result: a finding landed, or the frontier narrowed (field-parsed —
    a free-text reason mentioning 'done' must not matter)."""
    if event["type"] == "finding.recorded":
        return True
    return (
        event["type"] == "item.state_changed"
        and event["data"].get("to") in _NARROWING_STATES
    )


def check_stall(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    window: int = DEFAULT_STALL_WINDOW,
) -> dict | None:
    """Emit ``stall.detected`` if the last ``window`` attempts were dry.

    Returns the event's data ``{window, items_since_result, tried}`` when the
    stall fired, else ``None``. ``items_since_result`` counts completed
    attempts since the last result anywhere in the stream (it can exceed the
    window); ``tried`` is the ordered, deduplicated statements of the items
    attempted inside the window — the "with what has been tried" SPEC.md §3
    requires the signal to carry.
    """
    events = [
        {"seq": seq, "type": type_, "item_id": item_id, "data": json.loads(data)}
        for seq, type_, item_id, data in conn.execute(
            "SELECT seq, type, item_id, data FROM event WHERE run_id = ?"
            " ORDER BY seq",
            (run_id,),
        )
    ]
    ended = [e for e in events if e["type"] == "attempt.ended"]
    if len(ended) < window:
        return None

    # Everything after the window's first completed attempt: results an
    # attempt produces (the done transition, a recorded finding) land after
    # its attempt.ended, so this span holds exactly the window's yield.
    boundary = ended[-window]["seq"]
    if any(_is_result(e) for e in events if e["seq"] > boundary):
        return None

    last_result_seq = max((e["seq"] for e in events if _is_result(e)), default=-1)
    items_since_result = sum(1 for e in ended if e["seq"] > last_result_seq)

    tried_ids: list[str] = []
    for e in ended[-window:]:
        if e["item_id"] is not None and e["item_id"] not in tried_ids:
            tried_ids.append(e["item_id"])
    tried = [
        statement
        for iid in tried_ids
        for (statement,) in conn.execute(
            "SELECT statement FROM item WHERE id = ?", (iid,)
        )
    ]

    data = {
        "window": window,
        "items_since_result": items_since_result,
        "tried": tried,
    }
    append_event(conn, path, run_id, "stall.detected", data=data)
    return data
