"""Acceptance criteria that assert nothing, and the two things that catch them.

Three runs are the evidence. `r_96187080b710` froze 13 criteria of which 1
already passed before any item ran, `r_4ee74497d0f8` 18 of which 2 did, and
`r_82a8ccd47e77` 22 of which 6 did. All three were `create` runs against empty
directories, so every one of those passes was a criterion holding of nothing.

The criteria reconstructed below are that run's own, verbatim where the command
does not need a Python interpreter to be present:

- `! grep -rnE '(time\\.(sleep|time|monotonic))' tests/` for "no test depends on
  wall-clock time". `grep -r` over a directory that does not exist exits 2, and
  `!` turns 2 into 0.
- `test -z "$(find . -type f -iregex ...)"` for "no binary assets anywhere".
  Nothing is found, so the string is empty, so `test -z` succeeds.
- `... ; echo "exit=$?"` for "the start command boots the game". The exit status
  the harness reads is `echo`'s, so the criterion could not fail on any tree.

The first two need an empty tree to be vacuous and are caught by the probe. The
third is vacuous on every tree and is caught by reading the command. The
difference is the whole design: one mechanism can only run where passing early
is suspicious, and the other runs everywhere.
"""

from __future__ import annotations

import json

import pytest

from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import (
    VacuousAcceptance,
    interpret,
    unfalsifiable_reason,
)
from plimsoll.survey import SurveyEntry

RUN_ID = "r_ba7c1d0e4f92"
GENERATED_AT = "2026-08-05T11:02:00Z"
NOW = 1_754_395_200

# `r_82a8ccd47e77` criterion 15, verbatim but for the trimmed alternation.
NO_WALL_CLOCK = "! grep -rnE '(time\\.(sleep|time|monotonic))' tests/"
# `r_82a8ccd47e77` criterion 16, its second half.
NO_BINARY_ASSETS = (
    "test -z \"$(find . -path ./.venv -prune -o -type f"
    " -iregex '.*\\.\\(png\\|wav\\|ttf\\)' -print)\""
)
# `r_82a8ccd47e77` criterion 2: the exit status is `echo`'s, on any tree.
BOOTS_THE_GAME = "timeout 60 ./.venv/bin/python -m rpg; echo \"exit=$?\""


def spec_args(acceptance, **over):
    args = {
        "goal": "Build a small keyboard-driven game.",
        "mode": "closed",
        "mode_reason": "the end state is enumerable up front",
        "acceptance": acceptance,
        "scope": ["the game package and its tests"],
        "out_of_scope": ["packaging for distribution"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }
    args.update(over)
    return args


def db(root):
    conn = open_db(root)
    if conn.execute("SELECT 1 FROM run WHERE id = ?", (RUN_ID,)).fetchone() is None:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
    return conn


def run_interpret(root, script, inventory=None):
    backend = FauxBackend(script=list(script))
    result = interpret(
        "build me a game",
        inventory if inventory is not None else [],
        backend,
        db(root),
        run_id=RUN_ID,
        root=root,
        generated_at=GENERATED_AT,
        recorded_at=NOW,
    )
    return result, backend


def emit(acceptance, **over):
    return tool_call_response([("emit_spec", spec_args(acceptance, **over))])


def revise(acceptance, environment=None):
    args = {"acceptance": acceptance}
    if environment is not None:
        args["environment"] = environment
    return tool_call_response([("revise_acceptance", args)])


def adopt_inventory():
    """A human SPEC.md, which is what `classify_decision` reads as adopt."""
    return [SurveyEntry(path="SPEC.md", provenance="human", stamp=None)]


def built_tree(root):
    """A tree with work in it: what adopt and extend runs are pointed at."""
    (root / "rpg").mkdir()
    (root / "rpg" / "game.py").write_text("PLAYER = 1\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_game.py").write_text("def test_x(): pass\n", encoding="utf-8")
    (root / "README.md").write_text("# rpg\n", encoding="utf-8")


def completed_event(root):
    events = [e for e in read_events(events_path(root)) if e["type"] == "interpret.completed"]
    assert len(events) == 1, events
    return events[0]["data"]


def assumption_text(conn):
    return "\n".join(
        f"{row[0]}\n{row[1]}"
        for row in conn.execute(
            "SELECT ambiguity, choice FROM assumption WHERE run_id = ?", (RUN_ID,)
        )
    )


# --- what the static read of a command says, with no tree at all ------------


class TestUnfalsifiableCommand:
    """`unfalsifiable_reason` alone: no tree, no disposition, no model."""

    def test_control_the_boots_the_game_criterion_could_not_fail(self):
        reason = unfalsifiable_reason(BOOTS_THE_GAME)
        assert reason is not None
        assert "echo" in reason

    @pytest.mark.parametrize(
        "command",
        [
            "pytest -q || true",
            "grep -q needle file.txt; echo done",
            "true",
            "make check | echo swallowed",
            "run-the-suite\necho finished",
            "test -f out.txt; exit 0",
        ],
    )
    def test_control_status_swallowing_shapes_are_named(self, command):
        assert unfalsifiable_reason(command) is not None, command

    @pytest.mark.parametrize(
        "command",
        [
            # `r_82a8ccd47e77` criterion 20, verbatim. `&&` propagates the
            # failure of the left side, so this is a perfectly good command and
            # flagging it would make the lint useless on real checklists.
            "./.venv/bin/python -m compileall -q rpg tests && echo compileall-ok",
            "test -f out1.txt",
            NO_WALL_CLOCK,
            NO_BINARY_ASSETS,
            # A `;` inside a quoted Python program is not a shell separator.
            'python -c "import sys; print(sys.version); sys.exit(1)"',
            # A pipeline whose last stage is a real check.
            "git ls-files | grep -q '\\.py$'",
        ],
    )
    def test_control_good_commands_are_not_named(self, command):
        assert unfalsifiable_reason(command) is None, command


# --- the probe, on a create run against a tree with no work in it -----------


def test_control_a_vacuous_universal_criterion_is_dropped_on_a_create_run(tmp_path):
    """The defect itself: "no X anywhere" over a tree that has no X to have.

    Both reconstructed criteria exit 0 against `tmp_path` for the reason the
    module docstring gives, and neither says anything about the game the run is
    about to build. The third criterion is a real one and must survive: a
    mechanism that dropped everything would be indistinguishable from a
    mechanism that dropped nothing.
    """
    good = {"criterion": "the game module exists", "command": "test -f rpg/game.py"}
    result, backend = run_interpret(
        tmp_path,
        [
            emit(
                [
                    {"criterion": "no test depends on wall-clock time", "command": NO_WALL_CLOCK},
                    {"criterion": "no binary assets are committed", "command": NO_BINARY_ASSETS},
                    good,
                ]
            ),
            # The revision declines to sharpen them, so both are dropped.
            revise([good]),
        ],
    )

    assert [e.command for e in result.acceptance] == ["test -f rpg/game.py"]
    dropped = {item.command for item in result.vacuous}
    assert dropped == {NO_WALL_CLOCK, NO_BINARY_ASSETS}, result.vacuous
    for item in result.vacuous:
        assert "exits 0 against the target directory" in item.reason
        assert item.outcome == "withdrawn", "handed back, and its author let it go"

    # A refusal a reader can act on: which criterion, and why it asserts
    # nothing, in the durable record and in the operator's own file.
    data = completed_event(tmp_path)
    assert data["acceptance_count"] == 1
    assert {item["criterion"] for item in data["vacuous"]} == {
        "no test depends on wall-clock time",
        "no binary assets are committed",
    }
    ledger = assumption_text(db(tmp_path))
    assert "asserts nothing about this run's work" in ledger
    assert "no binary assets are committed" in ledger
    assert NO_WALL_CLOCK not in (tmp_path / "SPEC.md").read_text(encoding="utf-8")
    assert len(backend.calls) == 2, "the model is offered exactly one revision"


def test_control_the_revision_turn_can_sharpen_a_criterion_instead(tmp_path):
    """The point of handing it back: a sharpened criterion is kept, not lost.

    The repair is the one the revision prompt asks for. The universal is
    conjoined with a witness that the set it quantifies over is not empty, so
    the command now fails on an empty tree and can only pass once the tests
    exist.
    """
    sharpened = (
        "test -d tests && test -n \"$(ls tests)\" && "
        "! grep -rnE '(time\\.(sleep|time|monotonic))' tests/"
    )
    result, backend = run_interpret(
        tmp_path,
        [
            emit(
                [
                    {
                        "criterion": "no test depends on wall-clock time",
                        "command": NO_WALL_CLOCK,
                        "fails_today": "there is no tests/ directory yet",
                    }
                ]
            ),
            revise(
                [
                    {
                        "criterion": "no test depends on wall-clock time",
                        "command": sharpened,
                        "fails_today": "tests/ does not exist, so the witness fails",
                    }
                ]
            ),
        ],
    )

    assert [e.command for e in result.acceptance] == [sharpened]
    # The original is still on the record as having been caught, and its
    # outcome says the author acted on it rather than stood by it.
    assert [item.outcome for item in result.vacuous] == ["withdrawn"]
    assert result.vacuous[0].command == NO_WALL_CLOCK
    assert len(backend.calls) == 2
    # Both turns are paid for, and both are reported.
    assert result.usage.prompt_tokens == 20
    assert result.usage.completion_tokens == 10
    data = completed_event(tmp_path)
    assert data["acceptance"][0]["fails_today"] == (
        "tests/ does not exist, so the witness fails"
    )
    assert [item["outcome"] for item in data["vacuous"]] == ["withdrawn"]


def test_control_an_interpretation_of_nothing_but_vacuous_criteria_is_refused(tmp_path):
    """Nothing survives, so there is no run to have: refused before any write.

    The same judgement `NoFalsifiableAcceptance` makes about a spec with no
    commands at all, and it must land in the same place: before SPEC.md, before
    ASSUMPTIONS.md, before a checklist exists to be frozen.
    """
    both = [
        {"criterion": "no test depends on wall-clock time", "command": NO_WALL_CLOCK},
        {"criterion": "no binary assets are committed", "command": NO_BINARY_ASSETS},
    ]
    with pytest.raises(VacuousAcceptance) as excinfo:
        run_interpret(tmp_path, [emit(both), revise(both)])

    message = str(excinfo.value)
    assert "no test depends on wall-clock time" in message
    assert "no binary assets are committed" in message
    assert NO_WALL_CLOCK in message, "the command is named, not just the criterion"
    assert not (tmp_path / "SPEC.md").exists()
    assert not (tmp_path / "ASSUMPTIONS.md").exists()


def test_control_a_reply_with_no_revision_leaves_the_good_criteria_standing(tmp_path):
    """A failed second turn costs the vacuous criteria and nothing else."""
    good = {"criterion": "the game module exists", "command": "test -f rpg/game.py"}
    result, _ = run_interpret(
        tmp_path,
        [
            emit([{"criterion": "no wall-clock", "command": NO_WALL_CLOCK}, good]),
            text_response("I would rather not."),
        ],
    )
    assert [e.command for e in result.acceptance] == ["test -f rpg/game.py"]
    assert [item.command for item in result.vacuous] == [NO_WALL_CLOCK]
    assert result.vacuous[0].outcome == "dropped"


# --- the dispositions where passing today is ordinary -----------------------


def test_control_a_good_criterion_that_passes_today_survives_an_adopt_run(tmp_path):
    """**The control that decides whether any of this is safe to ship.**

    On `adopt` the tree already contains the work, so a criterion that passes
    right now is the ordinary case and frequently the point: the criteria
    describe an end state some of which already holds. `test -f README.md`
    passes against this tree the moment it is written, and it is a perfectly
    good criterion.

    A disposition-blind mechanism fails this test twice over. It would drop the
    criterion, and before that it would spend a turn asking for it to be
    sharpened, which the single-response script here cannot answer: the faux
    backend raises rather than inventing a reply, so an unwanted second turn is
    an error and not a silent pass.
    """
    built_tree(tmp_path)
    result, backend = run_interpret(
        tmp_path,
        [
            emit(
                [
                    {"criterion": "the readme is present", "command": "test -f README.md"},
                    {"criterion": "the changelog is present", "command": "test -f CHANGELOG.md"},
                ]
            )
        ],
        inventory=adopt_inventory(),
    )

    assert result.decision == "adopt"
    assert [e.command for e in result.acceptance] == [
        "test -f README.md",
        "test -f CHANGELOG.md",
    ]
    assert result.vacuous == ()
    assert len(backend.calls) == 1, "no revision was asked for and none was needed"


def test_control_an_extend_run_keeps_criteria_that_already_hold(tmp_path):
    """`extend` is the adopt argument with a weaker document, and the same rule.

    The inventory is a generated spec from a prior run, which
    `classify_decision` calls extend, and the tree it describes is still there.
    """
    built_tree(tmp_path)
    result, backend = run_interpret(
        tmp_path,
        [emit([{"criterion": "the readme is present", "command": "test -f README.md"}])],
        inventory=[SurveyEntry(path="NOTES.md", provenance="human", stamp=None)],
    )
    assert result.decision == "extend"
    assert [e.command for e in result.acceptance] == ["test -f README.md"]
    assert result.vacuous == ()
    assert len(backend.calls) == 1


def test_control_a_create_run_against_a_tree_holding_code_is_not_probed(tmp_path):
    """`classify_decision` reads documentation, so `create` does not imply empty.

    A directory with a package and no documentation of any kind classifies
    `create`. The criteria written for it may be true of the code already
    there, and dropping them would be the adopt defect reached by another road.
    The gate is a measurement of the tree, not an inference from the label.
    """
    built_tree(tmp_path)
    result, backend = run_interpret(
        tmp_path,
        [emit([{"criterion": "the game module exists", "command": "test -f rpg/game.py"}])],
    )
    assert result.decision == "create"
    assert [e.command for e in result.acceptance] == ["test -f rpg/game.py"]
    assert result.vacuous == ()
    assert len(backend.calls) == 1


def test_control_a_command_that_cannot_fail_is_dropped_on_an_adopt_run(tmp_path):
    """The static half is disposition-blind, and this is where that is visible.

    `; echo "exit=$?"` makes the exit status `echo`'s on a full repository
    exactly as it does on an empty one, so this one criterion is dropped where
    the criterion above it, which the probe would have flagged, is kept.
    """
    built_tree(tmp_path)
    result, backend = run_interpret(
        tmp_path,
        [
            emit(
                [
                    {"criterion": "the readme is present", "command": "test -f README.md"},
                    {"criterion": "the start command boots the game", "command": BOOTS_THE_GAME},
                ]
            ),
            revise([{"criterion": "the readme is present", "command": "test -f README.md"}]),
        ],
        inventory=adopt_inventory(),
    )

    assert result.decision == "adopt"
    assert [e.command for e in result.acceptance] == ["test -f README.md"]
    assert [item.command for item in result.vacuous] == [BOOTS_THE_GAME]
    assert "echo" in result.vacuous[0].reason
    assert len(backend.calls) == 2


def test_control_a_criterion_moved_to_environment_leaves_the_acceptance_list(tmp_path):
    """The other honest repair: a precondition filed in the wrong section.

    `r_82a8ccd47e77`'s first criterion was "the pinned interpreter exists and
    has pygame importable", which was true before the run started and stayed
    true throughout. It is a fact about the environment, and the revision may
    move it there rather than pretend it is an end state.
    """
    good = {"criterion": "the game module exists", "command": "test -f rpg/game.py"}
    result, _ = run_interpret(
        tmp_path,
        [
            emit([{"criterion": "a posix shell is available", "command": "true"}, good]),
            revise(
                [good],
                environment=[{"fact": "a posix shell is available", "probe": "true"}],
            ),
        ],
    )
    assert [e.command for e in result.acceptance] == ["test -f rpg/game.py"]
    assert [item.outcome for item in result.vacuous] == ["withdrawn"]
    body = (tmp_path / "SPEC.md").read_text(encoding="utf-8")
    assert "a posix shell is available" in body.split("## Environment")[1]
    assert "a posix shell is available" not in body.split("## Acceptance")[1].split("## Scope")[0]


def test_control_the_run_record_reconciles_the_criteria_that_were_dropped(tmp_path):
    """What a reader gets months later: the count, and what is missing from it.

    `interpret.completed` is the store, so the criteria the model first wrote
    and the criteria the run was judged on must both be recoverable from it.
    """
    good = {"criterion": "the game module exists", "command": "test -f rpg/game.py"}
    run_interpret(
        tmp_path,
        [
            emit([{"criterion": "no wall-clock in tests", "command": NO_WALL_CLOCK}, good]),
            revise([good]),
        ],
    )
    data = completed_event(tmp_path)
    assert data["acceptance_count"] == 1
    assert len(data["acceptance"]) == 1
    assert json.dumps(data["vacuous"]).count("no wall-clock in tests") == 1
    assert data["vacuous"][0]["outcome"] == "withdrawn"
