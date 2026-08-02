"""A verify's own droppings are the harness's, not the item's (1b-4, SPEC.md §16).

Item 1 of run r_bf597934b31e declared the scope ``todo/__init__.py,
todo/storage.py``, passed all three verifies, and was then reported by
``scope.exceeded`` for ``todo/__pycache__/__init__.cpython-312.pyc`` and
``todo/__pycache__/storage.cpython-312.pyc``. Both were written by the item's
own third verify, ``python -m compileall -q todo``, which the harness runs
itself; the harness's ``git add -A`` then committed them, so
``git show --stat a9dbf66`` is DEVLOG.md plus two bytecode blobs. Item 5 of
the same run was accused of a ``.pyc`` belonging to a test file a different
item had written, because its verify ran the suite and recompiled it.

One ordering, three faults: the harness dirties the tree, commits the dirt,
and reports its own footprint as the item's overreach.

The line is not "a verify made it" — a verify that builds the artefact the
item was asked to deliver makes files too, and those must still be committed.
It is the item's declared scope: what appears while the harness is running
verify commands and falls outside that declaration is the harness's own, and
what falls inside it is a deliverable however it came to exist. Both sides are
driven end to end below, because the defect is in the ordering of a real item
and nothing short of one exhibits it.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import loop
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.loop import StepResult

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# The shape of the live failure: a verify that compiles the item's source and
# leaves bytecode beside it, in a directory the item never declared.
COMPILING_VERIFY = (
    "test -f todo/storage.py"
    " && mkdir -p todo/__pycache__"
    " && printf 'bytecode' > todo/__pycache__/storage.cpython-312.pyc"
)


@dataclass
class ScriptedExecutor:
    """Executor-protocol stand-in: applies ``writes`` during EXECUTE."""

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


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "artifact-test")
    _git(root, "config", "user.email", "artifact-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def conn(tmp_path):
    conn = open_db(tmp_path / "state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn
    conn.close()


def _mk_item(conn, patterns: tuple[str, ...], command: str, *, parallel: bool = False):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, 0, 'write the storage module', ?, 'agent',"
            " 'ready', 0, 0, ?, ?)",
            (ITEM, RUN_ID, "inquiry" if parallel else "build", int(parallel), NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_0', ?, ?, 60)",
            (ITEM, command),
        )
        for pattern in patterns:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (ITEM, pattern),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _drive(conn, tmp_path, repo, patterns, command, writes=None, parallel=False):
    _mk_item(conn, patterns, command, parallel=parallel)
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=repo,
        now=NOW,
        executor=ScriptedExecutor(
            writes={"todo/storage.py": "tasks = []\n", **(writes or {})}
        ),
    )
    committed = _git(
        repo, "show", "--name-only", "--format=", "HEAD"
    ).split()
    events = read_events(events_path(tmp_path / "state"))
    return state, committed, events


def _exceeded(events) -> list[str]:
    return [
        f
        for e in events
        if e["type"] == "scope.exceeded"
        for f in e["data"]["files"]
    ]


def test_a_file_the_harness_s_own_verify_left_is_not_committed(
    conn, repo, tmp_path
):
    """The commit is the item's work, not the checking of it."""
    state, committed, _ = _drive(
        conn, tmp_path, repo, ("todo/storage.py",), COMPILING_VERIFY
    )

    assert state == "done"
    assert "todo/storage.py" in committed
    assert not [p for p in committed if p.endswith(".pyc")]
    assert not (repo / "todo/__pycache__/storage.cpython-312.pyc").exists()


def test_the_item_is_not_accused_of_the_harness_s_own_footprint(
    conn, repo, tmp_path
):
    """A false accusation is worse than a missing one: it teaches the operator
    that the signal is noise, and then the real overreach reads as noise too."""
    state, _, events = _drive(
        conn, tmp_path, repo, ("todo/storage.py",), COMPILING_VERIFY
    )

    assert state == "done"
    assert "commit.made" in [e["type"] for e in events]
    assert _exceeded(events) == []


def test_an_agent_written_file_outside_scope_is_still_committed_and_named(
    conn, repo, tmp_path
):
    """The over-fix this must not become: 1b-4's actual signal is untouched.

    A file EXECUTE wrote outside the item's declared scope is the item's own
    overreach. It is committed (advisory, never blocking) and `scope.exceeded`
    still names it — which is the entire point of the diff.
    """
    state, committed, events = _drive(
        conn,
        tmp_path,
        repo,
        ("todo/storage.py",),
        COMPILING_VERIFY,
        writes={"notes.txt": "the agent wrote this\n"},
    )

    assert state == "done"
    assert "notes.txt" in committed
    assert _exceeded(events) == ["notes.txt"]


def test_a_verify_built_deliverable_inside_scope_survives_control(
    conn, repo, tmp_path
):
    """The control the whole distinction rests on.

    A rule of "delete whatever the verify made" would fix the droppings by
    destroying the deliverables of every item whose build step *is* its check.
    The declared scope is what separates the two, so an artefact the verify
    creates inside it must reach the commit untouched and unreported.
    """
    building_verify = (
        "test -f todo/storage.py"
        " && mkdir -p dist"
        " && printf 'built\\n' > dist/storage.pkg"
        " && test -f dist/storage.pkg"
    )
    state, committed, events = _drive(
        conn, tmp_path, repo, ("todo/storage.py", "dist/"), building_verify
    )

    assert state == "done"
    assert "dist/storage.pkg" in committed
    assert (repo / "dist/storage.pkg").read_text(encoding="utf-8") == "built\n"
    assert _exceeded(events) == []


def test_a_parallel_item_discards_nothing_so_no_sibling_is_destroyed(
    conn, repo, tmp_path
):
    """The blast radius, bounded before it exists.

    A parallel item's footprint cannot be read off the whole tree: a sibling
    writing at the same moment appears exactly as a verify's dropping does,
    and deleting a sibling's in-flight work would be a far worse fault than
    the one being fixed. The defect does not arise there anyway — a parallel
    item's commit is scoped to ``parts/<item_id>`` — so this path discards
    nothing at all, and the file the verify made is still on disk afterwards.
    """
    part_verify = (
        "mkdir -p parts/i_aaaaaaaaaaaa"
        " && printf 'x' > parts/i_aaaaaaaaaaaa/out.txt"
        " && mkdir -p elsewhere"
        " && printf 'a sibling could look exactly like this' > elsewhere/other.txt"
    )
    state, _, _ = _drive(
        conn,
        tmp_path,
        repo,
        ("parts/i_aaaaaaaaaaaa/",),
        part_verify,
        writes={},
        parallel=True,
    )

    assert state == "done"
    assert (repo / "elsewhere/other.txt").exists()


def test_an_item_that_declared_no_scope_is_left_exactly_as_it_was(
    conn, repo, tmp_path
):
    """The deliberate limit, pinned so it is a decision and not a surprise.

    With no declared scope there is no statement in the system about what the
    item was supposed to touch, so nothing here can call a file a dropping
    without a filename blacklist — which would be wrong for some project on
    its first day. `scope.item_patterns` returning nothing already means
    "nothing to exceed, no event"; it now also means nothing to discard, and
    such an item commits its bytecode exactly as before.
    """
    state, committed, events = _drive(conn, tmp_path, repo, (), COMPILING_VERIFY)

    assert state == "done"
    assert "todo/__pycache__/storage.cpython-312.pyc" in committed
    assert _exceeded(events) == []
