"""The landing barrier stops being something a worker sits in.

Run ``r_b03a05f4933d`` (2026-08-03) proved concurrency worked and then spent
its afternoon not using it. Peak 4 workers, 65% of 57 minutes at concurrency
4 — and items 2, 3 and 4 finished their model sessions and then sat inside
`loop.run_item` for 16, 15 and 12 minutes waiting for item 1, which was still
*working*. Items 5 and 6 stayed ``ready`` and unclaimed for the whole run,
because a batch is dispatched whole and the next one cannot start until the
last worker of this one returns.

Landing serially in ordinal order is a deliberate property and nothing here
trades it away. What was never deliberate is that the wait was paid by a
worker: an item that has finished everything a worker is for should give the
worker back. So `isolation.LandingOrder.defer` takes the callable that
finishes the landing, `loop.run_item` returns, and the driver thread performs
the landings itself in ordinal order (`LandingOrder.drain`).

Two tests, and they are deliberately opposite:

- The first asserts what was measured, in the form it was measured in: a
  worker must not be idle while a ``ready`` item goes unclaimed.
- The second is the control, ``-k "barrier and control"``: landings still
  happen one at a time and in ordinal order, proved on a batch whose *work*
  finishes in exactly the reverse order.

Both need `pinned_capacity`. Without it `capacity.affordable_workers` may
narrow the batch to one on a loaded box, `isolation.parallel_batch` returns
nothing, the run goes serial, and both tests pass while proving nothing.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import threading
from pathlib import Path

import pytest

from plimsoll import lifecycle, loop
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.loop import StepResult
from plimsoll.turn import Usage

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

# Long enough that a slow box does not fail the test, short enough that the
# pre-fix behaviour is a failure rather than a suite that has to be killed.
PATIENCE_S = 20.0


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _try_git(root, *args) -> int:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True
    ).returncode


def _registered_worktrees(root: Path) -> list[str]:
    listing = subprocess.run(
        ["git", "-C", str(root), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
    ).stdout
    return [
        line.split(" ", 1)[1]
        for line in listing.splitlines()
        if line.startswith("worktree ")
        and Path(line.split(" ", 1)[1]).resolve() != Path(root).resolve()
    ]


@pytest.fixture(autouse=True)
def _pinned_machine(pinned_capacity):
    """See the module docstring: the batch is pinned, not hoped for."""


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "handoff-test")
    _git(root, "config", "user.email", "handoff-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    try:
        yield root
    finally:
        for path in _registered_worktrees(root):
            _try_git(root, "worktree", "remove", "--force", path)
            shutil.rmtree(path, ignore_errors=True)
        _try_git(root, "worktree", "prune")


@pytest.fixture
def db(tmp_path):
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'loop', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_build_item(conn: sqlite3.Connection, iid: str, *, ordinal: int, file: str):
    """A frozen, ready, parallel build item that delivers exactly one file.

    The declared scope is not decoration: `isolation._eligible` refuses a
    parallel build item without one, so an item written without it would never
    reach a batch and these tests would pass by never dispatching.
    """
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, 1, ?)",
            (iid, RUN_ID, ordinal, f"deliver {file}", NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (f"v_{iid}", iid, f"test -f {file}"),
        )
        conn.execute(
            "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)", (iid, file)
        )


def _note(text: str) -> StepResult:
    return StepResult(
        text=text,
        usages=(
            Usage(prompt_tokens=1, completion_tokens=1, cost_usd=None, model="faux-1"),
        ),
        tool_calls=0,
        requeries=0,
        transport_retries=0,
    )


class _Executor:
    """Runs a per-item EXECUTE body in whatever tree it is handed.

    A delegate owns its own tool loop and writes files the harness never sees
    until they are on disk (SPEC.md §16), so an executor that writes directly
    is the faithful stand-in.
    """

    def __init__(self, bodies: dict) -> None:
        self._bodies = bodies

    def run_step(self, item_id, worktree, payload):
        if payload.step == "EXECUTE":
            self._bodies[item_id](Path(worktree))
        return _note(f"{payload.step} done")


def _audit_ok() -> list:
    """The run-end DOC AUDIT still goes through the backend, not the executor."""
    return [tool_call_response([("emit_audit", {"findings": []})])] * 4


def _drive(conn, path, repo, executor, *, max_parallel):
    return lifecycle.run_loop(
        conn,
        path,
        RUN_ID,
        FauxBackend(script=_audit_ok()),
        repo,
        now=NOW,
        max_parallel=max_parallel,
        control_root=repo,
        executor=executor,
    )


IDS = ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb", "i_cccccccccccc"]
FILES = ["alpha.py", "beta.py", "gamma.py"]


def _three_items(conn):
    for n, (iid, file) in enumerate(zip(IDS, FILES, strict=True)):
        _mk_build_item(conn, iid, ordinal=n, file=file)
    # Once, after all three: a frozen closed run takes no new items, so this
    # cannot be each item's own business.
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


def test_a_worker_does_not_idle_at_the_barrier_while_a_ready_item_is_unclaimed(
    repo, db
):
    """What run r_b03a05f4933d measured, in the shape it measured it.

    Three eligible build items and **two** workers. The first item's EXECUTE
    is still running; the second's finishes at once. The question the run
    failed is whether the third item — ``ready``, eligible, and with a worker
    that has nothing left to do — gets claimed, or waits for a batch to end.

    Asserted from inside the first item's own EXECUTE, because that is the
    only place the answer is a fact rather than a coincidence: by the time the
    run is over the third item has been claimed either way, and what was wrong
    was *when*. Before the hand-off the second worker was blocked inside
    `loop.run_item` at the barrier and this waits its full patience for
    nothing.
    """
    conn, path = db
    a, b, c = IDS
    _three_items(conn)

    third_started = threading.Event()
    seen: dict[str, bool] = {}

    def first(tree: Path) -> None:
        # Not `assert`: the point is to record what was true while this item
        # was working, and then say so from the test body where a failure
        # reads as a failure rather than as a dead worker thread.
        seen["third_ran_while_first_worked"] = third_started.wait(PATIENCE_S)
        (tree / "alpha.py").write_text("alpha\n", encoding="utf-8")

    def second(tree: Path) -> None:
        (tree / "beta.py").write_text("beta\n", encoding="utf-8")

    def third(tree: Path) -> None:
        third_started.set()
        (tree / "gamma.py").write_text("gamma\n", encoding="utf-8")

    executor = _Executor({a: first, b: second, c: third})
    state = _drive(conn, path, repo, executor, max_parallel=2)

    assert seen.get("third_ran_while_first_worked") is True, (
        "the second worker was still holding its slot at the landing barrier,"
        " so the third item stayed ready and unclaimed"
    )
    assert state == "goal_verified"
    assert dict(
        conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,))
    ) == {a: "done", b: "done", c: "done"}
    # And the throughput was not bought with the property that pays for it:
    # one commit per item, in checklist order.
    subjects = _git(repo, "log", "--format=%s").splitlines()
    assert [s.split(":")[0] for s in subjects[:3]] == [c, b, a]


def test_barrier_control_landings_are_still_one_at_a_time_in_ordinal_order(
    repo, db, monkeypatch
):
    """The control: what the hand-off must not have bought its throughput with.

    Serialised landing in ordinal order is why a receipt is honest (nothing
    else is touching the run root while an item's verify runs there), why
    "4 of 6 done" describes the first four, and why ``git log`` reads as an
    index of the checklist. A hand-off that let landings overlap, or let them
    happen in completion order, would be a faster run of a different design.

    Driven on a batch whose work finishes in exactly the reverse of checklist
    order — the third item first, the first item last — so completion order
    and ordinal order cannot be confused for each other. `loop._land_phase` is
    wrapped rather than inferred from timestamps: an interleaving is a fact
    about which calls were open at once, and the entry and exit of each call
    is that fact directly.
    """
    conn, path = db
    a, b, c = IDS
    _three_items(conn)

    landings: list[tuple[str, str]] = []
    lock = threading.Lock()
    real_land_phase = loop._land_phase

    def recording_land_phase(att, **kwargs):
        with lock:
            landings.append(("enter", att.item_id))
        try:
            return real_land_phase(att, **kwargs)
        finally:
            with lock:
                landings.append(("exit", att.item_id))

    monkeypatch.setattr(loop, "_land_phase", recording_land_phase)

    # The first item works until both of its successors have finished theirs,
    # so the completion order is c, b, a and the landing order must not be.
    others_done = threading.Barrier(3, timeout=PATIENCE_S)

    def body(file: str, wait_first: bool):
        def run(tree: Path) -> None:
            if wait_first:
                others_done.wait()
            (tree / file).write_text(file, encoding="utf-8")
            if not wait_first:
                others_done.wait()

        return run

    executor = _Executor(
        {
            a: body("alpha.py", wait_first=True),
            b: body("beta.py", wait_first=False),
            c: body("gamma.py", wait_first=False),
        }
    )
    try:
        state = _drive(conn, path, repo, executor, max_parallel=3)
    finally:
        others_done.abort()

    assert state == "goal_verified"
    # One at a time, and in checklist order: every entry is followed by its own
    # exit, and the entries run a, b, c whatever order the work finished in.
    assert landings == [
        ("enter", a), ("exit", a),
        ("enter", b), ("exit", b),
        ("enter", c), ("exit", c),
    ]
