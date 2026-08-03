"""A refused landing is legible: PARALLEL-BUILD.md stage 3's acceptance.

Stage 2 made a conflicting apply *survivable*. `repo.TransferConflict` stopped
it killing the run, the attempt row got the file names in its error text, the
``item.state_changed`` event got a ``landing`` field, and `progress` got a
count. §5 said in as many words that stage 2 *"treats a conflict as an opaque
verify failure"* and left legibility to stage 3.

This file is what opaque cost, and it is not hypothetical. Run
``r_136b30b1ef70`` finished nine of nine items and recorded two findings about
this harness. F-73: an item's own frozen verify redirected into the run root,
the step ran it as a rehearsal, the landing patch then contained an addition of
a path that already existed, and the apply was refused. That attempt is in the
database, error and all:

    landing conflicted: this item's diff no longer applies to the run root,
    which moved while it worked (evidence/demo-manifest-end.txt). git apply
    said: error: evidence/demo-manifest-end.txt: already exists in working
    directory

Everything a retry needed was in that sentence. Two things were still wrong,
and they are what this file pins:

- **The retry was told the opposite of the truth.** The sentence arrived under
  the failed block's opening line, *"doing the same work again is the one
  response already known not to work"*. For a refused apply nothing judged the
  work at all, and redoing it against the tree as it now stands is the entire
  correct response.
- **The operator was told nothing.** `progress.landing_line` gated on the run
  having a parallel build item. ``r_136b30b1ef70`` had none, so the one
  recorded conflict in its event stream printed nowhere, and F-73 was written
  by an agent reading the SQLite file by hand.

Every test here starts where a real caller starts, per LATER.md's unreachable
machinery defence: `lifecycle.run_loop` or `loop.run_item`, a real executor,
a real git repository, a real refused ``git apply``. The assertions are on the
prompt string the retry's model is handed and on the line `progress` renders,
never on the helper that builds either.

``-k "conflict and control"`` selects the controls. The first of them is the
one that makes this file evidence rather than the code agreeing with itself: it
takes the payload a genuine conflicted retry was handed and puts back exactly
the one thing stage 2 produced, ``kind='failed'``, which is byte for byte the
pre-fix rendering.

**The conflict has to be real, so the batch that produces it is pinned.**
``_conflicted_retry`` drives two items at ``max_parallel=2`` and every test
here rests on the collision that follows. `capacity.affordable_workers`
re-probes at dispatch and `isolation.parallel_batch` returns nothing rather
than a batch of one, so under about 2560 MiB available the two items run
serially, the second one's diff applies cleanly, and this file fails on its
own premise assertion with a reading of the room rather than of the code.
``_pinned_machine`` below fixes that reading; the pin's control lives in
`tests/test_parallel_build.py` under ``-k "pinned and control"``.
"""

from __future__ import annotations

import dataclasses
import shutil
import sqlite3
import subprocess
import threading
from pathlib import Path

import pytest

from plimsoll import lifecycle, loop, progress
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.loop import StepPayload, StepResult
from plimsoll.turn import Usage

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

# Nothing here should ever wait this long. It is the difference between a test
# that fails and a suite that has to be killed.
PATIENCE_S = 30.0

# The two claims a conflicted retry must never be handed. The first is the
# failed block's opening sentence, which is correct advice after a verify
# refused the work and backwards advice after an apply that never ran one.
WRONG_ADVICE = "Doing the same work again is the one response already known"
NOT_A_VERIFY_FAILURE = ("amend-verify", "failed verify:", "what that verify printed")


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


@pytest.fixture(autouse=True)
def _pinned_machine(pinned_capacity):
    """The machine this file needs, stated instead of hoped for.

    See the module docstring, and `tests/conftest.py` for the fixture. File
    wide, because every test here reaches a conflict through
    ``_conflicted_retry`` and nothing here reads the real machine.
    """


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo, reaped of every linked worktree before it is released."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "conflict-test")
    _git(root, "config", "user.email", "conflict-test@example.invalid")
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
) -> None:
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


class RecordingExecutor:
    """Runs a per-item EXECUTE body, keeping every payload it was handed.

    The payload objects are the ones the step actually received, which is what
    lets the control below strip exactly one field from a payload a genuine
    conflicted retry produced rather than from one a test invented.
    """

    def __init__(self, bodies: dict) -> None:
        self._bodies = bodies
        self.seen: list[tuple[str, StepPayload]] = []

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        self.seen.append((item_id, payload))
        if payload.step == "EXECUTE" and item_id in self._bodies:
            self._bodies[item_id](Path(worktree))
        return _note(f"{payload.step} done")

    def payloads(self, item_id: str, step: str) -> list[StepPayload]:
        return [p for iid, p in self.seen if iid == item_id and p.step == step]


def _ids(n: int) -> list[str]:
    return [f"i_{'abcdef'[k] * 12}" for k in range(n)]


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


def _once(parties: int, timeout: float):
    """A rendezvous that happens on the first pass and never again.

    A retry re-enters EXECUTE alone, and a plain `threading.Barrier` would sit
    there until it broke. What the caller wants is "these items met once",
    which is a fact about the first attempt. Same helper, same reasoning, as
    `test_parallel_build._once`.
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
    """Rewrite one line of ``shared.py``, the collision `test_parallel_build` uses.

    Two items editing lines 2 and 4 of a five-line file never touch the same
    line and still collide: ``git diff``'s three lines of context put the whole
    file in both hunks, so the second patch's pre-image no longer matches once
    the first has landed.

    ``rendezvous`` pins what that sentence assumes and does not say: **both
    items seeded their worktrees from the same tree**. A patch is a diff from
    its own seed, so an item that seeds after its sibling has committed applies
    cleanly and there is no conflict for stage 3 to render. Meeting inside
    EXECUTE proves both worktrees exist and neither has landed. See
    `test_parallel_build._edits` for the measurement that prompted it.
    """

    def body(tree: Path) -> None:
        if rendezvous is not None:
            rendezvous()
        target = tree / "shared.py"
        lines = target.read_text(encoding="utf-8").splitlines()
        lines[line - 1] = text
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return body


def _conflicted_retry(repo, db) -> tuple[RecordingExecutor, str]:
    """Drive a real batch to a real refused apply; return the executor and the
    id of the item whose landing was refused.

    Item A lands first and commits; item B's diff no longer applies, is
    recorded as a conflict, and B is retried from the new tip. This is
    `test_parallel_build.py`'s M1 scenario, driven again here because the
    payload the retry receives is what stage 3 is about and no assertion on it
    exists there.
    """
    conn, path = db
    a, b = _ids(2)
    _mk_item(
        conn, a, ordinal=0, verify="grep -q two-A shared.py",
        scope=("shared.py",), parallel=1,
    )
    _mk_item(
        conn, b, ordinal=1, verify="grep -q four-B shared.py",
        scope=("shared.py",), parallel=1,
    )
    _freeze(conn)
    # Both worktrees seeded from the same tree, asserted rather than raced for.
    meet, both_seeded = _once(2, PATIENCE_S)
    executor = RecordingExecutor(
        {a: _edits(2, "two-A", meet), b: _edits(4, "four-B", meet)}
    )

    try:
        assert _drive(conn, path, repo, executor, max_parallel=2) == "goal_verified"
    finally:
        both_seeded.abort()

    landings = [
        event["data"]["landing"]
        for event in read_events(path)
        if event["type"] == "item.state_changed" and "landing" in event["data"]
    ]
    # The premise of every assertion below. Without it the test would pass by
    # never having produced the failure it is about.
    assert [entry["phase"] for entry in landings] == ["apply"], landings
    assert landings[0]["files"] == ["shared.py"]
    return executor, b


# --- the headline: what the retry is actually handed -------------------------


def test_a_conflicted_retry_is_told_the_tree_moved_and_which_files(repo, db):
    """PARALLEL-BUILD.md stage 3: *"the conflict detail in the retry's
    prior-attempt context so the retry knows the tree moved"*.

    Asserted on the rendered prompt of the step that has tools and takes the
    decision, for a retry that follows a genuinely refused ``git apply``, in a
    run driven from `lifecycle.run_loop`.

    Four claims, and each is a property of the code rather than an
    encouragement. The apply is all-or-nothing (`repo.transfer` refuses
    ``--3way``), so the run root is untouched. It is the landing's first act,
    so no verify ran and nothing judged the work. The worktree is opened per
    attempt and given back in `run_item`'s ``finally``, so the last attempt's
    files are gone and the new worktree is seeded from the run root as it
    stands. And therefore redoing the work is right, which after a failed
    verify it is not.
    """
    executor, conflicted = _conflicted_retry(repo, db)

    prepare = executor.payloads(conflicted, "PREPARE")
    execute = executor.payloads(conflicted, "EXECUTE")
    assert len(prepare) == 2 and len(execute) == 2, "the item did not retry"

    for payload in (prepare[1], execute[1]):
        prompt = payload.render()
        # It is a retry, and it is on the ladder: a conflict rides the §3
        # breaker exactly as any other recorded failure does.
        assert "this is attempt 2 of 2" in prompt
        # Told apart from a failed verify in the heading itself.
        assert "conflicted, not judged" in prompt
        # The file that moved, named as data off the event's `landing` field.
        assert "`shared.py`" in prompt
        # The three things only a conflict can say.
        assert "Nothing judged your work" in prompt
        assert "run root is unchanged by that attempt" in prompt
        assert "That attempt's files are gone" in prompt
        # And the response, stated as the opposite of the failed block's.
        assert "Redoing the work is the right response here" in prompt
        # F-73's and F-58's actual cause, which no batch is needed to produce.
        assert "writes into the run root" in prompt
        # None of the verify-failure furniture, and above all not the
        # correction path: there is no verify to amend.
        assert WRONG_ADVICE not in prompt
        for forbidden in NOT_A_VERIFY_FAILURE:
            assert forbidden not in prompt, forbidden

    # The first attempt knew nothing, so this is the conflict's own doing and
    # not a block that renders on every step of every item.
    assert "conflicted, not judged" not in prepare[0].render()


def test_conflict_control_stage_twos_rendering_says_the_backwards_thing(repo, db):
    """The control that makes the test above evidence (SPEC.md §8: *"a
    verification that has never failed is not evidence"*).

    Stage 2's report claimed the conflicting file names already reached
    `attempt._prior_attempt`, and that claim is true: they are in the attempt
    row's error text and always were. So the pre-fix rendering is reproduced
    exactly by putting back the one thing stage 2 produced, ``kind='failed'``
    with no ``conflict_files``, on the payload a genuine conflicted retry was
    handed. Nothing is synthesised.

    What the control has to show is that the names were never the missing part.
    They are still there in the pre-fix render, inside the recorded error, and
    every claim the fix makes is absent, and the sentence the retry is given
    instead is the one that tells it not to redo the work.
    """
    executor, conflicted = _conflicted_retry(repo, db)
    retry = executor.payloads(conflicted, "PREPARE")[1]
    assert "conflicted, not judged" in retry.render()  # the fixed path

    prior = retry.pinned.prior_attempt
    assert prior is not None and prior.kind == "conflicted"
    pre_fix = dataclasses.replace(
        retry,
        pinned=dataclasses.replace(
            retry.pinned,
            prior_attempt=dataclasses.replace(prior, kind="failed", conflict_files=()),
        ),
    ).render()

    # Stage 2 did reach the retry, and it reached it with the file name.
    assert "shared.py" in pre_fix
    assert "landing conflicted" in pre_fix
    assert "this is attempt 2 of 2" in pre_fix
    # And with the advice that is backwards for a conflict, which is the whole
    # of what stage 3 changes.
    assert WRONG_ADVICE in pre_fix
    for expected in (
        "conflicted, not judged",
        "Nothing judged your work",
        "run root is unchanged by that attempt",
        "That attempt's files are gone",
        "Redoing the work is the right response here",
    ):
        assert expected not in pre_fix, expected


def test_conflict_control_a_post_apply_verify_failure_is_not_told_the_tree_moved(
    repo, db
):
    """The second control, and the distinction SCHEMA.md §3's amendment insists
    on: *"a post-apply verify failure may equally be an ordinary defect and
    nothing in the tree distinguishes them"*.

    Both halves of M1's count ride the same ``landing`` field and the same
    ``record_failure``, so a change that keyed off the field's presence rather
    than off ``phase`` would render every failed landing in a batch as a
    conflict. Here item A's diff applies cleanly and its own verify then
    refuses it, inside a batch, with the ``landing`` key present and
    ``phase='verify'``. Its retry must get the ordinary failed rendering, the
    named verify and the correction path, because for that failure the ordinary
    advice is the right advice.
    """
    conn, path = db
    a, b = _ids(2)
    # A writes into its own file and fails a verify that cannot pass; B is a
    # quiet sibling, present only so the batch is a batch and the landing is
    # gated.
    _mk_item(
        conn, a, ordinal=0, verify="test -f never-written.txt",
        scope=("alpha.py",), parallel=1,
    )
    _mk_item(
        conn, b, ordinal=1, verify="test -f beta.py", scope=("beta.py",), parallel=1
    )
    _freeze(conn)

    def write(name: str):
        def body(tree: Path) -> None:
            (tree / name).write_text(f"{name}\n", encoding="utf-8")

        return body

    executor = RecordingExecutor({a: write("alpha.py"), b: write("beta.py")})
    _drive(conn, path, repo, executor, max_parallel=2)

    landings = [
        event["data"]["landing"]
        for event in read_events(path)
        if event["type"] == "item.state_changed" and "landing" in event["data"]
    ]
    assert landings and all(entry["phase"] == "verify" for entry in landings), landings
    assert progress.landing_failures(conn, RUN_ID)[0] == 0  # no apply conflicted

    retry = executor.payloads(a, "PREPARE")[1].render()
    # The ordinary failed rendering, unchanged by stage 3.
    assert "this is attempt 2 of 2" in retry
    assert "failed verify:" in retry
    assert f"amend-verify {repo} --verify v_{a}" in retry
    assert WRONG_ADVICE in retry
    # And none of the conflict rendering, which would be a diagnosis the tree
    # does not support.
    for forbidden in (
        "conflicted, not judged",
        "Nothing judged your work",
        "run root is unchanged by that attempt",
    ):
        assert forbidden not in retry, forbidden


# --- the serial conflict, which is the one that has actually happened --------


def _f73_body(root: Path, at_run_root_until: list[int]):
    """F-73, at the smallest size that reproduces it.

    The step writes a new file into its worktree *and* into the run root, the
    way a verify carrying an absolute redirection into the run root does when a
    step runs it as a rehearsal. The landing patch then contains an addition of
    a path the run root already has, and ``git apply`` refuses it with
    ``already exists in working directory``, which is the exact stderr run
    ``r_136b30b1ef70`` recorded.

    The two copies carry *different* bytes, and that is load-bearing rather
    than incidental. `repo.reconciled_base` concedes a path whose run-root copy
    is byte for byte what the item produced, because conceding it changes
    nothing on disk, so the identical-bytes rehearsal now lands instead of
    refusing (``tests/test_work_phase_seed.py``). What is still a refusal, and
    is what this file is about, is two genuinely different versions of one
    path: nothing in the harness can say which is the item's answer, so it
    refuses and says which file.

    The second attempt writes only into its worktree, which is the correction
    F-73 names, so the item recovers and the test also shows what recovery
    looks like.
    """

    def body(tree: Path) -> None:
        (tree / "evidence").mkdir(exist_ok=True)
        (tree / "evidence" / "manifest.txt").write_text("manifest\n", encoding="utf-8")
        if at_run_root_until[0] > 0:
            at_run_root_until[0] -= 1
            (root / "evidence").mkdir(exist_ok=True)
            (root / "evidence" / "manifest.txt").write_text(
                "a rehearsal's own manifest\n", encoding="utf-8"
            )

    return body


def test_a_serial_conflict_reaches_both_the_retry_and_the_operator(repo, db):
    """The run that paid for this had no parallel items at all.

    ``r_136b30b1ef70`` was serial, and `loop._land_phase` records a refused
    apply with its ``landing`` field whether or not the landing held a barrier,
    so the event was there. `progress.landing_line` gated on the run owning a
    parallel build item and returned ``None``, so the operator's report said
    nothing about the one failure in the run that was not the item's own fault.

    Both halves are asserted here off one real refused apply, driven through
    `loop.run_item` twice: the retry's prompt, and the line `progress` renders.
    """
    conn, path = db
    (item,) = _ids(1)
    _mk_item(conn, item, ordinal=0, verify="test -f evidence/manifest.txt")
    _freeze(conn)
    executor = RecordingExecutor({item: _f73_body(repo, [1])})
    backend = FauxBackend(script=[])

    first = loop.run_item(
        conn, path, item, backend, repo, now=NOW, executor=executor
    )
    assert first == "ready", "the apply was not refused"
    second = loop.run_item(
        conn, path, item, backend, repo, now=NOW, executor=executor
    )
    assert second == "done", "the item did not recover from its conflict"

    # It was recorded as a conflict, on the field and not in a sentence, on a
    # run with no parallel item anywhere in it.
    assert progress.landing_failures(conn, RUN_ID) == (1, 0)
    assert progress.conflicting_paths(conn, RUN_ID) == ("evidence/manifest.txt",)

    # The retry was told the tree had moved, and which file.
    retry = executor.payloads(item, "PREPARE")[1].render()
    assert "conflicted, not judged" in retry
    assert "`evidence/manifest.txt`" in retry
    assert "already exists in working directory" in retry
    assert WRONG_ADVICE not in retry

    # And the operator is told, by a line that named nothing before stage 3 on
    # a parallel run and did not exist at all on this one.
    line = progress.landing_line(conn, RUN_ID)
    assert line is not None, "progress is still silent about a recorded conflict"
    assert "1 would not apply" in line
    assert "evidence/manifest.txt" in line
    # Without claiming a cause the harness cannot see. There was no batch.
    assert "batch" not in line


def test_conflict_control_a_clean_serial_run_reports_no_landing_line(repo, db):
    """The control on the operator line: SCHEMA.md §3's rule 2 in the other
    direction. A line that appears on every serial run is a line an operator
    learns to ignore, and it would also make the assertion above pass on a run
    where nothing was refused. The same item, writing only where it should.
    """
    conn, path = db
    (item,) = _ids(1)
    _mk_item(conn, item, ordinal=0, verify="test -f evidence/manifest.txt")
    _freeze(conn)
    executor = RecordingExecutor({item: _f73_body(repo, [0])})

    assert (
        loop.run_item(
            conn, path, item, FauxBackend(script=[]), repo, now=NOW, executor=executor
        )
        == "done"
    )
    assert progress.landing_failures(conn, RUN_ID) == (0, 0)
    assert progress.conflicting_paths(conn, RUN_ID) == ()
    assert progress.landing_line(conn, RUN_ID) is None
    assert not [
        event
        for event in read_events(path)
        if event["type"] == "item.state_changed" and "landing" in event["data"]
    ]


def test_conflict_control_an_earlier_conflict_does_not_colour_a_later_failure(repo, db):
    """The correlation control on `attempt._last_landing`.

    It reads the newest ``failed`` edge, not the newest edge carrying a
    ``landing`` key, and the two differ for exactly this item: attempt 1's
    apply is refused, attempt 2 lands cleanly and fails its own verify. If the
    reader searched backwards for a landing key it would hand attempt 3 the
    first attempt's conflict and tell it the tree had moved when nothing had.
    """
    conn, path = db
    (item,) = _ids(1)
    # Three attempts need the budget of a three-item run (`ceil(1.5 x items)`),
    # and the padding items are never claimed.
    with conn:
        for n in range(3):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, 'padding', 'build', 'agent', 'pending', 0, 0, ?)",
                (f"i_pad{n:08x}", RUN_ID, n + 1, NOW),
            )
    _mk_item(conn, item, ordinal=0, verify="test -f never-written.txt")
    with conn:
        conn.execute("UPDATE item SET max_retries = 3 WHERE id = ?", (item,))
    _freeze(conn)
    executor = RecordingExecutor({item: _f73_body(repo, [1])})
    backend = FauxBackend(script=[])

    for _ in range(3):
        loop.run_item(conn, path, item, backend, repo, now=NOW, executor=executor)

    outcomes = [
        row[0]
        for row in conn.execute(
            "SELECT error FROM attempt WHERE item_id = ? AND outcome = 'failed'"
            " ORDER BY seq",
            (item,),
        )
    ]
    assert len(outcomes) == 3
    assert outcomes[0].startswith("landing conflicted")
    assert outcomes[1].startswith("verify failed")

    # Attempt 2 followed the conflict and is told so.
    assert "conflicted, not judged" in executor.payloads(item, "PREPARE")[1].render()
    # Attempt 3 followed a verify failure and must not be.
    third = executor.payloads(item, "PREPARE")[2].render()
    assert "conflicted, not judged" not in third
    assert "failed verify:" in third
