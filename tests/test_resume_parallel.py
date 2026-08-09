"""`resume` restores `--max-parallel` from the run row, and a flag still wins.

Two defects, one flag, in sequence. `cmd_resume` first called `detached.start`
without the argument at all, so it took the default of 1: a run started with
`--max-parallel 4`, paused and resumed, came back serial and said nothing
about it, the same defect as `e8e6b6e` one level up. The repair gave `resume`
its own flag, which fixed the omission and left the trap: the run row did not
record the original, so the operator had to re-type the number or lose it
silently.

Schema v29 closes the trap the way this file's original docstring said was
worth doing: `_insert_run_row` records `max_parallel` at run start and
`cmd_resume` reads it back as the default. An explicit flag on `resume` still
wins, because the ceiling is an operator budget rather than part of what the
run's numbers mean. A row from before v29 recorded nothing and resumes serial,
which is what every such resume already did.
"""

from __future__ import annotations

import argparse

import pytest

from plimsoll import cli


@pytest.fixture
def captured_start(monkeypatch):
    """`detached.start`'s keyword arguments, without spawning anything."""
    seen: dict = {}

    def fake_start(root, **kwargs):
        seen.update(kwargs)
        seen["root"] = root
        return 4242

    monkeypatch.setattr(cli.detached, "start", fake_start)
    return seen


def _resume_args(directory, **overrides) -> argparse.Namespace:
    parser = cli.build_parser()
    argv = ["resume", str(directory)]
    for flag, value in overrides.items():
        argv += [f"--{flag.replace('_', '-')}", str(value)]
    return parser.parse_args(argv)


def test_the_parser_accepts_max_parallel_on_resume():
    args = _resume_args("/tmp/x", max_parallel=4)
    assert args.max_parallel == 4


def test_resume_flag_defaults_to_absent_so_the_row_can_speak():
    """None, not 1: the parser must not manufacture a value that would be
    indistinguishable from an operator's explicit `--max-parallel 1`, or the
    row could never win. The help says where the default comes from."""
    args = _resume_args("/tmp/x")
    assert args.max_parallel is None

    sub = [
        action
        for action in cli.build_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    ][0]
    flag = [
        a for a in sub.choices["resume"]._actions if "--max-parallel" in a.option_strings
    ]
    assert len(flag) == 1
    assert "run row records" in flag[0].help


def test_resume_hands_the_value_to_the_detached_child(tmp_path, captured_start, monkeypatch):
    """The load-bearing one: the value reaches `detached.start`, not just argparse."""
    run = _fake_open_run(tmp_path, monkeypatch)
    cli.cmd_resume(_resume_args(tmp_path, max_parallel=4))
    assert captured_start["max_parallel"] == 4
    assert captured_start["run_id"] == run


def test_resume_control_a_row_without_the_column_is_serial(
    tmp_path, captured_start, monkeypatch
):
    """The control: a run row that never recorded the value resumes serial.

    The fake row below has no `max_parallel` key at all, which is exactly the
    shape of a row from a database predating schema v29. The child must still
    be told a value, and the value must be 1: what every pre-v29 resume
    already did, not a crash over a column the row predates.
    """
    _fake_open_run(tmp_path, monkeypatch)
    cli.cmd_resume(_resume_args(tmp_path))
    assert "max_parallel" in captured_start
    assert captured_start["max_parallel"] == 1


# --- the run row's copy: recorded at `run`, restored at `resume` (schema v29) -


def test_a_run_recorded_parallel_resumes_parallel_without_the_flag(
    tmp_path, captured_start
):
    """The load-bearing one for v29: `--max-parallel 4` at `run`, nothing at
    `resume`, and the child still gets 4. Real database, real migration, real
    `_latest_open_run`; only the spawn is caught."""
    run_id = _recorded_run(tmp_path, max_parallel=4)
    cli.cmd_resume(_resume_args(tmp_path))
    assert captured_start["max_parallel"] == 4
    assert captured_start["run_id"] == run_id


def test_an_explicit_flag_on_resume_overrides_the_recorded_value(
    tmp_path, captured_start
):
    """The row is the default, not a mandate: an operator retightening the
    ceiling on a busier machine must win over what the run started with."""
    _recorded_run(tmp_path, max_parallel=4)
    cli.cmd_resume(_resume_args(tmp_path, max_parallel=2))
    assert captured_start["max_parallel"] == 2


def test_a_null_column_from_a_pre_v29_row_resumes_serial(tmp_path, captured_start):
    """The control on the real database: a migrated row holds NULL, and NULL
    reads back as 1 rather than as None handed to the child or a crash."""
    run_id = _recorded_run(tmp_path, max_parallel=4)
    conn = cli.open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "UPDATE run SET max_parallel = NULL WHERE id = ?", (run_id,)
            )
    finally:
        conn.close()
    cli.cmd_resume(_resume_args(tmp_path))
    assert captured_start["max_parallel"] == 1


def _recorded_run(root, *, max_parallel: int) -> str:
    """A real run row in a real state database, paused before any item ran."""
    run_id = "r_000000000002"
    conn = cli.open_db(root)
    try:
        cli._insert_run_row(
            conn,
            run_id=run_id,
            prompt="a one-line prompt",
            executor_kind="delegate",
            model="claude-opus-5",
            preset="full",
            now=1_753_747_200,
            verify_shell="/bin/sh",
            max_parallel=max_parallel,
        )
    finally:
        conn.close()
    return run_id


def _fake_open_run(root, monkeypatch) -> str:
    """The smallest open run `cmd_resume` will accept, with no database."""
    run_id = "r_000000000001"
    row = {
        "id": run_id,
        "executor": "delegate",
        "model": "opus",
        "mode": "closed",
        "ended_at": None,
    }

    class _Conn:
        def close(self):
            pass

    # `_require_state` runs before the database is opened, so the file has to
    # exist even though nothing reads it here.
    state = root / ".plimsoll"
    state.mkdir(parents=True, exist_ok=True)
    (state / "state.db").touch()

    monkeypatch.setattr(cli, "open_db", lambda _root: _Conn())
    monkeypatch.setattr(cli, "_latest_open_run", lambda _conn: row)
    monkeypatch.setattr(cli.lifecycle, "read_control", lambda _root: None)
    return run_id
