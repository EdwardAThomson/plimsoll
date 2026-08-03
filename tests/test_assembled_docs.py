"""Documents assembled from parts: PARALLEL-BUILD.md stage 4's acceptance.

Stage 4's target is the dominant conflict source between concurrent build
items, and §3 says what it is: over six runs measured by
`scripts/commutability.py`, **10 of 173 pairs collide in code and 62 of 173
once shared documents are counted**, and on the fixrun 36 of the 39 colliding
pairs were one file, ``DIVERGENCES.md``, which the checklist had told every
item to append a row to. Three independent runs, four different documents, one
instruction.

So the load-bearing test here is not a unit test of the assembler. It is the
fixrun's shape rebuilt as a fixture and measured with the same instrument
stage 0 built:

    test_assembled_control_ten_items_on_one_ledger_collide_thirty_six_ways
    test_assembled_from_parts_the_same_ten_items_collide_zero_ways

The first is the control, and it is the one that makes the second mean
anything: it drives ten items' diffs, written against one shared base, through
``commutability.pair_apply_verdict`` and asserts they conflict. It fails the
moment the instrument stops discriminating, and it is what "this is the whole
point of the stage" looks like as an assertion. The second is the same ten
items writing fragments instead, and it asserts both halves of the claim: zero
colliding pairs, *and* an assembled document carrying every row in ordinal
order. A test that only proved the collisions gone would be satisfied by ten
items that wrote nothing.

The acceptance tests §4 names that bear on this stage are **T4** (each commit
contains exactly its own item's footprint) and **T6** (nothing was lost), both
asserted inside the ``run_loop`` test below rather than as tests of their own:
the fragment is the item's own file and must ride the item's own commit, and
the assembled document must not be reported as anything having escaped. T1,
T2, T3 and T7 are stage 2's dispatcher properties and are unchanged by this;
`tests/test_parallel_build.py` owns them.

*"The failure mode of this codebase is unreachable machinery"* (LATER.md, now
eleven instances). So the assembler is driven from where a real caller starts:
`lifecycle.run_loop` with a real git repository, real worktrees and a real
landing barrier, and `plan.plan` from an ``emit_checklist`` call, rather than
by calling `assembly.write_document` and declaring victory. Two of LATER.md's
eleven are precisely a column no planner could set (`2657651`) and an argument
`start()` dropped on the floor (`a9edc42`).

The controls are named so they all match::

    -k "assembled and control"

One of those controls needs the machine in a particular state and now says so.
``test_assembled_and_control_a_shared_ledger_batch_conflicts_at_the_landing``
drives three items at ``max_parallel=3`` and asserts they collide; on a box
with less than about 2560 MiB available `capacity.affordable_workers` narrows
the batch, `isolation.parallel_batch` returns nothing rather than a batch of
one, the three items land one after another with nothing to collide over, and
the control fails on the very assertion that makes the test below it mean
something. ``_pinned_machine`` fixes the reading; its own control is in
`tests/test_parallel_build.py` under ``-k "pinned and control"``.
"""

from __future__ import annotations

import importlib.util
import itertools
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from plimsoll import assembly, isolation, lifecycle, plan
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.interpret import AcceptanceEntry, InterpretResult, RefusingHumanOverwrite
from plimsoll.loop import StepResult
from plimsoll.payload import _pinned, assemble_payload
from plimsoll.survey import parse_stamp
from plimsoll.turn import Usage

REPO_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "commutability", REPO_ROOT / "scripts" / "commutability.py"
)
commutability = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
sys.modules.setdefault("commutability", commutability)
_spec.loader.exec_module(commutability)

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

LEDGER = "DIVERGENCES.md"


# --- git helpers -------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _try_git(root: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True).returncode


def _registered_worktrees(root: Path) -> list[str]:
    listing = _git(root, "worktree", "list", "--porcelain")
    paths = [
        line.split(" ", 1)[1]
        for line in listing.splitlines()
        if line.startswith("worktree ")
    ]
    return [p for p in paths if Path(p).resolve() != Path(root).resolve()]


def _init(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "test")
    _git(root, "config", "commit.gpgsign", "false")


def _commit(root: Path, subject: str) -> str:
    _git(root, "add", "-A")
    _git(root, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", subject)
    return _git(root, "rev-parse", "HEAD").strip()


def _diff(root: Path, a: str, b: str) -> str:
    return _git(root, "diff", "--no-renames", "--binary", "--no-color", "-U3", a, b)


# --- the fixrun's shape ------------------------------------------------------

# Ten items, nine of which were told to append a row to one ledger. That is the
# fixrun exactly: `scripts/commutability.py` measured 39 colliding pairs of 55
# there and 36 of them driven by `DIVERGENCES.md`, and 36 is C(9,2): the nine
# items that touched the ledger, every pair of them. The tenth item here
# touches only code, so it collides with nobody and is also the item that
# proves "contributes nothing leaves no gap" further down.
CONTRIBUTORS = 9
ITEMS = 10
PAIRS = ITEMS * (ITEMS - 1) // 2  # 45
LEDGER_PAIRS = CONTRIBUTORS * (CONTRIBUTORS - 1) // 2  # 36

LEDGER_HEAD = (
    "# Divergences\n"
    "\n"
    "| id | divergence | resolution |\n"
    "| --- | --- | --- |\n"
)


def _row(n: int) -> str:
    return f"| D{n} | item {n} diverged | resolved by item {n} |\n"


def _fixture_ids(count: int = ITEMS) -> list[str]:
    """Ids of the shape the harness mints, distinct and ordinal-ordered."""
    return [f"i_{n:012d}" for n in range(count)]


@pytest.fixture(autouse=True)
def _pinned_machine(pinned_capacity):
    """The machine this file needs, stated instead of hoped for.

    See the module docstring, and `tests/conftest.py` for the fixture. File
    wide rather than on the one control that fails without it: the tests that
    do not need a batch are indifferent to the pin, and one rule for the file
    is cheaper to keep true than a list of exceptions.
    """


@pytest.fixture
def ledger_repo(tmp_path):
    """A repo whose ledger already has content, as a real project's would."""
    root = tmp_path / "project"
    _init(root)
    (root / LEDGER).write_text(LEDGER_HEAD + _row(0), encoding="utf-8")
    (root / "module.py").write_text("".join(f"line {n}\n" for n in range(1, 41)))
    base = _commit(root, "base")
    return root, base


@pytest.fixture
def doc_root(tmp_path):
    """A bare run root: no git, no document, nothing but what a test puts there.

    Deliberately not `ledger_repo`. That fixture's run root holds an
    *unstamped* ledger, which the assembler is required to refuse, and a unit
    test of the rendering that started from a refused state would be measuring
    the refusal.
    """
    root = tmp_path / "run-root"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _diffs_appending_to_one_ledger(root: Path, base: str) -> list[str]:
    """Ten diffs against one base: nine append a ledger row, one does not.

    This is what the fixrun's checklist produced, and the shape stage 4 exists
    to remove. Every diff is written against the *same* base, which is what a
    parallel batch actually produces and what `scripts/commutability.py`'s
    module docstring names as the shape where its apply probe is decisive.
    """
    diffs = []
    for n in range(ITEMS):
        _git(root, "checkout", "-q", "-B", f"item{n}", base)
        text = (root / LEDGER).read_text(encoding="utf-8")
        if n < CONTRIBUTORS:
            (root / LEDGER).write_text(text + _row(n + 1), encoding="utf-8")
        (root / f"work_{n}.py").write_text(f"WORK = {n}\n", encoding="utf-8")
        diffs.append(_diff(root, base, _commit(root, f"item {n}")))
    _git(root, "checkout", "-q", base)
    return diffs


def _diffs_writing_fragments(root: Path, base: str, ids: list[str]) -> list[str]:
    """The same ten items, each writing only its own fragment.

    Byte for byte the same rows; the only difference is the path each item
    writes them to.
    """
    diffs = []
    for n, iid in enumerate(ids):
        _git(root, "checkout", "-q", "-B", f"part{n}", base)
        if n < CONTRIBUTORS:
            fragment = assembly.fragment_path(root, iid, LEDGER)
            fragment.parent.mkdir(parents=True, exist_ok=True)
            fragment.write_text(
                (LEDGER_HEAD if n == 0 else "") + _row(n + 1), encoding="utf-8"
            )
        (root / f"work_{n}.py").write_text(f"WORK = {n}\n", encoding="utf-8")
        diffs.append(_diff(root, base, _commit(root, f"item {n}")))
    _git(root, "checkout", "-q", base)
    return diffs


def _colliding_pairs(root: Path, base: str, diffs: list[str], scratch: Path) -> int:
    tree = commutability.BaseTree(root, base)
    collisions = 0
    for (i, a), (j, b) in itertools.combinations(enumerate(diffs), 2):
        verdict = commutability.pair_apply_verdict(
            tree, a, tree, b, scratch / f"{i}-{j}"
        )
        if verdict == "collide":
            collisions += 1
    return collisions


def test_assembled_control_ten_items_on_one_ledger_collide_thirty_six_ways(
    ledger_repo, tmp_path
):
    """THE CONTROL. Nine items appending to one ledger cannot all land.

    PARALLEL-BUILD.md §3: *"the dominant conflict source is still one shared
    document, 36 of the 39"*, and 36 is every pair of the nine items that
    touched it. This test is the pre-fix behaviour asserted rather than
    described: it fails if the measuring instrument stops discriminating, and
    without it the zero below would be indistinguishable from a fixture that
    measured nothing.

    Note what the tenth item shows: it edits code only, and it collides with
    nobody. The conflict is not "ten items ran at once"; it is one file.
    """
    root, base = ledger_repo
    diffs = _diffs_appending_to_one_ledger(root, base)
    assert len(diffs) == ITEMS

    collisions = _colliding_pairs(root, base, diffs, tmp_path / "before")

    assert collisions == LEDGER_PAIRS == 36
    assert PAIRS == 45


def test_assembled_from_parts_the_same_ten_items_collide_zero_ways(
    ledger_repo, doc_root, tmp_path
):
    """The whole point of the stage, in one number, plus the document itself.

    The same ten items, the same nine rows, the same base. Each item writes its
    row into ``parts/<its own id>/DIVERGENCES.md`` instead of into the shared
    file, so no two of them write a common path and the collision class is
    gone rather than reconciled. Against the pre-fix code this fixture is the
    one above, which conflicts 36 ways.

    The second half is not decoration. Removing the collisions by having the
    items write nowhere would satisfy the first assertion; what has to also be
    true is that the document still exists and still says everything the nine
    items said, in checklist order and not in landing order.
    """
    root, base = ledger_repo
    ids = _fixture_ids()
    diffs = _diffs_writing_fragments(root, base, ids)

    collisions = _colliding_pairs(root, base, diffs, tmp_path / "after")
    assert collisions == 0

    # And the document the nine fragments make, assembled in ordinal order.
    conn, _ = _fresh_db(tmp_path / "state")
    try:
        for ordinal, iid in enumerate(ids):
            _insert_item(
                conn,
                iid,
                ordinal=ordinal,
                assembles=(LEDGER,) if ordinal < CONTRIBUTORS else (),
            )
        # Every fragment on disk at once: what the run root holds after the
        # last of the nine has landed.
        for n, iid in enumerate(ids[:CONTRIBUTORS]):
            _write_fragment(
                doc_root, iid, LEDGER, (LEDGER_HEAD if n == 0 else "") + _row(n + 1)
            )
        path = assembly.write_document(
            conn, doc_root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        )
    finally:
        conn.close()

    assert path is not None
    text = path.read_text(encoding="utf-8")
    assert parse_stamp(text) is not None, "the assembled document carries the §2 stamp"
    rows = [line for line in text.splitlines() if line.startswith("| D")]
    assert rows == [_row(n + 1).rstrip("\n") for n in range(CONTRIBUTORS)]
    assert "| id | divergence | resolution |" in text


def test_assembled_a_fragment_that_never_arrives_leaves_no_gap(doc_root, tmp_path):
    """An item that contributes nothing contributes nothing, not a hole.

    A blocked item's fragment is simply absent, and a present-but-blank one is
    treated the same way: the rendered document is the fragments that exist,
    in order, with nothing standing in for the ones that do not. The
    alternative (an empty section per missing contributor) turns every
    blocked item into a permanent mark in a deliverable.
    """
    root = doc_root
    ids = _fixture_ids(4)
    conn, _ = _fresh_db(tmp_path / "state")
    try:
        for ordinal, iid in enumerate(ids):
            _insert_item(conn, iid, ordinal=ordinal, assembles=(LEDGER,))
        # #0 lands, #1 never runs, #2 lands, #3 writes an empty fragment.
        _write_fragment(root, ids[0], LEDGER, LEDGER_HEAD + _row(1))
        _write_fragment(root, ids[2], LEDGER, _row(3))
        _write_fragment(root, ids[3], LEDGER, "   \n")
        path = assembly.write_document(
            conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        )
    finally:
        conn.close()

    assert path is not None
    rows = [line for line in path.read_text().splitlines() if line.startswith("| D")]
    assert rows == [_row(1).rstrip("\n"), _row(3).rstrip("\n")]


def test_assembled_rendering_twice_does_not_duplicate_a_row(doc_root, tmp_path):
    """A retry rewrites one fragment; it never appends a second entry.

    The property the appending writer did not have, and the reason SCHEMA.md
    gives for `finding` and `devlog` being tables: the document is regenerated
    whole from the fragments, so rendering it again is a no-op and rendering it
    after a retry rewrote a fragment carries the retry's text once.
    """
    root = doc_root
    ids = _fixture_ids(2)
    conn, _ = _fresh_db(tmp_path / "state")
    try:
        for ordinal, iid in enumerate(ids):
            _insert_item(conn, iid, ordinal=ordinal, assembles=(LEDGER,))
        _write_fragment(root, ids[0], LEDGER, LEDGER_HEAD + _row(1))
        _write_fragment(root, ids[1], LEDGER, _row(2))
        first = assembly.write_document(
            conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        ).read_text()
        second = assembly.write_document(
            conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        ).read_text()
        # And now the retry: item #1 rewrites its own fragment.
        _write_fragment(root, ids[1], LEDGER, "| D2 | corrected | corrected |\n")
        third = assembly.write_document(
            conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        ).read_text()
    finally:
        conn.close()

    assert first == second
    assert first.count("| D2 |") == 1
    assert third.count("| D2 |") == 1
    assert "corrected" in third


def test_assembled_no_fragment_at_all_writes_no_document(doc_root, tmp_path):
    """A run whose contributors all failed leaves no empty file behind.

    ``None`` is not the empty string. Writing a stamped, empty document would
    replace a previous run's copy with a statement that nothing was found,
    which is not the same claim as having found nothing.
    """
    root = doc_root
    conn, _ = _fresh_db(tmp_path / "state")
    try:
        _insert_item(conn, _fixture_ids(1)[0], ordinal=0, assembles=("NOTHING.md",))
        path = assembly.write_document(
            conn, root, RUN_ID, "NOTHING.md", generated_at="2026-08-03T00:00:00Z"
        )
    finally:
        conn.close()

    assert path is None
    assert not (root / "NOTHING.md").exists()


# --- the human's copy (D7) ---------------------------------------------------


def test_assembled_an_unstamped_document_is_refused_not_overwritten(
    doc_root, tmp_path
):
    """D7's question, asked of a document the harness has never written before.

    SCHEMA.md §2: *"No stamp means human-authored, which means read-only"*, and
    it fails safe. An assembled document that silently replaced an operator's
    own ledger would be a worse bug than the collisions it removes, so the
    render raises and the operator's bytes are still there afterwards.
    """
    root = doc_root
    ids = _fixture_ids(1)
    handwritten = "# My own ledger\n\nI wrote this by hand.\n"
    (root / LEDGER).write_text(handwritten, encoding="utf-8")
    conn, _ = _fresh_db(tmp_path / "state")
    try:
        _insert_item(conn, ids[0], ordinal=0, assembles=(LEDGER,))
        _write_fragment(root, ids[0], LEDGER, _row(1))
        with pytest.raises(RefusingHumanOverwrite) as excinfo:
            assembly.write_document(
                conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
            )
    finally:
        conn.close()

    assert LEDGER in str(excinfo.value)
    assert (root / LEDGER).read_text(encoding="utf-8") == handwritten
    # The record survives the refusal: the fragment is the item's own file.
    assert assembly.fragment_path(root, ids[0], LEDGER).exists()


def test_assembled_and_control_a_stamped_document_is_replaced(doc_root, tmp_path):
    """The control on the refusal above: the stamp is what is being read.

    Without this, the refusal would be satisfied by an assembler that never
    writes anything at all, and "we do not overwrite human documents" would be
    indistinguishable from "we do not write documents".
    """
    root = doc_root
    ids = _fixture_ids(1)
    conn, _ = _fresh_db(tmp_path / "state")
    try:
        _insert_item(conn, ids[0], ordinal=0, assembles=(LEDGER,))
        _write_fragment(root, ids[0], LEDGER, _row(1))
        first = assembly.write_document(
            conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        )
        assert first is not None
        _write_fragment(root, ids[0], LEDGER, _row(7))
        second = assembly.write_document(
            conn, root, RUN_ID, LEDGER, generated_at="2026-08-03T00:00:00Z"
        )
    finally:
        conn.close()

    assert second is not None
    text = second.read_text(encoding="utf-8")
    assert "| D7 |" in text and "| D1 |" not in text


# --- the checklist: PLAN's authoring surface (LATER.md's failure mode) -------


def _interpretation() -> InterpretResult:
    return InterpretResult(
        mode="closed",
        mode_reason="the end state can be written down in advance",
        decision="create",
        goal="ship the thing",
        spec_path=None,
        assumptions_path=None,
        acceptance=(AcceptanceEntry(criterion="it works", command="true"),),
        assumptions=(),
        gaps=(),
        usage=Usage(prompt_tokens=1, completion_tokens=1, cost_usd=None, model="faux-1"),
    )


def _plan_raw(statement, *, scope, assembles=None, kind="build"):
    raw = {
        "statement": statement,
        "kind": kind,
        "owner": "agent",
        "bears_on": "it serves the goal",
        "scope": list(scope),
        "verify": [{"command": "true", "negative_control": "false"}],
    }
    if assembles is not None:
        raw["assembles"] = list(assembles)
    return raw


def _plan(tmp_path, items):
    root = tmp_path / "root"
    root.mkdir(parents=True, exist_ok=True)
    conn = open_db(tmp_path / "state")
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, executor, started_at) VALUES (?, 'p', 'closed', 'g',"
                " 'create', 'faux', 'faux-1', 'loop', ?)",
                (RUN_ID, NOW),
            )
        backend = FauxBackend(
            script=[tool_call_response([("emit_checklist", {"items": items})])]
        )
        result = plan.plan(
            "prompt",
            _interpretation(),
            backend,
            conn,
            run_id=RUN_ID,
            root=root,
            generated_at="2026-08-03T00:00:00Z",
            created_at=NOW,
        )
        rows = conn.execute(
            "SELECT i.ordinal, a.document FROM item_assembly a JOIN item i"
            " ON i.id = a.item_id ORDER BY i.ordinal, a.document"
        ).fetchall()
        scopes = dict(
            conn.execute(
                "SELECT i.ordinal, group_concat(s.pattern) FROM item_scope s"
                " JOIN item i ON i.id = s.item_id GROUP BY i.ordinal"
            )
        )
        return result, rows, scopes, conn
    except Exception:
        conn.close()
        raise


def test_assembled_plan_can_author_it_and_it_reaches_the_item_rows(tmp_path):
    """T3's shape, applied to this declaration: PLAN can author it.

    LATER.md's eleven instances of unreachable machinery include exactly this
    failure for the `parallel` column (`2657651`): the column and the batching
    that honoured it landed twenty-five minutes apart, and no planner could set
    the field. So the test starts at an ``emit_checklist`` call and ends at the
    ``item_assembly`` rows and the rendered ``checklist.yaml``.

    It also asserts the fragment directory reached the item's scope. That is
    mechanical, added at parse time because the item id is derived from the run
    and the ordinal and PLAN has never seen it, and without it every
    contributor's own fragment would be reported as a footprint outside its
    declared scope on every landing.
    """
    result, rows, scopes, conn = _plan(
        tmp_path,
        [
            _plan_raw("first", scope=["a.py"], assembles=[LEDGER]),
            _plan_raw("second", scope=["b.py"], assembles=[LEDGER, "COVERAGE.md"]),
            _plan_raw("third", scope=["c.py"]),
        ],
    )
    try:
        assert rows == [(0, LEDGER), (1, "COVERAGE.md"), (1, LEDGER)]
        first_id = result.checklist.items[0].id
        assert assembly.fragment_scope_pattern(first_id) in scopes[0]
        assert scopes[2] == "c.py", "an item declaring nothing gains nothing"
        yaml = result.checklist_path.read_text(encoding="utf-8")
        assert f'assembles: ["{LEDGER}"]' in yaml
        assert f'assembles: ["{LEDGER}", "COVERAGE.md"]' in yaml
    finally:
        conn.close()


def test_assembled_and_control_freeze_refuses_the_document_in_an_items_scope(
    tmp_path,
):
    """The fixrun's checklist, refused before any work happens.

    §3.D on that checklist: *"Every one of the twelve declares
    ``DIVERGENCES.md``."* Under stage 4 the same checklist would declare the
    document assembled and go on telling every item it may write it, which is
    two incompatible instructions: the render would overwrite whatever the item
    wrote, without a word.

    This is the control on the freeze judgement, and it is a control in the
    sense §4 asks for: the same checklist without the scope entry freezes, so
    the refusal is discriminating rather than blanket.
    """
    with pytest.raises(plan.ChecklistRefused) as excinfo:
        _plan(
            tmp_path / "refused",
            [
                _plan_raw("first", scope=["a.py", LEDGER], assembles=[LEDGER]),
                _plan_raw("second", scope=["b.py", LEDGER], assembles=[LEDGER]),
            ],
        )
    message = str(excinfo.value)
    assert "assembled document" in message
    assert message.count(LEDGER) >= 2
    assert "parts/" in message, "the refusal names the fragment path to write instead"
    assert f"of {len(plan.FREEZE_JUDGEMENTS)} freeze checks failed" in message

    # The discriminating half: drop the scope entry and the same checklist
    # freezes.
    _, rows, _, conn = _plan(
        tmp_path / "accepted",
        [
            _plan_raw("first", scope=["a.py"], assembles=[LEDGER]),
            _plan_raw("second", scope=["b.py"], assembles=[LEDGER]),
        ],
    )
    conn.close()
    assert [document for _, document in rows] == [LEDGER, LEDGER]


def test_assembled_a_harness_rendering_cannot_also_be_assembled(tmp_path):
    """``DEVLOG.md`` is already a rendering of a table; two whole-file writers
    on one path is decided by whichever ran second."""
    for reserved in ("DEVLOG.md", "FINDINGS.md", "SPEC.md", "checklist.yaml"):
        with pytest.raises(plan.MalformedChecklistCall) as excinfo:
            _plan(
                tmp_path / reserved.replace("/", "_"),
                [_plan_raw("first", scope=["a.py"], assembles=[reserved])],
            )
        assert reserved in str(excinfo.value)


def test_assembled_a_document_outside_the_run_root_is_refused(tmp_path):
    """A declared document is a path the harness will write; it does not leave
    the run root, and it does not land inside the fragment directory."""
    for bad in ("/etc/passwd", "../escape.md", "parts/x/LEDGER.md"):
        with pytest.raises(plan.MalformedChecklistCall):
            _plan(
                tmp_path / bad.replace("/", "_").replace(".", "_"),
                [_plan_raw("first", scope=["a.py"], assembles=[bad])],
            )


# --- the run, from where a real caller starts --------------------------------


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo, reaped of every linked worktree before it is released."""
    root = tmp_path / "repo"
    _init(root)
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    _commit(root, "initial")
    try:
        yield root
    finally:
        for path in _registered_worktrees(root):
            _try_git(root, "worktree", "remove", "--force", path)
            shutil.rmtree(path, ignore_errors=True)
        _try_git(root, "worktree", "prune")


def _fresh_db(state: Path):
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " executor, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'loop', ?)",
            (RUN_ID, NOW),
        )
    return conn, events_path(state)


@pytest.fixture
def db(tmp_path):
    conn, path = _fresh_db(tmp_path / "state")
    yield conn, path
    conn.close()


def _insert_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int,
    verify: str = "true",
    scope: tuple[str, ...] = (),
    assembles: tuple[str, ...] = (),
    parallel: int = 1,
) -> None:
    """A frozen, ready build item, declared exactly as PLAN would declare it.

    The fragment directory is added to the scope here because
    `plan._with_fragment_scope` adds it there: a test that skipped it would be
    testing a row shape the planner cannot produce.
    """
    patterns = list(scope)
    if assembles and patterns:
        patterns.append(assembly.fragment_scope_pattern(iid))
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
        for pattern in patterns:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (iid, pattern),
            )
        for document in assembles:
            conn.execute(
                "INSERT INTO item_assembly (item_id, document) VALUES (?, ?)",
                (iid, document),
            )


def _write_fragment(root: Path, iid: str, document: str, text: str) -> Path:
    path = assembly.fragment_path(root, iid, document)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _freeze(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("UPDATE item SET frozen = 1")


def _audit_ok() -> list:
    return [tool_call_response([("emit_audit", {"findings": []})])] * 4


def _note(text: str) -> StepResult:
    return StepResult(
        text=text,
        usages=(Usage(prompt_tokens=1, completion_tokens=1, cost_usd=None, model="faux-1"),),
        tool_calls=0,
        requeries=0,
        transport_retries=0,
    )


class _Executor:
    """Runs a per-item EXECUTE body in whatever tree it is handed.

    A delegate owns its own tool loop and writes files the harness never sees
    until they are on disk (SPEC.md §16), so an executor that writes directly
    is the faithful stand-in for both paths.
    """

    def __init__(self, bodies: dict) -> None:
        self._bodies = bodies

    def run_step(self, item_id, worktree, payload):
        if payload.step == "EXECUTE":
            self._bodies[item_id](Path(worktree))
        return _note(f"{payload.step} done")


def _drive(conn, path, root, executor, *, max_parallel):
    return lifecycle.run_loop(
        conn,
        path,
        RUN_ID,
        FauxBackend(script=_audit_ok()),
        root,
        now=NOW,
        max_parallel=max_parallel,
        control_root=root,
        executor=executor,
    )


def _contribute(iid: str, ordinal: int):
    """An EXECUTE body that writes one item's own fragment and its own file."""

    def body(tree: Path) -> None:
        _write_fragment(
            tree, iid, LEDGER, (LEDGER_HEAD if ordinal == 0 else "") + _row(ordinal + 1)
        )
        (tree / f"work_{ordinal}.py").write_text(f"WORK = {ordinal}\n", encoding="utf-8")

    return body


def _run_ledger_batch(conn, path, repo, *, max_parallel, count=4):
    ids = _fixture_ids(count)
    bodies = {}
    for ordinal, iid in enumerate(ids):
        _insert_item(
            conn,
            iid,
            ordinal=ordinal,
            verify=f"test -f work_{ordinal}.py",
            scope=(f"work_{ordinal}.py",),
            assembles=(LEDGER,),
        )
        bodies[iid] = _contribute(iid, ordinal)
    _freeze(conn)
    state = _drive(conn, path, repo, _Executor(bodies), max_parallel=max_parallel)
    return ids, state


def test_assembled_a_parallel_batch_lands_one_document_through_run_loop(repo, db):
    """The test that starts where a real caller starts (LATER.md).

    Four build items, driven through `lifecycle.run_loop` with
    ``max_parallel=4``, each writing only its own fragment. What comes out is
    one document at the run root carrying four rows in *checklist* order, not
    in the order the workers finished.

    Deliberately no ``threading.Barrier`` inside EXECUTE. T1 in
    `tests/test_parallel_build.py` already proves the dispatcher really runs
    build items at once, and that proof is stage 2's; repeating it here would
    only add a second test that fails on a loaded machine, where
    `capacity.affordable_workers` narrows the batch and the barrier times out.
    What this test owns is that the document assembles correctly however the
    batch was scheduled, which is a claim a narrowed batch does not weaken.

    It also asserts §4's T4 and T6 for this stage's artefact:

    - **T4**, each commit contains exactly its own item's footprint: no item's
      commit carries a sibling's fragment. The assembled document itself is in
      every contributor's commit and is meant to be, exactly as ``DEVLOG.md``
      is: it is the harness's writing, not the item's, and it is rendered after
      the item's footprint has been captured for precisely that reason.
    - **T6**, nothing was lost: no ``scope.exceeded`` event, and the tree is
      clean at the batch boundary.
    """
    conn, path = db
    ids, state = _run_ledger_batch(conn, path, repo, max_parallel=4, count=4)

    assert state == "goal_verified"
    assert dict(conn.execute("SELECT id, state FROM item")) == {i: "done" for i in ids}

    text = (repo / LEDGER).read_text(encoding="utf-8")
    assert parse_stamp(text) is not None
    rows = [line for line in text.splitlines() if line.startswith("| D")]
    assert rows == [_row(n + 1).rstrip("\n") for n in range(4)]

    # T4: no item's commit carries a sibling's fragment.
    for iid in ids:
        sha = _git(repo, "log", "--format=%H", f"--grep=^{iid}", "-1").strip()
        assert sha, f"no commit for {iid}"
        files = set(_git(repo, "show", "--name-only", "--format=", sha).split())
        assert assembly.fragment_relpath(iid, LEDGER) in files
        assert LEDGER in files
        for other in ids:
            if other != iid:
                assert assembly.fragment_relpath(other, LEDGER) not in files

    # T6: nothing left the tree, and nothing was reported as having escaped.
    events = read_events(path)
    assert [e for e in events if e["type"] == "scope.exceeded"] == []
    assert _git(repo, "status", "--porcelain").strip() == ""
    assert _registered_worktrees(repo) == []


def _landing_conflicts(conn) -> list[str]:
    return [
        error
        for (error,) in conn.execute("SELECT error FROM attempt WHERE error IS NOT NULL")
        if "landing conflicted" in error
    ]


def test_assembled_and_control_a_shared_ledger_batch_conflicts_at_the_landing(
    repo, db
):
    """THE CONTROL, in the harness rather than in the probe.

    The two collision counts above are measured with
    `scripts/commutability.py`, which predicts whether a patch applies. This is
    the same instruction driven through `lifecycle.run_loop`: three concurrent
    build items, each told to append its own row to one shared
    ``DIVERGENCES.md``, exactly as the fixrun's checklist told twelve items to.
    The first lands; the ones behind it find the file has moved under them and
    their landings are refused, which is the collision measured above arriving
    as recorded item failures and lost model sessions.

    It is the control for the test below it, which is the same three items
    contributing fragments and recording no conflict at all. Without this one,
    that one would be satisfied by a batch that never had anything to collide
    over.
    """
    conn, path = db
    ids = _fixture_ids(3)
    bodies = {}
    for ordinal, iid in enumerate(ids):
        _insert_item(
            conn,
            iid,
            ordinal=ordinal,
            verify=f"test -f work_{ordinal}.py",
            scope=(f"work_{ordinal}.py", LEDGER),
        )

        def body(tree: Path, ordinal=ordinal) -> None:
            ledger = tree / LEDGER
            text = ledger.read_text(encoding="utf-8") if ledger.exists() else LEDGER_HEAD
            ledger.write_text(text + _row(ordinal + 1), encoding="utf-8")
            (tree / f"work_{ordinal}.py").write_text(f"W = {ordinal}\n", encoding="utf-8")

        bodies[iid] = body
    (repo / LEDGER).write_text(LEDGER_HEAD, encoding="utf-8")
    _commit(repo, "the ledger every item was told to append to")
    _freeze(conn)

    _drive(conn, path, repo, _Executor(bodies), max_parallel=3)

    conflicts = _landing_conflicts(conn)
    assert conflicts, "a shared ledger must actually conflict, or this proves nothing"
    assert all(LEDGER in error for error in conflicts)


def test_assembled_from_parts_the_same_batch_records_no_conflict(repo, db):
    """The same three items, contributing fragments: no conflicted landing.

    Byte for byte the same three rows, in the same document, from the same
    concurrent batch. Nothing collides, every item lands on its first attempt,
    and the document carries all three rows in checklist order.
    """
    conn, path = db
    ids, state = _run_ledger_batch(conn, path, repo, max_parallel=3, count=3)

    assert state == "goal_verified"
    assert _landing_conflicts(conn) == []
    assert len(conn.execute("SELECT id FROM attempt").fetchall()) == 3
    rows = [
        line
        for line in (repo / LEDGER).read_text(encoding="utf-8").splitlines()
        if line.startswith("| D")
    ]
    assert rows == [_row(n + 1).rstrip("\n") for n in range(3)]


def test_assembled_and_control_a_serial_run_produces_the_same_document(repo, db):
    """The control §4 asks for on "a serial run is unaffected".

    Same checklist, ``max_parallel=1``. The assembled document has to be
    byte-identical to the parallel run's, because ordinal order is read from
    the frozen checklist and not from who finished first. A document that
    differed between the two would mean the parallel path had been given its
    own semantics, which is what this design exists to avoid.
    """
    conn, path = db
    ids, state = _run_ledger_batch(conn, path, repo, max_parallel=1, count=4)

    assert state == "goal_verified"
    assert dict(conn.execute("SELECT id, state FROM item")) == {i: "done" for i in ids}
    rows = [
        line
        for line in (repo / LEDGER).read_text(encoding="utf-8").splitlines()
        if line.startswith("| D")
    ]
    assert rows == [_row(n + 1).rstrip("\n") for n in range(4)]


def test_assembled_and_control_a_checklist_declaring_nothing_writes_nothing(repo, db):
    """The other half of "a serial run is unaffected": a checklist that never
    heard of this feature must not gain a document from it.

    Same items, same fragments on disk, no ``item_assembly`` row. Nothing at
    the run root is assembled, and the fragment files are ordinary committed
    output, which is what they were before this existed.
    """
    conn, path = db
    ids = _fixture_ids(2)
    bodies = {}
    for ordinal, iid in enumerate(ids):
        _insert_item(
            conn,
            iid,
            ordinal=ordinal,
            verify=f"test -f work_{ordinal}.py",
            scope=(f"work_{ordinal}.py", assembly.fragment_scope_pattern(iid)),
        )
        bodies[iid] = _contribute(iid, ordinal)
    _freeze(conn)

    state = _drive(conn, path, repo, _Executor(bodies), max_parallel=1)

    assert state == "goal_verified"
    assert not (repo / LEDGER).exists()
    assert assembly.fragment_path(repo, ids[0], LEDGER).exists()


def test_assembled_a_retry_does_not_duplicate_the_items_row(repo, db):
    """One item, two attempts, one row.

    The first attempt's verify fails after a clean landing, so the run root is
    reset and the item is retried from the last commit; the second attempt
    rewrites the same fragment. The document must carry that item's row once.
    A ledger every item appended to would carry it twice, because the retry's
    append is a second append.
    """
    conn, path = db
    iid = _fixture_ids(1)[0]
    _insert_item(
        conn,
        iid,
        ordinal=0,
        verify="test -f second.py",
        scope=("first.py", "second.py"),
        assembles=(LEDGER,),
    )
    _freeze(conn)
    attempts = {"n": 0}

    def body(tree: Path) -> None:
        attempts["n"] += 1
        _write_fragment(tree, iid, LEDGER, LEDGER_HEAD + _row(attempts["n"]))
        (tree / "first.py").write_text("first\n", encoding="utf-8")
        if attempts["n"] > 1:
            (tree / "second.py").write_text("second\n", encoding="utf-8")

    state = _drive(conn, path, repo, _Executor({iid: body}), max_parallel=1)

    assert state == "goal_verified"
    assert attempts["n"] == 2, "the first attempt must actually have failed"
    text = (repo / LEDGER).read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| D")]
    assert rows == [_row(2).rstrip("\n")], "the retry's row, once"


def test_assembled_an_item_that_writes_the_document_itself_is_refused(repo, db):
    """The item that ignores the declaration, caught at the landing.

    Freeze catches the *checklist* that asks for this
    (`plan.validate_freeze_judgements`); this catches the item that does it
    anyway, which is the case the delegate path makes real, since `claude -p`
    owns its own tool loop and the harness sees a write only once it is on
    disk. Refused rather than allowed and then silently overwritten by the
    render on its way past, which is the failure this stage is about.

    The item's fragment is not lost as a record: it is refused before the
    commit, so the retry writes it again from a clean tree.
    """
    conn, path = db
    iid = _fixture_ids(1)[0]
    _insert_item(
        conn, iid, ordinal=0, verify="true", scope=("work.py",), assembles=(LEDGER,)
    )
    _freeze(conn)

    def body(tree: Path) -> None:
        (tree / "work.py").write_text("work\n", encoding="utf-8")
        (tree / LEDGER).write_text(LEDGER_HEAD + _row(1), encoding="utf-8")

    state = _drive(conn, path, repo, _Executor({iid: body}), max_parallel=1)

    assert state == "blocked"
    assert conn.execute("SELECT state FROM item WHERE id = ?", (iid,)).fetchone() == (
        "blocked",
    )
    errors = [
        error
        for (error,) in conn.execute(
            "SELECT error FROM attempt WHERE item_id = ? ORDER BY seq", (iid,)
        )
    ]
    assert errors and all("assembled document written directly" in e for e in errors)
    assert all(assembly.fragment_relpath(iid, LEDGER) in e for e in errors)


def test_assembled_and_control_the_same_item_lands_when_it_writes_its_fragment(
    repo, db
):
    """The control on the refusal above.

    Byte for byte the same row, written to the fragment path instead of the
    document. It lands, it commits, and the document is rendered from it. So
    the refusal above discriminates on *where* the item wrote, which is the
    only thing it is entitled to refuse on.
    """
    conn, path = db
    iid = _fixture_ids(1)[0]
    _insert_item(
        conn, iid, ordinal=0, verify="true", scope=("work.py",), assembles=(LEDGER,)
    )
    _freeze(conn)

    def body(tree: Path) -> None:
        (tree / "work.py").write_text("work\n", encoding="utf-8")
        _write_fragment(tree, iid, LEDGER, LEDGER_HEAD + _row(1))

    state = _drive(conn, path, repo, _Executor({iid: body}), max_parallel=1)

    assert state == "goal_verified"
    assert "| D1 |" in (repo / LEDGER).read_text(encoding="utf-8")


def test_assembled_the_declaration_is_frozen_with_the_rest_of_the_checklist(db):
    """`item_assembly` is a side table with `item_scope`'s freeze triggers.

    SCHEMA.md §1 on `item_scope`: *"carries the same freeze triggers as the
    checklist"*. A declaration an item could gain or lose mid-run would let a
    document change what it is assembled from after work had been done against
    the old answer.
    """
    conn, _ = db
    iid = _fixture_ids(1)[0]
    _insert_item(conn, iid, ordinal=0, assembles=(LEDGER,))
    _freeze(conn)

    for sql, args in (
        ("INSERT INTO item_assembly (item_id, document) VALUES (?, 'OTHER.md')", (iid,)),
        ("UPDATE item_assembly SET document = 'OTHER.md' WHERE item_id = ?", (iid,)),
        ("DELETE FROM item_assembly WHERE item_id = ?", (iid,)),
    ):
        with pytest.raises(sqlite3.IntegrityError, match="frozen"), conn:
            conn.execute(sql, args)
    assert assembly.documents_for(conn, iid) == (LEDGER,)


def test_assembled_the_agent_is_told_where_its_fragment_goes(db):
    """The reachability test LATER.md's section asks for, at the prompt.

    *"The cheap partial defence: for any feature with an operator or agent
    surface, one test that drives it through ``cli.main(argv)`` or asserts the
    instruction appears in ``assemble_payload(...).render()``."* This is the
    second of those, and this feature needs it more than most: the fragment
    path contains the item's own id, which is a hash of the run id and the
    ordinal, so an agent that is not shown it cannot derive it. Without this
    block the checklist declares the document, the item writes the shared file
    because that is what its statement asks for, and every landing is refused.
    """
    conn, _ = db
    iid = _fixture_ids(1)[0]
    _insert_item(conn, iid, ordinal=0, scope=("work.py",), assembles=(LEDGER,))
    pinned = _pinned(conn, RUN_ID, iid)

    for step in ("PREPARE", "EXECUTE"):
        rendered = assemble_payload(step, pinned).render()
        assert assembly.fragment_relpath(iid, LEDGER) in rendered
        assert "do not create or edit the document itself" in rendered
    # COMMIT has no tools and the writing is done: not re-billed there.
    assert LEDGER not in assemble_payload("COMMIT", pinned).render()


def test_assembled_and_control_an_item_declaring_nothing_is_told_nothing(db):
    """The control on the block above: it is the declaration being read.

    An instruction that appears in every prompt is not evidence that the
    declaration reached anything, and §4 of PARALLEL-BUILD.md is explicit that
    every claim here needs the control that makes it falsifiable.
    """
    conn, _ = db
    iid = _fixture_ids(1)[0]
    _insert_item(conn, iid, ordinal=0, scope=("work.py",))
    rendered = assemble_payload("EXECUTE", _pinned(conn, RUN_ID, iid)).render()

    assert "Documents assembled from parts" not in rendered
    assert "parts/" not in rendered


def test_assembled_reserved_documents_are_the_ones_the_harness_renders(db):
    """The reserved set is derived, not a second hand-maintained list.

    `isolation.HARNESS_DOCUMENTS` is the run's four operator artifacts; a fifth
    appearing there must become reserved here without anyone remembering to
    add it.
    """
    assert isolation.HARNESS_DOCUMENTS <= assembly.RESERVED_DOCUMENTS
    assert {"SPEC.md", "checklist.yaml"} <= assembly.RESERVED_DOCUMENTS
