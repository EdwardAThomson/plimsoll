"""Event stream: SCHEMA.md §3 — ``.plimsoll/events.jsonl`` and the ``event`` table.

The table is the source of truth; the file is the tail-able projection so
``progress`` and the watcher need no database handle. Both carry the same
records under the common envelope ``{ts, run_id, seq, type, item_id, data}``.

Write ordering: ``append_event`` allocates ``seq`` and inserts the row inside
one IMMEDIATE transaction, appends the file line while that write lock is still
held, then commits. Holding the lock across the file append serializes writers,
so file line order always matches ``seq`` order — committing first and
appending after would let two writers interleave their appends out of order.
The crash window this buys is one orphan tail line (file written, commit lost),
which a later file/table comparison can see and re-heal; the reverse ordering
would instead silently misorder a healthy stream.

Reading: per §3 rule 1 and the §10 negative control, a consumer must be able to
tell "nothing happened" from "I stopped receiving". ``read_events`` therefore
raises ``CorruptStream`` — carrying every problem found plus the events it did
parse — on a malformed line, a truncated final line, or a ``seq`` gap. It never
returns a damaged stream as if it were quiet.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from plimsoll.db import (
    EVENT_TYPES,
    LEGACY_STATE_DIR,
    STATE_DIR,
    ensure_state_dir,
    state_dir,
)

__all__ = [
    "EVENT_TYPES",
    "EVENTS_FILENAME",
    "CorruptStream",
    "append_event",
    "events_path",
    "read_events",
]

EVENTS_FILENAME = "events.jsonl"

_REQUIRED_KEYS = frozenset({"ts", "run_id", "seq", "type", "item_id", "data"})


class CorruptStream(Exception):
    """The events file is damaged: malformed line, truncation, or seq gap.

    Carries ``problems`` (one string per defect, with line numbers) and
    ``events`` (everything that did parse), so a caller can still show partial
    history — but only after being told the stream is not to be trusted.
    """

    def __init__(self, problems: list[str], events: list[dict]):
        super().__init__("; ".join(problems))
        self.problems = problems
        self.events = events


def events_path(root: str | Path) -> Path:
    """The events file path for a run rooted at ``root``."""
    return state_dir(root) / EVENTS_FILENAME


def _now_iso() -> str:
    return (
        datetime.now(UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def append_event(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    type: str,
    *,
    item_id: str | None = None,
    data: dict | None = None,
) -> int:
    """Append one event to the table and the file; return its ``seq``.

    Requires a connection with no open transaction: seq allocation, the row
    insert, and the file append all happen under one IMMEDIATE transaction so
    concurrent writers cannot produce gaps or misordered file lines.
    """
    if type not in EVENT_TYPES:
        raise ValueError(f"unknown event type {type!r}; not in SCHEMA.md §3 registry")
    if conn.in_transaction:
        raise ValueError("append_event needs a connection with no open transaction")

    payload = data if data is not None else {}
    ts = _now_iso()
    path = Path(path)
    if path.parent.name in (STATE_DIR, LEGACY_STATE_DIR):
        # Same self-ignoring rule as open_db: harness state never gets swept
        # into an item commit by the loop's ``git add -A``.
        ensure_state_dir(path.parent)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)

    conn.execute("BEGIN IMMEDIATE")
    try:
        (seq,) = conn.execute(
            "SELECT COALESCE(MAX(seq), -1) + 1 FROM event WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        conn.execute(
            "INSERT INTO event (run_id, seq, ts, type, item_id, data)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, seq, ts, type, item_id, json.dumps(payload, sort_keys=True)),
        )
        envelope = {
            "ts": ts,
            "run_id": run_id,
            "seq": seq,
            "type": type,
            "item_id": item_id,
            "data": payload,
        }
        line = (json.dumps(envelope, separators=(",", ":")) + "\n").encode()
        # One O_APPEND write per line: POSIX appends atomically, so concurrent
        # processes never interleave partial lines.
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return seq


def read_events(path: str | Path) -> list[dict]:
    """Parse the events file; raise ``CorruptStream`` on any damage.

    A missing or empty file is genuinely quiet and returns ``[]``. Anything
    else that is not a clean, gap-free stream — unparseable line, truncated
    final line, missing envelope fields, per-run ``seq`` not contiguous from
    0 — raises, with partial results attached to the exception.
    """
    path = Path(path)
    if not path.exists():
        return []
    text = path.read_bytes().decode("utf-8", errors="replace")
    if not text:
        return []

    complete = text.endswith("\n")
    lines = text.split("\n")
    if complete:
        lines = lines[:-1]

    events: list[dict] = []
    problems: list[str] = []
    for i, line in enumerate(lines, start=1):
        last = i == len(lines)
        if not line.strip():
            problems.append(f"line {i}: blank line in append-only stream")
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            if last and not complete:
                problems.append(f"line {i}: truncated final line")
            else:
                problems.append(f"line {i}: malformed JSON")
            continue
        if not isinstance(obj, dict) or not _REQUIRED_KEYS <= obj.keys():
            problems.append(f"line {i}: missing envelope fields")
            continue
        events.append(obj)

    # seq must be contiguous from 0 per run, in file order. The file is the
    # complete append-only history, so a gap — at the head or anywhere else —
    # means events were lost, which is itself an alerting condition. A
    # duplicate means an append died between its file write and its COMMIT
    # and the seq was reallocated (SCHEMA.md §3, 2026-08-09 amendment): the
    # repeat's predecessor is an orphan line whose row rolled back, so it is
    # refused for the same reason a gap is.
    next_seq: dict[str, int] = {}
    for obj in events:
        rid, seq = obj["run_id"], obj["seq"]
        expected = next_seq.get(rid, 0)
        if seq != expected:
            problems.append(f"run {rid}: expected seq {expected}, saw {seq}")
        next_seq[rid] = seq + 1

    if problems:
        raise CorruptStream(problems, events)
    return events
