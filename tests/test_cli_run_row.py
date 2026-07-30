"""The entry point's run row: `backend` and `executor` are distinct columns.

Both once took the same value. `cmd_run`'s INSERT named nine columns with the
executor kind in `backend`'s placeholder and never named `executor` at all, so
it kept its `'loop'` default — every delegate run recorded `backend='delegate'`
(not an llm-backends id, contradicting SCHEMA.md §1) and claimed the harness
had owned the tool loop. `lifecycle._emit_run_started_once` reads the executor
off this row, so `run.started` misreported it too, defeating the whole point of
the column: a run's numbers are not comparable across executors.

443 tests passed over that bug because nothing covered the entry point's
INSERT. These are the assertions that would have caught it.
"""

from __future__ import annotations

import sqlite3

import pytest

from build_harness.cli import _BACKEND_ID, _insert_run_row
from build_harness.db import open_db

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _row(conn, run_id=RUN_ID):
    return conn.execute(
        "SELECT backend, model, preset, executor FROM run WHERE id = ?", (run_id,)
    ).fetchone()


def _insert(conn, **kw):
    kw.setdefault("run_id", RUN_ID)
    kw.setdefault("prompt", "a one-line prompt")
    kw.setdefault("model", "claude-opus-5")
    kw.setdefault("preset", "full")
    kw.setdefault("now", NOW)
    _insert_run_row(conn, **kw)


@pytest.fixture
def conn(tmp_path):
    c = open_db(tmp_path)
    yield c
    c.close()


def test_delegate_run_records_the_delegate(conn):
    """The regression: `executor` must not be left at its 'loop' default."""
    _insert(conn, executor_kind="delegate")
    backend, model, _, executor = _row(conn)
    assert executor == "delegate"
    assert backend == "claude-cli"
    # The value that used to land in `backend`, asserted absent by name: the
    # bug was one slot's worth of drift, so a positive check alone would pass
    # again if the two columns were ever re-crossed.
    assert backend != "delegate"
    assert model == "claude-opus-5"


def test_loop_run_records_the_loop(conn):
    _insert(conn, executor_kind="loop")
    backend, _, _, executor = _row(conn)
    assert executor == "loop"
    assert backend == "api"
    assert backend != "loop"


def test_backend_and_executor_never_share_a_value(conn):
    """The columns answer different questions, so they may not be aliases.

    Stated as a property rather than two literals: any future executor added
    to `_BACKEND_ID` has to name a transport, not repeat itself.
    """
    for index, kind in enumerate(_BACKEND_ID):
        run_id = f"r_{index:012d}"
        _insert(conn, run_id=run_id, executor_kind=kind)
        backend, _, _, executor = _row(conn, run_id)
        assert executor == kind
        assert backend != executor


def test_every_backend_id_is_an_llm_backends_id():
    """SCHEMA.md §1 documents `backend` as an llm-backends id — literally.

    `llm_interface.initialize_llm` accepts exactly these four. Hardcoded
    rather than imported: this asserts the contract the document states, and
    importing the list from llm-backends would make the test agree with
    whatever that package currently says instead.
    """
    assert set(_BACKEND_ID.values()) <= {"codex", "api", "gemini-cli", "claude-cli"}


def test_executor_check_constraint_still_bites(conn):
    """The negative control: the column is constrained, not merely written.

    If `executor` ever loses its CHECK, the tests above keep passing while a
    typo becomes storable. The insert is deliberately outside `raises` — with
    both inside, an insert that failed for any reason would satisfy the
    expectation and the CHECK would go untested.
    """
    _insert(conn, executor_kind="delegate")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE run SET executor = 'delagate' WHERE id = ?", (RUN_ID,))
    assert _row(conn)[3] == "delegate"


def test_harness_progress_renders_instead_of_raising(tmp_path, capsys):
    """`harness progress` is the operator's only view of a detached run (§7).

    It called a `progress.render` that does not exist and passed a `run_id`
    the renderer has no parameter for, so every invocation raised — broken in
    the one command with no test. A detached run was therefore unobservable,
    which is the failure SPEC.md §7 is named after.
    """
    from build_harness.cli import main

    conn = open_db(tmp_path)
    try:
        _insert(conn, executor_kind="delegate")
    finally:
        conn.close()

    assert main(["progress", str(tmp_path)]) == 0
    assert RUN_ID in capsys.readouterr().out


def test_harness_progress_fails_loudly_with_no_state(tmp_path, capsys):
    """The negative control: cannot-see must not look like nothing-happened.

    A monitor that prints nothing on an unreachable database is the exact
    failure §7 calls out, so absence has to be an error with a message, not
    an empty report and exit 0.
    """
    from build_harness.cli import main

    assert main(["progress", str(tmp_path / "never-ran")]) == 1
    assert "FAIL" in capsys.readouterr().err
