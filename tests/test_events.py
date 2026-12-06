"""Tests for the SCHEMA.md §3 event stream (core-plan item 4)."""

import json
import multiprocessing
import os
import sqlite3
import time

import pytest

from plimsoll.db import open_db
from plimsoll.events import (
    EVENT_TYPES,
    CorruptStream,
    append_event,
    events_path,
    read_events,
)

RUN_ID = "r_000000000001"


def _insert_run(conn, run_id=RUN_ID):
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux', 'faux-1', 0)",
        (run_id,),
    )
    conn.commit()


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    _insert_run(conn)
    yield conn, events_path(tmp_path)
    conn.close()


def test_registry_holds_39_types():
    # SCHEMA.md §3's table has 28 rows (pricing.unknown_model added by 1b-15,
    # run.exhausted by v12, verify.amended by v13, plan.refused by v17,
    # acceptance.ran by v21, memory.contradicted by v22, growth.turn by
    # v23, acceptance.baseline/amended/rechecked by v24, step.model by
    # v26, verify.shadowed by v27, and memo.recorded by v30); three
    # rows carry a type
    # pair (29 strings), plus
    # loop.heartbeat added by core-plan #16b and scope.exceeded by
    # core-plan-1b 1b-4, both after SCHEMA.md was written. That made 37;
    # step.quiet and step.stopped (v31, 2026-12-06) make 39.
    assert len(EVENT_TYPES) == 39
    assert len(set(EVENT_TYPES)) == 39


def test_all_registry_types_accepted(env):
    conn, path = env
    for t in EVENT_TYPES:
        append_event(conn, path, RUN_ID, t)
    events = read_events(path)
    assert [e["type"] for e in events] == list(EVENT_TYPES)
    (count,) = conn.execute("SELECT COUNT(*) FROM event").fetchone()
    assert count == len(EVENT_TYPES)


def test_unknown_type_rejected_by_writer(env):
    conn, path = env
    with pytest.raises(ValueError, match="unknown event type"):
        append_event(conn, path, RUN_ID, "run.exploded")
    assert not path.exists()


def test_unknown_type_rejected_by_table_check(env):
    conn, _ = env
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO event (run_id, seq, ts, type) VALUES (?, 0, 't', 'nope')",
            (RUN_ID,),
        )


def test_envelope_fields(env):
    conn, path = env
    append_event(conn, path, RUN_ID, "run.started", data={"mode": "closed"})
    line = path.read_text().splitlines()[0]
    obj = json.loads(line)
    assert list(obj) == ["ts", "run_id", "seq", "type", "item_id", "data"]
    assert obj["seq"] == 0
    assert obj["item_id"] is None
    assert obj["data"] == {"mode": "closed"}
    assert obj["ts"].endswith("Z")


def test_file_lines_equal_table_rows(env):
    conn, path = env
    for i, t in enumerate(["run.started", "item.claimed", "verify.ran"]):
        append_event(conn, path, RUN_ID, t, item_id=f"i_{i}", data={"n": i})
    file_rows = [
        (e["run_id"], e["seq"], e["type"], e["item_id"]) for e in read_events(path)
    ]
    table_rows = conn.execute(
        "SELECT run_id, seq, type, item_id FROM event ORDER BY seq"
    ).fetchall()
    assert file_rows == [tuple(r) for r in table_rows]
    assert len(file_rows) == 3


def test_seq_is_per_run(env):
    conn, path = env
    _insert_run(conn, "r_000000000002")
    assert append_event(conn, path, RUN_ID, "run.started") == 0
    assert append_event(conn, path, "r_000000000002", "run.started") == 0
    assert append_event(conn, path, RUN_ID, "run.ended") == 1


def _worker(root, run_id, n_events):
    conn = open_db(root)
    path = events_path(root)
    for _ in range(n_events):
        attempt = 0
        while True:
            try:
                append_event(
                    conn, path, run_id, "watcher.heartbeat", data={"pid": os.getpid()}
                )
                break
            except sqlite3.OperationalError:
                # Database locked past busy_timeout. This used to spin with no
                # backoff ("retry, not sleep"), which is self-defeating: four
                # processes at full CPU contending for one write lock make the
                # contention they are waiting on worse. Idle it finished in
                # under a second; on a box also running a delegate session it
                # exceeded the 120s join below, twice in a row, and blocked
                # run r_b2c588921361 at the retry limit on 2026-08-01.
                #
                # The backoff is capped low on purpose. The invariant under
                # test is that concurrent writers produce a gap-free seq, and
                # that needs real contention — 4 workers x 25 events still
                # collide constantly. What it no longer does is burn a core
                # while colliding.
                attempt += 1
                time.sleep(min(0.001 * attempt, 0.05))
    conn.close()


def test_seq_gap_free_under_concurrent_writers(tmp_path):
    conn = open_db(tmp_path)
    _insert_run(conn)
    conn.close()

    workers, per_worker = 4, 25
    procs = [
        multiprocessing.Process(target=_worker, args=(tmp_path, RUN_ID, per_worker))
        for _ in range(workers)
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=120)
        # Distinguish "still running" from "exited non-zero". A bare
        # `assert p.exitcode == 0` reports `None != 0` on a timeout, which
        # reads like a crash and sent the first diagnosis of this failure
        # looking for a bug in append_event.
        assert not p.is_alive(), (
            f"worker {p.pid} still running after 120s: the writers are"
            " contending, not crashed"
        )
        assert p.exitcode == 0

    total = workers * per_worker
    conn = open_db(tmp_path)
    seqs = [s for (s,) in conn.execute("SELECT seq FROM event ORDER BY seq")]
    conn.close()
    assert seqs == list(range(total))

    events = read_events(events_path(tmp_path))  # raises on any gap or disorder
    assert [e["seq"] for e in events] == list(range(total))


def test_truncated_stream_reported_not_read_as_empty(env):
    conn, path = env
    for t in ["run.started", "item.claimed", "verify.ran"]:
        append_event(conn, path, RUN_ID, t)
    raw = path.read_bytes()
    path.write_bytes(raw[: len(raw) - 20])  # chop mid final line, no newline
    with pytest.raises(CorruptStream) as exc:
        read_events(path)
    assert any("truncated" in p for p in exc.value.problems)
    assert [e["type"] for e in exc.value.events] == ["run.started", "item.claimed"]


def test_malformed_line_reported(env):
    conn, path = env
    append_event(conn, path, RUN_ID, "run.started")
    with path.open("a") as fh:
        fh.write("{not json}\n")
    append_event(conn, path, RUN_ID, "run.ended")
    with pytest.raises(CorruptStream) as exc:
        read_events(path)
    assert any("malformed" in p for p in exc.value.problems)


def test_seq_gap_reported(env):
    _, path = env
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {"ts": "t", "run_id": RUN_ID, "seq": 0, "type": "run.started", "item_id": None, "data": {}},
        {"ts": "t", "run_id": RUN_ID, "seq": 2, "type": "run.ended", "item_id": None, "data": {}},
    ]
    path.write_text("".join(json.dumps(x) + "\n" for x in lines))
    with pytest.raises(CorruptStream) as exc:
        read_events(path)
    assert any("expected seq 1" in p for p in exc.value.problems)


def test_seq_duplicate_reported(env):
    """The orphan-line window (SCHEMA.md §3, 2026-08-09 amendment): an append
    that dies between its file write and its COMMIT leaves a line whose seq
    the next writer reallocates. The repeat must be refused like a gap, not
    read as one event happening twice."""
    _, path = env
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {"ts": "t", "run_id": RUN_ID, "seq": 0, "type": "run.started", "item_id": None, "data": {}},
        {"ts": "t", "run_id": RUN_ID, "seq": 1, "type": "verify.ran", "item_id": None, "data": {}},
        {"ts": "t", "run_id": RUN_ID, "seq": 1, "type": "run.ended", "item_id": None, "data": {}},
    ]
    path.write_text("".join(json.dumps(x) + "\n" for x in lines))
    with pytest.raises(CorruptStream) as exc:
        read_events(path)
    assert any("expected seq 2, saw 1" in p for p in exc.value.problems)


def test_missing_or_empty_file_is_genuinely_quiet(tmp_path):
    assert read_events(tmp_path / "nope.jsonl") == []
    empty = tmp_path / "empty.jsonl"
    empty.touch()
    assert read_events(empty) == []


def test_rejected_append_leaves_no_trace(env):
    conn, path = env
    append_event(conn, path, RUN_ID, "run.started")
    with pytest.raises(sqlite3.IntegrityError):
        # FK violation: run does not exist. Neither table nor file may grow.
        append_event(conn, path, "r_nonexistent", "run.started")
    (count,) = conn.execute("SELECT COUNT(*) FROM event").fetchone()
    assert count == 1
    assert len(read_events(path)) == 1
