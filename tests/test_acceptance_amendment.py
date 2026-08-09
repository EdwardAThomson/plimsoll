"""An acceptance criterion that is wrong can be corrected, and only on evidence.

Run `r_43aca2c63ab3` at `~/experiments/rpg-core` built all eight of its items,
ran 114 tests of its own green, enforced both invariants its operator named,
and was recorded `goal_unverified`. Fifteen of its sixteen acceptance criteria
passed. The sixteenth walked the `ast` of `rpg_core/persistence.py` collecting
`ImportFrom` nodes only, found none (the file uses four plain
`import rpg_core.quests as quests` statements) and concluded that persistence
imported none of the four systems it imports at lines 35 onward. Its own
output printed the modules and then declared them missing:

    cross-system imports: none
    persistence does not import all four systems: ['dialogue', 'economy', 'factions', 'quests']

The code was right and the check was wrong, and there was nothing anywhere
that could say so. `docs/LATER.md`'s "A frozen verify that is wrong has no
correction path" is the same problem one level down; this is that section's
resolution applied to the thing that decides the run's own verdict.

The strings below are that run's, out of its own `interpret.completed` event:
the criterion verbatim, and the command verbatim except for the interpreter
path, which is substituted for `sys.executable` so the test runs anywhere. The
predicate, the part that was wrong, is byte-identical.

`-k "acceptance and amend and control"` reaches the controls. Each one names
all three words in its own function name, so the selector does not depend on
the module or class it happens to sit in. They are the tests that matter here:
a door that opens on an unevidenced or unjustified request is worse than no
door, because it lets an inconvenient criterion be made to go away and leaves
a record saying it was corrected.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

from plimsoll import amend, lifecycle
from plimsoll import interpret as interpret_mod
from plimsoll.cli import main
from plimsoll.db import EVENT_TYPES, SCHEMA_VERSION, open_db
from plimsoll.events import append_event, events_path
from plimsoll.progress import render_progress

RUN_ID = "r_43aca2c63ab3"
NOW = 1_785_854_686

# --- run r_43aca2c63ab3's own strings ----------------------------------------

CRITERION = (
    "No two systems write to the same module file: each system's state classes"
    " are defined in its own module, and no module other than persistence"
    " imports more than the dataclasses it needs from a sibling system (checked"
    " as: quests/dialogue/factions/economy do not import each other's private"
    " state mutators; persistence is the only module importing all four)."
)

# The defect, unmodified. The first loop handles `ast.Import` and
# `ast.ImportFrom`; the second, the one that judges persistence, handles
# `ImportFrom` alone, so four `import rpg_core.quests as quests` statements
# register as nothing at all.
BROKEN = (
    f'{sys.executable} -c "import ast,sys,pathlib;'
    " sysmods={'quests','dialogue','factions','economy'}; report=[]\n"
    "for m in sysmods:\n"
    "  t=ast.parse(pathlib.Path('rpg_core',m+'.py').read_text())\n"
    "  imps=set()\n"
    "  for n in ast.walk(t):\n"
    "    if isinstance(n,ast.ImportFrom) and n.module: imps|={n.module.split('.')[-1]}\n"
    "    if isinstance(n,ast.Import):\n"
    "      for a in n.names: imps|={a.name.split('.')[-1]}\n"
    "  cross=imps&sysmods-{m}\n"
    "  if cross: report.append(f'{m} imports {sorted(cross)}')\n"
    "print('cross-system imports:', report or 'none')\n"
    "t=ast.parse(pathlib.Path('rpg_core/persistence.py').read_text())\n"
    "imps=set()\n"
    "for n in ast.walk(t):\n"
    "  if isinstance(n,ast.ImportFrom) and n.module: imps|={n.module.split('.')[-1]}\n"
    "sys.exit(0 if sysmods<=imps else 'persistence does not import all four"
    ' systems: \'+str(sorted(sysmods-imps)))"'
)

# The correction, and it is one line: the second loop learns the `ast.Import`
# branch the first loop already had. Nothing about what the criterion asks for
# changes, which is why the criterion's text is carried forward untouched.
CORRECTED = BROKEN.replace(
    "for n in ast.walk(t):\n"
    "  if isinstance(n,ast.ImportFrom) and n.module: imps|={n.module.split('.')[-1]}\n"
    "sys.exit(",
    "for n in ast.walk(t):\n"
    "  if isinstance(n,ast.ImportFrom) and n.module: imps|={n.module.split('.')[-1]}\n"
    "  if isinstance(n,ast.Import):\n"
    "    for a in n.names: imps|={a.name.split('.')[-1]}\n"
    "sys.exit(",
)

# One of the fifteen that passed, so the reconstruction has a majority to be a
# minority of. r_43aca2c63ab3's first criterion, same shape, same interpreter.
PASSING = (
    f'{sys.executable} -c "import os,sys;'
    " need=['rpg_core/__init__.py','rpg_core/quests.py','rpg_core/dialogue.py',"
    "'rpg_core/factions.py','rpg_core/economy.py','rpg_core/persistence.py'];"
    " missing=[p for p in need if not os.path.isfile(p)];"
    " sys.exit('missing: '+', '.join(missing) if missing else 0)\""
)
PASSING_CRITERION = (
    "A Python package skeleton exists at rpg_core/ with an __init__.py and one"
    " module per system (quests, dialogue, factions, economy, persistence)."
)

# The correction really is a correction and not a rewrite: it must still fail
# against a tree where persistence genuinely does not import all four.
NEGATIVE_CONTROL = (
    f'{sys.executable} -c "import ast,sys,pathlib;'
    " sysmods={'quests','dialogue','factions','economy'};"
    " t=ast.parse('import json'); imps=set();"
    " sys.exit(0 if sysmods<=imps else 'control: none imported')\""
)


def _write_tree(root: Path) -> None:
    """The shape of `rpg_core` that the broken criterion misjudges.

    Minimal, and faithful in the one respect that matters: persistence reaches
    its four siblings with plain `import rpg_core.x as x`, which is what the
    real file does and what `ImportFrom`-only walking cannot see.
    """
    pkg = root / "rpg_core"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for module in ("quests", "dialogue", "factions", "economy"):
        (pkg / f"{module}.py").write_text(
            "from dataclasses import dataclass\n\n\n"
            "@dataclass\nclass State:\n    value: int = 0\n",
            encoding="utf-8",
        )
    (pkg / "persistence.py").write_text(
        "import rpg_core.dialogue as dialogue\n"
        "import rpg_core.economy as economy\n"
        "import rpg_core.factions as factions\n"
        "import rpg_core.quests as quests\n\n"
        "MODULES = (dialogue, economy, factions, quests)\n",
        encoding="utf-8",
    )


def _record_criteria(conn: sqlite3.Connection, root: Path) -> None:
    """What INTERPRET wrote, without a model turn."""
    acceptance = [
        {"criterion": PASSING_CRITERION, "command": PASSING},
        {"criterion": CRITERION, "command": BROKEN},
    ]
    append_event(
        conn,
        events_path(root),
        RUN_ID,
        "interpret.completed",
        data={
            "mode": "closed",
            "disposition": "create",
            "acceptance_count": len(acceptance),
            "acceptance": acceptance,
            "gaps": 0,
            "shell": "/bin/sh",
        },
    )


@pytest.fixture
def unverified_run(tmp_path):
    """r_43aca2c63ab3 in miniature: the work is right, one criterion is not.

    The ending is real (`run_acceptance` executes both commands in the verify
    envelope and `lifecycle.end_run` writes the verdict `goal_verdict` returns
    ), so what this fixture yields is a run that genuinely earned
    `goal_unverified` from a criterion that is genuinely wrong.
    """
    root = tmp_path / "rpg-core"
    root.mkdir()
    _write_tree(root)
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, executor, started_at, verify_shell) VALUES (?, 'build an rpg"
            " core', 'closed', 'five systems, stdlib only', 'create', 'claude-cli',"
            " 'opus', 'full', 'delegate', ?, '/bin/sh')",
            (RUN_ID, NOW),
        )
    _record_criteria(conn, root)
    verdict = interpret_mod.run_acceptance(
        conn, events_path(root), RUN_ID, root, now=NOW
    )
    lifecycle.end_run(
        conn,
        events_path(root),
        RUN_ID,
        end_reason=lifecycle.goal_verdict("closed", verdict),
        now=NOW,
        detail={"acceptance": verdict.summary()},
    )
    conn.commit()
    yield conn, root, verdict
    conn.close()


def _criterion_ids(root: Path) -> tuple[str, str]:
    conn = open_db(root)
    try:
        entries = interpret_mod.recorded_acceptance(conn, RUN_ID)
    finally:
        conn.close()
    return entries[0].criterion_id, entries[1].criterion_id


def _finding(root: Path, *, names: str, status: str = "--established") -> int:
    argv = [
        "finding",
        str(root),
        status,
        "--claim",
        f"acceptance criterion {names} has an inverted predicate: it walks"
        " ImportFrom nodes only and rpg_core/persistence.py uses plain"
        " `import rpg_core.quests as quests`",
        "--evidence",
        "the criterion's own output prints `cross-system imports: none` and"
        " then `persistence does not import all four systems: ['dialogue',"
        " 'economy', 'factions', 'quests']`; the four imports are in the file",
        "--obtained-by",
        "read rpg_core/persistence.py and re-ran the criterion's ast walk with"
        " the ast.Import branch the first loop already had",
    ]
    if status == "--ruled-out":
        argv += ["--obstruction", "the ast module cannot see these imports"]
    return main(argv)


def _finding_id(root: Path) -> str:
    conn = open_db(root)
    try:
        return conn.execute(
            "SELECT id FROM finding ORDER BY rowid DESC LIMIT 1"
        ).fetchone()[0]
    finally:
        conn.close()


def _amend(
    root: Path,
    criterion: str,
    fid: str,
    *,
    command: str = CORRECTED,
    control: str = NEGATIVE_CONTROL,
) -> int:
    return main(
        [
            "amend-acceptance",
            str(root),
            "--criterion",
            criterion,
            "--command",
            command,
            "--justified-by",
            fid,
            "--negative-control",
            control,
        ]
    )


def _events(root: Path, type_: str) -> list[dict]:
    conn = open_db(root)
    try:
        return [
            json.loads(row[0])
            for row in conn.execute(
                "SELECT data FROM event WHERE run_id = ? AND type = ? ORDER BY seq",
                (RUN_ID, type_),
            )
        ]
    finally:
        conn.close()


# --- the case ----------------------------------------------------------------


class TestTheRunThatWasRightAndWasCalledUnverified:
    def test_the_reconstruction_ends_unverified_on_a_criterion_that_is_wrong(
        self, unverified_run
    ):
        """The starting position, asserted rather than assumed.

        Two things have to be true at once for this to be the real case and
        not a run that simply failed: the run ends `goal_unverified`, and the
        criterion that did it is itself false about the tree. The second is
        what the corrected command establishes, and it is checked here so
        every test below rests on a demonstrated premise.
        """
        conn, root, verdict = unverified_run

        assert conn.execute(
            "SELECT end_reason FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()[0] == "goal_unverified"
        summary = verdict.summary()
        assert (summary["passed"], summary["criteria"]) == (1, 2)
        (failed,) = summary["failed"]
        assert failed["criterion"] == CRITERION
        assert failed["exit_code"] == 1

        (ran,) = [
            e for e in _events(root, "acceptance.ran") if e["command"] == BROKEN
        ]
        assert "cross-system imports: none" in ran["output_tail"]
        assert (
            "persistence does not import all four systems"
            in ran["output_tail"]
        ), "the criterion prints what it found and then denies finding it"

    def test_the_failing_criterion_is_named_by_an_id_the_correction_can_take(
        self, unverified_run
    ):
        """Identity is the whole precondition. Criteria were an anonymous list
        on one event, so there was nothing a correction could be *about*."""
        _, root, verdict = unverified_run
        _, broken_id = _criterion_ids(root)

        assert broken_id.startswith("a_")
        (failed,) = verdict.summary()["failed"]
        assert failed["criterion_id"] == broken_id


class TestCorrectingAcceptanceOnARunThatHasEnded:
    def test_the_corrected_criterion_is_what_a_later_read_executes(
        self, unverified_run
    ):
        """The fold. Every reader of the criteria gets the corrected one, and
        the event INTERPRET wrote is not touched: it still says what INTERPRET
        said, which stays true."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        assert _finding(root, names=broken_id) == 0
        assert _amend(root, broken_id, _finding_id(root)) == 0

        conn = open_db(root)
        try:
            live = interpret_mod.recorded_acceptance(conn, RUN_ID)
            original = json.loads(
                conn.execute(
                    "SELECT data FROM event WHERE run_id = ? AND"
                    " type = 'interpret.completed'",
                    (RUN_ID,),
                ).fetchone()[0]
            )
        finally:
            conn.close()

        assert [e.command for e in live] == [PASSING, CORRECTED]
        assert live[1].criterion == CRITERION, "the text is carried forward"
        assert live[1].criterion_id != broken_id, "a heir gets its own id"
        assert original["acceptance"][1]["command"] == BROKEN

    def test_the_recheck_says_the_goal_would_verify_now(self, unverified_run):
        """The run ends differently, in the only sense a finished run can. The
        corrected criteria pass; the answer is recorded as its own statement."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)
        assert _amend(root, broken_id, _finding_id(root)) == 0

        (rechecked,) = _events(root, "acceptance.rechecked")
        assert (rechecked["passed"], rechecked["criteria"]) == (2, 2)
        assert rechecked["would_be"] == "goal_verified"
        assert rechecked["amendments"] == 1
        assert rechecked["failed"] == []

    def test_the_recheck_does_not_rewrite_the_verdict_the_run_claimed(
        self, unverified_run
    ):
        """The condition on opening the door at all, and `amend.unpark`'s rule
        one level up: the amendment is legal after the end, the transition it
        would cause is not. A run that silently became `goal_verified` later
        would be a worse record than one that stayed wrong."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)
        assert _amend(root, broken_id, _finding_id(root)) == 0

        conn = open_db(root)
        try:
            assert conn.execute(
                "SELECT end_reason FROM run WHERE id = ?", (RUN_ID,)
            ).fetchone()[0] == "goal_unverified"
            (ended,) = [
                json.loads(row[0])
                for row in conn.execute(
                    "SELECT data FROM event WHERE run_id = ? AND type = 'run.ended'",
                    (RUN_ID,),
                )
            ]
            types = [
                row[0]
                for row in conn.execute(
                    "SELECT type FROM event WHERE run_id = ? ORDER BY seq", (RUN_ID,)
                )
            ]
        finally:
            conn.close()

        assert ended["acceptance"]["verified"] is False, "the ending is untouched"
        assert types.index("run.ended") < types.index("acceptance.amended")
        assert types.index("run.ended") < types.index("acceptance.rechecked")

    def test_the_correction_is_marked_as_later_than_the_run(self, unverified_run):
        """A reader has to tell a correction *of* a run from one made *by* it
        without reconstructing it from clocks: `verify.amended`'s rule."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)
        _amend(root, broken_id, _finding_id(root))

        (amended,) = _events(root, "acceptance.amended")
        assert amended["after_run_ended"] is True
        assert amended["supersedes"] == broken_id
        assert amended["superseded_command"] == BROKEN
        assert amended["justified_by"] == _finding_id(root)
        # The control was executed, and the record says what both commands
        # returned. Without these nothing distinguishes an evidenced door from
        # a paragraph promising one.
        assert amended["negative_control_exit"] != 0
        assert amended["replacement_exit"] == 0

    def test_both_the_original_verdict_and_the_recheck_are_rendered_together(
        self, unverified_run
    ):
        """Never one without the other. The recheck alone would read as the
        run's own claim; the row alone is what came apart from the truth."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)
        _amend(root, broken_id, _finding_id(root))

        conn = open_db(root)
        try:
            out = render_progress(conn, now=NOW + 600)
        finally:
            conn.close()

        assert "acceptance criteria amended: 1" in out
        assert "rechecked on the corrected criteria: 2 of 2 passed" in out
        assert "would be goal_verified" in out
        assert "the run row still says goal_unverified" in out

    def test_a_second_correction_must_name_the_heir(self, unverified_run):
        """Chains resolve forwards, as `amend_verify`'s do. Two heirs to one
        criterion is an ambiguity, not a correction."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)
        _amend(root, broken_id, _finding_id(root))

        conn = open_db(root)
        try:
            with pytest.raises(amend.AlreadyAmended):
                amend.amend_acceptance(
                    conn,
                    events_path(root),
                    RUN_ID,
                    root=root,
                    criterion_id=broken_id,
                    command="true",
                    justified_by=_finding_id(root),
                    negative_control="false",
                    now=NOW,
                )
        finally:
            conn.close()


# --- the controls ------------------------------------------------------------
#
# The door must not be usable to make an inconvenient criterion go away. Each
# of these asserts a refusal AND that the criteria are unchanged afterwards,
# because a gate that raises and writes anyway has refused nothing.


def _criteria_unchanged(root: Path, broken_id: str) -> None:
    conn = open_db(root)
    try:
        live = interpret_mod.recorded_acceptance(conn, RUN_ID)
        (amendments,) = conn.execute(
            "SELECT COUNT(*) FROM event WHERE run_id = ? AND"
            " type = 'acceptance.amended'",
            (RUN_ID,),
        ).fetchone()
    finally:
        conn.close()
    assert amendments == 0
    assert [e.criterion_id for e in live][1] == broken_id
    assert live[1].command == BROKEN


class TestTheAcceptanceAmendmentControls:
    def test_control_an_acceptance_amendment_with_no_finding_is_refused(
        self, unverified_run
    ):
        """Evidence is the price, exactly as it is for a verify. Naming a
        finding that does not exist is the cheapest possible attempt at the
        door and it is the one an agent reaches for first."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)

        assert _amend(root, broken_id, "f_000000000000") == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_whose_finding_names_something_else_is_refused(
        self, unverified_run
    ):
        """A real, established finding of this run that is about anything else.
        Without this the gate would be "record any finding", and evidence that
        need not be about the thing it unlocks is not evidence."""
        _, root, _ = unverified_run
        passing_id, broken_id = _criterion_ids(root)
        # Established, this run's, and it names the *other* criterion.
        _finding(root, names=passing_id)

        assert _amend(root, broken_id, _finding_id(root)) == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_on_a_ruled_out_finding_is_refused(
        self, unverified_run
    ):
        """A dead end is not a proof. Amending on one would let "I could not
        make this work" stand in for "this cannot work"."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id, status="--ruled-out")

        assert _amend(root, broken_id, _finding_id(root)) == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_of_a_passing_criterion_is_refused(
        self, unverified_run
    ):
        """The control that matters most, and the one with no counterpart on
        the verify door.

        A verify arrives at that door having parked an item, which is a state
        the queue can be asked about. A criterion parks nothing, so without
        this the acceptance door would be strictly cheaper than the verify
        door, and what it would be cheaper about is a criterion nobody has any
        evidence against. That is the door being used to delete a check that
        is merely inconvenient: the one use it must never have.

        The finding here is established, belongs to this run, and names the
        criterion by id. Everything `amend_verify` asks for is present. The
        request is refused anyway, because the criterion passed.
        """
        _, root, _ = unverified_run
        passing_id, broken_id = _criterion_ids(root)
        _finding(root, names=passing_id)

        assert _amend(root, passing_id, _finding_id(root), command="true") == 1
        _criteria_unchanged(root, broken_id)
        conn = open_db(root)
        try:
            assert interpret_mod.recorded_acceptance(conn, RUN_ID)[0].command == PASSING
        finally:
            conn.close()

    def test_control_an_acceptance_amendment_of_a_criterion_that_never_ran_is_refused(
        self, tmp_path
    ):
        """The other half of the same rule. A criterion is corrected on the
        strength of what it did, and one whose run never reached its ending
        has not done anything, so there is nothing yet that could be wrong
        about it, however well evidenced the claim."""
        root = tmp_path / "rpg-core"
        root.mkdir()
        _write_tree(root)
        conn = open_db(root)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at, verify_shell) VALUES (?, 'p', 'closed', 'g',"
                " 'create', 'faux', 'faux-1', ?, '/bin/sh')",
                (RUN_ID, NOW),
            )
        _record_criteria(conn, root)
        conn.commit()
        conn.close()
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)

        assert _amend(root, broken_id, _finding_id(root)) == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_uncontrolled_acceptance_amendment_is_refused(
        self, unverified_run
    ):
        """SPEC.md §3 rule 3 at the level of the run's own goal. A criterion
        that has never failed is not evidence either, and a replacement
        installed with no control would be the one check in the run exempt
        from the rule every item's verify obeys."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)
        fid = _finding_id(root)

        assert _amend(root, broken_id, fid, control="   ") == 1
        # And a control that is a copy of the replacement is the same command
        # twice: it distinguishes nothing.
        assert _amend(root, broken_id, fid, control=CORRECTED) == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_whose_control_passes_is_refused(
        self, unverified_run
    ):
        """The control is executed, not asserted. `--negative-control true`
        satisfies every structural check and proves nothing, which is what the
        verify door found out on 2026-08-02 after shipping the flag unrun."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)

        assert _amend(root, broken_id, _finding_id(root), control="true") == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_whose_control_cannot_run_is_refused(
        self, unverified_run
    ):
        """126 and 127 mean nothing ran. A control that "fails" because it is
        a typo defeats the rule with a spelling mistake."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)

        assert (
            _amend(root, broken_id, _finding_id(root), control="no-such-command-xyzzy")
            == 1
        )
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_that_changes_nothing_is_refused(
        self, unverified_run
    ):
        """An amendment that restates the criterion's own command spends the
        door for no reason and leaves a record claiming a correction."""
        _, root, _ = unverified_run
        _, broken_id = _criterion_ids(root)
        _finding(root, names=broken_id)

        assert _amend(root, broken_id, _finding_id(root), command=BROKEN) == 1
        _criteria_unchanged(root, broken_id)

    def test_control_an_acceptance_amendment_cannot_restate_the_criterion(self):
        """The line between correcting a check and lowering the goal.

        There is no parameter for it anywhere: not on the CLI, not on the
        library call. An agent able to restate what it is being judged on can
        pass any run, and the freeze exists so it cannot.
        """
        import inspect

        assert "criterion" not in [
            name
            for name in inspect.signature(amend.amend_acceptance).parameters
            if name != "criterion_id"
        ]
        argv = main.__globals__["build_parser"]().parse_args(
            [
                "amend-acceptance",
                ".",
                "--criterion",
                "a_1",
                "--command",
                "true",
                "--justified-by",
                "f_1",
                "--negative-control",
                "false",
            ]
        )
        assert not hasattr(argv, "criterion_text")


# --- the freeze baseline -----------------------------------------------------


class TestTheFreezeBaseline:
    """The criteria executed once before any item works.

    Cheap prevention, and narrow: it catches a criterion that was already true
    before the run started, which is the acceptance-criteria analogue of a
    negative control. It does **not** catch the defect above: that criterion
    fails at freeze, correctly, and fails at the end, incorrectly, and no
    reading of fail-then-fail separates a wrong check from an unmet goal.
    """

    def test_plimsoll_run_really_executes_the_baseline_before_item_one(
        self, tmp_path, monkeypatch, capsys
    ):
        """The call site, not the mechanism.

        A baseline that is correct, covered and reached by nothing is this
        codebase's characteristic defect, and `docs/LATER.md` names it as
        such. So this starts at argv and asserts on the stream: one
        `acceptance.baseline` per criterion, all of them before the first
        `attempt.started`, which is what "before any item has done work"
        means in a record rather than in a comment.
        """
        from plimsoll import cli
        from plimsoll.events import read_events
        from plimsoll.faux_backend import (
            FauxBackend,
            text_response,
            tool_call_response,
        )

        met = {"criterion": "the artifact exists", "command": "test -f out1.txt"}
        script = [
            tool_call_response(
                [
                    (
                        "emit_spec",
                        {
                            "goal": "One text artifact exists: out1.txt.",
                            "mode": "closed",
                            "mode_reason": "the end state is one enumerable file",
                            "acceptance": [met],
                            "scope": ["one text file at the project root"],
                            "out_of_scope": ["anything beyond that file"],
                            "environment": [
                                {"fact": "posix shell", "probe": "sh -c 'exit 0'"}
                            ],
                            "assumptions": [],
                        },
                    )
                ]
            ),
            tool_call_response(
                [
                    (
                        "emit_checklist",
                        {
                            "items": [
                                {
                                    "statement": "write out1.txt",
                                    "kind": "build",
                                    "owner": "agent",
                                    "bears_on": "the whole goal",
                                    "deps": [],
                                    "verify": [
                                        {
                                            "command": "test -f out1.txt",
                                            "negative_control": "test ! -f out1.txt",
                                        }
                                    ],
                                }
                            ]
                        },
                    )
                ]
            ),
            text_response("plan: write out1.txt"),
            tool_call_response(
                [("write_file", {"path": "out1.txt", "content": "built 1\n"})]
            ),
            text_response("wrote out1.txt"),
            text_response("summary: out1.txt added"),
            tool_call_response([("emit_audit", {"findings": []})]),
        ]
        monkeypatch.setattr(
            "plimsoll.live_backend.LiveBackend",
            lambda **kw: FauxBackend(script=script),
        )
        root = tmp_path / "project"
        root.mkdir()
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                "Build one text artifact, out1.txt, stating it was built.",
                "--executor",
                "loop",
                "--run-id",
                "r_base00000001",
            ]
        )
        types = [e["type"] for e in read_events(events_path(root))]

        assert code == 0, "the baseline must not change what a healthy run earns"
        assert types.count("acceptance.baseline") == 1
        assert types.index("acceptance.baseline") < types.index("attempt.started")
        # Before anything was built, so the criterion fails at freeze and the
        # run is told nothing was already true.
        assert "0 of 1 criteria already pass" in capsys.readouterr().out

    def test_a_criterion_already_true_before_any_work_is_recorded_as_such(
        self, tmp_path
    ):
        root = tmp_path / "rpg-core"
        root.mkdir()
        _write_tree(root)  # the tree exists already, so PASSING passes at freeze
        conn = open_db(root)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at, verify_shell) VALUES (?, 'p', 'closed', 'g',"
                " 'create', 'faux', 'faux-1', ?, '/bin/sh')",
                (RUN_ID, NOW),
            )
        _record_criteria(conn, root)
        baseline = interpret_mod.freeze_baseline(
            conn, events_path(root), RUN_ID, root, now=NOW
        )
        passing_id, broken_id = _criterion_ids(root)
        verdict = interpret_mod.run_acceptance(
            conn, events_path(root), RUN_ID, root, now=NOW
        )
        conn.close()

        assert [r.passed for r in baseline.results] == [True, False]
        assert verdict.passed_at_freeze == (passing_id,)
        assert verdict.summary()["passed_at_freeze"] == [passing_id]

    def test_control_the_baseline_is_a_separate_event_from_the_ending(
        self, unverified_run
    ):
        """`acceptance.ran` means the execution that decides the verdict, and
        its readers count it as that. A freeze pass borrowing the type would
        double every run's criteria count."""
        _, root, _ = unverified_run

        assert len(_events(root, "acceptance.ran")) == 2
        assert _events(root, "acceptance.baseline") == []
        assert all(e["phase"] == "ending" for e in _events(root, "acceptance.ran"))

    def test_control_passing_at_freeze_is_never_a_refusal(self, unverified_run):
        """On an adopt or extend run the criteria describe an end state some of
        which already holds, and refusing there would stop exactly the runs the
        harness is best at. `freeze_baseline` returns a verdict and raises
        nothing, whatever it finds."""
        _, root, _ = unverified_run
        conn = open_db(root)
        try:
            baseline = interpret_mod.freeze_baseline(
                conn, events_path(root), RUN_ID, root, now=NOW
            )
        finally:
            conn.close()

        assert baseline.results[0].passed
        assert conn is not None  # nothing raised; the run may proceed


# --- the schema ---------------------------------------------------------------


def test_the_registry_carries_the_acceptance_correction_types():
    assert "acceptance.amended" in EVENT_TYPES
    assert "acceptance.rechecked" in EVENT_TYPES
    assert "acceptance.baseline" in EVENT_TYPES
    assert SCHEMA_VERSION >= 24


def test_control_a_run_with_no_amendments_renders_exactly_as_before(
    unverified_run,
):
    """The common case by a wide margin. A run nobody corrected must gain no
    line at all: a section that is empty on every healthy run is a section
    readers learn to skip past, taking the real one with it."""
    conn, root, _ = unverified_run

    out = render_progress(conn, now=NOW + 600)

    assert "acceptance criteria amended" not in out
    assert "rechecked on the corrected criteria" not in out
