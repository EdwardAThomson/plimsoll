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

from plimsoll.cli import _BACKEND_ID, CliError, _ceiling_from_args, _insert_run_row
from plimsoll.db import open_db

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
    """`plimsoll progress` is the operator's only view of a detached run (§7).

    It called a `progress.render` that does not exist and passed a `run_id`
    the renderer has no parameter for, so every invocation raised — broken in
    the one command with no test. A detached run was therefore unobservable,
    which is the failure SPEC.md §7 is named after.
    """
    from plimsoll.cli import main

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
    from plimsoll.cli import main

    assert main(["progress", str(tmp_path / "never-ran")]) == 1
    assert "FAIL" in capsys.readouterr().err


# --- `max_parallel` (schema v29): recorded so `resume` can restore it --------


def _max_parallel_row(conn, run_id=RUN_ID):
    return conn.execute(
        "SELECT max_parallel FROM run WHERE id = ?", (run_id,)
    ).fetchone()


def test_max_parallel_lands_in_the_run_row(conn):
    """The column `tests/test_resume_parallel.py` said was worth adding: the
    ceiling was argv-only, so a resume had nothing to restore."""
    _insert(conn, executor_kind="delegate", max_parallel=4)
    assert _max_parallel_row(conn) == (4,)


def test_max_parallel_unstated_records_the_serial_default(conn):
    """1, not NULL: a run whose operator named no ceiling ran serial, and the
    row says so. NULL is reserved for rows written before the column existed,
    which no new insert may imitate."""
    _insert(conn, executor_kind="loop")
    assert _max_parallel_row(conn) == (1,)


# --- the §5 run ceiling's two columns, and the refusals that guard them -------


def _ceiling_row(conn, run_id=RUN_ID):
    return conn.execute(
        "SELECT ceiling_unit, ceiling_value FROM run WHERE id = ?", (run_id,)
    ).fetchone()


def test_ceiling_unit_and_value_land_in_the_run_row(conn):
    """The columns have been in the DDL since v1 and were written by nothing:
    `lifecycle` read them back, found NULL, and reported no ceiling forever."""
    _insert(conn, executor_kind="loop", ceiling_unit="usd", ceiling_value=50.0)
    assert _ceiling_row(conn) == ("usd", 50.0)


def test_neither_ceiling_flag_leaves_both_columns_null_no_default(conn):
    """The negative control on the write: an operator who names no ceiling gets
    none. SPEC.md §5's $50 is not reinstated here as a default, because a
    ceiling nobody chose is the control that silently does not exist."""
    _insert(conn, executor_kind="loop")
    assert _ceiling_row(conn) == (None, None)


def test_ceiling_unit_without_a_value_is_refused():
    with pytest.raises(CliError) as exc:
        _ceiling_from_args("usd", None, "api")
    assert "--ceiling-value" in str(exc.value)


def test_ceiling_value_without_a_unit_is_refused():
    with pytest.raises(CliError) as exc:
        _ceiling_from_args(None, 50.0, "api")
    assert "--ceiling-unit" in str(exc.value)


def test_neither_ceiling_flag_is_accepted_and_means_no_default():
    """Half a ceiling is refused; none at all is a legitimate answer."""
    assert _ceiling_from_args(None, None, "api") == (None, None)


def test_a_usd_ceiling_unit_on_a_delegate_run_is_refused_as_a_mismatch():
    """`_BACKEND_ID['delegate']` is claude-cli, which bounds.is_metered calls a
    subscription: its dollar figures are notional, so a dollar ceiling over
    them measures nothing."""
    with pytest.raises(CliError) as exc:
        _ceiling_from_args("usd", 50.0, _BACKEND_ID["delegate"])
    assert "claude-cli" in str(exc.value)


def test_hours_ceiling_unit_on_a_delegate_run_is_accepted(conn):
    """The refusal's negative control, on the same backend: the unit §5's table
    gives a subscription passes, and reaches the row unchanged."""
    assert _ceiling_from_args("hours", 6.0, _BACKEND_ID["delegate"]) == ("hours", 6.0)
    _insert(conn, executor_kind="delegate", ceiling_unit="hours", ceiling_value=6.0)
    assert _ceiling_row(conn) == ("hours", 6.0)


def test_an_hours_ceiling_unit_on_a_loop_run_is_refused_as_a_mismatch():
    """And the mismatch bites the other way round, so the rule is the backend's
    unit and not merely a blocklist of 'usd'."""
    with pytest.raises(CliError) as exc:
        _ceiling_from_args("hours", 6.0, _BACKEND_ID["loop"])
    assert "api" in str(exc.value)
    assert _ceiling_from_args("usd", 50.0, _BACKEND_ID["loop"]) == ("usd", 50.0)


def test_a_nonpositive_ceiling_value_is_refused():
    for value in (0.0, -1.0):
        with pytest.raises(CliError):
            _ceiling_from_args("usd", value, "api")


def test_the_schema_admits_only_the_three_ceiling_units(conn):
    """SCHEMA.md §1's CHECK is the backstop under the CLI's own refusal."""
    with pytest.raises(sqlite3.IntegrityError):
        _insert(conn, executor_kind="loop", ceiling_unit="euros", ceiling_value=1.0)
