"""Build items running at the same time: PARALLEL-BUILD.md stage 2's acceptance.

Stage 1 cut ``run_item`` in two and landed a single item's work from a worktree
into the run root. Stage 2 lets the *work* halves run at once and queues the
*landing* halves at a barrier, in ordinal order, one at a time. The document's
own acceptance for the stage is **T1, T2, T3, T7 and M1, with their controls**,
and §4.1 is blunt about which part is hard:

    Being allowed to is not evidence. ``isolation.parallel_batch`` returning
    two ids proves a query, nothing more.

So T1 does not assert that a batch formed. It puts a ``threading.Barrier(2)``
inside EXECUTE and lets the dispatcher prove itself: a serial dispatcher cannot
get two items into that step at once, so the barrier times out and the run dies
with ``BrokenBarrierError``. That is the whole test, and its control is the
same test at ``max_parallel=1``, which must fail exactly that way.

The tests here, and where the document asks for them:

- **T1** (§4.1): two build items are inside EXECUTE simultaneously.
  *Control*: ``max_parallel=1`` breaks the barrier.
- **T2** (§4.1): the two items' recorded ``attempt`` intervals overlap. This
  is the check that would have caught ``e8e6b6e``, which was diagnosed by
  noticing *"each attempt starting in the same second the previous one
  ended"*. *Control*: a serial run's intervals do not overlap, which is not a
  timing accident, because a serial ``started_at`` is read after the previous
  ``ended_at`` was written, so strict overlap is impossible by construction.
- **T3** (§4.1): reachability, one test per authoring surface. PLAN can
  author it, and the operator's ``--max-parallel`` reaches ``run_loop``. The
  third surface, the detached child, is `tests/test_detached_max_parallel.py`
  and already exists with its two controls; §4.1 says so and asks for nothing
  new there.
- **T7** (§4.2): a landing that fails resets the run root while a sibling is
  mid-work, and the sibling's work survives. *Control*: the same run with the
  per-item worktree taken away must lose the sibling's file, and must lose it
  by the file being gone rather than by an exception.
- **M1** (§4.3): a real collision between two items of one batch is recorded
  as a conflicted landing, counted by ``progress``, and costs one model session
  rather than the run.

``-k "parallel_build and control"`` selects the controls.

Every test here creates worktrees and threads. The ``repo`` fixture reaps every
linked worktree before it lets go, on failure as well as on success, and every
barrier and event carries a timeout, because a suite that leaks worktrees or
hangs is its own incident.

**Every test here needs the machine to have room for the batch, so it is
pinned rather than hoped for.** ``capacity.affordable_workers`` re-probes at
each dispatch and `isolation.parallel_batch` returns nothing at all when the
answer is one worker, so under about 2560 MiB available T1's barrier times
out, T2's intervals stop overlapping, T7's sibling is never mid-work, and M1
never produces the collision it is named after. That is not the tests being
delicate: it is the tests silently changing subject on a loaded box, and it
cost two agents an afternoon on 2026-08-03. ``_pinned_machine`` below fixes
the reading; ``-k "pinned and control"`` is what proves the pin is doing the
work.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

import pytest

from plimsoll import cli, isolation, lifecycle, loop, plan, progress
from plimsoll import repo as repo_module
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.loop import StepResult
from plimsoll.turn import Usage

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

# Nothing here should ever wait this long. It is the difference between a test
# that fails and a suite that has to be killed.
PATIENCE_S = 30.0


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
    paths = [
        line.split(" ", 1)[1]
        for line in listing.splitlines()
        if line.startswith("worktree ")
    ]
    return [p for p in paths if Path(p).resolve() != Path(root).resolve()]


@pytest.fixture(autouse=True)
def _pinned_machine(pinned_capacity):
    """The machine every test in this file needs, stated instead of assumed.

    See the module docstring. Autouse and file-wide because the serial
    controls want it too: ``max_parallel=1`` never reaches
    `capacity.affordable_workers`, so pinning there changes nothing and
    leaves one rule for the file rather than a list of exceptions to
    remember. Nothing here reads the real machine, so nothing here loses
    anything by not being able to.
    """


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo, reaped of every linked worktree before it is released."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "build-test")
    _git(root, "config", "user.email", "build-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    (root / "shared.py").write_text("one\ntwo\nthree\nfour\nfive\n", encoding="utf-8")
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


def _mk_build_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int,
    verify: str,
    scope: tuple[str, ...] = ("*",),
    parallel: int = 1,
) -> None:
    """A frozen, ready, parallel build item with a declared scope.

    The scope is not decoration: `isolation._eligible` refuses a parallel build
    item that declares none, so an item written without one here would never
    reach a batch and every test below would pass by not testing anything.
    """
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", parallel, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (f"v_{iid}", iid, verify),
        )
        for pattern in scope:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (iid, pattern),
            )


def _freeze(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


def _audit_ok() -> list:
    """The run-end DOC AUDIT still goes through the backend, not the executor."""
    return [tool_call_response([("emit_audit", {"findings": []})])] * 4


def _note(text: str) -> StepResult:
    return StepResult(
        text=text,
        usages=(Usage(prompt_tokens=1, completion_tokens=1, cost_usd=None, model="faux-1"),),
        tool_calls=0,
        requeries=0,
        transport_retries=0,
    )


class _Executor:
    """Runs a per-item EXECUTE body in whatever tree it is handed.

    A delegate owns its own tool loop and writes files the harness never sees
    until they are on disk (SPEC.md §16), so an executor that writes directly
    is the faithful stand-in. ``bodies`` maps an item id to a callable given
    the worktree; anything it does is that item's work.
    """

    def __init__(self, bodies: dict) -> None:
        self._bodies = bodies

    def run_step(self, item_id, worktree, payload):
        if payload.step == "EXECUTE":
            self._bodies[item_id](Path(worktree))
        return _note(f"{payload.step} done")


def _ids(n: int) -> list[str]:
    return [f"i_{'abcdef'[k] * 12}" for k in range(n)]


def _drive(conn, path, repo, executor, *, max_parallel, clock=None):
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
        clock=clock,
    )


# --- the pin's own control ---------------------------------------------------
#
# Select with `-k "pinned and control"`.


def test_pinned_capacity_control_a_two_item_batch_is_really_dispatched(db):
    """The condition every test below depends on, asserted rather than assumed.

    T1 proves two items were inside EXECUTE at once by making the dispatcher
    fail a barrier if they were not, and every other test here depends on the
    same batch forming without saying so. What none of them can say is *why*
    it formed, and on 2026-08-03 the answer stopped being "the dispatcher" and
    became "the box happened to have 4 GB free". This asserts the batch that
    `_pinned_machine` buys: two ready parallel build items, and
    `isolation.parallel_batch` handing back both of them.

    Its point is what it catches. If the pin is removed, renamed, or quietly
    stops reaching `capacity.probe`, this fails on the machine the suite
    actually runs on instead of eleven other tests failing somewhere else for
    a reason none of them names.
    """
    conn, _ = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="true", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="true", scope=("beta.py",))
    _freeze(conn)

    assert isolation.parallel_batch(conn, RUN_ID, limit=2) == [a, b]


def test_pinned_capacity_control_a_starved_machine_narrows_it_to_nothing(
    db, monkeypatch
):
    """And the other half: the pin is load-bearing, not decorative.

    The same two eligible items on a machine reporting 1200 MiB. `ROADMAP.md`
    item 5's diagnosis is that `capacity.affordable_workers` allows one worker
    there and `isolation.parallel_batch` returns nothing rather than a batch of
    one, so the two items run serially and every test above changes subject
    without failing. Forced here so that reading is a fact of the suite rather
    than a paragraph in a document.

    Patched inline rather than through a second fixture, because this file's
    autouse pin patches the same attribute and which of two fixtures won would
    be invisible at the point it mattered.
    """
    from plimsoll import capacity

    conn, _ = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="true", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="true", scope=("beta.py",))
    _freeze(conn)
    starved = capacity.Capacity(1200, "a machine under load", 4.0, "forced")
    monkeypatch.setattr(capacity, "probe", lambda: starved)

    allowed, reason = capacity.affordable_workers(2)
    assert allowed == 1 and reason is not None and "1200 MiB available" in reason
    assert isolation.parallel_batch(conn, RUN_ID, limit=2) == []


# --- T1: two build items are inside EXECUTE at the same time -----------------


def _barriered(barrier: threading.Barrier, name: str, *, pause: float = 0.0):
    """An EXECUTE body that will not return until a sibling reaches it too."""

    def body(tree: Path) -> None:
        (tree / f"{name}.py").write_text(f"{name} = 1\n", encoding="utf-8")
        barrier.wait()
        if pause:
            time.sleep(pause)

    return body


def test_t1_two_build_items_are_inside_execute_at_the_same_time(repo, db):
    """PARALLEL-BUILD.md §4.1 T1, and the reason it is a barrier and not a log.

    Neither item can leave EXECUTE until the other has entered it. A serial
    dispatcher cannot satisfy that at any speed, on any machine, so this is a
    proof rather than an observation: passing it means two build items really
    were in their model phase simultaneously, which is the entire claim stage 2
    makes.

    That both then land, commit and reach ``goal_verified`` is the other half.
    Two items overlapping and then corrupting each other would satisfy the
    barrier just as well.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)
    barrier = threading.Barrier(2, timeout=PATIENCE_S)
    executor = _Executor({a: _barriered(barrier, "alpha"), b: _barriered(barrier, "beta")})

    try:
        state = _drive(conn, path, repo, executor, max_parallel=2)
    finally:
        barrier.abort()

    assert state == "goal_verified"
    assert dict(
        conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,))
    ) == {a: "done", b: "done"}
    # Both landed, in ordinal order, each carrying its own file.
    subjects = [line for line in _git(repo, "log", "--format=%s").splitlines()]
    assert subjects[1].startswith(a) and subjects[0].startswith(b)
    assert _registered_worktrees(repo) == []


def test_t1_control_a_serial_dispatcher_cannot_reach_the_barrier(repo, db):
    """The control §4.1 names: *"the same test with ``max_parallel=1`` must
    fail on the barrier timeout."*

    The one assertion that makes T1 mean anything. Without it, T1 passes on a
    dispatcher that runs the two items one after another and a barrier with a
    party count of one.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)
    # Short, because this one is *meant* to time out and the wait is the test.
    barrier = threading.Barrier(2, timeout=2.0)
    executor = _Executor({a: _barriered(barrier, "alpha"), b: _barriered(barrier, "beta")})

    try:
        with pytest.raises(threading.BrokenBarrierError):
            _drive(conn, path, repo, executor, max_parallel=1)
    finally:
        barrier.abort()

    # And it failed by waiting alone, not by the second item having run early.
    assert not (repo / "beta.py").exists()
    assert _registered_worktrees(repo) == []


# --- T2: the recorded attempt intervals overlap ------------------------------


def _intervals(conn) -> list[tuple[int, int]]:
    return [
        (row[0], row[1])
        for row in conn.execute(
            "SELECT a.started_at, a.ended_at FROM attempt a JOIN item i"
            " ON i.id = a.item_id WHERE i.run_id = ? ORDER BY a.started_at",
            (RUN_ID,),
        )
    ]


def _overlap(first: tuple[int, int], second: tuple[int, int]) -> bool:
    """Strictly, so two adjacent intervals sharing an endpoint do not count.

    A serial run writes the second attempt's ``started_at`` after the first's
    ``ended_at``, so with a shared endpoint counted as overlap every serial run
    would report concurrency at one-second resolution.
    """
    return first[0] < second[1] and second[0] < first[1]


def test_t2_the_two_attempts_recorded_intervals_overlap(repo, db):
    """PARALLEL-BUILD.md §4.1 T2: the check that reads the data the harness
    already writes, and the one that would have caught ``e8e6b6e``.

    The barrier guarantees the overlap; the pause after it guarantees the
    overlap is *visible* at the one-second resolution ``attempt.started_at``
    is stored in. Without the pause a genuinely concurrent pair can record four
    equal timestamps and the strict comparison below would report no overlap
    for a run that had it, which is the failure mode this whole test is about,
    arriving from the other direction.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)
    barrier = threading.Barrier(2, timeout=PATIENCE_S)
    executor = _Executor(
        {
            a: _barriered(barrier, "alpha", pause=1.1),
            b: _barriered(barrier, "beta", pause=1.1),
        }
    )

    try:
        state = _drive(
            conn, path, repo, executor, max_parallel=2, clock=lambda: int(time.time())
        )
    finally:
        barrier.abort()

    assert state == "goal_verified"
    intervals = _intervals(conn)
    assert len(intervals) == 2, intervals
    assert _overlap(*intervals), intervals


def test_t2_control_a_serial_runs_intervals_do_not_overlap(repo, db):
    """The control §4.1 names: *"the same assertion against a
    ``max_parallel=1`` run must report non-overlap."*

    Deterministic rather than timed: the second attempt's ``started_at`` is
    read after the first attempt's ``ended_at`` has been written, so under the
    strict comparison a serial run cannot overlap however fast the box is.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)
    executor = _Executor(
        {
            a: lambda tree: (tree / "alpha.py").write_text("a\n", encoding="utf-8"),
            b: lambda tree: (tree / "beta.py").write_text("b\n", encoding="utf-8"),
        }
    )

    state = _drive(
        conn, path, repo, executor, max_parallel=1, clock=lambda: int(time.time())
    )

    assert state == "goal_verified"
    intervals = _intervals(conn)
    assert len(intervals) == 2, intervals
    assert not _overlap(*intervals), intervals


# --- T3: reachability, one test per authoring surface ------------------------


def _plan_item(statement, *, kind="build", parallel=None, scope=None):
    raw = {
        "statement": statement,
        "kind": kind,
        "owner": "agent",
        "bears_on": "it serves the goal",
        "verify": [{"command": "true"}],
    }
    if parallel is not None:
        raw["parallel"] = parallel
    if scope is not None:
        raw["scope"] = scope
    return raw


def test_t3_plan_can_author_a_parallel_build_item(tmp_path):
    """PARALLEL-BUILD.md §4.1 T3, first surface.

    *"Today ``plimsoll/plan.py:958`` refuses it, and lifting
    ``isolation.is_parallel`` without lifting this reproduces ``a5c13d0``
    exactly: a column no planner can set."* So this drives the tool arguments
    PLAN emits, loads them, and reads the row back, and then asks the
    dispatcher, because a row one half of the system writes and the other
    ignores is the same bug wearing the other hat.
    """
    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        checklist = plan._build_checklist(
            {
                "items": [
                    _plan_item("edit the queue", parallel=True, scope=["plimsoll/queue.py"]),
                    _plan_item("edit the loop", parallel=True, scope=["plimsoll/loop.py"]),
                ]
            },
            "closed",
            RUN_ID,
        )
        assert [item.parallel for item in checklist.items] == [True, True]
        plan.load_checklist(conn, RUN_ID, checklist, created_at=NOW)

        rows = dict(
            conn.execute(
                "SELECT statement, parallel FROM item WHERE run_id = ?", (RUN_ID,)
            )
        )
        assert rows == {"edit the queue": 1, "edit the loop": 1}
        with conn:
            conn.execute("UPDATE item SET state = 'ready'")
        assert len(isolation.parallel_batch(conn, RUN_ID)) == 2
        assert "parallel: true" in plan.render_checklist_yaml(checklist)
    finally:
        conn.close()


def test_t3_control_a_parallel_build_item_with_no_scope_is_refused(tmp_path):
    """The control on the surface above, and the answer to *"may an item with
    no declared scope be parallel at all"*.

    No. The flag on a build item is a claim that this work is safe to do beside
    its siblings, and an item that will not say what it touches has made that
    claim in a form nothing can check, report on or refuse: no `scope.exceeded`
    diff, no droppings check in `loop._verify_artifacts`, and
    `plan.validate_dependency_justification` treats it as saying nothing, so a
    checklist could assert independence and duck the check for it in one
    stroke. Refused at parse time rather than downgraded, for ``a5c13d0``'s
    reason: a checklist that reads parallel while running serially is worse
    than one that never claimed to be.
    """
    with pytest.raises(plan.PlanError, match="says what it touches"):
        plan._build_checklist(
            {"items": [_plan_item("edit something", parallel=True)]}, "closed", RUN_ID
        )
    # And the dispatcher refuses the same row independently, so a hand-written
    # database or one written before this rule cannot batch it either.
    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        for n, iid in enumerate(_ids(2)):
            _mk_build_item(conn, iid, ordinal=n, verify="true", scope=())
        assert isolation.parallel_batch(conn, RUN_ID) == []
        assert isolation.is_concurrent(conn, _ids(2)[0]) is False
    finally:
        conn.close()


def test_t3_the_operators_ceiling_reaches_the_run_loop(tmp_path, monkeypatch):
    """PARALLEL-BUILD.md §4.1 T3, second surface: *"the operator can reach it:
    ``cli.main(["run", ..., "--max-parallel", "3"])`` reaches ``run_loop``
    with 3."*

    Driven from ``cli.main`` and not from ``cmd_run``'s internals, because the
    caller is exactly where ``e8e6b6e`` went wrong: the flag rendered
    correctly, a test proved it rendered correctly, and the function that was
    supposed to receive it dropped it on the floor.
    """
    captured: dict = {}

    def fake_run_loop(*args, **kwargs):
        captured.update(kwargs)
        return "goal_verified"

    monkeypatch.setattr(cli, "run_loop", fake_run_loop)
    backend = FauxBackend(
        script=[
            tool_call_response(
                [
                    (
                        "emit_spec",
                        {
                            "goal": "One text artifact exists: out1.txt.",
                            "mode": "closed",
                            "mode_reason": "the end state is one enumerable file",
                            "acceptance": [
                                {
                                    "criterion": "the artifact exists",
                                    "command": "test -f out1.txt",
                                }
                            ],
                            "scope": ["one text file at the project root"],
                            "out_of_scope": ["anything else"],
                            "environment": [
                                {"fact": "posix shell", "probe": "sh -c 'exit 0'"}
                            ],
                            "assumptions": [],
                        },
                    )
                ]
            ),
            tool_call_response(
                [
                    (
                        "emit_checklist",
                        {
                            "items": [
                                {
                                    "statement": "write out1.txt",
                                    "kind": "build",
                                    "owner": "agent",
                                    "bears_on": "the whole goal",
                                    "deps": [],
                                    "scope": ["out1.txt"],
                                    "parallel": True,
                                    "verify": [
                                        {
                                            "command": "test -f out1.txt",
                                            "negative_control": "test ! -f out1.txt",
                                        }
                                    ],
                                },
                                {
                                    "statement": "write out2.txt",
                                    "kind": "build",
                                    "owner": "agent",
                                    "bears_on": "the whole goal",
                                    "deps": [],
                                    "scope": ["out2.txt"],
                                    "parallel": True,
                                    "verify": [
                                        {
                                            "command": "test -f out2.txt",
                                            "negative_control": "test ! -f out2.txt",
                                        }
                                    ],
                                },
                            ]
                        },
                    )
                ]
            ),
        ]
    )
    monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
    root = tmp_path / "project"
    root.mkdir(parents=True)

    code = cli.main(
        [
            "run",
            str(root),
            "--prompt",
            "Build two text artifacts.",
            "--executor",
            "loop",
            "--run-id",
            RUN_ID,
            "--max-parallel",
            "3",
        ]
    )

    assert code == 0
    assert captured.get("max_parallel") == 3
    # And the checklist PLAN wrote through the front door really does carry it,
    # so the two ends of the wire are proved in one call rather than two.
    conn = open_db(root)
    try:
        assert [
            row[0]
            for row in conn.execute(
                "SELECT parallel FROM item WHERE run_id = ? ORDER BY ordinal",
                (RUN_ID,),
            )
        ] == [1, 1]
    finally:
        conn.close()


def test_t3_control_the_ceiling_is_not_a_constant(tmp_path, monkeypatch):
    """The control on the surface above: a fix that passes a literal 3 would
    satisfy the test above and nothing else. Here the default must arrive as 1.
    """
    captured: dict = {}
    monkeypatch.setattr(
        cli, "run_loop", lambda *a, **k: (captured.update(k), "goal_verified")[1]
    )
    backend = FauxBackend(
        script=[
            tool_call_response(
                [
                    (
                        "emit_spec",
                        {
                            "goal": "One text artifact exists: out1.txt.",
                            "mode": "closed",
                            "mode_reason": "one enumerable file",
                            "acceptance": [
                                {"criterion": "it exists", "command": "test -f out1.txt"}
                            ],
                            "scope": ["one file"],
                            "out_of_scope": ["anything else"],
                            "environment": [
                                {"fact": "posix shell", "probe": "sh -c 'exit 0'"}
                            ],
                            "assumptions": [],
                        },
                    )
                ]
            ),
            tool_call_response(
                [
                    (
                        "emit_checklist",
                        {
                            "items": [
                                {
                                    "statement": "write out1.txt",
                                    "kind": "build",
                                    "owner": "agent",
                                    "bears_on": "the whole goal",
                                    "deps": [],
                                    "verify": [
                                        {
                                            "command": "test -f out1.txt",
                                            "negative_control": "test ! -f out1.txt",
                                        }
                                    ],
                                }
                            ]
                        },
                    )
                ]
            ),
        ]
    )
    monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
    root = tmp_path / "project"
    root.mkdir(parents=True)

    assert (
        cli.main(
            [
                "run",
                str(root),
                "--prompt",
                "Build one text artifact.",
                "--executor",
                "loop",
                "--run-id",
                RUN_ID,
            ]
        )
        == 0
    )
    assert captured.get("max_parallel") == 1


# --- T7: a failed landing does not destroy a sibling's work ------------------


@pytest.fixture
def rollback_spy(monkeypatch):
    """Fires the moment the barrier rolls the run root back to HEAD.

    T7 is about a *timing*: the sibling must still be mid-work at the instant
    ``git reset --hard`` and ``git clean -fd`` run in the run root. Waiting on
    the reset itself is the only way to sit exactly there; waiting on a state
    change or a sleep would test whatever the box happened to schedule.
    """
    fired = threading.Event()
    real = loop._roll_back_landing

    def spy(att, root, outcome):
        real(att, root, outcome)
        fired.set()

    # Spies on the rollback, not on `reset_worktree`, since the park-path fix
    # gave the rollback a second half (re-render BLOCKED.md) and a precise
    # form (the inverse of this item's own landing, so an untracked file the
    # item did not write survives). `reset_worktree` is still what runs when
    # there was no isolated landing to invert, which is exactly the control
    # below. What T7 pins is the *timing*, that the sibling is mid-EXECUTE
    # when the run root is rolled back, and that is this function either way.
    monkeypatch.setattr(loop, "_roll_back_landing", spy)
    return fired


def _t7_bodies(rolled_back: threading.Event, wrote: threading.Event) -> dict:
    """A fails after B has written; B is still inside EXECUTE at the rollback."""
    a, b = _ids(2)

    def first(tree: Path) -> None:
        # Nothing of its own: its verify fails whatever it writes, and what is
        # under test is what its failure does to somebody else.
        assert wrote.wait(PATIENCE_S), "the sibling never reached EXECUTE"

    def second(tree: Path) -> None:
        (tree / "sibling.txt").write_text("mid-work\n", encoding="utf-8")
        wrote.set()
        assert rolled_back.wait(PATIENCE_S), "the failed landing never rolled back"
        # The assertion at the moment it matters, as well as after the run.
        assert (tree / "sibling.txt").exists(), "the retry reset ate the sibling"

    return {a: first, b: second}


def test_t7_a_failed_landing_does_not_destroy_a_siblings_work(repo, db, rollback_spy):
    """PARALLEL-BUILD.md §4.2 T7, in its build form.

    *"``repo.reset_worktree`` is the operation that would delete the sibling
    and it is not taken under ``COMMIT_LOCK``."* Under stage 2 it is taken
    somewhere better than a lock: the sibling is not in that tree at all. Item
    A's landing fails its verify and rolls the run root back to HEAD, which it
    must, or its rejected diff is still lying there when B lands and B's
    ``git add -A`` commits it under B's name. B is inside EXECUTE, in
    ``.plimsoll/worktrees/<id>``, which the run root's own ``.gitignore`` hides
    from ``git clean -fd``.

    B then lands, verifies and commits its file, which is the part that makes
    this more than "the file was not deleted".
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(
        conn, a, ordinal=0, verify="test -f never-written.txt", scope=("alpha.py",)
    )
    _mk_build_item(
        conn, b, ordinal=1, verify="test -f sibling.txt", scope=("sibling.txt",)
    )
    _freeze(conn)
    wrote = threading.Event()
    executor = _Executor(_t7_bodies(rollback_spy, wrote))

    _drive(conn, path, repo, executor, max_parallel=2)

    assert (repo / "sibling.txt").read_text(encoding="utf-8") == "mid-work\n"
    states = dict(conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,)))
    assert states[b] == "done"
    assert states[a] in ("ready", "blocked"), states
    committed = _git(repo, "show", "--name-only", "--format=", ":/^" + b).split()
    assert "sibling.txt" in committed
    assert _registered_worktrees(repo) == []


def test_t7_control_without_the_per_item_worktree_the_sibling_is_lost(
    repo, db, rollback_spy, monkeypatch
):
    """The control §4.2 names: *"the same test against a build dispatcher with
    per-item isolation removed must fail, and must fail by finding the
    sibling's file gone rather than by an exception."*

    Isolation is removed through the door the harness already has rather than
    by breaking one: `repo.open_work_tree` returns the run root itself when git
    refuses a worktree, and that degenerate `WorkTree` is what this hands back.
    Everything else is unchanged, so what is being varied really is the
    isolation and not the dispatcher, the barrier or the rollback.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(
        conn, a, ordinal=0, verify="test -f never-written.txt", scope=("alpha.py",)
    )
    _mk_build_item(
        conn, b, ordinal=1, verify="test -f sibling.txt", scope=("sibling.txt",)
    )
    _freeze(conn)

    def no_worktree(root, item_id):
        root = Path(root)
        return repo_module.WorkTree(
            path=root, seed=repo_module.content_tree(root), root=root
        )

    monkeypatch.setattr(repo_module, "open_work_tree", no_worktree)

    wrote = threading.Event()
    a_body, _ = _t7_bodies(rollback_spy, wrote).values()
    survived: list[bool] = []

    def unguarded_second(tree: Path) -> None:
        # The same body with T7's in-flight assertion replaced by an
        # observation, so this test fails where §4.2 says it must, on finding
        # the sibling's file gone, rather than on an AssertionError raised
        # inside a worker thread. Recorded rather than read after the run,
        # because the failed item is retried afterwards and would write the
        # file back: the question is whether it survived the reset, not
        # whether some later attempt recreated it.
        (tree / "sibling.txt").write_text("mid-work\n", encoding="utf-8")
        wrote.set()
        assert rollback_spy.wait(PATIENCE_S), "the failed landing never rolled back"
        survived.append((tree / "sibling.txt").exists())

    executor = _Executor({a: a_body, b: unguarded_second})
    _drive(conn, path, repo, executor, max_parallel=2)

    assert survived, "the sibling never reached the moment under test"
    assert survived[0] is False, (
        "T7's assertion has to fail here, or it is checking nothing"
    )
    assert _registered_worktrees(repo) == []


# --- M1: the conflict rate, and what a conflict costs ------------------------


def _once(parties: int, timeout: float):
    """A rendezvous that happens on the first pass and never again.

    A retry re-enters EXECUTE alone, and a plain `threading.Barrier` would sit
    there until it broke. What the caller wants is "these items met once",
    which is a fact about the first attempt.
    """
    barrier = threading.Barrier(parties, timeout=timeout)
    met = threading.Event()

    def meet() -> None:
        if met.is_set():
            return
        try:
            barrier.wait()
        finally:
            met.set()

    return meet, barrier


def _edits(line: int, text: str, rendezvous=None):
    """Rewrite one line of ``shared.py``, leaving the rest alone.

    Two items editing lines 2 and 4 of a five-line file do not touch the same
    line and still collide: ``git diff``'s three lines of context put the whole
    file in both hunks, so the second patch's pre-image no longer matches once
    the first has landed. That is the collision `scripts/commutability.py`
    measures and §3 counts, reproduced at the smallest size that produces it.

    ``rendezvous`` pins the condition the collision needs and does not
    otherwise state: **both items seeded their worktrees from the same tree.**
    A patch is a diff from its own seed, so an item that seeds *after* its
    sibling's landing has committed produces a patch that applies cleanly and
    there is no collision to observe. That ordering is not the harness
    misbehaving — since `isolation.LandingOrder.hold` a worker that starts
    while a sibling is landing waits for the tree to settle first, which is
    what stops it seeding a half-applied one — but it is a race, and this test
    is about the conflict. Meeting inside EXECUTE proves both worktrees exist
    and neither item has landed, which is exactly the premise. Measured at
    roughly one full-suite run in five before it was pinned.
    """

    def body(tree: Path) -> None:
        if rendezvous is not None:
            rendezvous()
        target = tree / "shared.py"
        lines = target.read_text(encoding="utf-8").splitlines()
        lines[line - 1] = text
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return body


def test_m1_a_conflicted_landing_is_recorded_counted_and_survivable(repo, db):
    """PARALLEL-BUILD.md §4.3 M1, and §5's *"stage 2 works without stage 3, and
    treats a conflict as an opaque verify failure"* held to its word.

    Two build items of one batch edit the same region of one file. The first
    lands and commits; the second's diff no longer applies. Three things have
    to be true and none of them is the default:

    - the run does **not** die. An uncaught ``CalledProcessError`` out of
      ``git apply`` propagates through `lifecycle._drive_batch` and takes the
      whole run with it, which is what would happen without `TransferConflict`.
    - the failure is **not silent**. Opaque is allowed at stage 2; silent is
      not. The attempt's error names the file, and `progress` counts it.
    - the item **recovers**. It goes back on the §3 breaker, is retried from
      the new tip, and lands. The conflict costs one model session, which is
      what §3 said design C would cost.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(
        conn, a, ordinal=0, verify="grep -q two-A shared.py", scope=("shared.py",)
    )
    _mk_build_item(
        conn, b, ordinal=1, verify="grep -q four-B shared.py", scope=("shared.py",)
    )
    _freeze(conn)
    # Both worktrees seeded from the same tree, asserted rather than raced for.
    # See `_edits`; the retry meets nobody, so only the first pass waits.
    meet, both_seeded = _once(2, PATIENCE_S)
    executor = _Executor({a: _edits(2, "two-A", meet), b: _edits(4, "four-B", meet)})

    try:
        state = _drive(conn, path, repo, executor, max_parallel=2)
    finally:
        both_seeded.abort()

    assert state == "goal_verified"
    # The conflict was recorded as one, on a field and not in a sentence.
    landings = [
        event["data"]["landing"]
        for event in read_events(path)
        if event["type"] == "item.state_changed" and "landing" in event["data"]
    ]
    assert [entry["phase"] for entry in landings] == ["apply"]
    assert landings[0]["files"] == ["shared.py"]
    # The operator's count, which is M1 itself.
    assert progress.landing_failures(conn, RUN_ID) == (1, 0)
    line = progress.landing_line(conn, RUN_ID)
    assert line is not None and "1 would not apply" in line
    # And the error the retry is handed names the file that moved.
    errors = [
        row[0]
        for row in conn.execute(
            "SELECT error FROM attempt WHERE item_id = ? AND error IS NOT NULL"
            " ORDER BY seq",
            (b,),
        )
    ]
    assert errors and "landing conflicted" in errors[0] and "shared.py" in errors[0]
    # It cost one model session, not the run: both items are done, both
    # changes are in the tree, and B took two attempts to A's one.
    assert dict(
        conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,))
    ) == {a: "done", b: "done"}
    final = (repo / "shared.py").read_text(encoding="utf-8")
    assert "two-A" in final and "four-B" in final
    assert _git(repo, "status", "--porcelain") == ""


def test_m1_control_a_run_with_no_collision_reports_none(repo, db):
    """The control on M1: *"a check that reports nothing looks exactly like
    all-clear"* (SCHEMA.md §3, rule 2).

    The same two items editing lines far enough apart to commute. The count
    must be zero *and* say so, and no ``landing`` key may appear on any event,
    or the count above is measuring something that fires on every batch.
    """
    conn, path = db
    (repo / "wide.py").write_text(
        "\n".join(f"line{n}" for n in range(1, 41)) + "\n", encoding="utf-8"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "wide")
    a, b = _ids(2)
    _mk_build_item(
        conn, a, ordinal=0, verify="grep -q top-A wide.py", scope=("wide.py",)
    )
    _mk_build_item(
        conn, b, ordinal=1, verify="grep -q bottom-B wide.py", scope=("wide.py",)
    )
    _freeze(conn)

    def edit(line: int, text: str):
        def body(tree: Path) -> None:
            target = tree / "wide.py"
            lines = target.read_text(encoding="utf-8").splitlines()
            lines[line - 1] = text
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")

        return body

    executor = _Executor({a: edit(2, "top-A"), b: edit(38, "bottom-B")})

    assert _drive(conn, path, repo, executor, max_parallel=2) == "goal_verified"
    assert progress.landing_failures(conn, RUN_ID) == (0, 0)
    assert progress.landing_line(conn, RUN_ID) == (
        "parallel landings: none conflicted, none failed after applying"
    )
    assert not [
        event
        for event in read_events(path)
        if event["type"] == "item.state_changed" and "landing" in event["data"]
    ]
    final = (repo / "wide.py").read_text(encoding="utf-8")
    assert "top-A" in final and "bottom-B" in final


# --- the barrier itself ------------------------------------------------------


def test_the_landing_barrier_holds_ordinal_order_not_completion_order(
    repo, db, tmp_path
):
    """The item that finishes first does not land first, and says it is waiting.

    §5's own words are *"in ordinal order, one item at a time"*. Item 2 here
    finishes its work while item 1 is still in EXECUTE, so completion order
    would land it first. It waits instead, and what an operator reads while it
    waits is the reason on its ``verifying`` transition, naming who it is
    behind, because a worker that has stopped and said nothing is the shape of
    every hang this project has had to diagnose from outside the process.

    Item 1 holds EXECUTE until item 2's *waiting* transition is on the stream,
    not for a fixed interval after item 2 finished its work. Those are not the
    same wait: ``second_done`` is set when item 2's work ends, and item 2 then
    has a whole land phase to enter before it queues, so a sleep long enough
    on an idle box is a coin toss on a loaded one, and losing the toss means
    item 1 releases first, item 2 never waits, and this fails on an assertion
    about a *reason* rather than about scheduling. Polled off the ``event``
    table through its own connection, because `read_events` refuses a stream
    whose last line is mid-append and workers are appending throughout.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)
    second_done = threading.Event()

    def second_is_queued_behind_us() -> bool:
        reader = open_db(tmp_path / "state")
        try:
            return bool(
                reader.execute(
                    "SELECT 1 FROM event WHERE run_id = ? AND item_id = ?"
                    " AND type = 'item.state_changed'"
                    " AND data LIKE '%waiting at the landing barrier%'",
                    (RUN_ID, b),
                ).fetchone()
            )
        finally:
            reader.close()

    def first(tree: Path) -> None:
        (tree / "alpha.py").write_text("a\n", encoding="utf-8")
        assert second_done.wait(PATIENCE_S), "the second item never finished its work"
        deadline = time.monotonic() + PATIENCE_S
        while not second_is_queued_behind_us() and time.monotonic() < deadline:
            time.sleep(0.02)

    def second(tree: Path) -> None:
        (tree / "beta.py").write_text("b\n", encoding="utf-8")
        second_done.set()

    assert (
        _drive(conn, path, repo, _Executor({a: first, b: second}), max_parallel=2)
        == "goal_verified"
    )

    subjects = _git(repo, "log", "--format=%s").splitlines()
    assert subjects[1].startswith(a), "ordinal 0 must be the older commit"
    assert subjects[0].startswith(b)
    waiting = [
        event["data"]["reason"]
        for event in read_events(path)
        if event["type"] == "item.state_changed"
        and event["item_id"] == b
        and event["data"]["to"] == "verifying"
    ]
    assert waiting and "waiting at the landing barrier behind 1 item(s)" in waiting[0]
    assert a in waiting[0]


def test_parallel_build_control_no_worker_opens_its_own_connection(repo, db, monkeypatch):
    """`_drive_batch` opens every worker's connection before any worker runs.

    `db.reconnect` finds the database by reading ``PRAGMA database_list`` off
    the connection handed to it, and two threads doing that against one
    ``sqlite3.Connection`` at once read back each other's statement:
    ``'NoneType' object is not subscriptable``, or ``cannot reconnect to an
    in-memory database`` raised at a database on disk. `lifecycle._drive_batch`
    already hoists the reconnects onto the driver's thread and its comment says
    why, and nothing asserted it, so the guarantee lived in a comment while
    `tests/test_devlog_race.py` was still reconnecting inside its threads and
    failing about once in every few hundred suite runs because of it.

    Asserted as "which thread called", not as "how many": a future
    `_drive_batch` that opened connections lazily per worker would keep the
    count and lose the property.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)
    driver = threading.get_ident()
    callers: list[int] = []
    real = lifecycle.db.reconnect

    def watched(shared):
        callers.append(threading.get_ident())
        return real(shared)

    monkeypatch.setattr(lifecycle.db, "reconnect", watched)

    def body(name):
        def write(tree: Path) -> None:
            (tree / f"{name}.py").write_text(f"{name} = 1\n", encoding="utf-8")

        return write

    state = _drive(
        conn, path, repo, _Executor({a: body("alpha"), b: body("beta")}), max_parallel=2
    )

    assert state == "goal_verified"
    assert len(callers) == 2, "the batch did not open one connection per worker"
    assert set(callers) == {driver}, (
        "a worker opened its own connection, so two threads can read"
        " PRAGMA database_list off the shared connection at once"
    )


def test_control_an_item_that_never_lands_does_not_strand_the_batch(repo, db):
    """The control on the barrier's release: it is a ``finally``, not a step.

    Item 1 ends inside its work phase (an empty extraction here, but a pause,
    an exhausted credential and a ceiling trip all end the same way) and never
    reaches a landing at all. If release were part of the landing, item 2 would
    wait on it forever and this test would hang rather than fail, which is why
    it is here: one parked item deadlocking the rest of the batch is a failure
    no assertion elsewhere would catch.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_build_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",))
    _mk_build_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",))
    _freeze(conn)

    class Quits:
        def run_step(self, item_id, worktree, payload):
            if item_id == a and payload.step == "EXECUTE":
                raise loop.EmptyExtraction("said nothing at all")
            if payload.step == "EXECUTE":
                (Path(worktree) / "beta.py").write_text("b\n", encoding="utf-8")
            return _note(f"{payload.step} done")

    _drive(conn, path, repo, Quits(), max_parallel=2)

    states = dict(conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,)))
    assert states[b] == "done", "the second item landed despite the first not landing"
    assert states[a] != "done"
    assert _registered_worktrees(repo) == []
