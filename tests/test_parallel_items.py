"""Items that run at the same time without destroying each other's work.

The queue was always shaped for this — claims, heartbeats, a dependency DAG,
`promote_ready` promoting everything eligible at once — and the worktree was
not. Three whole-tree operations in `run_item` would corrupt a sibling:
`git add -A` sweeping their half-finished files into the wrong commit,
`worktree_sha` expiring an honestly-earned receipt because a sibling saved a
file, and `reset_worktree` running `git reset --hard` on retry and deleting
their work outright.

The unit of isolation is a directory, `parts/<item_id>/`, not a git worktree:
no checkouts, no merge conflicts as a new failure mode, and a triage item that
depends on the parallel set is just an ordinary DAG node reading their output.

The tests below are mostly about the corruption *not* happening, because that
is the failure that would be invisible: a commit containing someone else's
work still looks like a commit, and a run that quietly interleaves two items'
files still reports done. The serial path must also be untouched, which is
what most of the negative controls are for.
"""

from __future__ import annotations

import subprocess
import threading

import pytest

from plimsoll import isolation, lifecycle, loop, receipts
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.faux_backend import FauxBackend, tool_call_response

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
    # An open run built without INTERPRET, so it records no acceptance criteria
    # and nothing at its ending can verify the goal. Since schema v21 that ends
    # `goal_unverified` rather than `goal_verified` (`lifecycle.goal_verdict`):
    # an open run is done when the goal verifies or you stop it, and neither
    # happened here. Nothing about the dispatch below changed.
    conn = open_db(tmp_path / "state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'open', 'find out', 'create',"
            " 'faux', 'faux-1', 'delegate', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(tmp_path / "state")
    conn.close()


def _mk_item(conn, iid, *, ordinal, parallel=1, kind="inquiry", verify=None, state="ready"):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'agent', ?, 0, 0, ?, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", kind, state, parallel, NOW),
        )
        if verify:
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}", iid, verify),
            )
        conn.execute("UPDATE item SET frozen = 1 WHERE id = ?", (iid,))


def _audit_ok():
    """The run-end DOC AUDIT (1b-13) still goes through the backend, not the
    executor seam, so a run that reaches goal_verified needs one reply."""
    return [tool_call_response([("emit_audit", {"findings": []})])]


class TestEligibility:
    """Who may batch with whom, on a machine pinned to have room for them.

    The pin is class-scoped and not file-scoped on purpose: `TestCapacity`
    below reads the real machine and asserts the narrowing re-probes it, and a
    file-wide pin would leave those tests checking a constant. Here the
    question is eligibility, and `isolation.parallel_batch` answers it through
    `capacity.affordable_workers`, which on a box under about 2560 MiB returns
    ``[]`` whatever the rows say, so without the pin the two tests that expect
    a batch fail for a reason that has nothing to do with eligibility.
    """

    @pytest.fixture(autouse=True)
    def _pinned_machine(self, pinned_capacity):
        """`tests/conftest.py`; see the class docstring for why it stops here."""

    def test_a_build_item_is_never_parallel(self, db):
        """Its purpose is to change the shared tree. One confined to a scratch
        directory has not built anything, so the declaration is refused rather
        than honoured into a run that produces nothing."""
        conn, _ = db
        _mk_item(conn, "i_00000000000a", ordinal=0, parallel=1, kind="build")
        assert isolation.is_parallel(conn, "i_00000000000a") is False

    def test_an_undeclared_item_is_serial(self, db):
        """The default, and the direction a mistake must fail in: every run
        authored before this column existed keeps its old behaviour."""
        conn, _ = db
        _mk_item(conn, "i_00000000000a", ordinal=0, parallel=0)
        assert isolation.is_parallel(conn, "i_00000000000a") is False
        assert isolation.scope_of(conn, "/tmp", "i_00000000000a") is None

    def test_a_batch_needs_at_least_two(self, db):
        """One parallel item is a serial item with extra machinery."""
        conn, _ = db
        _mk_item(conn, "i_00000000000a", ordinal=0)
        assert isolation.parallel_batch(conn, RUN_ID) == []

    def test_a_serial_item_at_the_head_stops_the_batch(self, db):
        """Mixing a serial item in would put a whole-tree `git add -A` beside
        workers writing files, which is the corruption this prevents."""
        conn, _ = db
        _mk_item(conn, "i_00000000000a", ordinal=0, parallel=0)
        _mk_item(conn, "i_00000000000b", ordinal=1, parallel=1)
        _mk_item(conn, "i_00000000000c", ordinal=2, parallel=1)
        assert isolation.parallel_batch(conn, RUN_ID) == []

    def test_the_batch_stops_at_the_first_serial_item(self, db):
        conn, _ = db
        _mk_item(conn, "i_00000000000a", ordinal=0, parallel=1)
        _mk_item(conn, "i_00000000000b", ordinal=1, parallel=1)
        _mk_item(conn, "i_00000000000c", ordinal=2, parallel=0)
        _mk_item(conn, "i_00000000000d", ordinal=3, parallel=1)
        assert isolation.parallel_batch(conn, RUN_ID) == [
            "i_00000000000a",
            "i_00000000000b",
        ]

    def test_the_batch_is_capped(self, db):
        """Each concurrent item is a whole session being billed at once."""
        conn, _ = db
        for n, suffix in enumerate("abcdef"):
            _mk_item(conn, f"i_0000000000{suffix}0", ordinal=n)
        assert len(isolation.parallel_batch(conn, RUN_ID, limit=3)) == 3


class TestIsolation:
    def test_a_retry_reset_touches_only_its_own_directory(self, repo):
        """The one that would have been invisible. `git reset --hard` here
        deletes a sibling's in-flight work with no record it existed."""
        mine = isolation.ensure_part_dir(repo, "i_mine")
        theirs = isolation.ensure_part_dir(repo, "i_theirs")
        (mine / "draft.txt").write_text("mine\n", encoding="utf-8")
        (theirs / "draft.txt").write_text("theirs\n", encoding="utf-8")

        isolation.reset_part(repo, "i_mine")

        assert not (mine / "draft.txt").exists()
        assert mine.is_dir(), "the item still needs somewhere to write"
        assert (theirs / "draft.txt").read_text(encoding="utf-8") == "theirs\n"

    def test_a_scoped_tree_sha_ignores_a_siblings_write(self, repo):
        """A receipt binds to the tree it verified. Over the whole tree, a
        sibling saving an unrelated file expires a tick that was honestly
        earned; the run then retries work that was already correct."""
        mine = isolation.ensure_part_dir(repo, "i_mine")
        (mine / "out.txt").write_text("done\n", encoding="utf-8")
        before = receipts.worktree_sha(repo, mine)

        isolation.ensure_part_dir(repo, "i_theirs").joinpath("noise.txt").write_text(
            "unrelated\n", encoding="utf-8"
        )

        assert receipts.worktree_sha(repo, mine) == before
        # The negative control: the scoped SHA is not simply constant. Its own
        # directory changing must still expire it, or receipts stop meaning
        # anything at all.
        (mine / "out.txt").write_text("changed\n", encoding="utf-8")
        assert receipts.worktree_sha(repo, mine) != before

    def test_an_unscoped_tree_sha_still_sees_everything(self, repo):
        """Negative control for the serial path, which must be unchanged."""
        before = receipts.worktree_sha(repo)
        (repo / "anything.txt").write_text("x\n", encoding="utf-8")
        assert receipts.worktree_sha(repo) != before

    def test_a_scoped_commit_leaves_a_siblings_work_unstaged(self, repo):
        """`git add -A` would put the sibling's half-finished file into this
        item's commit: a commit that looks fine and contains someone else's
        unfinished work."""
        mine = isolation.ensure_part_dir(repo, "i_mine")
        (mine / "out.txt").write_text("mine\n", encoding="utf-8")
        isolation.ensure_part_dir(repo, "i_theirs").joinpath("wip.txt").write_text(
            "half done\n", encoding="utf-8"
        )

        info = loop.commit_item(
            repo, "i_mine", "do mine", scope=isolation.part_pathspec("i_mine")
        )

        committed = _git(repo, "show", "--name-only", "--format=", info.sha).split()
        assert committed == ["parts/i_mine/out.txt"]
        # Still untracked, so still theirs to commit. `git status --porcelain`
        # collapses a wholly-untracked directory to its name.
        assert "?? parts/i_theirs/" in _git(repo, "status", "--porcelain")

    def test_an_unscoped_commit_still_takes_everything(self, repo):
        """Negative control: the serial commit is unchanged."""
        (repo / "a.txt").write_text("a\n", encoding="utf-8")
        (repo / "b.txt").write_text("b\n", encoding="utf-8")
        info = loop.commit_item(repo, "i_serial", "do it")
        assert set(
            _git(repo, "show", "--name-only", "--format=", info.sha).split()
        ) == {"a.txt", "b.txt"}


class TestConcurrentCommits:
    def test_two_threads_committing_do_not_interleave(self, repo):
        """git's index is one file with its own lock. Two concurrent `git add`
        calls against one repo fail or interleave, and neither is a thing to
        discover mid-run. Each commit must contain exactly its own item."""
        for name in ("i_one", "i_two", "i_three", "i_four"):
            isolation.ensure_part_dir(repo, name).joinpath("out.txt").write_text(
                f"{name}\n", encoding="utf-8"
            )

        results: dict[str, str] = {}
        errors: list[BaseException] = []
        barrier = threading.Barrier(4)

        def commit(name):
            try:
                barrier.wait()  # maximise the overlap
                info = loop.commit_item(
                    repo, name, f"do {name}", scope=isolation.part_pathspec(name)
                )
                results[name] = info.sha
            except BaseException as exc:  # noqa: BLE001 - re-raised below
                errors.append(exc)

        threads = [
            threading.Thread(target=commit, args=(n,))
            for n in ("i_one", "i_two", "i_three", "i_four")
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, errors
        assert len(set(results.values())) == 4, "each item needs its own commit"
        for name, sha in results.items():
            files = _git(repo, "show", "--name-only", "--format=", sha).split()
            assert files == [f"parts/{name}/out.txt"], (name, files)


class TestDispatch:
    def test_a_batch_runs_every_item(self, repo, db):
        conn, path = db
        for n, suffix in enumerate("abc"):
            iid = f"i_0000000000{suffix}0"
            _mk_item(conn, iid, ordinal=n, verify=f"test -s parts/{iid}/out.txt")

        state = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_audit_ok()),
            repo,
            now=NOW,
            max_parallel=3,
            control_root=repo,
            executor=_ScriptedExecutor(),
        )

        assert state == "goal_unverified"
        states = dict(
            conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,))
        )
        assert set(states.values()) == {"done"}

    def test_each_item_committed_only_its_own_work(self, repo, db):
        """End to end, the property the whole feature is for."""
        conn, path = db
        ids = [f"i_0000000000{s}0" for s in "abc"]
        for n, iid in enumerate(ids):
            _mk_item(conn, iid, ordinal=n, verify=f"test -s parts/{iid}/out.txt")

        lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=_audit_ok()), repo, now=NOW,
            max_parallel=3, control_root=repo, executor=_ScriptedExecutor(),
        )

        for iid in ids:
            sha = conn.execute(
                "SELECT data FROM event WHERE type = 'commit.made' AND item_id = ?",
                (iid,),
            ).fetchone()
            assert sha is not None, f"{iid} never committed"
        log = _git(repo, "log", "--format=%s").splitlines()
        assert len([line for line in log if line.startswith("i_")]) == 3
        for iid in ids:
            files = _git(
                repo, "show", "--name-only", "--format=", f":/^{iid}"
            ).split()
            assert files == [f"parts/{iid}/out.txt"], (iid, files)

    def test_max_parallel_one_is_the_old_behaviour(self, repo, db):
        """The negative control on the dispatcher: the default must not form a
        batch at all, whatever the checklist declares."""
        conn, path = db
        for n, suffix in enumerate("ab"):
            iid = f"i_0000000000{suffix}0"
            _mk_item(conn, iid, ordinal=n, verify=f"test -s parts/{iid}/out.txt")

        seen: list[int] = []
        real = isolation.parallel_batch

        state = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=_audit_ok()), repo, now=NOW,
            control_root=repo, executor=_ScriptedExecutor(seen),
        )
        assert state == "goal_unverified"
        assert real is isolation.parallel_batch
        # One item in flight at any moment: the scripted executor records the
        # concurrency it observed.
        assert max(seen or [0]) <= 1


class _ScriptedExecutor:
    """Writes each item's file into that item's own directory.

    A real executor's step is a model call; here it is the minimum that
    exercises the isolation: every item writes one file, into its own part
    directory, and records how many peers were inside a step at the time.
    """

    def __init__(self, concurrency_log: list[int] | None = None) -> None:
        self._log = concurrency_log
        self._live = 0
        self._lock = threading.Lock()

    def run_step(self, item_id, worktree, payload):
        from plimsoll.turn import Usage

        root = worktree
        with self._lock:
            self._live += 1
            if self._log is not None:
                self._log.append(self._live)
        try:
            if payload.step == "EXECUTE":
                target = isolation.part_dir(root, item_id) / "out.txt"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(f"{item_id}\n", encoding="utf-8")
            return loop.StepResult(
                text=f"{payload.step} done",
                usages=(
                    Usage(
                        prompt_tokens=1,
                        completion_tokens=1,
                        cost_usd=None,
                        model="faux-1",
                    ),
                ),
                tool_calls=0,
                requeries=0,
                transport_retries=0,
            )
        finally:
            with self._lock:
                self._live -= 1


# --- capacity: item counts are not a measure of the machine --------------------


class TestCapacity:
    """`--max-parallel` counts work; the OOM killer counts megabytes.

    Nothing in this harness asked what the machine had until 2026-08-01, when
    the question came up while diagnosing a verify failure. Memory exhaustion
    turned out not to be that failure's cause (`memory.events` reports
    `oom_kill 0`), but the blindness it exposed was real: an operator passing
    --max-parallel 8 on a small box would have got eight `claude -p` sessions
    and found out from the kernel.
    """

    def test_a_tight_machine_narrows_the_batch(self):
        from plimsoll import capacity

        tight = capacity.Capacity(available_mb=2560, source="test")
        allowed, reason = capacity.affordable_workers(4, tight)
        assert allowed == 2, reason
        assert "2560 MiB available" in reason

    def test_a_roomy_machine_changes_nothing(self):
        """Negative control, and the common case. A capacity check that
        narrows a batch on a machine with room has invented a limit."""
        from plimsoll import capacity

        roomy = capacity.Capacity(available_mb=64_000, source="test")
        assert capacity.affordable_workers(4, roomy) == (4, None)

    def test_an_unreadable_machine_fails_open(self):
        """A probe that cannot read /proc must not block work. Refusing to run
        because we cannot measure is inventing a failure, not preventing one."""
        from plimsoll import capacity

        blind = capacity.Capacity(available_mb=None, source="unreadable")
        assert capacity.affordable_workers(4, blind) == (4, None)

    def test_it_never_narrows_below_one(self):
        """One at a time is what the harness did for its whole life before
        parallelism. Returning zero would turn a safeguard into an outage."""
        from plimsoll import capacity

        starved = capacity.Capacity(available_mb=1, source="test")
        allowed, reason = capacity.affordable_workers(4, starved)
        assert allowed == 1 and reason is not None

    def test_the_probe_reads_this_machine(self):
        """The seam. A capacity module nothing calls, or that reads nothing, is
        the shape of every unreachable mechanism in this repository."""
        from plimsoll import capacity

        c = capacity.probe()
        assert c.available_mb is None or c.available_mb > 0
        assert c.source
