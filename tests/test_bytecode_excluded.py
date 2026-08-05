"""Bytecode does not reach the tree the harness commits (`r_96187080b710`).

Three runs died of one fact. Items commit with ``git add -A``; a Python target
has no ``.gitignore`` on its first day; the harness's own verify commands import
the code they are checking and CPython writes ``__pycache__`` beside it.

- ``r_b03a05f4933d``: two verify commands, two ``.pyc`` directories, the first
  command's receipt bound to a tree the second had already replaced. Six items,
  every command exit 0, six ticks refused ``stale``.
- ``r_bb72cd6e0801``: the same, for an item whose scope is a *directory grant*,
  where the bytecode is inside the declaration and so is not a dropping.
- ``r_96187080b710``: the consequence nobody had looked for. Eight ``.pyc``
  files in the delivered tree; a sibling's regenerated ``.pyc`` made item 4's
  landing patch fail to apply (``error: the patch applies to
  'tests/__pycache__/test_append_roundtrip.cpython-312-pytest-9.1.1.pyc'
  (ce12f5aa...), which does not match the current contents``), costing 4.9
  minutes and $1.66; and all four of that run's ``scope.exceeded`` events named
  a ``.pyc`` path.

`repo.ensure_artifact_excludes` closes all three at one level: the patterns go
in ``.git/info/exclude``, which is repository-local, never committed, and
honoured by every ``git add`` the harness makes: the staging, the throwaway
index `receipts.worktree_sha` hashes, and the one `repo.content_tree` builds the
landing patch from. So the bytecode is outside the commit, outside the receipt's
tree and outside the patch, rather than swept out of each in turn.

The reconstruction is item 1 of ``r_96187080b710``'s shape and is driven end to
end, with the real interpreter and a real test suite, because the thing that
matters is that the bytecode arrives as a side effect of the verify importing
what it checks. Its scope is a directory grant (``evlog/``, as that item
declared), which is what makes it fail on ``main``: `loop._verify_artifacts`
correctly treats in-scope bytecode as a deliverable and does not touch it.

Two controls guard the two ways this fix could be wrong. It could be too broad
and stop an item committing a generated artefact it was asked for; and it could
take an ``adopt`` target's ``.gitignore`` as the harness's to edit.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import loop, repo
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.loop import StepResult

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200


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
def repo_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "bytecode-test")
    _git(root, "config", "user.email", "bytecode-test@example.invalid")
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


def _mk_item(conn, patterns: tuple[str, ...], commands: tuple[str, ...]) -> None:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, 0, 'implement the evlog package', 'build', 'agent',"
            " 'ready', 0, 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for n, command in enumerate(commands):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 120)",
                (f"v_{n}", ITEM, command),
            )
        for pattern in patterns:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (ITEM, pattern),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _drive(conn, tmp_path, root, patterns, commands, writes):
    _mk_item(conn, patterns, commands)
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=root,
        now=NOW,
        executor=ScriptedExecutor(writes=dict(writes)),
    )
    error = conn.execute(
        "SELECT error FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1",
        (ITEM,),
    ).fetchone()[0]
    committed = _git(root, "show", "--name-only", "--format=", "HEAD").split()
    return state, error, committed


# The package and the suite item 1 of `r_96187080b710` was asked for, cut to the
# smallest thing that still makes a pytest run write bytecode in two directories
# and a cache in a third. The `[tool.pytest.ini_options]` table is not decoration:
# it pins pytest's rootdir to this repository, which is where the real target's
# own pyproject.toml put it and therefore where `.pytest_cache/` lands.
EVLOG_SOURCES = {
    "pyproject.toml": (
        "[project]\nname = 'evlog'\nversion = '0'\n\n"
        "[tool.pytest.ini_options]\ntestpaths = ['tests']\n"
    ),
    "evlog/__init__.py": "from evlog.log import append  # noqa: F401\n",
    "evlog/log.py": (
        "def append(path, record):\n"
        "    with open(path, 'a', encoding='utf-8') as handle:\n"
        "        handle.write(record + '\\n')\n"
        "    return True\n"
    ),
    "tests/test_append_roundtrip.py": (
        "from evlog import append\n\n\n"
        "def test_append_writes_a_line(tmp_path):\n"
        "    target = tmp_path / 'log'\n"
        "    assert append(str(target), 'one')\n"
        "    assert target.read_text(encoding='utf-8') == 'one\\n'\n"
    ),
}


def _pytest_verifies() -> tuple[str, ...]:
    """The two commands that item declared, with this suite's interpreter.

    ``PYTHONPATH=.`` stands in for the editable install the real target had; it
    is what makes ``from evlog import append`` resolve, and therefore what makes
    the import that writes ``evlog/__pycache__`` actually happen.
    """
    py = sys.executable
    return (
        f"PYTHONPATH=. {py} -m pytest -q tests/",
        f"PYTHONPATH=. {py} -m pytest --collect-only -q tests/",
    )


def test_a_python_test_suite_s_bytecode_is_not_committed(conn, repo_root, tmp_path):
    """The reconstruction. Fails on ``main``: eight ``.pyc`` files shipped.

    The declared scope is the directory grant ``evlog/`` that item actually
    carried, so ``evlog/__pycache__/*.pyc`` is *inside* the declaration and
    `loop._verify_artifacts` is right not to discard it. Before this fix that
    left ``git add -A`` free to take it, which is how the delivered tree came to
    hold bytecode for a package whose sources are in the same commit.
    """
    state, error, committed = _drive(
        conn,
        tmp_path,
        repo_root,
        ("evlog/", "tests/test_append_roundtrip.py"),
        _pytest_verifies(),
        EVLOG_SOURCES,
    )

    assert state == "done", error
    assert "evlog/log.py" in committed
    assert [p for p in committed if p.endswith(".pyc")] == []
    assert [p for p in committed if "__pycache__" in p] == []
    assert [p for p in committed if p.startswith(".pytest_cache")] == []
    # The verify really did write the bytecode. Without this the assertions
    # above would pass on a run where the import never happened, which is the
    # way a reconstruction quietly stops reconstructing anything.
    assert list(repo_root.glob("evlog/__pycache__/*.pyc"))


def test_bytecode_control_a_generated_artefact_the_item_owns_still_commits(
    conn, repo_root, tmp_path
):
    """The control on the general case: an exclusion that is too broad fails here.

    `loop._verify_artifacts` already draws the line this project believes in
    (a file a verify makes is a deliverable when the item said it was for that),
    and the exclusion must not cut across it. So: an item asked to produce a
    *binary* artefact, produced by the verify command itself, in a directory
    that looks exactly like build output. It is not source, it is not text, it
    did not exist before the verify ran, and it must be in the commit.

    This is what stops the fix from becoming "the harness does not commit
    generated files", which would silently break every item whose job is to
    generate one. It fails against any exclusion phrased as ``dist/``,
    ``build/``, ``*.bin`` or "untracked non-text".
    """
    py = sys.executable
    build = (
        "mkdir -p dist && "
        f"PYTHONPATH=. {py} -c \""
        "import pathlib, struct;"
        " pathlib.Path('dist/table.bin').write_bytes(struct.pack('<4sI', b'EVL1', 7))"
        "\" && test -s dist/table.bin"
    )
    state, error, committed = _drive(
        conn,
        tmp_path,
        repo_root,
        ("dist/", "evlog/"),
        (build,),
        {"evlog/__init__.py": "", "evlog/log.py": "VERSION = 1\n"},
    )

    assert state == "done", error
    assert "dist/table.bin" in committed
    assert (repo_root / "dist/table.bin").read_bytes()[:4] == b"EVL1"


def test_bytecode_control_an_adopt_target_keeps_its_own_gitignore(repo_root):
    """The control on ownership: the operator's files are read, never written.

    An ``adopt`` or ``extend`` run is pointed at somebody else's repository,
    whose ``.gitignore`` predates the run and is part of what it ships. This
    fix must not append to it, reorder it, or create one where the project
    chose to have none, and it must leave alone whatever the operator already
    put in ``.git/info/exclude``, which is the file it does write.
    """
    theirs = "# ours, hands off\n/build-local/\n*.tmp\n"
    (repo_root / ".gitignore").write_text(theirs, encoding="utf-8")
    _git(repo_root, "add", "-A")
    _git(repo_root, "commit", "-q", "-m", "the operator's ignores")
    exclude = repo.artifact_exclude_file(repo_root)
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text("# operator's own local excludes\nscratch/\n", encoding="utf-8")

    added = repo.ensure_artifact_excludes(repo_root)

    assert added == repo.DERIVED_ARTEFACT_PATTERNS
    assert (repo_root / ".gitignore").read_text(encoding="utf-8") == theirs
    after = exclude.read_text(encoding="utf-8")
    assert after.startswith("# operator's own local excludes\nscratch/\n")
    assert "__pycache__/" in after.splitlines()
    # Their entries still do what they did. A rewrite that dropped `scratch/`
    # would leave `.gitignore` pristine and still have broken the repository.
    (repo_root / "scratch").mkdir()
    (repo_root / "scratch" / "note").write_text("x", encoding="utf-8")
    assert "scratch" not in _git(repo_root, "status", "--porcelain")


def test_bytecode_exclude_block_is_appended_once(repo_root):
    """Every item calls this. The second call must be a read and nothing else."""
    assert repo.ensure_artifact_excludes(repo_root) == repo.DERIVED_ARTEFACT_PATTERNS
    exclude = repo.artifact_exclude_file(repo_root)
    once = exclude.read_text(encoding="utf-8")

    assert repo.ensure_artifact_excludes(repo_root) == ()
    assert repo.ensure_artifact_excludes(repo_root) == ()
    assert exclude.read_text(encoding="utf-8") == once


def test_bytecode_exclude_reaches_the_work_worktree(repo_root, tmp_path):
    """One write at the run root has to cover the tree the work phase runs in.

    PREPARE and EXECUTE run in a linked worktree under
    ``.plimsoll/worktrees/<item>`` (`repo.open_work_tree`), and the hand-off out
    of it is a patch built by `repo.content_tree`, which is a ``git add -A``
    *there*. A linked worktree shares the common dir, so ``info/exclude`` is one
    file for both and there is no second one to keep in step. That resolution is
    read off git's own layout rather than asked of ``git rev-parse``, so it is
    pinned here: it is the kind of thing that works until git's ``commondir``
    file is somewhere else.
    """
    repo.ensure_artifact_excludes(repo_root)
    linked = tmp_path / "linked"
    subprocess.run(
        ["git", "-C", str(repo_root), "worktree", "add", "-q", str(linked)],
        capture_output=True,
        check=True,
    )

    assert repo.artifact_exclude_file(linked) == repo.artifact_exclude_file(repo_root)
    assert repo.ensure_artifact_excludes(linked) == ()
    (linked / "pkg" / "__pycache__").mkdir(parents=True)
    (linked / "pkg" / "__pycache__" / "m.cpython-312.pyc").write_bytes(b"bc")

    assert "__pycache__" not in _git(linked, "status", "--porcelain")


def _venv(root: Path) -> None:
    """The shape of an operator-provided virtual environment, in miniature.

    ``pyvenv.cfg`` plus a ``bin/python`` and one thing under ``lib/`` is enough
    for git to see a directory tree it would otherwise stage; the real one at
    ``r_82a8ccd47e77``'s target was 52 MB across several thousand files, and the
    count is not what the exclusion keys on.
    """
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "lib" / "python3.12" / "site-packages" / "pygame").mkdir(
        parents=True
    )
    (root / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    (root / ".venv" / "bin" / "python").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / ".venv" / "lib" / "python3.12" / "site-packages" / "pygame" / "-.so").write_bytes(  # noqa: E501
        b"\x7fELF"
    )


def test_a_target_s_own_virtualenv_is_not_staged(repo_root):
    """`r_82a8ccd47e77`: the preamble commit takes ``.venv/`` before item 1.

    Fails on ``main``, where `DERIVED_ARTEFACT_PATTERNS` stops at the bytecode
    entries. The interpreter in that target was the operator's, pinned in the
    prompt as the one every verify was to use, and it was excluded by hand to
    get the run started at all. Driven through `cli._commit_preamble` rather
    than a bare ``git add -A`` because that is the commit that took it: it runs
    in the foreground before any item exists, so no item's declared scope and
    no verify-artefact rule is anywhere near it.
    """
    from plimsoll import cli

    _venv(repo_root)
    repo.ensure_artifact_excludes(repo_root)
    (repo_root / "SPEC.md").write_text("the goal\n", encoding="utf-8")

    cli._commit_preamble(repo_root, RUN_ID)

    committed = _git(repo_root, "show", "--name-only", "--format=", "HEAD").split()
    assert "SPEC.md" in committed, "the preamble must still commit its own files"
    assert [p for p in committed if p.startswith(".venv")] == []
    assert ".venv" not in _git(repo_root, "status", "--porcelain")
    # The environment is still on disk and still usable. An exclusion that
    # deleted or moved it would break every verify command in the run.
    assert (repo_root / ".venv" / "bin" / "python").exists()


def test_a_stale_exclude_block_gains_a_later_pattern(repo_root):
    """The file outlives the run, so the marker cannot be the idle check.

    ``info/exclude`` is in the *target's* ``.git``. A repository the harness
    ran against before `.venv/` was added carries the three-entry block, and
    keying on `_EXCLUDE_MARKER` alone would have declared it finished and left
    every repeat target unprotected. Fails on ``main`` for that reason and not
    for the tuple's contents.
    """
    exclude = repo.artifact_exclude_file(repo_root)
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text(
        "scratch/\n"
        f"{repo._EXCLUDE_MARKER}\n"
        "# In git's own info/exclude, so this is never committed and your\n"
        "__pycache__/\n*.pyc\n.pytest_cache/\n",
        encoding="utf-8",
    )

    added = repo.ensure_artifact_excludes(repo_root)

    assert added == (".venv/",), "only the missing pattern, not the whole tuple"
    lines = exclude.read_text(encoding="utf-8").splitlines()
    assert ".venv/" in lines
    assert lines.count(repo._EXCLUDE_MARKER) == 1, "one heading, not a second block"
    assert lines.count("__pycache__/") == 1
    assert lines[0] == "scratch/", "the operator's own entry is untouched"
    # And now idle again.
    assert repo.ensure_artifact_excludes(repo_root) == ()


def test_bytecode_exclude_is_a_no_op_outside_a_repository(tmp_path):
    """A root that is not a git repository is answered, not raised at.

    `loop.run_item` calls this before it does anything else, and a precondition
    that crashed the loop where the old behaviour merely committed bytecode
    would be a worse trade than the defect.
    """
    plain = tmp_path / "not-a-repo"
    plain.mkdir()

    assert repo.artifact_exclude_file(plain) is None
    assert repo.ensure_artifact_excludes(plain) == ()
