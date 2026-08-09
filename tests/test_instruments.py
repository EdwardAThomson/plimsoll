"""Two instruments that misled, and the evidence that they no longer do.

ROADMAP.md item 4. Both defects are the same shape: a reader is told something
the run did not do, or is told nothing about something it did.

- **`verify.suspect` named a verify that never ran.**
  `queue.verify_looks_suspect` fires on two recorded failures whose error text
  is identical. Two refused applies of one item produce identical text and no
  verify runs in either, so at the default retry limit of 2 the park emitted
  `verify.suspect` and pointed an operator at a check that never executed.
  Stage 3 keeps the sentence out of the retry *prompt* by rendering
  `_conflict_block` instead; the event was what remained.
- **A narrowed batch was stderr and nothing else.** `isolation` logged
  "narrowing the batch to N" and no record survived the run, so a parallel run
  that quietly ran at one worker was indistinguishable from a run that had no
  parallel items in it.

Both fixes ride existing fields and existing event types, because the ``type``
CHECK is generated from ``db.EVENT_TYPES`` and a new one is a migration. The
suspect fix reads the ``landing`` field already on the ``verifying`` to
``failed`` edge; the narrowing fix puts a ``narrowing`` field on
``loop.heartbeat``, which is the beat the loop already emits at the boundary
where a batch is dispatched.

Every test that can start from a real caller does: `lifecycle.run_loop` or
`loop.run_item`, a real git repository, a real refused ``git apply``, a real
failing verify. The conflicts here are `progress.landing_failures`' serial
shape, which is not hypothetical: run ``r_136b30b1ef70`` recorded one, on a run
with no parallel items at all, when an item's own step wrote at the run root
and the landing patch then added a path that was already there (its F-73).

``-k "suspect and control"`` selects the one control that proves the heuristic
still fires when it should, and ``-k "narrowing and control"`` the one that
proves an unnarrowed batch writes nothing. Those two matter more than the
fixes: this project has already shipped instruments that went quiet, and a
signal that never fires costs more than one that fires wrongly.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from plimsoll import capacity, isolation, lifecycle, loop, progress, queue
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.loop import StepResult
from plimsoll.turn import Usage

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

SUSPECT_SENTENCE = (
    "every attempt failed identically; the verify may be asserting"
    " something the item was never asked to satisfy"
)


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _try_git(root, *args) -> int:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True).returncode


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


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo, reaped of every linked worktree before it is released."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "instrument-test")
    _git(root, "config", "user.email", "instrument-test@example.invalid")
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


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int,
    verify: str,
    scope: tuple[str, ...] = (),
    parallel: int = 0,
    max_retries: int | None = None,
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, max_retries, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?, ?, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", parallel, max_retries, NOW),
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


def _pad_iteration_budget(conn: sqlite3.Connection, extra: int) -> None:
    """Extra planned items, so ``ceil(1.5 x items)`` allows the attempts wanted.

    A one-item run allows exactly two attempts, one short of the three the
    dropped-conflict test needs. These rows are never claimed. Call before the
    freeze: the trigger refuses a closed run new items once one is frozen.
    """
    with conn:
        for n in range(extra):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, 'padding', 'build', 'agent', 'pending', 0, 0, ?)",
                (f"i_pad{n:09d}", RUN_ID, 90 + n, NOW),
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
    """Runs a per-item EXECUTE body in whatever tree it is handed."""

    def __init__(self, bodies: dict) -> None:
        self._bodies = bodies

    def run_step(self, item_id, worktree, payload):
        if payload.step == "EXECUTE" and item_id in self._bodies:
            self._bodies[item_id](Path(worktree))
        return _note(f"{payload.step} done")


def _ids(n: int) -> list[str]:
    return [f"i_{'abcdef'[k] * 12}" for k in range(n)]


def _drive(conn, path, root, executor, *, max_parallel):
    return lifecycle.run_loop(
        conn,
        path,
        RUN_ID,
        FauxBackend(script=_audit_ok()),
        root,
        now=NOW,
        max_parallel=max_parallel,
        control_root=root,
        executor=executor,
    )


def _events_of(path, type_: str) -> list[dict]:
    return [event for event in read_events(path) if event["type"] == type_]


def _errors(conn: sqlite3.Connection, item_id: str) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            "SELECT error FROM attempt WHERE item_id = ? AND outcome = 'failed'"
            " ORDER BY seq",
            (item_id,),
        )
    ]


def _collides_at_the_run_root(root: Path, name: str):
    """An EXECUTE body that writes one new file into the worktree and the tree.

    F-73's shape, at the smallest size that reproduces it. The landing patch
    adds ``name``; the run root already has it, so ``git apply`` refuses the
    whole patch (`repo.transfer` never passes ``--3way``) and the item's verify
    is never reached. Deterministic, serial, and identical on every attempt,
    which is exactly the pair of failures the heuristic used to fire on.

    **Different bytes at the two ends, deliberately.** `repo.reconciled_base`
    concedes a path the run root already holds *identical* content for, which
    is the rehearsed-verify case and is not a conflict; two versions of one new
    file is the case it refuses, and the case this needs.
    """

    def body(tree: Path) -> None:
        (tree / name).write_text("landed = 1\n", encoding="utf-8")
        (root / name).write_text("somebody else was here\n", encoding="utf-8")

    return body


# --- verify.suspect: the failures it is allowed to reason from ---------------


def test_two_refused_applies_raise_no_suspicion_of_a_verify_that_never_ran(repo, db):
    """The defect, driven from `lifecycle.run_loop` to the park it fires at.

    Both attempts are refused at the apply, which is the landing's first act,
    so no verify ran in either and the two errors are identical because the
    same file collided twice. Under the default limit of 2 the second one parks
    the item, and the park is where `record_failure` asks the heuristic.

    Four things are asserted, and the first three are the premise: without them
    the test would pass by never producing the failure it is about.
    """
    conn, path = db
    (item,) = _ids(1)
    _mk_item(conn, item, ordinal=0, verify="test -f landed.py")
    _freeze(conn)

    _drive(
        conn, path, repo,
        _Executor({item: _collides_at_the_run_root(repo, "landed.py")}), max_parallel=1,
    )

    errors = _errors(conn, item)
    assert len(errors) == 2 and len(set(errors)) == 1, errors
    assert "landing conflicted" in errors[0]
    landings = [
        event["data"].get("landing")
        for event in _events_of(path, "item.state_changed")
        if event["data"].get("to") == "failed"
    ]
    assert [entry and entry["phase"] for entry in landings] == ["apply", "apply"]
    (state,) = conn.execute("SELECT state FROM item WHERE id = ?", (item,)).fetchone()
    assert state == "blocked"
    # The whole point. Two identical errors, no verify behind either of them,
    # and nothing telling an operator to go and read one.
    assert _events_of(path, "verify.suspect") == []


def test_a_repeated_verify_failure_still_raises_suspect_control(repo, db):
    """THE CONTROL. The heuristic is right more often than it is wrong.

    Same driver, same limit, same two identical errors, and this time a verify
    really did run and really did fail the same way twice. That is the shape
    the sentence was written for and it must still arrive: this project has
    shipped four instruments that went quiet when they should not have, and a
    fix that bought silence on the false case by paying with the true one would
    be the fifth.
    """
    conn, path = db
    (item,) = _ids(1)
    _mk_item(conn, item, ordinal=0, verify="test -f never-written.py")
    _freeze(conn)

    def body(tree: Path) -> None:
        (tree / "something-else.py").write_text("work = 1\n", encoding="utf-8")

    _drive(conn, path, repo, _Executor({item: body}), max_parallel=1)

    errors = _errors(conn, item)
    assert len(errors) == 2 and len(set(errors)) == 1, errors
    # No landing key anywhere: the applies were clean and the verify is what
    # refused the work, twice, identically.
    assert not [
        event
        for event in _events_of(path, "item.state_changed")
        if "landing" in event["data"]
    ]
    suspect = _events_of(path, "verify.suspect")
    assert len(suspect) == 1
    assert suspect[0]["data"]["reason"] == SUSPECT_SENTENCE
    assert suspect[0]["item_id"] == item


def test_a_dropped_conflict_still_leaves_the_verify_failures_counting(repo, db):
    """Dropped per attempt, not disqualifying the item.

    Three attempts at ``max_retries=3``: the first is refused at the apply, the
    second and third run the verify and fail it identically. The conflict is
    not evidence about any verify and comes out; the two that are stay in, and
    the heuristic fires on them.

    This is what makes the correlation load-bearing rather than decorative. A
    fix that suppressed the sentence for any item that had ever conflicted
    would pass the two tests above and fail this one, and it would have made
    the instrument quiet on an item whose verify was genuinely wrong. It also
    fires where the raw error text could not: unfiltered the three errors read
    as two distinct strings and the heuristic returned nothing at all.
    """
    conn, path = db
    (item,) = _ids(1)
    _pad_iteration_budget(conn, 3)
    _mk_item(conn, item, ordinal=0, verify="test -f never-written.py", max_retries=3)
    _freeze(conn)
    attempts: list[int] = []

    def body(tree: Path) -> None:
        attempts.append(1)
        (tree / "work.py").write_text("work = 1\n", encoding="utf-8")
        if len(attempts) == 1:
            # Only the first attempt collides; the retries land cleanly and
            # reach the verify, which refuses them.
            (repo / "work.py").write_text("somebody else was here\n", encoding="utf-8")

    executor = _Executor({item: body})
    for _ in range(3):
        loop.run_item(conn, path, item, FauxBackend(script=[]), repo, now=NOW, executor=executor)

    errors = _errors(conn, item)
    assert len(errors) == 3, errors
    assert "landing conflicted" in errors[0]
    assert errors[1] == errors[2] and "landing conflicted" not in errors[1]
    suspect = _events_of(path, "verify.suspect")
    assert len(suspect) == 1
    assert suspect[0]["data"]["reason"] == SUSPECT_SENTENCE


def test_the_landing_is_correlated_to_its_own_attempt_and_no_other(repo, db):
    """The join the event table looked unable to make.

    `LATER.md` recorded that closing this needs the ``landing`` field
    *"correlated per attempt"* and that *"the event table has no attempt id, so
    it is not a one-liner"*. The column is still absent and the correlation is
    still exact: ``attempt.ended`` carries the attempt's own ``seq``, and
    `record_failure` emits it and then the ``failed`` edge before anything else
    can write for that item. So the two are joined by adjacency in one item's
    own stream, which is what `queue._refused_applies` reads.

    Asserted on the stream a real run left, not on a hand-built one: attempt 0
    is the refusal and attempts 1 and 2 are not, and the function says so by
    ``seq`` rather than by count.
    """
    conn, path = db
    (item,) = _ids(1)
    _pad_iteration_budget(conn, 3)
    _mk_item(conn, item, ordinal=0, verify="test -f never-written.py", max_retries=3)
    _freeze(conn)
    attempts: list[int] = []

    def body(tree: Path) -> None:
        attempts.append(1)
        (tree / "work.py").write_text("work = 1\n", encoding="utf-8")
        if len(attempts) == 1:
            (repo / "work.py").write_text("somebody else was here\n", encoding="utf-8")

    executor = _Executor({item: body})
    for _ in range(3):
        loop.run_item(conn, path, item, FauxBackend(script=[]), repo, now=NOW, executor=executor)

    assert queue._refused_applies(conn, item) == {0}
    # And the ordinal reading it replaces would have been wrong here for a
    # different reason too: the failed attempts and the failed edges are the
    # same three rows only because nothing halted.
    assert len(_errors(conn, item)) == 3


# --- batch narrowing: the record that was only ever a line on stderr ---------


def _narrowings(path) -> list[dict]:
    return [
        event["data"]["narrowing"]
        for event in _events_of(path, "loop.heartbeat")
        if "narrowing" in event["data"]
    ]


def _forced_capacity(monkeypatch, available_mb: int | None) -> None:
    monkeypatch.setattr(
        capacity, "probe", lambda: capacity.Capacity(available_mb, "test probe")
    )


def test_a_run_narrowed_to_one_worker_says_so_where_a_reader_will_find_it(
    repo, db, monkeypatch
):
    """The condition ROADMAP.md item 5's M1 flake fires under, recorded.

    Two parallel build items, ``--max-parallel 2``, and a machine reporting
    1200 MiB free: `capacity.affordable_workers` allows one worker, the batch
    is dropped and both items run serially. The run still finishes, both items
    still tick, and until this existed the only difference between that run and
    a run with no parallel items in it was a line on stderr that nobody kept.

    Driven from `lifecycle.run_loop`, so the narrowing is the one the real
    dispatch took rather than one a test asked for.
    """
    conn, path = db
    _forced_capacity(monkeypatch, 1200)
    a, b = _ids(2)
    _mk_item(conn, a, ordinal=0, verify="test -f alpha.py", scope=("alpha.py",), parallel=1)
    _mk_item(conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",), parallel=1)
    _freeze(conn)

    def writes(name: str):
        return lambda tree: (tree / name).write_text(f"{name} = 1\n", encoding="utf-8")

    state = _drive(
        conn, path, repo, _Executor({a: writes("alpha.py"), b: writes("beta.py")}),
        max_parallel=2,
    )

    assert state == "goal_verified"
    recorded = _narrowings(path)
    assert recorded, "a run that went serial under a capacity bound recorded nothing"
    first = recorded[0]
    assert first["workers"] == 1
    assert first["eligible"] == 2
    assert first["bound"] == "capacity"
    assert first["limit"] == 2
    assert "1200 MiB available" in first["reason"]
    # And the operator's report says it, rather than leaving it in the stream.
    line = progress.narrowing_line(conn, RUN_ID)
    assert line is not None
    assert "single worker" in line and "the machine's free memory" in line


def test_narrowing_names_which_of_the_two_bounds_cut_the_batch(db, monkeypatch):
    """Three eligible items, three different narrowings, three different names.

    ``--max-parallel`` is the operator's ceiling and `capacity.affordable_workers`
    is the machine's, they compose by taking the smaller, and a reader who
    cannot tell which one cut cannot act on either: one is a flag they chose
    and the other is a box that is too small. The count they are recorded
    against is the whole eligible run, which is not recoverable from the batch
    that came out.
    """
    conn, path = db
    for n, iid in enumerate(_ids(3)):
        _mk_item(conn, iid, ordinal=n, verify="true", scope=(f"{iid}.py",), parallel=1)
    _freeze(conn)

    _forced_capacity(monkeypatch, 64_000)
    assert len(isolation.parallel_batch(conn, RUN_ID, limit=2)) == 2
    _forced_capacity(monkeypatch, 1200)
    assert isolation.parallel_batch(conn, RUN_ID, limit=4) == []
    assert len(isolation.parallel_batch(conn, RUN_ID, limit=2)) == 0

    operator, machine, both = _narrowings(path)
    assert (operator["bound"], operator["workers"], operator["limit"]) == ("operator", 2, 2)
    assert operator["eligible"] == 3 and operator["reason"] is None
    assert (machine["bound"], machine["workers"], machine["limit"]) == ("capacity", 1, 4)
    assert (both["bound"], both["workers"], both["limit"]) == ("both", 1, 2)
    assert both["eligible"] == 3


def test_a_narrowing_that_did_not_happen_records_nothing_control(db, monkeypatch):
    """THE CONTROL, and the reason the record is worth reading at all.

    A batch that got every eligible item writes no ``narrowing``, so its
    absence keeps meaning "nothing was cut" rather than "nobody looked". The
    same for a single ready item, which is not a narrowed batch but the
    ordinary serial case and would otherwise report a narrowing to one worker
    on every serial run in the project.

    ``loop.heartbeat`` is asserted on directly rather than through the field,
    because riding an existing type is only safe if the beats that are not
    about narrowing stay silent about it.
    """
    conn, path = db
    _forced_capacity(monkeypatch, 64_000)
    a, b = _ids(2)
    _mk_item(conn, a, ordinal=0, verify="true", scope=("a.py",), parallel=1)
    _mk_item(conn, b, ordinal=1, verify="true", scope=("b.py",), parallel=1)
    _freeze(conn)

    assert len(isolation.parallel_batch(conn, RUN_ID, limit=4)) == 2
    assert _narrowings(path) == []
    assert _events_of(path, "loop.heartbeat") == []

    with conn:
        conn.execute("UPDATE item SET state = 'done' WHERE id = ?", (b,))
    assert isolation.parallel_batch(conn, RUN_ID, limit=4) == []
    assert _narrowings(path) == []
    assert progress.narrowing_line(conn, RUN_ID) is None
