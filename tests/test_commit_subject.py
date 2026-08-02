"""The item commit's subject is a subject (SPEC.md §9, DESIGN-DEBT.md).

Item 1 of run r_bf597934b31e committed `a9dbf66` with a subject line of some
five hundred characters: the whole frozen item statement, unwrapped, on line
1. ``git log --oneline`` was unusable and every tool that assumes a short
subject was defeated.

What was wrong is the formatting and not the derivation. DESIGN-DEBT.md files
"a mechanically derived subject, traceable to the item that produced it" as an
axis where plimsoll is ahead of the reviewed agents, and that property is
pinned here rather than merely preserved: the item id still leads, the text is
still fixed data the harness already holds, and no model output reaches the
line. The statement moves to the body, verbatim, where ``git log --grep``
finds it exactly as before.

The end-to-end cases drive a real item through `loop.run_item` and read the
commit back out of git, because the 500-character subject was produced by the
one caller that exists and by nothing in the tests.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import loop
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.loop import StepResult, commit_subject
from plimsoll.repo import SUBJECT_COLS

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# Item 1 of r_bf597934b31e, verbatim: the statement that produced `a9dbf66`.
LIVE_STATEMENT = (
    "Create the `todo` package with a stdlib-only JSON storage module"
    " `todo/storage.py` exposing load(path=None) -> list of task dicts (path"
    " defaults to env TODO_DB, missing file yields []), save(tasks, path=None)"
    " writing {'tasks': [...]} to disk atomically and flushed on every call,"
    " add(tasks, text) appending {'id': unique string, 'text': text, 'done':"
    " False} and raising ValueError on blank/whitespace text, toggle(tasks,"
    " task_id) / edit(tasks, task_id, text) / delete(tasks, task_id) each"
    " raising KeyError on an unknown id, and filter_tasks(tasks, status) for"
    " status in {'all','active','done'}."
)


# --- the derivation ---------------------------------------------------------


def test_a_five_hundred_character_statement_fits_the_line():
    subject, clipped = commit_subject(ITEM, LIVE_STATEMENT)
    assert clipped
    assert len(subject) <= SUBJECT_COLS
    assert subject.startswith(f"{ITEM}: ")
    assert subject.endswith("…")


def test_the_clip_lands_on_a_word_boundary():
    """Mid-word is worse than shorter: a broken token reads as corruption."""
    subject, _ = commit_subject(ITEM, LIVE_STATEMENT)
    tail = subject[len(ITEM) + 2 : -1]
    assert LIVE_STATEMENT.startswith(tail)
    assert LIVE_STATEMENT[len(tail)] == " "


def test_a_first_clause_is_preferred_to_a_word_count():
    """When the statement has a natural first clause, that is the summary."""
    statement = (
        "Add the .gitignore. It must cover __pycache__ and any other build"
        " artefact the verify commands leave behind in the worktree."
    )
    subject, clipped = commit_subject(ITEM, statement)
    assert clipped
    assert subject == f"{ITEM}: Add the .gitignore…"


def test_a_clause_too_short_to_say_anything_is_not_used():
    """`MIN_CLAUSE_CHARS`: "First…" is deliberate-looking and useless."""
    statement = "First: " + "write the storage module and then the server " * 5
    subject, _ = commit_subject(ITEM, statement)
    assert not subject.startswith(f"{ITEM}: First…")
    assert len(subject) <= SUBJECT_COLS


def test_a_single_unbreakable_word_is_cut_rather_than_dropped():
    """The degenerate case, stated: a mid-word cut beats an empty subject."""
    subject, clipped = commit_subject(ITEM, "x" * 400)
    assert clipped
    assert len(subject) == SUBJECT_COLS
    assert subject.endswith("…")


def test_whitespace_in_the_statement_never_reaches_the_line():
    """A newline in a statement would end the subject and start a body."""
    subject, _ = commit_subject(ITEM, "do\n\tthe   thing")
    assert subject == f"{ITEM}: do the thing"


# --- one real item, committed -----------------------------------------------


@dataclass
class ScriptedExecutor:
    """Executor-protocol stand-in; COMMIT's text becomes the commit body."""

    writes: dict[str, str] = field(default_factory=dict)
    note: str = "COMMIT done."

    def run_step(self, item_id: str, worktree: Path, payload) -> StepResult:
        if payload.step == "EXECUTE":
            for rel, content in self.writes.items():
                target = Path(worktree) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        return StepResult(
            text=self.note, tool_calls=0, requeries=0, transport_retries=0, usages=()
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
    _git(root, "config", "user.name", "subject-test")
    _git(root, "config", "user.email", "subject-test@example.invalid")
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


def _mk_item(conn, statement: str):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, statement, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_0', ?, 'test -f todo/storage.py', 60)",
            (ITEM,),
        )
        conn.execute("UPDATE item SET frozen = 1")


def _drive(conn, tmp_path, repo, statement: str) -> tuple[str, str]:
    _mk_item(conn, statement)
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=repo,
        now=NOW,
        executor=ScriptedExecutor(writes={"todo/storage.py": "tasks = []\n"}),
    )
    assert state == "done"
    return _git(repo, "log", "-1", "--format=%B").rstrip("\n"), state


def test_a_driven_item_commits_a_readable_oneline(conn, repo, tmp_path):
    """The defect itself: `git log --oneline` after one real item."""
    _drive(conn, tmp_path, repo, LIVE_STATEMENT)
    oneline = _git(repo, "log", "-1", "--oneline").rstrip("\n")

    assert len(oneline) < 90
    assert oneline.split(" ", 1)[1].startswith(f"{ITEM}: ")
    subject = _git(repo, "log", "-1", "--format=%s").rstrip("\n")
    assert len(subject) <= SUBJECT_COLS


def test_the_whole_statement_survives_in_the_body(conn, repo, tmp_path):
    """Traceability moves, it does not go: the body is as greppable as line 1."""
    message, _ = _drive(conn, tmp_path, repo, LIVE_STATEMENT)
    subject, _, body = message.partition("\n\n")

    assert LIVE_STATEMENT not in subject
    assert LIVE_STATEMENT in body
    assert "COMMIT done." in body
    # And findable the way anyone would actually look for it.
    found = _git(repo, "log", "--format=%H", "--grep", "filter_tasks(tasks, status)")
    assert found.strip()


def test_a_short_statement_is_carried_whole_control(conn, repo, tmp_path):
    """The control on the ellipsis: it must mean something when it appears.

    A derivation that clipped unconditionally would fix `git log --oneline`
    and lie on every ordinary item instead, and a permanent "…" trains the
    reader to ignore the one place it is load-bearing. A statement that fits
    is printed whole, carries no marker, and is not repeated in the body.
    """
    short = "write todo/storage.py"
    message, _ = _drive(conn, tmp_path, repo, short)
    subject, _, body = message.partition("\n\n")

    assert subject == f"{ITEM}: {short}"
    assert "…" not in subject
    assert body.strip() == "COMMIT done."
    assert "Item statement, in full" not in message
