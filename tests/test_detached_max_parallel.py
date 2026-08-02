"""`--max-parallel` has to survive the trip from the CLI to the child process.

`detached.start` took a `max_parallel` argument and did not pass it on. The
child was therefore always launched serial, and since `--detach` is how every
real run is started, the parallelism shipped on 2026-08-01 never executed once.

Run `r_6323a6e98c87` was launched with `--max-parallel 4`. PLAN marked seven of
its eleven items parallel, `promote_ready` made all seven ready at the same
tick, and `isolation.parallel_batch` returns a batch of four when asked against
that run's own database. They still ran strictly one after another, each
attempt starting in the same second the previous one ended.

The same shape as every other unreachable mechanism here: `child_argv` renders
the flag correctly and `tests/test_executor_select.py` proves it. Nothing
tested the seam between the caller and the thing it calls. So these tests drive
`start` itself and read the argv it actually hands to `Popen`.
"""

from __future__ import annotations

import pytest

from plimsoll import detached

RUN_ID = "r_0123456789ab"


@pytest.fixture
def spawned(monkeypatch, tmp_path):
    """Capture the argv `start` hands to Popen, without starting anything."""
    captured: dict[str, list[str]] = {}

    class FakeProc:
        pid = 4242

    def fake_popen(argv, **kwargs):
        captured["argv"] = list(argv)
        captured["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(detached.subprocess, "Popen", fake_popen)
    (tmp_path / ".git").mkdir()

    def start(**kwargs):
        detached.start(tmp_path, run_id=RUN_ID, **kwargs)
        return captured

    return start


def test_the_ceiling_reaches_the_child(spawned):
    argv = spawned(max_parallel=4)["argv"]
    assert "--max-parallel" in argv
    assert argv[argv.index("--max-parallel") + 1] == "4"


def test_a_different_ceiling_is_not_hardcoded(spawned):
    """Control against a fix that passes a constant. 4 was the number in the
    incident, so a test that only ever checks 4 would pass on a hardcode."""
    argv = spawned(max_parallel=7)["argv"]
    assert argv[argv.index("--max-parallel") + 1] == "7"


def test_serial_stays_silent(spawned):
    """Negative control. The flag must be absent, not present-and-1: a child
    argv that always carries it would make this test pass while telling us
    nothing about whether the value travelled."""
    assert "--max-parallel" not in spawned(max_parallel=1)["argv"]


def test_the_default_is_serial(spawned):
    """Omitting the argument entirely is the pre-parallelism behaviour and the
    safe direction for a mistake to fail in."""
    assert "--max-parallel" not in spawned()["argv"]


def test_the_child_is_the_detached_loop(spawned):
    """Anchors the argv being asserted about: if `start` ever spawns something
    else, the assertions above would be checking a flag on the wrong command."""
    argv = spawned(max_parallel=2)["argv"]
    # `-P` since 2026-08-02: the child must not import the clone it is
    # editing (tests/test_detached_safepath.py).
    assert argv[1:4] == [detached.SAFE_PATH, "-m", "plimsoll.detached"]
    assert str(argv[4]).endswith("/" + argv[4].rsplit("/", 1)[-1])
