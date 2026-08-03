"""`resume` carries `--max-parallel`, because a resumed run used to lose it.

`cmd_resume` called `detached.start` without the argument at all, so it took
the default of 1. A run started with `--max-parallel 4`, paused and resumed,
came back serial and said nothing about it: the operator's window reported a
healthy run, the items ran one at a time, and the only evidence was a wall
clock nobody was measuring.

That is the same defect as `e8e6b6e`, where `detached.start` dropped the flag
on its way to the child, one level up. It is also the shape `LATER.md` calls
this codebase's signature failure: a mechanism that is correct and reached by
nothing, except here it is reached by one caller and not the other.

The flag is not inherited from the run row because the run row does not record
it. Recording it would let a resume restore the original, and that is worth
doing; it is a schema change and this test pins the behaviour that exists.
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


def test_resume_defaults_to_serial_and_says_so_in_help():
    """Serial by default, and the help says why rather than leaving it a trap."""
    args = _resume_args("/tmp/x")
    assert args.max_parallel == 1

    sub = [
        action
        for action in cli.build_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    ][0]
    flag = [
        a for a in sub.choices["resume"]._actions if "--max-parallel" in a.option_strings
    ]
    assert len(flag) == 1
    assert "silently becomes" in flag[0].help


def test_resume_hands_the_value_to_the_detached_child(tmp_path, captured_start, monkeypatch):
    """The load-bearing one: the value reaches `detached.start`, not just argparse."""
    run = _fake_open_run(tmp_path, monkeypatch)
    cli.cmd_resume(_resume_args(tmp_path, max_parallel=4))
    assert captured_start["max_parallel"] == 4
    assert captured_start["run_id"] == run


def test_resume_control_without_the_flag_the_child_is_serial(
    tmp_path, captured_start, monkeypatch
):
    """The control: this test fails against the pre-fix code by never seeing the key.

    Pre-fix, `cmd_resume` passed no `max_parallel` at all, so the assertion
    below raised `KeyError` rather than comparing 1 against 4. That is the
    distinction the fix exists to make: the flag is now always stated, and its
    default is a choice rather than an omission.
    """
    _fake_open_run(tmp_path, monkeypatch)
    cli.cmd_resume(_resume_args(tmp_path))
    assert "max_parallel" in captured_start
    assert captured_start["max_parallel"] == 1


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
