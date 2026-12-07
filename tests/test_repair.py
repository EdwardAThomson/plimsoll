"""The REPAIR step (`plimsoll/repair.py`): a failed verify, fixed in place once.

**The failure.** Run ``r_dfba67967637``, item ``i_6c033a203b4d``: an hour of
work, 843 lines across 16 files, five verify commands passed and the sixth
failed one line of a self-test. The attempt was recorded as failed, the tree
was reset to the last commit, and the item started again from nothing.

**What is asserted here**, each against the thing that would show it false:

- a repair that fixes the cause ends in an ordinary tick and one commit, with
  EXECUTE run once (the work was not redone) and the whole verify sequence run
  twice (not only the command that failed);
- a repair that does not fix it ends in the ordinary recorded failure, the run
  root back at the last commit and the retry starting from nothing, exactly as
  before;
- no repair is taken after a stopped or crashed step, on a pause, on exit 2,
  on a hung verify, or in a gated landing;
- the bound is ``run.max_repairs`` per attempt, and a run that recorded none
  takes none, which is the control for everything above;
- the protections the work step is under hold for the repair step at least as
  strictly: the amendment door is shut, an assertion-count drop still halts,
  the failed sequence's receipts cannot tick, and a repair that changed
  nothing is not verified again.

Faux backend and executor doubles throughout; nothing here starts a model.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import threading
from pathlib import Path

import pytest

from plimsoll import (
    bounds,
    cli,
    findings,
    isolation,
    lifecycle,
    loop,
    progress,
    queue,
    receipts,
    repair,
    step_tools,
)
from plimsoll.db import SCHEMA_VERSION, open_db
from plimsoll.events import events_path, read_events
from plimsoll.executor import DelegateExecutor
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.payload import (
    ALL_STEPS,
    REPAIR_STEP,
    STEPS,
    PinnedContext,
    PriorAttempt,
    RepairBrief,
    assemble_payload,
)
from plimsoll.step import StepResult, StepStop
from plimsoll.turn import TransientBackendError, Usage

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# Two commands, so "which passed" and "the whole sequence runs again" are both
# observable: the first passes on what EXECUTE wrote, the second is the one a
# repair has to make pass.
FIRST = "test -f made.txt"
SECOND = "grep -q right out.txt"


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _commit_count(root) -> int:
    return int(_git(root, "rev-list", "--count", "HEAD").strip())


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "repair-test")
    _git(root, "config", "user.email", "repair-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    try:
        yield root
    finally:
        listing = subprocess.run(
            ["git", "-C", str(root), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
        ).stdout
        for line in listing.splitlines():
            if line.startswith("worktree ") and Path(line[9:]) != root:
                subprocess.run(
                    ["git", "-C", str(root), "worktree", "remove", "--force", line[9:]],
                    capture_output=True,
                )
                shutil.rmtree(line[9:], ignore_errors=True)


def _open(tmp_path, max_repairs: int | None = 1):
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at, max_repairs) VALUES (?, 'p', 'closed',"
            " 'build the thing', 'create', 'faux', 'faux-1', 'loop', ?, ?)",
            (RUN_ID, NOW, max_repairs),
        )
    return conn, events_path(state)


@pytest.fixture
def db(tmp_path):
    """A run that takes one repair per attempt, which is what a new run records."""
    conn, path = _open(tmp_path)
    yield conn, path
    conn.close()


def _mk_item(
    conn: sqlite3.Connection,
    iid: str = ITEM,
    *,
    ordinal: int = 0,
    verify: tuple[str, ...] = (FIRST, SECOND),
    timeout_s: int = 60,
    kind: str = "build",
    parallel: int = 0,
    assertion_regex: str | None = None,
    scope: tuple[str, ...] = (),
    freeze: bool = True,
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'agent', 'ready', 0, 0, ?, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", kind, parallel, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s,"
                " assertion_regex) VALUES (?, ?, ?, ?, ?)",
                (f"v_{iid}_{index}", iid, command, timeout_s, assertion_regex),
            )
        for pattern in scope:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (iid, pattern),
            )
        if freeze:
            conn.execute("UPDATE item SET frozen = 1")


def _result(step: str, text: str | None = None, *, cost: float | None = None, **more):
    return StepResult(
        text=text or f"{step} done",
        tool_calls=0,
        requeries=0,
        transport_retries=0,
        usages=(
            Usage(prompt_tokens=1, completion_tokens=1, cost_usd=cost, model="faux-1"),
        ),
        step=step,
        **more,
    )


def _wrong(tree: Path) -> None:
    """What EXECUTE leaves: the first verify satisfied, the second not."""
    (tree / "made.txt").write_text("made\n", encoding="utf-8")
    (tree / "out.txt").write_text("wrong\n", encoding="utf-8")


def _fix(tree: Path) -> None:
    (tree / "out.txt").write_text("right\n", encoding="utf-8")


def _not_a_fix(tree: Path) -> None:
    """A change, so the repair is verified again, that fixes nothing."""
    (tree / "out.txt").write_text("still wrong\n", encoding="utf-8")


class _Executor:
    """A delegate stand-in: each step's body writes straight into its tree.

    ``bodies`` maps a step name to a callable given the tree, or to a list of
    them consumed one per call of that step (so a second repair, or a second
    attempt's EXECUTE, can differ from the first). ``seen`` keeps, per step,
    every ``(tree, rendered payload)`` it was handed.
    """

    def __init__(self, bodies: dict, *, results: dict | None = None) -> None:
        self._bodies = {
            step: list(body) if isinstance(body, list) else body
            for step, body in bodies.items()
        }
        self._results = results or {}
        self.seen: dict[str, list[tuple[Path, str]]] = {}
        self._lock = threading.Lock()

    def calls(self, step: str) -> int:
        return len(self.seen.get(step, ()))

    def run_step(self, item_id, worktree, payload):
        step = payload.step
        with self._lock:
            self.seen.setdefault(step, []).append((Path(worktree), payload.render()))
            body = self._bodies.get(step)
            if isinstance(body, list):
                body = body.pop(0) if body else None
        if body is not None:
            body(Path(worktree))
        made = self._results.get(step)
        return made(step) if made is not None else _result(step)


def _run(conn, path, repo, executor, **more) -> str:
    return loop.run_item(
        conn, path, ITEM, FauxBackend(script=[]), repo, now=NOW, executor=executor, **more
    )


def _edges(path, item_id: str = ITEM) -> list[dict]:
    return [
        event["data"]
        for event in read_events(path)
        if event["type"] == "item.state_changed" and event["item_id"] == item_id
    ]


def _transitions(path, item_id: str = ITEM) -> list[tuple[str, str]]:
    return [(edge["from"], edge["to"]) for edge in _edges(path, item_id)]


def _repair_phases(path, item_id: str = ITEM) -> list[str]:
    return [e["repair"]["phase"] for e in _edges(path, item_id) if "repair" in e]


def _failed_repair(path, item_id: str = ITEM) -> dict:
    """The ``repair`` key on this item's newest ``failed`` edge."""
    failed = [edge for edge in _edges(path, item_id) if edge["to"] == "failed"]
    return failed[-1]["repair"]


def _attempts(conn, item_id: str = ITEM) -> list[tuple]:
    return conn.execute(
        "SELECT seq, outcome, error FROM attempt WHERE item_id = ? ORDER BY seq",
        (item_id,),
    ).fetchall()


def _clean(repo) -> bool:
    return not _git(repo, "status", "--porcelain").strip()


# --- the repair that works ---------------------------------------------------


def test_a_repair_fixes_the_failed_verify_in_place_and_the_item_commits(repo, db):
    """The case the step exists for, end to end."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})
    before = _commit_count(repo)

    state = _run(conn, path, repo, executor)

    assert state == "done"
    # The work was not redone: one PREPARE, one EXECUTE, one attempt.
    assert executor.calls("PREPARE") == 1
    assert executor.calls("EXECUTE") == 1
    assert executor.calls("REPAIR") == 1
    assert _attempts(conn) == [(0, "ok", None)]
    assert conn.execute(
        "SELECT state, consecutive_failures FROM item WHERE id = ?", (ITEM,)
    ).fetchone() == ("done", 0)
    # One commit, holding the work and the fix together.
    assert _commit_count(repo) == before + 1
    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert {"made.txt", "out.txt"} <= set(committed)
    assert (repo / "out.txt").read_text(encoding="utf-8") == "right\n"
    assert _clean(repo)


def test_the_repair_is_two_transitions_and_every_edge_says_which_repair(repo, db):
    """`pl progress` and the events log can see it happened and how it ended."""
    conn, path = db
    _mk_item(conn)
    _run(conn, path, repo, _Executor({"EXECUTE": _wrong, "REPAIR": _fix}))

    assert _transitions(path) == [
        ("ready", "running"),
        ("running", "verifying"),
        ("verifying", "running"),
        ("running", "verifying"),
        ("verifying", "done"),
    ]
    edges = _edges(path)
    assert "repair" not in edges[0] and "repair" not in edges[1]
    started, finished, done = (edge["repair"] for edge in edges[2:])
    assert started == {
        "round": 1,
        "limit": 1,
        "phase": "started",
        "verify_cmd_id": f"v_{ITEM}_1",
        "command": SECOND,
        "exit_code": 1,
        "passed": [f"v_{ITEM}_0"],
        "not_run": [],
    }
    assert finished == {
        "round": 1,
        "limit": 1,
        "phase": "finished",
        "files": ["out.txt"],
        "files_total": 1,
    }
    assert done == {"round": 1, "limit": 1, "phase": "passed"}
    assert edges[2]["reason"].startswith("repair 1/1: verify failed (1): ")
    assert edges[3]["reason"] == "REPAIR finished"
    # The step reports through `step.model` like any other, in order.
    steps = [e["data"]["step"] for e in read_events(path) if e["type"] == "step.model"]
    assert steps == ["PREPARE", "EXECUTE", "REPAIR", "COMMIT"]


def test_the_whole_verify_sequence_runs_again_not_only_the_failed_command(repo, db):
    conn, path = db
    _mk_item(conn)
    _run(conn, path, repo, _Executor({"EXECUTE": _wrong, "REPAIR": _fix}))

    ran = [
        (e["data"]["command"], e["data"]["exit_code"])
        for e in read_events(path)
        if e["type"] == "verify.ran"
    ]
    assert ran == [(FIRST, 0), (SECOND, 1), (FIRST, 0), (SECOND, 0)]
    # Every execution kept its own receipt: the failed sequence is history,
    # not overwritten (SPEC.md §3, "retry history is append-only").
    rows = conn.execute(
        "SELECT verify_cmd_id, exit_code FROM receipt WHERE item_id = ? ORDER BY rowid",
        (ITEM,),
    ).fetchall()
    assert rows == [
        (f"v_{ITEM}_0", 0),
        (f"v_{ITEM}_1", 1),
        (f"v_{ITEM}_0", 0),
        (f"v_{ITEM}_1", 0),
    ]
    assert len({r[0] for r in conn.execute("SELECT id FROM receipt")}) == 4


def test_a_serial_items_repair_runs_in_its_worktree_not_in_the_run_root(repo, db):
    """PARALLEL-BUILD.md stage 1 holds for the fourth step as for the first two."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})
    _run(conn, path, repo, executor)

    execute_tree = executor.seen["EXECUTE"][0][0]
    repair_tree = executor.seen["REPAIR"][0][0]
    assert repair_tree == execute_tree
    assert repair_tree != repo
    assert repair_tree == isolation.work_tree_dir(repo, ITEM)
    # COMMIT is the land-phase step and still gets the run root.
    assert executor.seen["COMMIT"][0][0] == repo


def test_the_repair_is_told_what_failed_what_passed_and_what_it_may_not_do(repo, db):
    conn, path = db
    _mk_item(conn, verify=(FIRST, "cat out.txt; grep -q right out.txt", "test -f later.txt"))

    def fix(tree: Path) -> None:
        _fix(tree)
        (tree / "later.txt").write_text("x\n", encoding="utf-8")

    class _OwnsItsLoop(_Executor):
        # A delegate: it can run commands and read any path, so it is the
        # route that is told where the verify ran.
        owns_tool_loop = True

    executor = _OwnsItsLoop(
        {"EXECUTE": _wrong, "REPAIR": fix},
        results={"EXECUTE": lambda step: _result(step, "EXECUTE-NOTE: wrote both files")},
    )
    assert _run(conn, path, repo, executor) == "done"

    text = executor.seen["REPAIR"][0][1]
    assert "You are the REPAIR step" in text
    assert f"Failed: [v_{ITEM}_1] `cat out.txt; grep -q right out.txt`, exit 1" in text
    # The tail of what the failing command printed.
    assert "wrong" in text.split("What it printed")[1].split("Passed before it")[0]
    assert f"- [v_{ITEM}_0] `{FIRST}`" in text.split("Passed before it")[1]
    assert f"- [v_{ITEM}_2] `test -f later.txt`" in text.split("Not run yet")[1]
    assert "EXECUTE-NOTE: wrote both files" in text
    assert "Do not weaken, skip, delete" in text
    assert "runs the full verify sequence again from the first" in text
    # Where the verify ran, since that is not where this step works.
    assert f"The verify ran in `{repo}`" in text
    # The amendment door is named as shut and its recipe is not printed.
    assert "`plimsoll amend-verify` is not available to this step" in text
    assert "--justified-by" not in text
    # And the harness still keeps the commit for itself.
    assert "The commit is the harness's, not yours" in text


def test_the_commit_body_is_told_there_was_a_repair(repo, db):
    conn, path = db
    _mk_item(conn)
    executor = _Executor(
        {"EXECUTE": _wrong, "REPAIR": _fix},
        results={"REPAIR": lambda step: _result(step, "REPAIR-NOTE: out.txt said wrong")},
    )
    _run(conn, path, repo, executor)

    commit_input = executor.seen["COMMIT"][0][1]
    assert "a REPAIR step changed the tree before they passed" in commit_input
    assert "REPAIR-NOTE: out.txt said wrong" in commit_input


def test_control_an_item_that_verifies_first_time_has_no_repair_anywhere(repo, db):
    """The control: the step is conditional, and its absence leaves no trace."""
    conn, path = db
    _mk_item(conn)

    def right_first_time(tree: Path) -> None:
        _wrong(tree)
        _fix(tree)

    executor = _Executor({"EXECUTE": right_first_time})
    assert _run(conn, path, repo, executor) == "done"

    assert executor.calls("REPAIR") == 0
    assert _repair_phases(path) == []
    assert _transitions(path) == [
        ("ready", "running"),
        ("running", "verifying"),
        ("verifying", "done"),
    ]
    assert "REPAIR" not in executor.seen["COMMIT"][0][1]


def test_the_harness_owned_loop_gives_repair_executes_tools_and_no_more(repo, db):
    """Through `loop.run_step` and the faux backend, not an executor double."""
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(
        script=[
            text_response("note: write made.txt and out.txt"),
            tool_call_response(
                [
                    ("write_file", {"path": "made.txt", "content": "made\n"}),
                    ("write_file", {"path": "out.txt", "content": "wrong\n"}),
                ]
            ),
            text_response("wrote both"),
            tool_call_response([("read_file", {"path": "out.txt"})]),
            tool_call_response([("write_file", {"path": "out.txt", "content": "right\n"})]),
            text_response("out.txt held the wrong word; corrected"),
            text_response("summary: two files"),
        ]
    )

    assert loop.run_item(conn, path, ITEM, backend, repo, now=NOW) == "done"
    assert (repo / "out.txt").read_text(encoding="utf-8") == "right\n"
    repair_calls = [
        call for call in backend.calls
        if "the REPAIR step" in call["messages"][0]["content"]
    ]
    assert repair_calls, "the REPAIR session never reached the backend"
    # A fresh session on this route, like every other step of it (SPEC.md §4).
    assert len(repair_calls[0]["messages"]) == 1
    assert step_tools.STEP_TOOLS["REPAIR"] == step_tools.STEP_TOOLS["EXECUTE"]
    assert step_tools.STEP_TOOLS["COMMIT"] == ()


# --- the repair that does not work -------------------------------------------


def test_a_repair_that_does_not_fix_it_falls_back_to_reset_and_retry(repo, db):
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _not_a_fix})
    before = _commit_count(repo)

    state = _run(conn, path, repo, executor)

    # Today's ending, unchanged: a recorded failure on the §3 breaker.
    assert state == "ready"
    assert _commit_count(repo) == before
    [(seq, outcome, error)] = _attempts(conn)
    assert (seq, outcome) == (0, "failed")
    # The failed verify's own sentence and nothing appended to it, so two
    # attempts that fail one check read identically whatever their repairs did
    # (`queue.verify_looks_suspect`). What became of the repair is a field.
    assert error == f"verify failed (1): {SECOND}"
    assert conn.execute(
        "SELECT consecutive_failures FROM item WHERE id = ?", (ITEM,)
    ).fetchone() == (1,)
    # The run root is back at the last commit: nothing of the attempt is left.
    assert _clean(repo)
    assert not (repo / "out.txt").exists() and not (repo / "made.txt").exists()
    assert _transitions(path) == [
        ("ready", "running"),
        ("running", "verifying"),
        ("verifying", "running"),
        ("running", "verifying"),
        ("verifying", "failed"),
        ("failed", "ready"),
    ]
    assert _repair_phases(path) == ["started", "finished", "failed"]


def test_the_retry_after_a_failed_repair_starts_from_nothing_and_is_told(repo, db):
    conn, path = db
    _mk_item(conn)
    found: list[bool] = []

    def execute(tree: Path) -> None:
        found.append((tree / "out.txt").exists() or (tree / "made.txt").exists())
        _wrong(tree)

    executor = _Executor({"EXECUTE": execute, "REPAIR": _not_a_fix})
    assert _run(conn, path, repo, executor) == "ready"
    assert _run(conn, path, repo, executor) == "blocked"

    # Both attempts began on a tree with none of the last attempt's files.
    assert found == [False, False]
    # A repair is per attempt: the second attempt got its own.
    assert executor.calls("EXECUTE") == 2
    assert executor.calls("REPAIR") == 2
    assert [a[1] for a in _attempts(conn)] == ["failed", "failed"]
    # The retry's own prompt carries the failure, repair included.
    retry_prepare = executor.seen["PREPARE"][1][1]
    assert "Previous attempt (this is attempt 2 of 2)" in retry_prepare
    assert "A repair step was also tried on that attempt's tree" in retry_prepare
    # And the retry, unlike the repair, is offered the correction path.
    assert "--justified-by" in retry_prepare
    # Nothing of either attempt is left; the park's own report is.
    assert _git(repo, "status", "--porcelain").split() == ["??", "BLOCKED.md"]


@pytest.mark.parametrize("recorded", [None, 0])
def test_control_a_run_that_recorded_no_repairs_resets_exactly_as_before(
    repo, tmp_path, recorded
):
    """NULL is a run from before schema v32; 0 is an operator who said no."""
    conn, path = _open(tmp_path, max_repairs=recorded)
    try:
        _mk_item(conn)
        executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})

        assert _run(conn, path, repo, executor) == "ready"

        assert executor.calls("REPAIR") == 0
        assert _repair_phases(path) == []
        assert _transitions(path) == [
            ("ready", "running"),
            ("running", "verifying"),
            ("verifying", "failed"),
            ("failed", "ready"),
        ]
        [(_, outcome, error)] = _attempts(conn)
        assert (outcome, error) == ("failed", f"verify failed (1): {SECOND}")
        assert _clean(repo)
    finally:
        conn.close()


# --- when no repair is taken -------------------------------------------------


def _stopped(step: str) -> StepResult:
    return _result(
        step,
        "delegate step stopped by the harness: no progress",
        stopped=StepStop(kind="no_progress", reason="no progress for 600s"),
    )


def _crashed(step: str) -> StepResult:
    return _result(step, "delegate step failed: exited 1", failed=True)


@pytest.mark.parametrize(
    "step, ended", [("EXECUTE", _stopped), ("EXECUTE", _crashed), ("PREPARE", _stopped)]
)
def test_no_repair_after_a_step_that_did_not_run_to_its_own_end(repo, db, step, ended):
    """A timeout or a crash keeps the reset: that tree was never finished."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix}, results={step: ended})

    assert _run(conn, path, repo, executor) == "ready"

    assert executor.calls("REPAIR") == 0
    assert _repair_phases(path) == []
    assert _attempts(conn)[0][1] == "failed"
    assert _clean(repo)


def test_the_delegates_failed_step_says_so_as_a_fact():
    """`StepResult.failed` is what `ItemAttempt.work_finished` reads."""
    crashed = DelegateExecutor._failure("exited 1: boom", "EXECUTE")
    assert crashed.failed is True
    assert _result("EXECUTE").failed is False


def test_no_repair_when_a_pause_is_waiting(repo, db):
    """Pause keeps today's behaviour: the failed verify is recorded, no new step."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})

    def control():
        # Quiet until the verify has run, so the pause is first seen at the
        # one poll this test is about.
        (ran,) = conn.execute("SELECT COUNT(*) FROM receipt").fetchone()
        return "pause" if ran else None

    assert _run(conn, path, repo, executor, control=control) == "ready"
    assert executor.calls("REPAIR") == 0
    assert _attempts(conn)[0][1] == "failed"


def test_a_pause_during_the_repair_abandons_the_attempt_and_resets(repo, db):
    conn, path = db
    _mk_item(conn)
    repairing = threading.Event()

    def fix(tree: Path) -> None:
        _fix(tree)
        repairing.set()

    executor = _Executor({"EXECUTE": _wrong, "REPAIR": fix})
    state = _run(
        conn, path, repo, executor,
        control=lambda: "pause" if repairing.is_set() else None,
    )

    assert state == "paused"
    [(_, outcome, error)] = _attempts(conn)
    assert (outcome, error) == ("abandoned", "pause requested")
    # Released from `running`, where the repair had put it, and nothing of the
    # attempt is left in the run root for the next item to commit.
    assert _transitions(path)[-1] == ("running", "ready")
    assert conn.execute(
        "SELECT state, consecutive_failures FROM item WHERE id = ?", (ITEM,)
    ).fetchone() == ("ready", 0)
    assert _clean(repo)


def test_no_repair_for_exit_2_which_parks(repo, db):
    conn, path = db
    _mk_item(conn, verify=("exit 2",))
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})

    assert _run(conn, path, repo, executor) == "blocked"
    assert executor.calls("REPAIR") == 0
    assert conn.execute(
        "SELECT block_kind FROM item WHERE id = ?", (ITEM,)
    ).fetchone() == ("sticky",)


def test_no_repair_for_a_verify_that_hung(repo, db):
    """Exit 124 is the harness's word for a hang, and a hang judged nothing."""
    conn, path = db
    _mk_item(conn, verify=("sleep 5",), timeout_s=1)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})

    assert _run(conn, path, repo, executor) == "ready"
    assert executor.calls("REPAIR") == 0
    assert _attempts(conn)[0][2].startswith("verify failed (124)")
    assert 124 in repair.NOT_A_JUDGEMENT


def test_a_repair_step_the_backend_could_not_finish_leaves_the_failure_standing(
    repo, db
):
    """Not a release: the attempt was consumed by a verify, not by weather."""
    conn, path = db
    _mk_item(conn)

    def down(tree: Path) -> None:
        raise TransientBackendError("503 for the fifth time")

    executor = _Executor({"EXECUTE": _wrong, "REPAIR": down})
    assert _run(conn, path, repo, executor) == "ready"

    [(_, outcome, error)] = _attempts(conn)
    assert outcome == "failed"
    assert error == f"verify failed (1): {SECOND}"
    assert "503 for the fifth time" in _failed_repair(path)["detail"]
    assert _repair_phases(path) == ["started", "abandoned", "abandoned"]
    # One sequence only: nothing was verified again.
    assert sum(1 for e in read_events(path) if e["type"] == "verify.ran") == 2
    assert _clean(repo)


# --- the bound ---------------------------------------------------------------


def test_the_default_bound_is_one_repair_per_attempt(repo, db):
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": [_not_a_fix, _fix]})

    # The second body would have fixed it. It is never asked.
    assert _run(conn, path, repo, executor) == "ready"
    assert executor.calls("REPAIR") == 1
    assert bounds.DEFAULT_MAX_REPAIRS == 1


def test_a_run_that_recorded_two_repairs_takes_up_to_two(repo, tmp_path):
    conn, path = _open(tmp_path, max_repairs=2)
    try:
        _mk_item(conn)
        executor = _Executor({"EXECUTE": _wrong, "REPAIR": [_not_a_fix, _fix]})

        assert _run(conn, path, repo, executor) == "done"

        assert executor.calls("REPAIR") == 2
        assert executor.calls("EXECUTE") == 1
        assert _repair_phases(path) == [
            "started", "finished", "started", "finished", "passed",
        ]
        rounds = [e["repair"]["round"] for e in _edges(path) if "repair" in e]
        assert rounds == [1, 1, 2, 2, 2]
        # Three sequences, three sets of receipts, none overwritten.
        assert conn.execute("SELECT COUNT(*) FROM receipt").fetchone() == (6,)
        assert (repo / "out.txt").read_text(encoding="utf-8") == "right\n"
    finally:
        conn.close()


def test_a_repair_spends_from_the_attempt_and_starts_no_new_one(repo, db):
    """It counts against cost like any step, and against iterations not at all."""
    conn, path = db
    _mk_item(conn)
    priced = {s: (lambda step: _result(step, cost=0.25)) for s in ALL_STEPS}
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix}, results=priced)

    assert _run(conn, path, repo, executor) == "done"

    # Four steps at a quarter each, the repair among them.
    assert conn.execute(
        "SELECT cost_usd FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone() == (1.0,)
    assert bounds.iterations_used(conn, RUN_ID) == 1
    repair_cost = [
        e["data"]["cost_usd"]
        for e in read_events(path)
        if e["type"] == "step.model" and e["data"]["step"] == "REPAIR"
    ]
    assert repair_cost == [0.25]


def test_a_repair_that_trips_the_item_ceiling_parks_like_any_other_step(repo, db):
    conn, path = db
    _mk_item(conn)
    cap = bounds.item_ceiling(conn, RUN_ID).cost_usd
    assert cap is not None, "the faux backend is metered, so a dollar cap applies"
    executor = _Executor(
        {"EXECUTE": _wrong, "REPAIR": _fix},
        results={"REPAIR": lambda step: _result(step, cost=cap + 1.0)},
    )

    assert _run(conn, path, repo, executor) == "blocked"

    block_kind, reason = conn.execute(
        "SELECT block_kind, block_reason FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    assert block_kind == "sticky" and "item cost cap tripped" in reason
    # Aborted cheaply: no second verify, no COMMIT step.
    assert executor.calls("COMMIT") == 0
    assert sum(1 for e in read_events(path) if e["type"] == "verify.ran") == 2
    # Nothing of the attempt is left in the run root; the park's report is.
    assert _git(repo, "status", "--porcelain").split() == ["??", "BLOCKED.md"]


def test_repair_limit_reads_the_row_and_is_none_for_a_run_that_predates_it(tmp_path):
    conn, _ = _open(tmp_path, max_repairs=3)
    try:
        assert bounds.repair_limit(conn, RUN_ID) == 3
        with conn:
            conn.execute("UPDATE run SET max_repairs = NULL WHERE id = ?", (RUN_ID,))
        assert bounds.repair_limit(conn, RUN_ID) == bounds.LEGACY_MAX_REPAIRS == 0
        assert bounds.repair_limit(conn, "r_not_in_table") == 0
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE run SET max_repairs = -1 WHERE id = ?", (RUN_ID,))
    finally:
        conn.close()


# --- the protections hold for the repair step --------------------------------


def test_a_repair_that_changes_nothing_is_not_verified_again(repo, db):
    """The same commands over the same tree can only pass by being flaky."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": lambda tree: None})

    assert _run(conn, path, repo, executor) == "ready"

    assert executor.calls("REPAIR") == 1
    assert sum(1 for e in read_events(path) if e["type"] == "verify.ran") == 2
    assert _repair_phases(path) == ["started", "unchanged", "unchanged"]
    assert "changed nothing" in _failed_repair(path)["detail"]


def test_a_good_repair_survives_the_verify_having_written_the_same_file(repo, db):
    """Finding 6. The verify itself rewrites the file the repair then edits, so
    the repair's own delta no longer fits the run root. That is not the
    repair's fault, and the answer is to land the worktree again whole, as the
    first landing did, not to discard a fix that works."""
    conn, path = db
    _mk_item(conn, verify=("echo appended >> out.txt; grep -q right out.txt",))
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})

    assert _run(conn, path, repo, executor) == "done"

    assert _repair_phases(path) == ["started", "finished", "passed"]
    # What was committed is the repair's file plus what the second verify
    # appended to it, and nothing of the first verify's append.
    assert (repo / "out.txt").read_text(encoding="utf-8") == "right\nappended\n"
    assert _clean(repo)


def test_a_repair_that_cannot_be_landed_at_all_leaves_the_failure_standing(
    repo, db, monkeypatch
):
    """All-or-nothing, like the landing: a refused patch changes nothing."""
    from plimsoll import repo as repo_module

    conn, path = db
    _mk_item(conn, verify=("echo appended >> out.txt; grep -q right out.txt",))
    real = loop.land_work
    landings: list[int] = []

    def land(root, work, item_id):
        landings.append(1)
        if len(landings) > 1:
            raise repo_module.TransferConflict("refused", paths=("out.txt",))
        return real(root, work, item_id)

    monkeypatch.setattr(loop, "land_work", land)
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})

    assert _run(conn, path, repo, executor) == "ready"

    assert _repair_phases(path) == ["started", "conflicted", "conflicted"]
    assert "out.txt" in _failed_repair(path)["detail"]
    # Not recorded as a landing conflict: a verify did run and did judge the
    # work, and the retry must be told that, not "nothing judged your work".
    assert all("landing" not in edge for edge in _edges(path))
    assert sum(1 for e in read_events(path) if e["type"] == "verify.ran") == 1
    assert _clean(repo)


def test_a_repair_that_amends_the_verify_is_refused(repo, db):
    """The one door in the freeze is shut for the step that most wants it."""
    conn, path = db
    _mk_item(conn)

    def amend_and_fix(tree: Path) -> None:
        # What `plimsoll amend-verify` does once it has been satisfied: a
        # superseding row justified by a finding. The repair also makes the
        # original command pass, so only the refusal can explain a failure.
        finding = findings.record_finding(
            conn,
            path,
            RUN_ID,
            status="established",
            claim=f"v_{ITEM}_1 cannot be satisfied",
            evidence="it greps for a word",
            obtained_by="reading it",
            root=repo,
            generated_at="2026-12-07T00:00:00Z",
            recorded_at=NOW,
            item_id=ITEM,
        )
        with conn:
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s,"
                " negative_control, supersedes, justified_by)"
                " VALUES (?, ?, 'true', 60, 'false', ?, ?)",
                (f"v_{ITEM}_amended", ITEM, f"v_{ITEM}_1", finding),
            )
        _fix(tree)

    executor = _Executor({"EXECUTE": _wrong, "REPAIR": amend_and_fix})
    assert _run(conn, path, repo, executor) == "ready"

    assert _repair_phases(path) == ["started", "refused", "refused"]
    assert "verify commands changed during the repair step" in (
        _failed_repair(path)["detail"]
    )
    # Nothing was verified again, so nothing could tick on the amended check.
    assert sum(1 for e in read_events(path) if e["type"] == "verify.ran") == 2
    assert _commit_count(repo) == 1


def test_a_repair_that_passes_by_running_fewer_assertions_is_halted(repo, db):
    """`receipts.check_gate`'s drop rule, with the pre-repair receipt as its
    baseline: green over less ground is not green."""
    conn, path = db
    _mk_item(
        conn,
        verify=("cat count.txt && test -f ok.txt",),
        assertion_regex=r"(\d+) passed",
    )

    def execute(tree: Path) -> None:
        (tree / "count.txt").write_text("5 passed\n", encoding="utf-8")

    def delete_tests(tree: Path) -> None:
        (tree / "count.txt").write_text("3 passed\n", encoding="utf-8")
        (tree / "ok.txt").write_text("ok\n", encoding="utf-8")

    executor = _Executor({"EXECUTE": execute, "REPAIR": delete_tests})
    assert _run(conn, path, repo, executor) == "blocked"

    block_kind, reason = conn.execute(
        "SELECT block_kind, block_reason FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    assert block_kind == "sticky"
    assert "assertion count fell 5 → 3" in reason
    assert _commit_count(repo) == 1


def test_control_a_repair_that_keeps_the_assertion_count_ticks(repo, db):
    conn, path = db
    _mk_item(
        conn,
        verify=("cat count.txt && test -f ok.txt",),
        assertion_regex=r"(\d+) passed",
    )

    def execute(tree: Path) -> None:
        (tree / "count.txt").write_text("5 passed\n", encoding="utf-8")

    def honest(tree: Path) -> None:
        (tree / "ok.txt").write_text("ok\n", encoding="utf-8")

    executor = _Executor({"EXECUTE": execute, "REPAIR": honest})
    assert _run(conn, path, repo, executor) == "done"


def test_the_failed_sequences_receipts_cannot_tick_the_repaired_tree(repo, db):
    """`VerifyWindow.opened_after`: same attempt, earlier sequence, stale."""
    conn, path = db
    _mk_item(conn, verify=("true",))
    queue.claim(conn, path, ITEM, claim_id="c", now=NOW)
    attempt = queue.start_attempt(conn, path, ITEM, started_at=NOW)
    tree = receipts.worktree_sha(repo)

    def write(sequence: int) -> None:
        receipts.write_receipt(
            conn, path, RUN_ID,
            item_id=ITEM, verify_cmd_id=f"v_{ITEM}_0", attempt_id=attempt,
            command="true", exit_code=0, duration_ms=1, output_sha256="0" * 64,
            tree_sha=tree, assertion_count=None, negative_control_exit=None,
            ran_at=NOW, sequence=sequence,
        )

    write(0)
    after_first = receipts.last_receipt_rowid(conn, ITEM)
    assert after_first > 0

    # A window that opened after that receipt does not admit it, though the
    # attempt matches, the exit is 0 and the tree is the same tree.
    second = receipts.VerifyWindow(
        attempt_id=attempt, closed_on=tree, opened_after=after_first
    )
    verdict = receipts.check_gate(conn, ITEM, tree_sha=tree, window=second)
    assert verdict.status == "stale"
    assert "earlier verify sequence of this attempt" in verdict.detail

    # Control: the window it was written in admits it, and so does the second
    # window once the second sequence has written its own.
    first = receipts.VerifyWindow(attempt_id=attempt, closed_on=tree)
    assert receipts.check_gate(conn, ITEM, tree_sha=tree, window=first).status == "ok"
    write(1)
    assert receipts.check_gate(conn, ITEM, tree_sha=tree, window=second).status == "ok"
    # And the two sequences' receipts have ids of their own.
    assert receipts.receipt_id("v", "a") != receipts.receipt_id("v", "a", 1)


# --- parallel and isolated items ---------------------------------------------


def test_an_item_confined_to_a_part_directory_is_repaired_in_place(repo, db):
    """A parallel inquiry item works in the run root, so its repair does too,
    under the same part-directory confinement as its EXECUTE."""
    conn, path = db
    part = f"parts/{ITEM}"
    _mk_item(
        conn, kind="inquiry", parallel=1, verify=(f"grep -q right {part}/out.txt",)
    )

    def execute(tree: Path) -> None:
        (tree / part).mkdir(parents=True, exist_ok=True)
        (tree / part / "out.txt").write_text("wrong\n", encoding="utf-8")

    def fix(tree: Path) -> None:
        (tree / part / "out.txt").write_text("right\n", encoding="utf-8")

    executor = _Executor({"EXECUTE": execute, "REPAIR": fix})
    assert _run(conn, path, repo, executor) == "done"

    assert executor.seen["REPAIR"][0][0] == repo
    # Not told the verify ran somewhere else: it ran right here.
    assert "The verify ran in" not in executor.seen["REPAIR"][0][1]
    finished = [e["repair"] for e in _edges(path) if e.get("repair", {}).get("phase") == "finished"]
    assert finished[0]["files"] == [f"{part}/out.txt"]
    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert f"{part}/out.txt" in committed


def test_the_harness_owned_loop_refuses_a_repair_write_outside_the_part(repo):
    """The write door is EXECUTE's door: same refusal, same code."""
    pinned = PinnedContext(
        goal="g", item_id=ITEM, statement="s", state="running",
        verify_commands=("true",), blocked=(), part_scope=f"parts/{ITEM}",
    )
    backend = FauxBackend(
        script=[
            tool_call_response([("write_file", {"path": "escape.txt", "content": "x"})]),
            text_response("done"),
        ]
    )
    loop.run_step(
        assemble_payload(REPAIR_STEP, pinned, carry="brief"), backend, repo, model="faux-1"
    )
    assert not (repo / "escape.txt").exists()
    refusal = backend.calls[1]["messages"][-1]["content"]
    assert "refused" in str(refusal) and f"parts/{ITEM}/" in str(refusal)


def test_no_repair_in_a_gated_landing(repo, tmp_path, pinned_capacity, capfd):
    """A parallel build batch lands through the barrier, and a model session
    inside the barrier would stall every sibling behind it."""
    conn, path = _open(tmp_path, max_repairs=1)
    try:
        a, b = "i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"
        _mk_item(conn, a, ordinal=0, parallel=1, verify=("grep -q right a.txt",),
                 scope=("a.txt",), freeze=False)
        _mk_item(conn, b, ordinal=1, parallel=1, verify=("test -f b.txt",),
                 scope=("b.txt",), freeze=True)
        # One attempt only, so the attempt under test is the gated one. A
        # retry of a lone item is dispatched serially, lands without a
        # barrier, and is offered a repair like any serial item.
        with conn:
            conn.execute("UPDATE item SET max_retries = 1 WHERE id = ?", (a,))

        class _Batch(_Executor):
            def run_step(self, item_id, worktree, payload):
                if payload.step == "EXECUTE":
                    name = "a.txt" if item_id == a else "b.txt"
                    (Path(worktree) / name).write_text("wrong\n", encoding="utf-8")
                return super().run_step(item_id, worktree, payload)

        executor = _Batch({"REPAIR": _fix})
        lifecycle.run_loop(
            conn, path, RUN_ID,
            FauxBackend(script=[tool_call_response([("emit_audit", {"findings": []})])] * 4),
            repo, now=NOW, max_parallel=2, control_root=repo, executor=executor,
        )

        states = dict(conn.execute("SELECT id, state FROM item"))
        assert states[b] == "done"
        assert states[a] == "blocked"
        assert executor.calls("REPAIR") == 0
        assert _repair_phases(path, a) == []
        # The verify-phase landing detail is what proves this was the barrier.
        failed = [e for e in _edges(path, a) if e["to"] == "failed"]
        assert failed and all(e["landing"]["phase"] == "verify" for e in failed)
        assert "no repair step is taken" in capfd.readouterr().err
    finally:
        conn.close()


# --- the payload, the session and the step table -----------------------------


def _pinned(**over) -> PinnedContext:
    base = dict(
        goal="build the thing", item_id=ITEM, statement="do it", state="running",
        verify_commands=("true",), verify_ids=("v_1",), blocked=(),
    )
    base.update(over)
    return PinnedContext(**base)


def test_repair_is_a_step_a_payload_can_be_built_for_and_not_one_of_the_three():
    assert REPAIR_STEP == "REPAIR"
    assert STEPS == ("PREPARE", "EXECUTE", "COMMIT")
    assert ALL_STEPS == (*STEPS, "REPAIR")
    assert assemble_payload("REPAIR", _pinned(), carry="x").step == "REPAIR"
    assert set(step_tools.STEP_TOOLS) == set(ALL_STEPS)


def test_the_repair_payload_drops_the_earlier_attempt_and_the_amendment_door():
    prior = PriorAttempt(
        kind="failed", attempt_no=2, limit=2, error="verify failed (1): x",
        verify_id="v_1", command="x", exit_code=1, output="boom",
    )
    pinned = _pinned(mode="open", run_root="/r", prior_attempt=prior, prior_note="OLD-NOTE")

    execute = assemble_payload("EXECUTE", pinned, carry="c").render()
    fixing = assemble_payload("REPAIR", pinned, carry="c").render()

    # EXECUTE is the control: all three are really there to be dropped.
    assert "## Previous attempt" in execute
    assert "amend-verify" in execute
    assert "OLD-NOTE" in execute
    assert "## Previous attempt" not in fixing
    assert "amend-verify" not in fixing
    assert "OLD-NOTE" not in fixing
    # What an open run is for is still said, and so is the commit rule.
    assert "plimsoll finding /r --established" in fixing
    assert "The commit is the harness's, not yours" in fixing


def test_the_brief_says_when_a_failing_command_printed_nothing():
    """The real case: `... > log 2>&1 && grep -q ...` prints nothing at all."""
    text = RepairBrief(
        round=1, limit=1, verify_id="v_9", command="x > log 2>&1 && grep -q ok log",
        exit_code=1, verify_root="/run/root", runs_commands=True,
    ).render()
    assert "It printed nothing the harness captured" in text
    assert "The verify ran in `/run/root`" in text
    assert "Passed before it" not in text and "Not run yet" not in text


def test_the_brief_discloses_a_clipped_output():
    text = RepairBrief(
        round=1, limit=1, verify_id="v_9", command="x", exit_code=1,
        output="tail", output_chars=5000, output_truncated=True,
    ).render()
    assert "last 4 of 5000 recorded characters" in text
    assert f"the last {receipts.OUTPUT_TAIL_CHARS} characters of a longer stream" in text


def test_the_delegate_repair_continues_the_work_phases_session(monkeypatch, tmp_path):
    """`step_tools.CONTINUES_SESSION` is read, not copied: REPAIR resumes what
    EXECUTE left, with tools, and COMMIT after it still starts fresh."""
    from plimsoll import supervise

    seen: list[list[str]] = []

    def fake(argv, **kwargs):
        seen.append(list(argv))
        return supervise.Supervised.from_output(
            0, json.dumps({"result": "ok", "session_id": "sid-1", "num_turns": 1})
        )

    # Patched where the delegate's fork lives, so no CLI is ever started; the
    # binary name below cannot exist, which turns a missed patch into a
    # failed assertion and not a bill (`tests/test_commit_session.py`).
    monkeypatch.setattr("plimsoll.executor.supervise.run_supervised", fake)
    executor = DelegateExecutor(claude_bin="/nonexistent/claude")
    for step in ("PREPARE", "EXECUTE", "REPAIR", "COMMIT"):
        executor.run_step(ITEM, tmp_path, assemble_payload(step, _pinned(), carry="c"))

    prepare, execute, fixing, commit = seen
    assert "--resume" not in prepare
    assert execute[-2:] == ["--resume", "sid-1"]
    assert fixing[-2:] == ["--resume", "sid-1"]
    assert "--tools" not in fixing
    assert "--resume" not in commit and "--tools" in commit
    assert step_tools.session_to_resume("REPAIR", "sid-1") == "sid-1"


# --- the progress note -------------------------------------------------------


def test_a_repair_continues_the_attempts_progress_note(repo, db):
    """One account of the attempt, not the repair's overwriting the work's."""
    from plimsoll import notes

    conn, path = db
    _mk_item(conn)

    def execute(tree: Path) -> None:
        _wrong(tree)
        notes.live_path(tree, ITEM).write_text("EXECUTE: wrote both\n", encoding="utf-8")

    seen_by_repair: list[str] = []

    def fix(tree: Path) -> None:
        note = notes.live_path(tree, ITEM)
        seen_by_repair.append(note.read_text(encoding="utf-8"))
        with note.open("a", encoding="utf-8") as handle:
            handle.write("REPAIR: corrected out.txt\n")
        _fix(tree)

    class _Keeps(_Executor):
        owns_tool_loop = True

    executor = _Keeps({"EXECUTE": execute, "REPAIR": fix})
    assert _run(conn, path, repo, executor) == "done"

    assert seen_by_repair == ["EXECUTE: wrote both\n"]
    assert "EXECUTE: wrote both" in executor.seen["REPAIR"][0][1]
    kept = notes.latest(repo, ITEM)
    assert kept is not None
    assert kept.text == "EXECUTE: wrote both\nREPAIR: corrected out.txt\n"
    # Never in the commit: the note lives under a directory git ignores.
    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert not [name for name in committed if "notes" in name]


# --- progress ----------------------------------------------------------------


def test_progress_reports_repairs_and_how_they_ended(repo, tmp_path):
    conn, path = _open(tmp_path)
    try:
        fixed, unfixed = "i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"
        _mk_item(conn, fixed, ordinal=0, freeze=False)
        _mk_item(conn, unfixed, ordinal=1)
        assert progress.repair_line(conn, RUN_ID) is None

        loop.run_item(
            conn, path, fixed, FauxBackend(script=[]), repo, now=NOW,
            executor=_Executor({"EXECUTE": _wrong, "REPAIR": _fix}),
        )
        loop.run_item(
            conn, path, unfixed, FauxBackend(script=[]), repo, now=NOW,
            executor=_Executor({"EXECUTE": _wrong, "REPAIR": _not_a_fix}),
        )

        line = progress.repair_line(conn, RUN_ID)
        assert line is not None
        assert "2 repair step(s)" in line
        assert "1 then verified" in line
        assert "1 fell back to reset and retry" in line
        assert line in progress.render_progress(conn, now=NOW)
    finally:
        conn.close()


def test_progress_says_an_item_in_flight_is_being_repaired(repo, db):
    conn, path = db
    _mk_item(conn)
    during: list[str] = []

    def fix(tree: Path) -> None:
        during.append(progress.render_progress(conn, now=NOW))
        _fix(tree)

    _run(conn, path, repo, _Executor({"EXECUTE": _wrong, "REPAIR": fix}))

    assert "repair 1/1 after a failed verify" in during[0]
    # Control: said only while it is true.
    assert "repair 1/1 after a failed verify" not in progress.render_progress(conn, now=NOW)


# --- the run row and the two flags -------------------------------------------


def test_schema_v32_adds_the_column_and_nothing_else_needed_a_rebuild(tmp_path):
    conn = open_db(tmp_path)
    try:
        assert SCHEMA_VERSION >= 32
        columns = [row[1] for row in conn.execute("PRAGMA table_info(run)")]
        assert "max_repairs" in columns
        # The repair edge is admitted in Python, and the event is a key on an
        # existing type: no new event type came with the step.
        assert ("verifying", "running") in queue._ALLOWED
    finally:
        conn.close()


def test_a_new_run_records_one_repair_and_the_flag_overrides_it(tmp_path):
    conn = open_db(tmp_path)
    try:
        common = dict(
            prompt="p", executor_kind="loop", model="m", preset="full", now=NOW
        )
        cli._insert_run_row(conn, run_id="r_000000000001", **common)
        cli._insert_run_row(conn, run_id="r_000000000002", max_repairs=0, **common)
        assert bounds.repair_limit(conn, "r_000000000001") == 1
        assert bounds.repair_limit(conn, "r_000000000002") == 0
    finally:
        conn.close()

    parser = cli.build_parser()
    run = ["run", "x", "--prompt", "p"]
    assert parser.parse_args(run).max_repairs == 1
    assert parser.parse_args([*run, "--max-repairs", "0"]).max_repairs == 0
    assert parser.parse_args(["resume", "x"]).max_repairs is None
    assert parser.parse_args(["resume", "x", "--max-repairs", "2"]).max_repairs == 2
    with pytest.raises(SystemExit):
        parser.parse_args([*run, "--max-repairs", "-1"])


def test_resume_can_give_a_run_that_predates_the_column_its_repair_step(
    tmp_path, monkeypatch, capsys
):
    """The long run already under way is the one most likely to want it."""
    root = tmp_path / "root"
    root.mkdir()
    conn = open_db(root)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, executor, started_at) VALUES (?, 'p', 'closed', 'g',"
                " 'create', 'faux', 'faux-1', 'loop', ?)",
                (RUN_ID, NOW),
            )
        assert bounds.repair_limit(conn, RUN_ID) == 0
    finally:
        conn.close()
    monkeypatch.setattr(cli.detached, "start", lambda *a, **k: 4242)
    monkeypatch.setattr(cli, "_watch", lambda *a, **k: None)
    parser = cli.build_parser()

    # Omitted: inherited, which for this row is none, and said.
    assert cli.cmd_resume(parser.parse_args(["resume", str(root)])) == 0
    assert "max-repairs=0" in capsys.readouterr().out

    assert cli.cmd_resume(
        parser.parse_args(["resume", str(root), "--max-repairs", "1"])
    ) == 0
    assert "max-repairs=1" in capsys.readouterr().out
    conn = open_db(root)
    try:
        # Written to the row, which is the one copy the loop reads.
        assert bounds.repair_limit(conn, RUN_ID) == 1
    finally:
        conn.close()


# --- review findings, 2026-12-07 ---------------------------------------------
#
# Each of these was written to fail against the code as first delivered.


def _loop_script(repair_calls: list) -> list:
    """PREPARE, EXECUTE (writes the wrong word), REPAIR as given, COMMIT."""
    return [
        text_response("note: write made.txt and out.txt"),
        tool_call_response(
            [
                ("write_file", {"path": "made.txt", "content": "made\n"}),
                ("write_file", {"path": "out.txt", "content": "wrong\n"}),
            ]
        ),
        text_response("wrote both"),
        *repair_calls,
        text_response("summary"),
    ]


def test_finding_1_the_harness_owned_loop_is_not_sent_outside_its_worktree(repo, db):
    """`read_file` is rooted at the worktree and cannot run a command, so a
    brief that names the run root or says "run it yourself" is an invitation
    the step cannot accept and `PathEscapesRoot` punishes."""
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(
        script=_loop_script(
            [
                tool_call_response(
                    [("write_file", {"path": "out.txt", "content": "right\n"})]
                ),
                text_response("fixed"),
            ]
        )
    )
    assert loop.run_item(conn, path, ITEM, backend, repo, now=NOW) == "done"

    brief = next(
        call["messages"][0]["content"]
        for call in backend.calls
        if "the REPAIR step" in call["messages"][0]["content"]
    )
    assert str(repo) not in brief.split("## REPAIR input")[1]
    assert "The verify ran in" not in brief
    assert "running it yourself" not in brief
    assert "You cannot run commands in this step" in brief


def test_finding_1_a_repair_that_reaches_outside_its_tree_does_not_kill_the_run(
    repo, db
):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(
        script=_loop_script(
            [tool_call_response([("read_file", {"path": str(repo / "out.txt")})])]
        )
    )

    # Before the fix this raised `PathEscapesRoot` out of `run_item` and left
    # the item in `running` with its attempt open.
    assert loop.run_item(conn, path, ITEM, backend, repo, now=NOW) == "ready"

    assert conn.execute("SELECT state FROM item WHERE id = ?", (ITEM,)).fetchone() == (
        "ready",
    )
    [(_, outcome, error)] = _attempts(conn)
    assert (outcome, error) == ("failed", f"verify failed (1): {SECOND}")
    assert _repair_phases(path) == ["started", "abandoned", "abandoned"]
    assert "PathEscapesRoot" in _failed_repair(path)["detail"]
    assert _clean(repo)


PRINTS = "cat out.txt; grep -q right out.txt"


def _mute_commit(tree: Path) -> None:
    from plimsoll.loop_errors import EmptyExtraction

    raise EmptyExtraction("nothing at all")


def test_finding_2_the_retry_is_not_told_a_check_failed_that_the_repair_fixed(
    repo, db
):
    """The repair's second sequence passed; the attempt then failed for another
    reason. The pre-repair receipt is history, not the failure."""
    from plimsoll import blocked

    conn, path = db
    _mk_item(conn, verify=(FIRST, PRINTS))
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix, "COMMIT": _mute_commit})

    assert _run(conn, path, repo, executor) == "ready"
    assert _attempts(conn)[0][2].startswith("empty extraction")
    assert _run(conn, path, repo, executor) == "blocked"

    retry_prepare = executor.seen["PREPARE"][1][1]
    assert "Previous attempt (this is attempt 2 of 2)" in retry_prepare
    assert "recorded as: empty extraction" in retry_prepare
    assert "failed verify:" not in retry_prepare
    assert "--justified-by" not in retry_prepare
    # BLOCKED.md's "what the verify said" has the same reader and the same rule.
    body = blocked.render_blocked_body(conn, RUN_ID)
    assert "No failing verify recorded output." in body


def test_finding_2_control_a_failure_the_repair_did_not_fix_is_still_named(repo, db):
    from plimsoll import blocked

    conn, path = db
    _mk_item(conn, verify=(FIRST, PRINTS))
    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _not_a_fix})
    assert _run(conn, path, repo, executor) == "ready"
    assert _run(conn, path, repo, executor) == "blocked"

    retry_prepare = executor.seen["PREPARE"][1][1]
    assert f"failed verify: [v_{ITEM}_1] `{PRINTS}`, exit 1" in retry_prepare
    # The newest failing output, which is the post-repair one.
    assert "still wrong" in retry_prepare
    assert "still wrong" in blocked.render_blocked_body(conn, RUN_ID)


def test_finding_3_a_drop_against_the_earlier_attempt_is_not_hidden_by_a_repair(
    repo, db
):
    """Attempt 0 covered ten assertions. Attempt 1 covers six before its repair
    and six after. Six against six is no drop; six against ten is."""
    conn, path = db
    _mk_item(conn, verify=("true",))
    tree = receipts.worktree_sha(repo)

    def receipt(attempt: str, count: int, exit_code: int, sequence: int = 0) -> None:
        receipts.write_receipt(
            conn, path, RUN_ID,
            item_id=ITEM, verify_cmd_id=f"v_{ITEM}_0", attempt_id=attempt,
            command="true", exit_code=exit_code, duration_ms=1,
            output_sha256="0" * 64, tree_sha=tree, assertion_count=count,
            negative_control_exit=None, ran_at=NOW, sequence=sequence,
        )

    queue.claim(conn, path, ITEM, claim_id="c", now=NOW)
    first = queue.start_attempt(conn, path, ITEM, started_at=NOW)
    receipt(first, 10, 0)
    queue.start_verifying(conn, path, ITEM, reason="EXECUTE finished")
    queue.record_failure(conn, path, ITEM, first, now=NOW, error="doc audit: x")

    queue.claim(conn, path, ITEM, claim_id="c", now=NOW)
    second = queue.start_attempt(conn, path, ITEM, started_at=NOW)
    receipt(second, 6, 1)
    opened = receipts.last_receipt_rowid(conn, ITEM)
    receipt(second, 6, 0, sequence=1)

    window = receipts.VerifyWindow(attempt_id=second, closed_on=tree, opened_after=opened)
    verdict = receipts.check_gate(conn, ITEM, tree_sha=tree, window=window)
    assert verdict.status == "drop"
    assert "10 → 6" in verdict.detail


def test_finding_4_verify_suspect_still_fires_when_the_repairs_ended_differently(
    repo, db
):
    """Two attempts, one check failing both times, one repair that did not fix
    it and one that changed nothing. The heuristic reads attempt errors, and
    they must be the same sentence."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor(
        {"EXECUTE": _wrong, "REPAIR": [_not_a_fix, lambda tree: None]}
    )
    assert _run(conn, path, repo, executor) == "ready"
    assert _run(conn, path, repo, executor) == "blocked"

    errors = [a[2] for a in _attempts(conn)]
    assert errors == [f"verify failed (1): {SECOND}"] * 2
    assert [e["repair"]["phase"] for e in _edges(path) if e["to"] == "failed"] == [
        "failed", "unchanged",
    ]
    assert [e for e in read_events(path) if e["type"] == "verify.suspect"]


def test_finding_5_the_retry_is_handed_what_the_repair_step_concluded(repo, db):
    """A repair that decides the check is wrong changes nothing and says so.
    That note is the most useful thing the attempt produced, and the retry is
    the session that can act on it."""
    conn, path = db
    _mk_item(conn)
    executor = _Executor(
        {"EXECUTE": _wrong},
        results={
            "REPAIR": lambda step: _result(
                step, "REPAIR-NOTE: the check greps for a word the item never asks for"
            )
        },
    )
    assert _run(conn, path, repo, executor) == "ready"

    # On the record, so it survives the attempt.
    record = _failed_repair(path)
    assert record["phase"] == "unchanged"
    assert "REPAIR-NOTE: the check greps for a word" in record["note"]

    executor = _Executor({"EXECUTE": _wrong, "REPAIR": _fix})
    assert _run(conn, path, repo, executor) == "done"
    retry_prepare = executor.seen["PREPARE"][0][1]
    assert "A repair step was also tried on that attempt's tree" in retry_prepare
    assert "changed nothing" in retry_prepare
    assert "REPAIR-NOTE: the check greps for a word the item never asks for" in (
        retry_prepare
    )
    # EXECUTE gets it too; COMMIT, which gets no prior-attempt block, does not.
    assert "REPAIR-NOTE" in executor.seen["EXECUTE"][0][1]
    assert "the check greps" not in executor.seen["COMMIT"][0][1]


def test_finding_7_no_repair_after_an_execute_that_ran_out_of_tool_calls(repo, db):
    """An autosubmitted step was cut off by its own bound. Its result used to
    be indistinguishable from one that finished."""
    from plimsoll.executor import LoopExecutor

    conn, path = db
    # Exit 1, not grep's exit 2 for a missing file: the second write is the
    # call the cap refused, and a park is not what is under test.
    _mk_item(conn, verify=(FIRST, "test -f out.txt"))
    backend = FauxBackend(
        script=[
            text_response("note"),
            tool_call_response(
                [
                    ("write_file", {"path": "made.txt", "content": "made\n"}),
                    ("write_file", {"path": "out.txt", "content": "wrong\n"}),
                ]
            ),
            # The reply to "your tool budget is exhausted".
            text_response("ran out of calls before out.txt"),
        ]
    )
    executor = LoopExecutor(backend=backend, model="faux-1", max_tool_calls=1)

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW, executor=executor)

    assert state == "ready"
    assert _repair_phases(path) == []
    assert not [
        call for call in backend.calls
        if "the REPAIR step" in call["messages"][0]["content"]
    ]


def test_finding_7_the_result_says_it_was_autosubmitted(repo):
    pinned = _pinned()
    backend = FauxBackend(
        script=[
            tool_call_response(
                [
                    ("write_file", {"path": "a.txt", "content": "a"}),
                    ("write_file", {"path": "b.txt", "content": "b"}),
                ]
            ),
            text_response("out of budget"),
        ]
    )
    cut = loop.run_step(
        assemble_payload("EXECUTE", pinned), backend, repo, model="faux-1",
        max_tool_calls=1,
    )
    assert cut.autosubmitted is True
    whole = loop.run_step(
        assemble_payload("EXECUTE", pinned),
        FauxBackend(script=[text_response("done")]),
        repo,
        model="faux-1",
    )
    assert whole.autosubmitted is False


def test_finding_8_an_item_that_is_being_verified_cannot_be_claimed(repo, db):
    """The repair edge is `verifying` to `running`, which is also the shape of
    a claim. `claim` must not be able to take it."""
    conn, path = db
    _mk_item(conn)
    queue.claim(conn, path, ITEM, claim_id="first", now=NOW)
    queue.start_attempt(conn, path, ITEM, started_at=NOW)
    queue.start_verifying(conn, path, ITEM, reason="EXECUTE finished")

    with pytest.raises(queue.InvalidTransition):
        queue.claim(conn, path, ITEM, claim_id="second", now=NOW)
    assert conn.execute(
        "SELECT state, claim_id FROM item WHERE id = ?", (ITEM,)
    ).fetchone() == ("verifying", None)


def _resumable(tmp_path) -> Path:
    root = tmp_path / "root"
    root.mkdir()
    conn = open_db(root)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, executor, started_at, max_repairs) VALUES (?, 'p',"
                " 'closed', 'g', 'create', 'faux', 'faux-1', 'loop', ?, 0)",
                (RUN_ID, NOW),
            )
    finally:
        conn.close()
    return root


def _recorded(root: Path) -> int:
    conn = open_db(root)
    try:
        return bounds.repair_limit(conn, RUN_ID)
    finally:
        conn.close()


def test_finding_9_a_resume_that_is_refused_leaves_the_bound_as_it_was(
    tmp_path, monkeypatch
):
    root = _resumable(tmp_path)
    monkeypatch.setattr(cli, "_watch", lambda *a, **k: None)
    args = cli.build_parser().parse_args(["resume", str(root), "--max-repairs", "2"])

    def no_shell(run):
        raise cli.CliError("the recorded shell is not on this machine")

    monkeypatch.setattr(cli, "_require_recorded_shell", no_shell)
    with pytest.raises(cli.CliError):
        cli.cmd_resume(args)
    assert _recorded(root) == 0
    monkeypatch.undo()

    monkeypatch.setattr(cli, "_watch", lambda *a, **k: None)

    def cannot_start(*a, **k):
        raise RuntimeError("the lock is held")

    monkeypatch.setattr(cli.detached, "start", cannot_start)
    with pytest.raises(RuntimeError):
        cli.cmd_resume(args)
    assert _recorded(root) == 0

    # Control: a resume that starts does write it.
    monkeypatch.setattr(cli.detached, "start", lambda *a, **k: 4242)
    assert cli.cmd_resume(args) == 0
    assert _recorded(root) == 2


@pytest.mark.parametrize(
    "ended, reason",
    [(_crashed, "delegate step failed: exited 1"), (_stopped, "no progress for 600s")],
)
def test_finding_10_a_repair_step_that_did_not_run_is_abandoned_not_unchanged(
    repo, db, ended, reason
):
    conn, path = db
    _mk_item(conn)
    executor = _Executor(
        # It changed the tree before it died, so only the step's own ending
        # can explain why nothing was verified again.
        {"EXECUTE": _wrong, "REPAIR": _fix},
        results={"REPAIR": ended},
    )
    assert _run(conn, path, repo, executor) == "ready"

    assert _repair_phases(path) == ["started", "abandoned", "abandoned"]
    record = _failed_repair(path)
    assert reason in record["detail"]
    # The executor's account of a failure is not the repair's closing note.
    assert "note" not in record
    assert sum(1 for e in read_events(path) if e["type"] == "verify.ran") == 2
    assert _clean(repo)
