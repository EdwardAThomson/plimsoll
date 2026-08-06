"""A verify's ``-m NAME`` can resolve to a file the run itself wrote.

Every verify in run ``r_82a8ccd47e77`` was ``./.venv/bin/python -m pytest``.
``-m`` puts the working directory first on ``sys.path``, so all 24 executed
``pytest.py`` **in the repository root**, written by an item of that run as a
stand-in for pytest: the pinned interpreter carried only pip and pygame and the
prompt forbade installing more.

It happened to be fine. The shim delegates to real pytest when it is importable,
and mutating ``_move_entity`` to return early failed 72 of 114 tests. But every
tick in that run rested on an oracle the run had authored, the harness could not
tell, and nothing recorded it. `verify.shadowed` records it.

**Detection only.** Nothing here refuses anything, and no test below asserts a
refusal, because the same mechanism would refuse the legitimate case: a project's
own test runner at its root is normal, and an item's tests are agent-authored
whatever they import. The control asserts exactly that: a shadowing file that
predates the run is reported with ``authored_by: null`` and the verify runs.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from plimsoll import verify
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events

RUN_ID = "r_shadow00001"
ITEM = "i_shadow00001"
NOW = 1_753_747_200


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "shadow-test")
    _git(root, "config", "user.email", "shadow-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the preamble commit stands in for itself")
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at, verify_shell) VALUES (?, 'p', 'closed', 'g', 'create',"
            " 'faux', 'faux-1', ?, '/bin/sh')",
            (RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            # `frozen = 0` here and set below: the freeze trigger refuses a
            # verify added after it, which is the point of the freeze and not
            # something a test gets to route around.
            " VALUES (?, ?, 0, 'build it', 'build', 'agent', 'ready', 0, 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
    yield conn, root
    conn.close()


def _add_verify(conn, command: str, vid: str = "v_0") -> None:
    with conn:
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (vid, ITEM, command),
        )


def _run(conn, root):
    with conn:
        conn.execute("UPDATE item SET frozen = 1 WHERE id = ?", (ITEM,))
        conn.execute(
            "INSERT OR IGNORE INTO attempt (id, item_id, seq, started_at)"
            " VALUES ('a_0', ?, 0, ?)",
            (ITEM, NOW),
        )
    return verify.run_verify(
        conn, events_path(root), RUN_ID, ITEM, "a_0", root, now=NOW
    )


def _shadowed(root) -> list[dict]:
    return [
        e["data"]
        for e in read_events(events_path(root))
        if e["type"] == "verify.shadowed"
    ]


# --- the parse --------------------------------------------------------------


@pytest.mark.parametrize(
    "command,expected",
    [
        ("./.venv/bin/python -m pytest -q", ["pytest"]),
        ("SDL_VIDEODRIVER=dummy ./.venv/bin/python -m pytest -q tests/", ["pytest"]),
        ("cd . && python3 -m pytest", ["pytest"]),
        ("python -m pytest.main", ["pytest.main"]),
        # The flag's other users, none of them an interpreter.
        ("grep -m 1 pytest README.md", []),
        ("sort -m a b", []),
        ("uname -m", []),
        # A separator ends the interpreter's reach.
        ("python -c 'pass' && grep -m 1 pytest README.md", []),
        # A module with no file of that name in the tree is not shadowed.
        ("python -m compileall -q .", []),
    ],
)
def test_the_parse_reads_a_real_corpus_and_the_flag_s_other_users(
    project, command, expected
):
    """`r_82a8ccd47e77`'s own commands, and the three traps `-m` sets.

    Cheapness is the whole question this finding turned on, and this is the
    answer to it: `shlex` plus one rule about what counts as an interpreter.
    A parse needing a shell grammar would have been the reason to build
    nothing.
    """
    _, root = project
    (root / "pytest.py").write_text("import sys\n", encoding="utf-8")

    assert [m for m, _ in verify.shadowing_modules(command, root)] == expected


def test_a_package_directory_shadows_as_readily_as_a_module(project):
    """``pytest/__init__.py`` is the same resolution by another route."""
    _, root = project
    (root / "pytest").mkdir()
    (root / "pytest" / "__init__.py").write_text("", encoding="utf-8")

    assert verify.shadowing_modules("python -m pytest -q", root) == [
        ("pytest", "pytest/__init__.py")
    ]


def test_a_command_the_parser_cannot_tokenise_is_answered_not_raised(project):
    """An instrument that raised where the verify would have run is worse than
    the defect. The shell that is about to execute this can parse it; `shlex`
    cannot, and answers empty."""
    _, root = project
    (root / "pytest.py").write_text("", encoding="utf-8")

    assert verify.shadowing_modules("python -m pytest 'unclosed", root) == []


# --- the event --------------------------------------------------------------


def test_a_verify_resolving_a_module_the_run_wrote_is_recorded(project):
    """The reconstruction. Fails on ``main``, where nothing records this.

    The shim is uncommitted, which is the state it is in at the moment the
    authoring item's own verify runs: the file exists in the tree, the commit
    that will carry it has not been made, and the verify about to execute is
    already standing on it.
    """
    conn, root = project
    (root / "pytest.py").write_text(
        "import sys\nprint('shim')\nsys.exit(0)\n", encoding="utf-8"
    )
    _add_verify(conn, "python3 -m pytest -q")

    _, exit_code, _ = _run(conn, root)

    assert exit_code == 0, "detection only: the verify still runs and still passes"
    (event,) = _shadowed(root)
    assert event["module"] == "pytest"
    assert event["path"] == "pytest.py"
    assert event["authored_by"] == "uncommitted"
    assert event["verify_cmd_id"] == "v_0"
    assert event["item_id"] == ITEM


def test_a_committed_shim_names_the_run_s_own_commit(project):
    """The case the run actually ran in: an earlier item committed the shim.

    `authored_by` is the sha, matched against this run's own `commit.made`
    events, which is what separates "the run wrote this" from "the project
    ships one".
    """
    conn, root = project
    (root / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "item 1: a stand-in for pytest")
    sha = _git(root, "rev-parse", "HEAD").strip()
    from plimsoll.events import append_event

    append_event(
        conn,
        events_path(root),
        RUN_ID,
        "commit.made",
        item_id=ITEM,
        data={"sha": sha, "item_id": ITEM, "files": 1, "insertions": 2, "deletions": 0},
    )
    _add_verify(conn, "python3 -m pytest -q")

    _run(conn, root)

    (event,) = _shadowed(root)
    assert event["authored_by"] == sha


def test_shadow_control_a_runner_that_predates_the_run_is_not_blamed(project):
    """The control. A project's own test runner is the ordinary case.

    It is still reported, because what the harness knows is the resolution, and
    it is reported as what it is: ``authored_by: null``. A detector that called
    this the run's own oracle would fire on every repository that ships a
    ``tasks.py``, and the signal would stop being read.
    """
    conn, root = project
    (root / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the project's own runner, before the run")
    _add_verify(conn, "python3 -m pytest -q")

    _, exit_code, _ = _run(conn, root)

    assert exit_code == 0
    (event,) = _shadowed(root)
    assert event["authored_by"] is None


def test_shadow_control_an_ordinary_verify_records_nothing(project):
    """Silent on the healthy run, and git is never asked.

    A line under every verify is a line nobody reads, and the cost argument
    for building this at all was that the git call happens only when a
    shadowing file was found.
    """
    conn, root = project
    _add_verify(conn, "python3 -m pytest -q || true")

    _run(conn, root)

    assert _shadowed(root) == []


def test_each_execution_is_its_own_event(project):
    """Two verifies on one shim are two ticks resting on it, not one."""
    conn, root = project
    (root / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _add_verify(conn, "python3 -m pytest -q", vid="v_0")
    _add_verify(conn, "python3 -m pytest -q tests/", vid="v_1")

    _run(conn, root)

    assert [e["verify_cmd_id"] for e in _shadowed(root)] == ["v_0", "v_1"]


def test_progress_names_the_oracle_and_counts_what_stood_on_it(project):
    """The operator meets it. An event nothing renders is the defect repeated."""
    from plimsoll.progress import render_progress

    conn, root = project
    (root / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _add_verify(conn, "python3 -m pytest -q", vid="v_0")
    _add_verify(conn, "python3 -m pytest -q tests/", vid="v_1")
    _run(conn, root)

    report = render_progress(conn, now=NOW + 60)

    assert "verify oracles inside the tree" in report
    assert "-m pytest -> pytest.py" in report
    assert "written by this run, not yet committed" in report
    assert "2 execution(s)" in report


def test_the_registry_and_the_schema_admit_the_type():
    """A type the event table's CHECK rejects is a type nothing can write."""
    from pathlib import Path

    from plimsoll.db import EVENT_TYPES, SCHEMA_VERSION

    assert "verify.shadowed" in EVENT_TYPES
    assert SCHEMA_VERSION >= 27
    schema = (Path(__file__).resolve().parent.parent / "docs/SCHEMA.md").read_text(
        encoding="utf-8"
    )
    assert "`verify.shadowed`" in schema


def test_the_event_survives_a_round_trip_through_the_stream(project):
    """It is on disk as JSON, not only in memory."""
    conn, root = project
    (root / "pytest.py").write_text("", encoding="utf-8")
    _add_verify(conn, "python3 -m pytest -q || true")

    _run(conn, root)

    lines = [
        json.loads(line)
        for line in events_path(root).read_text(encoding="utf-8").splitlines()
    ]
    assert any(e["type"] == "verify.shadowed" for e in lines)
