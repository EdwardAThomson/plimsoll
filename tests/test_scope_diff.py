"""1b-4: post-item scope diff — advisory ``scope.exceeded`` (SPEC.md §16).

The claims, per the checklist item:

- an item that edits an out-of-scope file produces one ``scope.exceeded``
  event **and still commits** — advisory, not blocking, per the [Hermes]
  phantom-reference precedent (record the weak signal, never enforce it);
- an in-scope item produces no event;
- an unscoped item (no declared patterns) produces no event — which is what
  keeps every 1a checklist byte-identical.

Plus the matcher itself (glob, directory grant, case sensitivity) and the
schema-v6 plumbing: ``item_scope`` rows load with the checklist, render in
``checklist.yaml``, and freeze with the rest.
"""

from __future__ import annotations

import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import loop, scope
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.loop import StepResult
from plimsoll.plan import (
    Checklist,
    ChecklistItem,
    VerifySpec,
    load_checklist,
    render_checklist_yaml,
)

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200


# --- the matcher ------------------------------------------------------------


def test_glob_pattern_matches():
    assert scope.in_scope("plimsoll/scope.py", ("plimsoll/*.py",))
    assert not scope.in_scope("tests/test_scope.py", ("plimsoll/*.py",))


def test_exact_path_matches():
    assert scope.in_scope("README.md", ("README.md",))
    assert not scope.in_scope("docs/README.md", ("README.md",))


def test_trailing_slash_is_a_directory_grant():
    assert scope.in_scope("src/deep/nested/mod.py", ("src/",))
    assert not scope.in_scope("srcfoo/mod.py", ("src/",))
    # fnmatch alone would need src/* per level; the grant covers all depths.
    assert scope.in_scope("src/a/b/c/d.txt", ("src/",))


def test_matching_is_case_sensitive():
    # fnmatchcase, not fnmatch: the host OS's case folding must not leak in.
    assert not scope.in_scope("SRC/mod.py", ("src/*.py",))


def test_out_of_scope_preserves_input_order():
    paths = ("a.txt", "src/ok.py", "b.txt")
    assert scope.out_of_scope(paths, ("src/",)) == ("a.txt", "b.txt")


def test_no_patterns_leaves_everything_out_of_scope():
    # The caller guards on "were patterns declared" — matching itself treats
    # an empty declaration as covering nothing.
    assert scope.out_of_scope(("a.txt",), ()) == ("a.txt",)


# --- schema v6: item_scope loads, renders, freezes --------------------------


def _checklist(scope_patterns: tuple[str, ...]) -> Checklist:
    return Checklist(
        mode="closed",
        items=(
            ChecklistItem(
                id=ITEM,
                ordinal=0,
                statement="do it",
                kind="build",
                owner="agent",
                bears_on="",
                deps=(),
                verify=(VerifySpec(command="true"),),
                scope=scope_patterns,
            ),
        ),
    )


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


def test_load_checklist_inserts_scope_rows(conn):
    load_checklist(conn, RUN_ID, _checklist(("src/", "*.md")), created_at=NOW)
    assert scope.item_patterns(conn, ITEM) == ("src/", "*.md")


def test_scope_frozen_with_the_checklist(conn):
    load_checklist(conn, RUN_ID, _checklist(("src/",)), created_at=NOW)
    with pytest.raises(sqlite3.IntegrityError, match="scope is immutable"):
        conn.execute(
            "INSERT INTO item_scope (item_id, pattern) VALUES (?, 'more/')",
            (ITEM,),
        )
    with pytest.raises(sqlite3.IntegrityError, match="scope is immutable"):
        conn.execute("DELETE FROM item_scope WHERE item_id = ?", (ITEM,))


def test_yaml_renders_scope_only_when_declared():
    scoped = render_checklist_yaml(_checklist(("src/", "*.md")))
    assert '    scope: ["src/", "*.md"]' in scoped
    unscoped = render_checklist_yaml(_checklist(()))
    assert "scope" not in unscoped


# --- the loop hook: one item end to end -------------------------------------


@dataclass
class ScriptedExecutor:
    """Executor-protocol stand-in: applies ``writes`` during EXECUTE.

    What tool loop produced the edits is irrelevant to 1b-4 — the diff reads
    the staged name-list, the same for LoopExecutor and DelegateExecutor.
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


def _git(root, *args):
    subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "scope-test")
    _git(root, "config", "user.email", "scope-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _mk_item(conn, patterns: tuple[str, ...]):
    # Fixture gotcha: scope rows must land before the freeze — the v6
    # triggers reject a post-freeze insert (that is the previous test).
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do it', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_0', ?, 'test -f src/mod.py', 60)",
            (ITEM,),
        )
        for pattern in patterns:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (ITEM, pattern),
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


def test_out_of_scope_edit_emits_event_and_still_commits(conn, repo, tmp_path):
    _mk_item(conn, ("src/",))
    state, events = _run(
        conn,
        tmp_path,
        repo,
        {"src/mod.py": "in scope\n", "notes.txt": "out of scope\n"},
    )

    assert state == "done"
    types = [e["type"] for e in events]
    assert types.count("scope.exceeded") == 1
    # Advisory by construction: the commit precedes the event.
    assert types.index("commit.made") < types.index("scope.exceeded")
    (event,) = [e for e in events if e["type"] == "scope.exceeded"]
    assert event["item_id"] == ITEM
    assert event["data"] == {
        "item_id": ITEM,
        "patterns": ["src/"],
        "files": ["notes.txt"],
    }
    # The commit stands, out-of-scope file included.
    show = subprocess.run(
        ["git", "-C", str(repo), "show", "--name-only", "--format=", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "notes.txt" in show and "src/mod.py" in show


def test_in_scope_edit_emits_nothing(conn, repo, tmp_path):
    _mk_item(conn, ("src/",))
    state, events = _run(conn, tmp_path, repo, {"src/mod.py": "in scope\n"})

    assert state == "done"
    assert "commit.made" in [e["type"] for e in events]
    assert "scope.exceeded" not in [e["type"] for e in events]


def test_unscoped_item_emits_nothing(conn, repo, tmp_path):
    _mk_item(conn, ())
    state, events = _run(
        conn, tmp_path, repo, {"src/mod.py": "x\n", "anywhere.txt": "y\n"}
    )

    assert state == "done"
    assert "commit.made" in [e["type"] for e in events]
    assert "scope.exceeded" not in [e["type"] for e in events]


def test_non_ascii_path_reported_unescaped(conn, repo, tmp_path):
    # core.quotepath octal-escapes non-ASCII names in porcelain diff output;
    # the -z capture must yield the raw path, both for matching (an in-scope
    # non-ASCII file must not leak into the event) and for reporting.
    _mk_item(conn, ("src/",))
    state, events = _run(
        conn,
        tmp_path,
        repo,
        {"src/mod.py": "verify target\n", "src/módulo.py": "in scope\n", "nótes.txt": "out\n"},
    )

    assert state == "done"
    (event,) = [e for e in events if e["type"] == "scope.exceeded"]
    assert event["data"]["files"] == ["nótes.txt"]


# --- the harness's own documents are not the item's overreach ---------------
#
# Measured, not supposed. Run ``r_bb72cd6e0801`` raised eight ``scope.exceeded``
# events and seven of them named ``DEVLOG.md`` and nothing else; the run after
# it, ``r_43aca2c63ab3``, raised five and every one of them was ``DEVLOG.md``
# alone. That is the event firing on nearly every item of a healthy parallel
# run, which is how an advisory signal an operator is meant to read on the rare
# occasion it means something becomes a line they scroll past.
#
# How the file gets into the footprint at all, reproduced below: the agent is
# handed a worktree that contains the log and keeps the log in it, the way
# agents do (run ``r_43aca2c63ab3`` also recorded a landing that had to concede
# ``DEVLOG.md`` because two items had both edited it). Its diff lands in the run
# root, the footprint is captured, and then `loop.run_item` re-renders the file
# whole from the ``devlog`` table before it commits. So the file the report
# named was in the item's footprint and its committed bytes were never the
# item's: they are the harness's own render, which is the same reason
# `isolation.part_escapes` has excluded these four since the day it was written.
#
# ``-k "scope and harness and control"`` selects the one that proves the event
# still fires for the thing it exists for, and it passes against the pre-fix
# code because it asserts what already worked.

SECOND = "i_bbbbbbbbbbbb"


def _mk_two_items(conn, first_patterns, second_patterns):
    """`ITEM` then `SECOND`, both scoped and frozen together.

    Two, because the interesting state is the *second* item's: the first is
    what makes the harness render a DEVLOG.md for the second one's agent to
    find in the worktree it is handed. Scope rows before the freeze, for the
    reason `_mk_item` above documents.
    """
    with conn:
        for iid, ordinal, patterns, target in (
            (ITEM, 0, first_patterns, "src/mod.py"),
            (SECOND, 1, second_patterns, "lib/two.py"),
        ):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, 'do it', 'build', 'agent', 'ready', 0, 0, ?)",
                (iid, RUN_ID, ordinal, NOW),
            )
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}", iid, f"test -f {target}"),
            )
            for pattern in patterns:
                conn.execute(
                    "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                    (iid, pattern),
                )
        conn.execute("UPDATE item SET frozen = 1")


def _run_one(conn, tmp_path, repo, item_id, writes, *, now=NOW):
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        item_id,
        backend=None,
        root=repo,
        now=now,
        executor=ScriptedExecutor(writes=writes),
    )
    return state, read_events(events_path(tmp_path / "state"))


def _second_item_keeps_the_log(conn, tmp_path, repo, writes):
    """Land the first item, then run the second with the log in its writes.

    The agent's copy of the log is read back off the run root, which is where
    the first item's landing left the harness's render, so what the second item
    carries is a real edit of a real rendered document rather than a file
    invented by the test.
    """
    _mk_two_items(conn, ("src/",), ("lib/",))
    state, _ = _run_one(conn, tmp_path, repo, ITEM, {"src/mod.py": "one\n"})
    assert state == "done"
    log = (repo / "DEVLOG.md").read_text(encoding="utf-8")
    kept = {"DEVLOG.md": log + "\n## a note the agent wrote\n\nDid the thing.\n"}
    return _run_one(conn, tmp_path, repo, SECOND, {**writes, **kept}, now=NOW + 5)


def test_the_harness_devlog_in_a_footprint_raises_nothing(conn, repo, tmp_path):
    """The defect: the item did its work, and the report cried anyway."""
    state, events = _second_item_keeps_the_log(
        conn, tmp_path, repo, {"lib/two.py": "two\n"}
    )

    assert state == "done"
    types = [e["type"] for e in events]
    assert "commit.made" in types
    assert "scope.exceeded" not in types
    # Why the event would have been false either way: what the commit carries
    # is the harness's render from the `devlog` table, not the agent's text.
    committed = (repo / "DEVLOG.md").read_text(encoding="utf-8")
    assert "a note the agent wrote" not in committed
    assert SECOND in committed


def test_scope_harness_control_an_item_that_strayed_still_raises(
    conn, repo, tmp_path
):
    """The control: real overreach must still be reported.

    Silencing the event generally would be worse than the noise, so this is the
    assertion that has to hold before and after. It does: it names the file the
    item had no business writing, and it passes against the pre-fix code, where
    the same event also carried ``DEVLOG.md``.
    """
    state, events = _second_item_keeps_the_log(
        conn, tmp_path, repo, {"lib/two.py": "two\n", "elsewhere.txt": "strayed\n"}
    )

    assert state == "done"
    types = [e["type"] for e in events]
    assert types.count("scope.exceeded") == 1
    (event,) = [e for e in events if e["type"] == "scope.exceeded"]
    assert event["item_id"] == SECOND
    assert "elsewhere.txt" in event["data"]["files"]


def test_a_stray_is_named_alone_beside_the_harnesss_own_log(conn, repo, tmp_path):
    """The narrowing itself: one name in the report, and it is the right one.

    The control above would pass on a fix that only stopped the event when
    ``DEVLOG.md`` was the *sole* file outside scope. This is the assertion that
    the log is dropped from the report and nothing else is.
    """
    _, events = _second_item_keeps_the_log(
        conn, tmp_path, repo, {"lib/two.py": "two\n", "elsewhere.txt": "strayed\n"}
    )

    (event,) = [e for e in events if e["type"] == "scope.exceeded"]
    assert event["data"]["files"] == ["elsewhere.txt"]
