"""A failed verify records what it said, not only a fingerprint of it.

`receipt` stored `output_sha256` and never the output. That proves two runs of
a command produced identical text, and answers none of the question an operator
actually has, which is why it failed.

Item i_d425db3b8fee of run r_b2c588921361 failed its verify four times on
2026-08-01, across three versions of the command. Diagnosing it produced two
confident wrong answers — load-related flakiness, then a busy-spin in a
concurrency test — both disproved by their own controls, and no error message
at any point, because there was no error message kept to read. For a project
whose whole argument is that evidence must be recorded rather than asserted,
storing a fingerprint of the evidence and discarding the evidence is the wrong
half to keep.

A bounded tail, not the whole stream: a full pytest run is megabytes and the
informative part of a failure is the end. The hash still covers the complete
output, so it remains the integrity claim; the tail is only for reading, and
`output_truncated` says which one you are holding.
"""

from __future__ import annotations

import hashlib

import pytest

from plimsoll import receipts
from plimsoll.db import open_db
from plimsoll.events import events_path

RUN_ID = "r_1234567890ab"
ITEM = "i_00000000000a"
VERIFY = "v_000000000001"
ATTEMPT = "a_000000000001"
NOW = 1_753_747_200


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux',"
            " 'faux-1', ?)",
            (RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " created_at) VALUES (?, ?, 0, 'do it', 'build', 'agent', 'verifying', ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command) VALUES (?, ?, 'pytest -q')",
            (VERIFY, ITEM),
        )
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at) VALUES (?, ?, 0, ?)",
            (ATTEMPT, ITEM, NOW),
        )
    yield conn, events_path(tmp_path)
    conn.close()


def _write(conn, path, output, exit_code=1, attempt=ATTEMPT):
    return receipts.write_receipt(
        conn,
        path,
        RUN_ID,
        item_id=ITEM,
        verify_cmd_id=VERIFY,
        attempt_id=attempt,
        command="pytest -q",
        exit_code=exit_code,
        duration_ms=100,
        output_sha256=hashlib.sha256(output.encode()).hexdigest(),
        tree_sha="deadbeef",
        assertion_count=None,
        negative_control_exit=None,
        ran_at=NOW,
        output=output,
    )


def _row(conn, rid):
    return conn.execute(
        "SELECT output_tail, output_truncated, output_sha256 FROM receipt"
        " WHERE id = ?",
        (rid,),
    ).fetchone()


def test_a_short_failure_is_kept_whole(env):
    conn, path = env
    failure = "FAILED tests/test_events.py::test_seq - assert 99 == 100"
    tail, truncated, _ = _row(conn, _write(conn, path, failure))
    assert tail == failure
    assert truncated == 0


def test_a_long_output_keeps_the_end(env):
    """pytest puts the summary last. The bet this makes is that the last 8000
    characters answer "why did this fail" more often than the first 8000."""
    conn, path = env
    noise = "." * 50_000
    verdict = "\nFAILED tests/test_x.py::test_y - TimeoutError\n1 failed, 687 passed"
    tail, truncated, _ = _row(conn, _write(conn, path, noise + verdict))
    assert tail.endswith(verdict)
    assert truncated == 1
    assert len(tail) == receipts.OUTPUT_TAIL_CHARS


def test_truncation_is_declared_not_inferred(env):
    """A clipped output that reads like a whole one is the same class of lie as
    a fabricated denominator: the reader cannot tell short from cut."""
    conn, path = env
    # A second receipt needs a second attempt: the id is derived from
    # (verify_cmd_id, attempt_id) and is deliberately not re-writable.
    with conn:
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at)"
            " VALUES ('a_000000000002', ?, 1, ?)",
            (ITEM, NOW),
        )
    exact = "x" * receipts.OUTPUT_TAIL_CHARS
    _, truncated, _ = _row(conn, _write(conn, path, exact))
    assert truncated == 0
    _, truncated, _ = _row(
        conn, _write(conn, path, exact + "y", attempt="a_000000000002")
    )
    assert truncated == 1


def test_the_hash_still_covers_the_whole_output(env):
    """The tail is for reading; the hash remains the integrity claim. If the
    hash silently became a hash of the tail, two runs producing different
    megabytes would start looking identical."""
    conn, path = env
    output = "y" * 40_000
    _, _, sha = _row(conn, _write(conn, path, output))
    assert sha == hashlib.sha256(output.encode()).hexdigest()
    assert sha != hashlib.sha256(output[-receipts.OUTPUT_TAIL_CHARS:].encode()).hexdigest()


def test_a_passing_verify_records_its_output_too(env):
    """Negative control on scope: this is not failure-only. A green verify's
    output is what a later reader compares against when it goes red."""
    conn, path = env
    tail, _, _ = _row(conn, _write(conn, path, "688 passed in 109s", exit_code=0))
    assert tail == "688 passed in 109s"


def test_an_empty_output_is_not_an_error(env):
    """Negative control: plenty of verifies are silent on success (`test -f x`),
    and a silent pass must not look like a missing record."""
    conn, path = env
    tail, truncated, _ = _row(conn, _write(conn, path, ""))
    assert tail == ""
    assert truncated == 0


def test_the_loop_passes_the_output_through(tmp_path):
    """The seam that actually matters. `write_receipt` growing a parameter is
    useless if `run_verify` never fills it — the exact shape of every
    unreachable mechanism in this repository's history."""
    import inspect

    from plimsoll import loop

    src = inspect.getsource(loop.run_verify)
    assert "output=output" in src, "run_verify must hand the output to the receipt"
