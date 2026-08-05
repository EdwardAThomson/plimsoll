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
import sys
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
#
# The `todo/scratch.log` line was added on 2026-08-05 and is not from the run.
# `repo.ensure_artifact_excludes` now keeps bytecode out of git entirely, so the
# `.pyc` above no longer reaches `repo.footprint` and so is no longer something
# this sweep can be seen to discard. The sweep is still the general rule and the
# log file is what still exercises it: an out-of-scope file a verify made, which
# is not on anybody's ignore list and never will be.
COMPILING_VERIFY = (
    "test -f todo/storage.py"
    " && mkdir -p todo/__pycache__"
    " && printf 'bytecode' > todo/__pycache__/storage.cpython-312.pyc"
    " && printf 'ran the compile\\n' > todo/scratch.log"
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
    """The commit is the item's work, not the checking of it.

    Two files now, discarded by two different mechanisms, and the difference is
    worth reading. ``todo/scratch.log`` is *deleted*: it is out of the item's
    declared scope, so this sweep calls it the harness's own dropping and takes
    it off disk. The ``.pyc`` is merely *invisible*: it is on
    `repo.DERIVED_ARTEFACT_PATTERNS`, so no ``git add`` the harness makes can
    see it, it never enters `repo.footprint`, and this sweep is not the thing
    keeping it out of the commit. It is still sitting in the worktree
    afterwards, which is the point of the last assertion.
    """
    state, committed, _ = _drive(
        conn, tmp_path, repo, ("todo/storage.py",), COMPILING_VERIFY
    )

    assert state == "done"
    assert "todo/storage.py" in committed
    assert not [p for p in committed if p.endswith(".pyc")]
    assert "todo/scratch.log" not in committed
    assert not (repo / "todo/scratch.log").exists()
    assert (repo / "todo/__pycache__/storage.cpython-312.pyc").exists()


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
    without a filename blacklist, which would be wrong for some project on its
    first day. `scope.item_patterns` returning nothing already means "nothing to
    exceed, no event"; it now also means nothing to discard, and such an item
    commits the log file exactly as before.

    **The bytecode half of this sentence stopped being true on 2026-08-05.**
    This test used to assert that the same item commits its ``.pyc``, and the
    assertion was the honest consequence of the rule above: with nothing
    declared there was nothing to measure a dropping against. What changed is
    that `repo.ensure_artifact_excludes` does not measure against anything. It
    is a fixed list of derived-artefact names in ``.git/info/exclude``, it does
    not ask what the item declared, and so it reaches exactly the case this
    limit could not. The limit itself is unchanged and is still pinned, by the
    log file, which is what the sweep alone was ever going to be able to judge.
    """
    state, committed, events = _drive(conn, tmp_path, repo, (), COMPILING_VERIFY)

    assert state == "done"
    assert "todo/scratch.log" in committed
    assert not [p for p in committed if p.endswith(".pyc")]
    assert _exceeded(events) == []


# --- the same droppings, seen by the receipt gate instead of the scope diff ---
#
# Run r_b03a05f4933d, 2026-08-03: six items, every verify command exit 0, six
# items refused `stale`. The verifies were `python -m filters.wc ...` and then
# `python -m unittest tests.test_wc`; the first wrote `filters/__pycache__` and
# bound its receipt to a tree holding it, the second wrote `tests/__pycache__`
# and moved the tree again, and the gate compared the first receipt against a
# tree that no longer existed. The discard above already knew those files were
# the harness's own. It just ran after the gate rather than before every SHA the
# gate reasons about.
#
# Reconstructed with the real interpreter and the real module, because a
# `printf > x.pyc` stand-in cannot show the part that matters: that the bytecode
# arrives as a side effect of the verify importing the code it is checking, and
# that there is no `.gitignore` to catch it.


def _mk_multi(
    conn,
    patterns: tuple[str, ...],
    commands: tuple[str, ...],
    *,
    controls: tuple[str | None, ...] = (),
    assertion_regex: str | None = None,
) -> None:
    """An item with more than one verify command — the shape the gate broke on."""
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, 0, 'implement the wc filter', 'build', 'agent',"
            " 'ready', 0, 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for n, command in enumerate(commands):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s,"
                " negative_control, assertion_regex) VALUES (?, ?, ?, 60, ?, ?)",
                (
                    f"v_{n}",
                    ITEM,
                    command,
                    controls[n] if n < len(controls) else None,
                    assertion_regex,
                ),
            )
        for pattern in patterns:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (ITEM, pattern),
            )
        conn.execute("UPDATE item SET frozen = 1")


# What the agent delivers: a package, a module, and a test that imports it.
# Nothing here is contrived — it is the smallest thing that makes `python -m`
# and `python -m unittest` write bytecode in two different directories.
FILTER_SOURCES = {
    "filters/__init__.py": "",
    "filters/wc.py": "import sys\n\nprint(len(sys.stdin.read().splitlines()))\n",
    "tests/__init__.py": "",
    "tests/test_wc.py": (
        "import unittest\n\nfrom filters import wc  # noqa: F401\n\n\n"
        "class WcTest(unittest.TestCase):\n"
        "    def test_the_module_imports(self):\n"
        "        self.assertTrue(True)\n"
    ),
}


def _python_verifies() -> tuple[str, ...]:
    """The two commands, run by the interpreter this suite is running under."""
    py = sys.executable
    return (
        f"printf 'a\\nb\\n' | {py} -m filters.wc",
        f"{py} -m unittest tests.test_wc",
    )


def _drive_filters(conn, tmp_path, repo, *, patterns=("filters/wc.py", "tests/test_wc.py")):
    _mk_multi(conn, patterns, _python_verifies())
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=repo,
        now=NOW,
        executor=ScriptedExecutor(writes=dict(FILTER_SOURCES)),
    )
    error = conn.execute(
        "SELECT error FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1",
        (ITEM,),
    ).fetchone()[0]
    return state, error


def test_a_verify_s_own_bytecode_no_longer_expires_its_own_receipt(
    conn, repo, tmp_path
):
    """The whole of r_b03a05f4933d, in one item.

    Two verify commands, both exit 0, both leaving ``__pycache__`` behind them
    in a repository with no ``.gitignore``. Before the fix the first command's
    receipt named a tree the second command had already replaced and the tick
    was refused ``stale``: a passing verify thrown away because the harness ran
    it. It must tick, and the bytecode must not be in the commit afterwards.

    It *is* on disk afterwards, and that assertion is deliberate rather than
    slack. Since 2026-08-05 the bytecode is excluded from git rather than swept
    off the filesystem (`repo.ensure_artifact_excludes`), so a run of this test
    that found the worktree clean would mean the verify never wrote any, and the
    reconstruction would have reconstructed nothing.
    """
    state, error = _drive_filters(conn, tmp_path, repo)

    assert state == "done", error
    assert list(repo.glob("**/__pycache__/*.pyc"))
    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert "filters/wc.py" in committed
    assert not [p for p in committed if p.endswith(".pyc")]


def test_bytecode_control_a_tree_that_moved_for_another_reason_is_refused(
    conn, repo, tmp_path, monkeypatch
):
    """The control the whole ordering rests on: staleness still detects staleness.

    The fix is "the harness's own droppings are outside every tree the gate
    reasons about", not "the gate stops asking". So the same item, with the
    same two Python verifies, is driven with one addition: something rewrites a
    file the item genuinely owns *after* the verifies have run and before the
    gate. That is the case SCHEMA.md §1's ``tree_sha`` clause exists for — what
    was verified is not what is about to be committed — and it must still be
    refused, with ``stale`` said out loud.

    Patched at `loop.run_verify` because that is exactly the window: after
    every receipt has been written, before `receipts.check_gate` measures.
    """
    real = loop.run_verify

    def verify_then_meddle(*args, **kwargs):
        result = real(*args, **kwargs)
        (repo / "filters/wc.py").write_text("import sys\nprint('edited')\n", "utf-8")
        return result

    monkeypatch.setattr(loop, "run_verify", verify_then_meddle)

    state, error = _drive_filters(conn, tmp_path, repo)

    assert state != "done"
    assert "tick refused (stale)" in (error or "")


# --- the directory-scope case, which the fix above could not reach -----------
#
# `fix/land-phase-2` closed the case where a verify's bytecode falls *outside*
# the item's declared scope: it is then the harness's own dropping and the
# discard takes it out of every tree the gate reasons about. It said plainly
# what it could not close — an item whose scope is a *directory grant* keeps
# its own bytecode in scope, so it is not a dropping, and the tree still moves
# between its verify commands — and left that reasoned rather than observed.
#
# Run `r_bb72cd6e0801` observed it. Item 10 of 11, scope `filters/` and
# `tests/`, the last item in the queue: two verify commands, both exit 0, both
# negative controls failing as they should, `tick refused (stale): receipt ...
# is bound to tree 398c44226496, worktree is now def406e7852e`, twice, then
# parked at the retry limit and `run.exhausted`. The two trees differ by nine
# files and every one of them is a `.pyc` under `tests/__pycache__/`.
#
# Reconstructed below from that item's own verify strings. Two substitutions,
# both mechanical and both named in the code: the `cd` goes to the test's repo
# instead of the run root, and `$P` is the interpreter running this suite. One
# omission, named for what it is: the first command's differential section,
# which runs each filter and the coreutils binary of the same name over four
# generated inputs and compares them byte for byte, is dropped, because
# reproducing it would mean shipping six byte-exact coreutils reimplementations
# in a fixture. What is kept of that command is its exit-status section,
# verbatim, and that is the part that matters here: it runs `python -m
# filters.<mod>` for all six modules, which is what writes `filters/__pycache__`
# and moves the tree under the receipt that command is about to be given.


# One line of the second command is 356 characters wide. It is reassembled
# here instead of being wrapped in the string, because wrapping it there would
# change the command and quoting it whole would put a line in this file that
# no rule here allows. The bytes it produces are the run's own.
_REQ_FILES = (
    "filters/__init__.py",
    "filters/__main__.py",
    "filters/cli.py",
    "filters/wc.py",
    "filters/cut.py",
    "filters/uniq.py",
    "filters/tr.py",
    "filters/head.py",
    "filters/tail.py",
    "tests/differential.py",
    "tests/test_wc.py",
    "tests/test_cut.py",
    "tests/test_uniq.py",
    "tests/test_tr.py",
    "tests/test_head.py",
    "tests/test_tail.py",
    "tests/test_control.py",
)
_REQ_LINE = "req = [" + ", ".join(f"'{path}'" for path in _REQ_FILES) + "]"


def _real_first_verify(root: Path, py: str) -> str:
    """`v_317075c501db` of item `i_c58606812628`, exit-status section.

    Verbatim from the run's database but for `__ROOT__` and `__PY__`, and but
    for the differential section that stood between `P=` and `n=0`.
    """
    return (
        r"""cd __ROOT__ || exit 1
export LC_ALL=C
P=__PY__
n=0
fail=0
for m in wc cut uniq tr head tail; do
printf 'a\n' | $P -m filters.$m > /dev/null 2>&1
test $? -eq 0 || { echo "nonzero success exit for $m"; fail=1; }
printf 'a\n' | $P -m filters.$m --definitely-not-a-flag > /dev/null 2>&1
test $? -ne 0 || { echo "bad flag accepted by $m"; fail=1; }
n=$((n+2))
done
echo "CHECKS $n"
exit $fail"""
    ).replace("__ROOT__", str(root)).replace("__PY__", py).replace("__REQ__", _REQ_LINE)


def _real_second_verify(root: Path, py: str) -> str:
    """`v_32a292f33eb7` of the same item, whole. Two substitutions, no cuts."""
    return (
        r"""cd __ROOT__ || exit 1
P=__PY__
$P -m compileall -q filters tests || { echo 'compileall failed'; exit 1; }
$P - <<'PY'
import ast
import pathlib
import sys
stdlib = set(sys.stdlib_module_names)
bad = []
for p in list(pathlib.Path('filters').rglob('*.py')) + list(pathlib.Path('tests').rglob('*.py')):
    tree = ast.parse(p.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split('.')[0]
                if root not in stdlib and root not in ('filters', 'tests'):
                    bad.append((str(p), alias.name))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            root = node.module.split('.')[0]
            if root not in stdlib and root not in ('filters', 'tests'):
                bad.append((str(p), node.module))
__REQ__
missing = [r for r in req if not pathlib.Path(r).is_file()]
print('NON-STDLIB:', bad)
print('MISSING:', missing)
print('CHECKS', len(req) + 1)
sys.exit(1 if bad or missing else 0)
PY"""
    ).replace("__ROOT__", str(root)).replace("__PY__", py).replace("__REQ__", _REQ_LINE)


def _real_second_control(root: Path, py: str) -> str:
    """That command's negative control, verbatim but for the same two tokens.

    Kept, rather than dropped as noise, because the control is a command the
    harness runs inside the same window: a design that closed the window before
    the last control ran would refuse the tick over the control's own bytecode,
    which is this defect one step to the right.
    """
    return (
        r"""cd __ROOT__ || exit 1
__PY__ - <<'PY'
import ast
import pathlib
import sys
stdlib = set(sys.stdlib_module_names)
bad = []
for p in list(pathlib.Path('filters').rglob('*.py')) + list(pathlib.Path('tests').rglob('*.py')):
    tree = ast.parse(p.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split('.')[0]
                if root not in stdlib and root not in ('filters', 'tests'):
                    bad.append((str(p), alias.name))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            root = node.module.split('.')[0]
            if root not in stdlib and root not in ('filters', 'tests'):
                bad.append((str(p), node.module))
__REQ__
missing = [r for r in req if not pathlib.Path(r).is_file()]
sys.exit(0 if bad or missing else 1)
PY"""
    ).replace("__ROOT__", str(root)).replace("__PY__", py).replace("__REQ__", _REQ_LINE)


# The item's deliverable, as much of it as its own verify commands ask about:
# the seventeen files the second command's `req` list requires to exist, none
# importing anything outside the standard library. Each filter is the shape the
# run's checklist asked for — `main(argv, stdin, stdout)` and a `__main__`
# guard — reduced to what the kept section of the first command exercises: a
# clean exit on a valid call, a non-zero exit on an unknown flag.
_FILTERS = ("wc", "cut", "uniq", "tr", "head", "tail")


def _filter_module(name: str) -> str:
    return (
        f'"""The {name} filter."""\n\n'
        "import sys\n\n\n"
        "def main(argv, stdin, stdout):\n"
        "    for arg in argv:\n"
        '        if arg.startswith("-"):\n'
        f'            sys.stderr.write("{name}: unrecognized option " + arg + "\\n")\n'
        "            return 2\n"
        "    stdout.write(stdin.read())\n"
        "    return 0\n\n\n"
        'if __name__ == "__main__":\n'
        "    sys.exit(main(sys.argv[1:], sys.stdin, sys.stdout))\n"
    )


def _test_module(name: str) -> str:
    return (
        "import io\n"
        "import unittest\n\n"
        f"from filters import {name}\n\n\n"
        f"class {name.capitalize()}Test(unittest.TestCase):\n"
        "    def test_it_copies_its_input(self):\n"
        "        out = io.StringIO()\n"
        f'        self.assertEqual({name}.main([], io.StringIO("a\\n"), out), 0)\n'
        '        self.assertEqual(out.getvalue(), "a\\n")\n'
    )


PACKAGE_SOURCES = {
    "filters/__init__.py": '"""Six small text filters."""\n',
    "filters/__main__.py": (
        "import sys\n\n"
        "from filters.cli import main\n\n"
        'if __name__ == "__main__":\n'
        "    sys.exit(main(sys.argv[1:]))\n"
    ),
    "filters/cli.py": (
        "import importlib\n"
        "import sys\n\n\n"
        "def main(argv):\n"
        "    if not argv:\n"
        "        return 2\n"
        '    module = importlib.import_module("filters." + argv[0])\n'
        "    return module.main(argv[1:], sys.stdin, sys.stdout)\n"
    ),
    "tests/__init__.py": "",
    "tests/differential.py": (
        "import io\n\n\n"
        "def run(filter_main, text):\n"
        '    """Run a filter over text and hand back what it wrote."""\n'
        "    out = io.StringIO()\n"
        "    filter_main([], io.StringIO(text), out)\n"
        "    return out.getvalue()\n"
    ),
    "tests/test_control.py": (
        "import unittest\n\n"
        "from tests.differential import run\n\n\n"
        "class ControlTest(unittest.TestCase):\n"
        "    def test_a_wrong_filter_is_detected(self):\n"
        '        wrong = lambda a, i, o: o.write("wrong")  # noqa: E731\n'
        '        self.assertNotEqual(run(wrong, "a\\n"), "a\\n")\n'
    ),
    **{f"filters/{name}.py": _filter_module(name) for name in _FILTERS},
    **{f"tests/test_{name}.py": _test_module(name) for name in _FILTERS},
}


def _drive_package(conn, tmp_path, repo):
    """Item 10's shape end to end: directory scope, two of its real verifies."""
    py = sys.executable
    _mk_multi(
        conn,
        ("filters/", "tests/"),
        (_real_first_verify(repo, py), _real_second_verify(repo, py)),
        controls=(None, _real_second_control(repo, py)),
        assertion_regex=r"CHECKS ([0-9]+)",
    )
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=repo,
        now=NOW,
        executor=ScriptedExecutor(writes=dict(PACKAGE_SOURCES)),
    )
    error = conn.execute(
        "SELECT error FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1",
        (ITEM,),
    ).fetchone()[0]
    return state, error


def _receipt_trees(conn) -> list[tuple[int, str]]:
    return conn.execute(
        "SELECT exit_code, tree_sha FROM receipt WHERE item_id = ? ORDER BY rowid",
        (ITEM,),
    ).fetchall()


def test_a_directory_scoped_item_ticks_though_its_own_verify_moved_the_tree(
    conn, repo, tmp_path
):
    """Run `r_bb72cd6e0801` item 10, which never got to be `done`.

    Two verify commands out of the run's own database. The first runs
    ``python -m filters.<mod>`` six times and leaves ``filters/__pycache__``;
    the second runs ``compileall -q filters tests`` and leaves
    ``tests/__pycache__`` as well. Both exit 0, and the second's negative
    control fails as a control must. Both directories are inside the item's
    declared scope, so neither pile is a dropping and neither is discarded, and
    the tree the first receipt was bound to is therefore not the tree the
    second one saw.

    Before this fix the gate compared every receipt to the tree at gate time
    and refused the first one ``stale``, and the item spent both its attempts
    on a verify that had passed twice.

    **What this reconstruction stopped proving on 2026-08-05, and why it is
    kept anyway.** It used to assert that the two receipts record two different
    trees, on the ground that a reconstruction in which the tree held still
    proves nothing. Both of this item's commands move the tree by *bytecode and
    nothing else*, and `repo.ensure_artifact_excludes` has taken bytecode out of
    every tree the harness measures, so the two receipts now name one tree and
    the assertion is inverted below. That is the fix working one level under the
    window: item 10 could not have failed the way it did.

    The window is not therefore untested. It is a rule about any mid-sequence
    write, not about bytecode, and the test immediately below drives a verify
    that moves the tree with a file no exclusion covers. This one is kept
    because it is the run's own commands and it pins the fact that they no
    longer move anything, which is the property that would silently rot if the
    exclusion were later narrowed.
    """
    state, error = _drive_package(conn, tmp_path, repo)

    assert state == "done", error
    trees = _receipt_trees(conn)
    assert [exit_code for exit_code, _ in trees] == [0, 0]
    assert len({tree for _, tree in trees}) == 1, "bytecode moved a measured tree"
    # And the bytecode is out of the commit even though a directory grant says
    # it is the item's own, which the discard rule alone could never have done:
    # `test_an_item_that_declared_no_scope_is_left_exactly_as_it_was` is the
    # same sentence read from the other end. It is still on disk, unswept.
    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert "filters/wc.py" in committed
    assert not [p for p in committed if p.endswith(".pyc")]
    assert list(repo.glob("filters/__pycache__/*.pyc"))


def test_the_window_still_ticks_when_a_verify_moves_the_tree_in_scope(
    conn, repo, tmp_path
):
    """The window's own property, with a mover no exclusion reaches.

    `receipts.check_gate` measures against the tree the verify sequence closed
    on rather than demanding the tree hold still between commands (`732beed`,
    SCHEMA.md §1). Bytecode was the observed way a sequence moved its own tree
    and is no longer able to, so the property needs a mover that is neither a
    dropping nor an artefact: a verify writing a collection listing *inside* the
    item's declared directory, which the evlog run's own checklist did
    (``pytest --collect-only -q > ...``) and which is a deliverable by every rule
    this project has.

    Two commands, both exit 0, and it is the *second* that writes: the first
    command's receipt is bound to a tree that no longer exists by the time the
    gate looks, which is the exact shape the gate used to refuse ``stale``. Two
    receipts, two different trees, and a tick.
    """
    _mk_multi(
        conn,
        ("filters/", "tests/"),
        (
            f"cd {repo} && test -f filters/wc.py && test -f tests/test_wc.py",
            f"cd {repo} && printf 'wc\\ncut\\nuniq\\n' > tests/collected.txt",
        ),
    )
    state = loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=repo,
        now=NOW,
        executor=ScriptedExecutor(writes=dict(PACKAGE_SOURCES)),
    )
    error = conn.execute(
        "SELECT error FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1",
        (ITEM,),
    ).fetchone()[0]

    assert state == "done", error
    trees = _receipt_trees(conn)
    assert [exit_code for exit_code, _ in trees] == [0, 0]
    assert len({tree for _, tree in trees}) == 2, "the tree held still; nothing tested"
    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert "tests/collected.txt" in committed


def test_stale_control_an_agent_edit_after_the_verify_is_refused(
    conn, repo, tmp_path, monkeypatch
):
    """The control the new rule is worth nothing without.

    The same item and the same two real verify commands, with one addition: a
    file the item genuinely owns is rewritten after `loop.run_verify` has
    returned — after the last command, its negative control and the last
    discard, which is the moment the verify window closes. That is what
    SCHEMA.md §1's clause exists for: what was verified is not what is about to
    be committed.

    A change that simply stopped comparing trees would pass the test above and
    fail this one. So would one that took the window's closing SHA at gate time
    instead of at the close of the sequence: the edit below lands between those
    two moments, and a gate that only ever compares a tree with itself cannot
    see it.
    """
    real = loop.run_verify

    def verify_then_meddle(*args, **kwargs):
        result = real(*args, **kwargs)
        (repo / "filters" / "wc.py").write_text(
            "import sys\n\n\ndef main(argv, stdin, stdout):\n    return 0\n",
            encoding="utf-8",
        )
        return result

    monkeypatch.setattr(loop, "run_verify", verify_then_meddle)

    state, error = _drive_package(conn, tmp_path, repo)

    assert state != "done"
    assert "tick refused (stale)" in (error or "")
    assert "the verify sequence closed on tree" in (error or "")
