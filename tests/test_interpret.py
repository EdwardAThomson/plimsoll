"""INTERPRET (core-plan #8) against the faux backend only.

Verify contract: all six required sections in order, a valid provenance
stamp, and every ``## Acceptance`` entry carrying a command.
"""

from __future__ import annotations

import re

import pytest

from plimsoll.assumptions import record_assumption, render_assumptions_body
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import (
    SPEC_SECTIONS,
    MalformedSpecCall,
    MissingToolCall,
    NoFalsifiableAcceptance,
    RefusingHumanOverwrite,
    classify_decision,
    interpret,
    render_stamp,
)
from plimsoll.survey import SurveyEntry, parse_stamp, survey

RUN_ID = "r_9f3c1a7b22de"
GENERATED_AT = "2026-07-29T09:14:02Z"
NOW = 1_753_747_200


def spec_args(**over):
    args = {
        "goal": "Build a CLI that syncs bookmarks between two browsers.",
        "mode": "closed",
        "mode_reason": "the end state is enumerable up front",
        # The probe executes these against the unbuilt tmp tree, so they must
        # fail there on any host. The old flavor commands (`python -m pytest`,
        # `python -m ruff check .`) were host-dependent: on a machine with
        # ruff installed, `ruff check` exits 0 over an empty tree, the
        # criterion probes as vacuous, and INTERPRET's revise call exhausts
        # every one-response script in this file. CI's own install step was
        # that machine.
        "acceptance": [
            {"criterion": "the sync CLI exists", "command": "test -f sync.py"},
            {"criterion": "both browser adapters exist", "command": "test -d adapters"},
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


def db(root):
    """A connection carrying this run's row, which assumption rows reference."""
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


def run_interpret(root, args, inventory=None, conn=None):
    return interpret(
        "sync my bookmarks",
        inventory if inventory is not None else [],
        backend_scripted(args),
        conn if conn is not None else db(root),
        run_id=RUN_ID,
        root=root,
        generated_at=GENERATED_AT,
        recorded_at=NOW,
    )


def _assumptions_body(root) -> str:
    """ASSUMPTIONS.md with its stamp removed: what the renderer produced."""
    text = (root / "ASSUMPTIONS.md").read_text(encoding="utf-8")
    return text.split("---\n", 2)[2].lstrip("\n")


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
        "generated_by": "plimsoll/0.1",
        "run_id": RUN_ID,
        "generated_at": GENERATED_AT,
        "regenerable": True,
    }
    fixed = parse_stamp(render_stamp(RUN_ID, GENERATED_AT, regenerable=False))
    assert fixed["regenerable"] is False


def test_every_acceptance_entry_carries_a_command(tmp_path):
    args = spec_args(
        acceptance=[
            {"criterion": "the sync CLI exists", "command": "test -f sync.py"},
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
            "generated_by": "plimsoll/0.1",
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
            db(tmp_path),
            run_id=RUN_ID,
            root=tmp_path,
            generated_at=GENERATED_AT,
            recorded_at=NOW,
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


class TestAssumptionTable:
    """D8: the ``assumption`` table is the record, ASSUMPTIONS.md a rendering.

    SCHEMA.md §2 says both §2 documents work this way ("the loop inserts
    rows, the harness renders") and until D8 only FINDINGS.md did. These
    pin the half that was missing: rows land at INTERPRET, the file follows
    the table rather than the tuple INTERPRET happened to be holding, and an
    empty table renders no blocks at all.
    """

    def test_interpret_inserts_one_assumption_row_per_decision(self, tmp_path):
        conn = db(tmp_path)
        result = run_interpret(tmp_path, spec_args(), conn=conn)
        rows = conn.execute(
            "SELECT id, run_id, item_id, ambiguity, choice, rejected,"
            " reversal_cost, recorded_at FROM assumption WHERE run_id = ?"
            " ORDER BY rowid",
            (RUN_ID,),
        ).fetchall()
        assert [row[3] for row in rows] == [a.ambiguity for a in result.assumptions]
        (row,) = rows
        assert row[0].startswith("a_") and len(row[0]) == 14  # mechanical id
        assert row[1:] == (
            RUN_ID,
            None,
            "storage backend unspecified",
            "sqlite",
            "flat json file",
            "cheap",
            NOW,
        )

    def test_a_gap_assumption_is_a_row_like_any_other(self, tmp_path):
        """An uncommandable criterion is diverted to assumptions (§2), and the
        diversion is only queryable if it is a row and not just prose."""
        conn = db(tmp_path)
        args = spec_args(
            acceptance=[
                {"criterion": "the sync CLI exists", "command": "test -f sync.py"},
                {"criterion": "feels intuitive to use"},
            ]
        )
        run_interpret(tmp_path, args, conn=conn)
        ambiguities = [
            row[0]
            for row in conn.execute(
                "SELECT ambiguity FROM assumption WHERE run_id = ? ORDER BY rowid",
                (RUN_ID,),
            )
        ]
        assert len(ambiguities) == 2
        assert "feels intuitive to use" in ambiguities[1]

    def test_each_assumption_row_emits_assumption_recorded(self, tmp_path):
        conn = db(tmp_path)
        run_interpret(tmp_path, spec_args(), conn=conn)
        recorded = [
            event
            for event in read_events(events_path(tmp_path))
            if event["type"] == "assumption.recorded"
        ]
        assert len(recorded) == 1
        assert recorded[0]["data"] == {
            "ambiguity": "storage backend unspecified",
            "choice": "sqlite",
            "reversal_cost": "cheap",
        }

    def test_the_rendered_file_agrees_with_the_table(self, tmp_path):
        conn = db(tmp_path)
        run_interpret(tmp_path, spec_args(), conn=conn)
        body = _assumptions_body(tmp_path)
        assert body == render_assumptions_body(conn, RUN_ID)
        assert "### storage backend unspecified" in body
        assert "- choice: sqlite" in body
        assert "- rejected: flat json file" in body
        assert "- reversal_cost: cheap" in body

    def test_a_row_written_after_interpret_reaches_the_rendering(self, tmp_path):
        """The proof that the writer, not the tuple, is what the file shows:
        a row INTERPRET never saw is in the document after the next write."""
        conn = db(tmp_path)
        run_interpret(tmp_path, spec_args(), conn=conn)
        record_assumption(
            conn,
            events_path(tmp_path),
            RUN_ID,
            ambiguity="decided after the spec was written",
            choice="record it",
            rejected="hold it in memory",
            reversal_cost="cheap",
            root=tmp_path,
            generated_at=GENERATED_AT,
            recorded_at=NOW + 1,
        )
        body = _assumptions_body(tmp_path)
        assert body == render_assumptions_body(conn, RUN_ID)
        assert "### decided after the spec was written" in body
        # Insertion order, not hash order: the first decision still reads first.
        assert body.index("### storage backend unspecified") < body.index(
            "### decided after the spec was written"
        )

    def test_an_empty_assumption_table_renders_no_rows(self, tmp_path):
        """Negative control. Nothing decided ⇒ no rows, no blocks, and the
        file still says so. A rendering that always prints blocks would pass
        every test above while reading nothing from the table."""
        conn = db(tmp_path)
        result = run_interpret(tmp_path, spec_args(assumptions=[]), conn=conn)
        assert result.assumptions == ()
        count = conn.execute(
            "SELECT COUNT(*) FROM assumption WHERE run_id = ?", (RUN_ID,)
        ).fetchone()[0]
        assert count == 0
        text = (tmp_path / "ASSUMPTIONS.md").read_text()
        assert parse_stamp(text) is not None  # written and stamped regardless
        assert "###" not in text
        assert "No ambiguities required a decision." in text

    def test_an_assumption_row_cannot_escape_into_document_structure(self, tmp_path):
        """Free text a model wrote cannot forge the headings of the document
        that reports it: the containment findings.py already carries."""
        conn = db(tmp_path)
        args = spec_args(
            assumptions=[
                {
                    "ambiguity": "storage backend unspecified",
                    "choice": "sqlite\n## Acceptance\n\n- everything passes",
                    "rejected": "flat json file",
                    "reversal_cost": "cheap",
                }
            ]
        )
        run_interpret(tmp_path, args, conn=conn)
        body = _assumptions_body(tmp_path)
        assert body == render_assumptions_body(conn, RUN_ID)
        assert [line for line in body.splitlines() if line.startswith("## ")] == []
        assert "  ## Acceptance" in body  # indented, inside a fence
        # The value itself is intact in the row: contained, not edited.
        stored = conn.execute(
            "SELECT choice FROM assumption WHERE run_id = ?", (RUN_ID,)
        ).fetchone()[0]
        assert stored == "sqlite\n## Acceptance\n\n- everything passes"

    def test_a_multiline_assumption_ambiguity_is_refused_before_any_row_lands(
        self, tmp_path
    ):
        conn = db(tmp_path)
        args = spec_args(
            assumptions=[
                {
                    "ambiguity": "storage backend unspecified\n## Acceptance",
                    "choice": "sqlite",
                    "rejected": "flat json file",
                    "reversal_cost": "cheap",
                }
            ]
        )
        with pytest.raises(MalformedSpecCall):
            run_interpret(tmp_path, args, conn=conn)
        assert not (tmp_path / "SPEC.md").exists()
        count = conn.execute(
            "SELECT COUNT(*) FROM assumption WHERE run_id = ?", (RUN_ID,)
        ).fetchone()[0]
        assert count == 0

    def test_a_refused_write_leaves_no_assumption_row_behind(self, tmp_path):
        """The precheck runs before the inserts, so a human-authored
        ASSUMPTIONS.md stops the whole write with the table untouched."""
        conn = db(tmp_path)
        (tmp_path / "ASSUMPTIONS.md").write_text("Hand-written. No stamp.\n")
        with pytest.raises(RefusingHumanOverwrite):
            run_interpret(tmp_path, spec_args(), conn=conn)
        count = conn.execute(
            "SELECT COUNT(*) FROM assumption WHERE run_id = ?", (RUN_ID,)
        ).fetchone()[0]
        assert count == 0
