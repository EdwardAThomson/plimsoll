"""A parallel item writing outside ``parts/<item_id>/``: the silent loss.

`isolation.py` confines a parallel item to one directory, and `stage_all`,
`commit_item` and the retry reset are all scoped to it. The consequence, found
while reviewing `commit_item` for an unrelated brief and reproduced here
before anything was changed: a file written *outside* that directory is never
staged, so it is never committed, never listed in ``staged_paths``, and
therefore never reachable by the 1b-4 scope diff either. It sits in the
worktree until the next `reset_worktree` deletes it: work that was planned,
done and paid for, with no event, no file and no line of report that it ever
existed. `test_part_escape_control_the_work_really_is_lost` is that loss on
its own, as the control for everything else here.

It has not bitten a real run only because `isolation.is_parallel` refuses
build items, so today only inquiry items run in parallel. "Unreachable,
therefore harmless" is the reasoning this project has been burned by from the
other direction eleven times, and the policy is one row in the item table.

Two doors, because there are two tool loops:

- the harness-owned loop (`LoopExecutor`) refuses the write at the moment it
  is attempted, so the agent is told rather than losing the work silently;
- the delegate (`claude -p`, SPEC.md §16) owns its own tool loop and writes
  files the harness never sees, so the only door left there is the commit,
  where `out_of_part_changes` reads the tree and one ``scope.exceeded``
  records what no commit will take.

The pathspec is deliberately *not* widened to commit the escaped file: the
per-directory scope is what makes concurrent commits safe, and the
interleaving it prevents is documented in `stage_all`. The work is still lost.
It just stops being lost in silence.

The two directions that must not fire have tests of their own: a parallel item
writing inside its part directory, and a serial item, which has no part
directory and legitimately writes anywhere in the tree.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import isolation, loop
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.loop import PinnedContext, StepResult
from plimsoll.turn import ToolCall

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200
PART = isolation.part_pathspec(ITEM)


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
def conn(tmp_path):
    conn = open_db(tmp_path / "state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'open', 'find out', 'create',"
            " 'faux', 'faux-1', 'delegate', ?)",
            (RUN_ID, NOW),
        )
    yield conn
    conn.close()


@dataclass
class ScriptedExecutor:
    """Executor-protocol stand-in: applies ``writes`` during EXECUTE.

    Which tool loop produced the edits is exactly the point of using one here:
    the delegate owns its own and the harness sees only the resulting tree, so
    the commit-time report must work from the tree alone.
    """

    writes: dict[str, str] = field(default_factory=dict)

    def run_step(self, item_id: str, worktree: Path, payload) -> StepResult:
        if payload.step == "EXECUTE":
            for rel, content in self.writes.items():
                target = Path(worktree) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        return StepResult(
            text="ok", tool_calls=0, requeries=0, transport_retries=0, usages=()
        )


def _mk_item(conn, *, parallel=1, kind="inquiry", verify="true"):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, 0, 'do it', ?, 'agent', 'ready', 0, 0, ?, ?)",
            (ITEM, RUN_ID, kind, parallel, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_0', ?, ?, 60)",
            (ITEM, verify),
        )
        conn.execute("UPDATE item SET frozen = 1")


def _run(conn, tmp_path, repo, writes):
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,  # the executor is explicit; no Backend is ever touched
        root=repo,
        now=NOW,
        executor=ScriptedExecutor(writes=writes),
    )
    return state, read_events(events_path(tmp_path / "state"))


# --- the loss, and the report of it -----------------------------------------


def test_part_escape_control_the_work_really_is_lost(conn, repo, tmp_path):
    """The control: what the report below is reporting, with nothing to fix it.

    Not a contrived input. ``notes/answer.md`` is what an inquiry item that
    misreads its brief actually writes, and the harness accepted it, ticked
    the item, and reported ``done``. The file is in no commit, in no diff
    stat, and one `reset_worktree` from gone. The next serial item's retry
    runs exactly that reset.
    """
    _mk_item(conn, verify=f"test -s {PART}/out.txt")
    state, _ = _run(
        conn,
        tmp_path,
        repo,
        {f"{PART}/out.txt": "the note\n", "notes/answer.md": "the whole answer\n"},
    )

    assert state == "done", "the item ticked, so nothing looked wrong"
    assert (
        _git(repo, "show", "--name-only", "--format=", "HEAD").split()
        == [f"{PART}/out.txt"]
    )
    # In no commit anywhere, not merely absent from this one.
    assert _git(repo, "log", "--all", "--format=%H", "--", "notes/answer.md") == ""

    loop.reset_worktree(repo)  # what the next serial item's retry does

    assert not (repo / "notes/answer.md").exists()
    assert _git(repo, "log", "--all", "--format=%H", "--", "notes/answer.md") == ""


def test_an_out_of_part_write_is_reported(conn, repo, tmp_path):
    """The fix's own assertion: the loss above stops being silent."""
    _mk_item(conn, verify=f"test -s {PART}/out.txt")
    state, events = _run(
        conn,
        tmp_path,
        repo,
        {f"{PART}/out.txt": "the note\n", "notes/answer.md": "the whole answer\n"},
    )

    assert state == "done"
    types = [e["type"] for e in events]
    # Advisory, like the 1b-4 diff: the commit is already made when it lands.
    assert types.index("commit.made") < types.index("scope.exceeded")
    (event,) = [e for e in events if e["type"] == "scope.exceeded"]
    assert event["item_id"] == ITEM
    assert event["data"]["files"] == ["notes/answer.md"]
    assert event["data"]["patterns"] == [f"{PART}/"]
    assert "not committed" in event["data"]["detail"]


def test_a_write_inside_the_part_directory_reports_nothing(conn, repo, tmp_path):
    """The first direction that must not fire: ordinary parallel work."""
    _mk_item(conn, verify=f"test -s {PART}/out.txt")
    state, events = _run(
        conn,
        tmp_path,
        repo,
        {f"{PART}/out.txt": "the note\n", f"{PART}/deep/nested/notes.md": "more\n"},
    )

    assert state == "done"
    assert "scope.exceeded" not in [e["type"] for e in events]
    assert set(_git(repo, "show", "--name-only", "--format=", "HEAD").split()) == {
        f"{PART}/out.txt",
        f"{PART}/deep/nested/notes.md",
    }


def test_a_serial_item_writing_anywhere_reports_nothing(conn, repo, tmp_path):
    """The second, and the dangerous regression here.

    A serial item has no part directory and its commit takes the whole tree,
    so there is nothing outside it to lose and nothing to report. Every run
    authored before `parallel` existed is this one.
    """
    _mk_item(conn, parallel=0, kind="build", verify="test -s anywhere.md")
    state, events = _run(
        conn,
        tmp_path,
        repo,
        {"anywhere.md": "top level\n", "src/deep/mod.py": "nested\n"},
    )

    assert state == "done"
    assert "scope.exceeded" not in [e["type"] for e in events]
    committed = set(_git(repo, "show", "--name-only", "--format=", "HEAD").split())
    assert {"anywhere.md", "src/deep/mod.py"} <= committed


def test_the_harness_own_documents_are_not_reported(conn, repo, tmp_path):
    """FINDINGS.md is the harness's, not the item's.

    An inquiry item on an open run is told to record findings, and
    `plimsoll finding` writes FINDINGS.md at the run root, outside every part
    directory, on the item class that runs in parallel today. BLOCKED.md is
    re-rendered whenever any item parks, and the loop appends this item's own
    DEVLOG entry (after this capture, so it is not visible here at all).
    Reporting them would fire on every well-behaved parallel item and teach an
    operator to ignore the event.
    """
    _mk_item(conn, verify=f"test -s {PART}/out.txt")
    state, events = _run(
        conn,
        tmp_path,
        repo,
        {
            f"{PART}/out.txt": "the note\n",
            "FINDINGS.md": "# Findings\n",
            "BLOCKED.md": "# Blocked\n",
        },
    )

    assert state == "done"
    assert "scope.exceeded" not in [e["type"] for e in events]


def test_the_scan_ignores_a_siblings_directory(repo):
    """A concurrent sibling is mid-write in its own part directory the whole
    time this scan runs. Those files belong to that item's commit, so seeing
    them here would report every batch as an escape."""
    isolation.ensure_part_dir(repo, "i_theirs").joinpath("wip.txt").write_text(
        "half done\n", encoding="utf-8"
    )
    isolation.ensure_part_dir(repo, ITEM).joinpath("out.txt").write_text(
        "mine\n", encoding="utf-8"
    )

    assert loop.out_of_part_changes(repo) == ()

    (repo / "loose.txt").write_text("outside\n", encoding="utf-8")
    assert loop.out_of_part_changes(repo) == ("loose.txt",)


# --- the harness-owned tool loop: refused at the seam ------------------------


def _write_call(rel: str) -> ToolCall:
    return ToolCall(
        id="c1", name="write_file", arguments={"path": rel, "content": "x\n"}
    )


ALLOWED = frozenset({"read_file", "write_file"})


def test_the_write_tool_refuses_a_path_outside_the_part_directory(tmp_path):
    """Told at the moment it tries, rather than told it succeeded and losing
    the work. Refused rather than raised, like the masked-secret refusal: the
    step reads why and carries on."""
    result = loop._dispatch_tool(
        tmp_path, ALLOWED, _write_call("notes/answer.md"), write_scope=PART
    )

    assert result.startswith("refused:")
    assert PART in result, "the refusal must say where the write may go"
    assert not (tmp_path / "notes/answer.md").exists()


def test_the_write_tool_still_writes_inside_the_part_directory(tmp_path):
    result = loop._dispatch_tool(
        tmp_path, ALLOWED, _write_call(f"{PART}/deep/out.txt"), write_scope=PART
    )

    assert result.startswith("wrote ")
    assert (tmp_path / PART / "deep/out.txt").read_text(encoding="utf-8") == "x\n"


def test_the_write_tool_is_unrestricted_without_a_part_scope(tmp_path):
    """The serial path, unchanged: no scope, no refusal, anywhere in the tree."""
    result = loop._dispatch_tool(tmp_path, ALLOWED, _write_call("anywhere.md"))

    assert result.startswith("wrote ")
    assert (tmp_path / "anywhere.md").read_text(encoding="utf-8") == "x\n"


def test_reads_outside_the_part_directory_are_untouched(tmp_path):
    """An item confined to one directory for its writes still has to read the
    repository to do any work worth doing."""
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    call = ToolCall(id="c1", name="read_file", arguments={"path": "README.md"})

    assert loop._dispatch_tool(tmp_path, ALLOWED, call, write_scope=PART) == "hello\n"


def test_the_pinned_context_carries_the_scope_only_for_a_parallel_item(
    conn, repo, tmp_path
):
    """The seam the refusal hangs off. `LoopExecutor` has no database
    connection, so the payload is the only thing that can tell a step which
    item class it is running."""
    _mk_item(conn)
    assert loop._pinned(conn, RUN_ID, ITEM, repo).part_scope == PART

    with conn:
        conn.execute("UPDATE item SET parallel = 0 WHERE id = ?", (ITEM,))
    assert loop._pinned(conn, RUN_ID, ITEM, repo).part_scope == ""


def test_the_scope_is_not_rendered_into_the_prompt():
    """Deliberate: the planner already writes the constraint into a parallel
    item's statement, and every rendered byte is re-billed per step (§4)."""
    pinned = PinnedContext(
        goal="g",
        item_id=ITEM,
        statement="do it",
        state="ready",
        verify_commands=("true",),
        blocked=(),
        part_scope=PART,
    )
    rendered = loop.assemble_payload("EXECUTE", pinned, carry="c").render()
    without = loop.assemble_payload(
        "EXECUTE", PinnedContext(**{**pinned.__dict__, "part_scope": ""}), carry="c"
    ).render()
    assert rendered == without
