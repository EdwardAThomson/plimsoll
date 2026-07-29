"""INTERPRET (core-plan #8) against the faux backend only.

Verify contract: all six required sections in order, a valid provenance
stamp, and every ``## Acceptance`` entry carrying a command.
"""

from __future__ import annotations

import re

import pytest

from build_harness.faux_backend import FauxBackend, text_response, tool_call_response
from build_harness.interpret import (
    SPEC_SECTIONS,
    MalformedSpecCall,
    MissingToolCall,
    NoFalsifiableAcceptance,
    RefusingHumanOverwrite,
    classify_decision,
    interpret,
    render_stamp,
)
from build_harness.survey import SurveyEntry, parse_stamp, survey

RUN_ID = "r_9f3c1a7b22de"
GENERATED_AT = "2026-07-29T09:14:02Z"


def spec_args(**over):
    args = {
        "goal": "Build a CLI that syncs bookmarks between two browsers.",
        "mode": "closed",
        "mode_reason": "the end state is enumerable up front",
        "acceptance": [
            {"criterion": "tests pass", "command": "python -m pytest -q"},
            {"criterion": "lint is clean", "command": "python -m ruff check ."},
        ],
        "scope": ["bookmark sync CLI"],
        "out_of_scope": ["a browser extension"],
        "environment": [{"fact": "python is 3.12", "probe": "python --version"}],
        "assumptions": [
            {
                "ambiguity": "storage backend unspecified",
                "choice": "sqlite",
                "rejected": "flat json file",
                "reversal_cost": "cheap",
            }
        ],
    }
    args.update(over)
    return args


def backend_scripted(args):
    return FauxBackend(script=[tool_call_response([("emit_spec", args)])])


def run_interpret(root, args, inventory=None):
    return interpret(
        "sync my bookmarks",
        inventory if inventory is not None else [],
        backend_scripted(args),
        run_id=RUN_ID,
        root=root,
        generated_at=GENERATED_AT,
    )


def section(text: str, name: str) -> str:
    """Extract one ## section's body from rendered SPEC.md."""
    match = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert match, f"section '## {name}' missing"
    return match.group(1)


def test_create_writes_all_six_sections_in_order(tmp_path):
    result = run_interpret(tmp_path, spec_args())
    assert result.decision == "create"
    text = (tmp_path / "SPEC.md").read_text()
    positions = [text.find(f"## {name}") for name in SPEC_SECTIONS]
    assert all(p != -1 for p in positions), f"missing sections: {positions}"
    assert positions == sorted(positions), "sections out of contract order"
    assert (tmp_path / "ASSUMPTIONS.md").exists()


def test_stamp_round_trips_through_survey_parse_stamp(tmp_path):
    run_interpret(tmp_path, spec_args())
    for name in ("SPEC.md", "ASSUMPTIONS.md"):
        stamp = parse_stamp((tmp_path / name).read_text())
        assert stamp is not None, f"{name} stamp did not parse"
        assert stamp["run_id"] == RUN_ID
        assert stamp["generated_at"] == GENERATED_AT
        assert stamp["regenerable"] is True
    # SURVEY itself must classify the written spec as harness-generated.
    entries = {e.path: e for e in survey(tmp_path)}
    assert entries["SPEC.md"].provenance == "generated"
    assert not entries["SPEC.md"].read_only


def test_render_stamp_unit_round_trip():
    assert parse_stamp(render_stamp(RUN_ID, GENERATED_AT)) == {
        "generated_by": "build-harness/0.1",
        "run_id": RUN_ID,
        "generated_at": GENERATED_AT,
        "regenerable": True,
    }
    fixed = parse_stamp(render_stamp(RUN_ID, GENERATED_AT, regenerable=False))
    assert fixed["regenerable"] is False


def test_every_acceptance_entry_carries_a_command(tmp_path):
    args = spec_args(
        acceptance=[
            {"criterion": "tests pass", "command": "python -m pytest -q"},
            {"criterion": "feels intuitive to use"},  # no possible command
        ]
    )
    result = run_interpret(tmp_path, args)
    body = section((tmp_path / "SPEC.md").read_text(), "Acceptance")
    entries = [line for line in body.splitlines() if line.startswith("- ")]
    assert entries, "acceptance section is empty"
    for line in entries:
        assert re.search(r"`[^`]+`", line), f"acceptance entry lacks a command: {line!r}"
    # The uncommandable criterion is diverted to assumptions, not written here.
    assert "feels intuitive" not in body
    assert result.gaps == ("feels intuitive to use",)
    assumptions = (tmp_path / "ASSUMPTIONS.md").read_text()
    assert "feels intuitive to use" in assumptions
    assert "acknowledged gap" in assumptions


def test_mode_section_carries_classification_and_reason(tmp_path):
    result = run_interpret(tmp_path, spec_args())
    body = section((tmp_path / "SPEC.md").read_text(), "Mode")
    assert "closed" in body
    assert "enumerable up front" in body
    assert result.mode == "closed"


def test_open_run_freezes_goal_verbatim(tmp_path):
    goal = "Determine whether the Foo conjecture holds for n < 10^6."
    args = spec_args(goal=goal, mode="open", mode_reason="the end state cannot be enumerated")
    result = run_interpret(tmp_path, args)
    text = (tmp_path / "SPEC.md").read_text()
    assert goal in section(text, "Goal")
    assert "open" in section(text, "Mode")
    assert result.mode == "open"
    assert result.goal == goal


def test_adopt_leaves_human_spec_byte_identical(tmp_path):
    human_spec = "# My project\n\nHand-written. No stamp.\n"
    (tmp_path / "SPEC.md").write_text(human_spec)
    inventory = survey(tmp_path)
    result = run_interpret(tmp_path, spec_args(), inventory=inventory)
    assert result.decision == "adopt"
    assert result.spec_path is None
    assert (tmp_path / "SPEC.md").read_text() == human_spec
    # ASSUMPTIONS.md is harness-owned output: written and stamped even on adopt.
    assert parse_stamp((tmp_path / "ASSUMPTIONS.md").read_text()) is not None


def test_classify_decision_over_synthetic_inventories():
    human_spec = SurveyEntry(path="SPEC.md", provenance="human", stamp=None)
    human_readme = SurveyEntry(path="README.md", provenance="human", stamp=None)
    generated_spec = SurveyEntry(
        path="SPEC.md",
        provenance="generated",
        stamp={
            "generated_by": "build-harness/0.1",
            "run_id": "r_0",
            "generated_at": "t",
            "regenerable": True,
        },
    )
    assert classify_decision([]) == "create"
    assert classify_decision([human_spec]) == "adopt"
    assert classify_decision([human_readme, human_spec]) == "adopt"
    assert classify_decision([human_readme]) == "extend"
    # A generated prior-run spec is regenerable — extend, not adopt.
    assert classify_decision([generated_spec]) == "extend"


def test_no_tool_call_is_a_typed_error(tmp_path):
    backend = FauxBackend(script=[text_response("Here is a spec in prose instead.")])
    with pytest.raises(MissingToolCall):
        interpret(
            "sync my bookmarks",
            [],
            backend,
            run_id=RUN_ID,
            root=tmp_path,
            generated_at=GENERATED_AT,
        )
    assert not (tmp_path / "SPEC.md").exists()


def test_zero_commanded_acceptance_is_a_hard_error(tmp_path):
    args = spec_args(acceptance=[{"criterion": "feels good"}, {"criterion": "looks right"}])
    with pytest.raises(NoFalsifiableAcceptance):
        run_interpret(tmp_path, args)
    assert not (tmp_path / "SPEC.md").exists()


def test_malformed_mode_and_reversal_cost_are_typed_errors(tmp_path):
    with pytest.raises(MalformedSpecCall):
        run_interpret(tmp_path, spec_args(mode="ajar"))
    bad_assumption = [
        {"ambiguity": "a", "choice": "b", "rejected": "c", "reversal_cost": "free"}
    ]
    with pytest.raises(MalformedSpecCall):
        run_interpret(tmp_path, spec_args(assumptions=bad_assumption))


def test_never_overwrites_an_unstamped_file(tmp_path):
    human = "Hand-written assumptions. No stamp.\n"
    (tmp_path / "ASSUMPTIONS.md").write_text(human)
    with pytest.raises(RefusingHumanOverwrite):
        run_interpret(tmp_path, spec_args())
    assert (tmp_path / "ASSUMPTIONS.md").read_text() == human


def test_refused_assumptions_write_leaves_no_partial_spec(tmp_path):
    # ASSUMPTIONS.md is human ⇒ the whole write is refused; a failed run must
    # not leave a half-delivered SPEC.md behind.
    (tmp_path / "ASSUMPTIONS.md").write_text("Hand-written assumptions. No stamp.\n")
    with pytest.raises(RefusingHumanOverwrite):
        run_interpret(tmp_path, spec_args())
    assert not (tmp_path / "SPEC.md").exists()


def test_regenerates_a_stamped_prior_run_spec(tmp_path):
    old_spec = render_stamp("r_old", "2026-01-01T00:00:00Z") + "\n## Goal\n\nold\n"
    (tmp_path / "SPEC.md").write_text(old_spec)
    inventory = survey(tmp_path)
    result = run_interpret(tmp_path, spec_args(), inventory=inventory)
    assert result.decision == "extend"
    text = (tmp_path / "SPEC.md").read_text()
    assert parse_stamp(text)["run_id"] == RUN_ID  # rewritten by this run
    assert "old" not in section(text, "Goal")
