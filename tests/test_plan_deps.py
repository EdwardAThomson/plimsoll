"""A dependency edge has to be a dependency, and PLAN gets to say why.

Run r_8d33e3b4185c was given five unrelated defects in five modules. PLAN
produced six items and chained them into a straight line (#1 on #0, #2 on #1,
#3 on #2, #4 on #3, plus a closing gate on all five), and its own declared
scopes said the four chain edges were fiction: five disjoint sets of files
whose only common pattern was ``tests/``, which every item declared. Item #0
blocked twenty-one minutes in; five items that could all have run sat
``pending`` behind it; the queue had nothing runnable, the run exhausted, and
the machine did nothing for nine hours.

The checklist is frozen so that "4 of 6 complete" keeps meaning something, and
the price of the freeze is that a bad edge is permanent once work starts. So
the refusal goes at freeze, where it costs one more PLAN call and no work at
all. The rule is mechanical, and the tests below are as much about what it must
NOT refuse as what it must: a false refusal blocks correct work, and the four
shapes that must survive it are a genuine chain, an unscoped item, a stated
reason, and the closing gate.
"""

from __future__ import annotations

import sqlite3

import pytest

from plimsoll import plan
from plimsoll.db import open_db
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.interpret import AcceptanceEntry, InterpretResult
from plimsoll.turn import Usage

RUN_ID = "r_8d33e3b4185c"
NOW = 1_753_747_200
GENERATED_AT = "2026-08-02T00:00:00Z"


def _raw(statement, *, scope=None, deps=None, kind="build"):
    raw = {
        "statement": statement,
        "kind": kind,
        "owner": "agent",
        "bears_on": "it serves the goal",
        "verify": [{"command": "true"}],
    }
    if scope is not None:
        raw["scope"] = scope
    if deps is not None:
        raw["deps"] = deps
    return raw


def _parse(items, mode="closed"):
    return plan._build_checklist({"items": items}, mode, RUN_ID)


def _iid(ordinal: int) -> str:
    return plan.item_id(RUN_ID, ordinal)


# --- run r_8d33e3b4185c, reconstructed -------------------------------------
#
# The scopes are the ones PLAN declared, verbatim; the statements are the five
# defects it was given plus the closing gate. `tests/` on every item is the
# pattern that carries no information, and dropping it is what lets the rule
# see the chain.

R_8D33_CHAINED = [
    _raw(
        "fix the safe-path handling in detached.py",
        scope=["plimsoll/detached.py", "tests/"],
        deps=[],
    ),
    _raw(
        "fix the EXHAUSTED banner in progress.py",
        scope=["plimsoll/progress.py", "plimsoll/stall.py", "plimsoll/queue.py", "tests/"],
        deps=[0],
    ),
    _raw(
        "record the checklist growth path in the schema",
        scope=[
            "plimsoll/plan.py",
            "plimsoll/e2e_closed.py",
            "plimsoll/db.py",
            "SCHEMA.md",
            "tests/",
        ],
        deps=[1],
    ),
    _raw(
        "render blocked items in progress",
        scope=["plimsoll/progress.py", "plimsoll/blocked.py", "tests/"],
        deps=[2],
    ),
    _raw(
        "give the findings CLI its missing flag",
        scope=["plimsoll/cli.py", "plimsoll/findings.py", "tests/"],
        deps=[3],
    ),
    # The closing gate: depends on all five, runs the whole suite, and
    # declares only what everything declares.
    _raw("run the full suite over the five fixes", scope=["tests/"], deps=[0, 1, 2, 3, 4]),
]


class TestTheRunThatCostNineHours:
    def test_the_chained_checklist_is_refused(self):
        with pytest.raises(plan.UnjustifiedDependency) as excinfo:
            plan.validate_dependency_justification(_parse(R_8D33_CHAINED))
        assert "4 dependency edges unjustified" in str(excinfo.value)

    def test_it_names_the_four_chain_edges_and_no_others(self):
        """Each offence line names both items; four lines, and the gate absent."""
        with pytest.raises(plan.UnjustifiedDependency) as excinfo:
            plan.validate_dependency_justification(_parse(R_8D33_CHAINED))
        message = str(excinfo.value)
        for later, earlier in ((1, 0), (2, 1), (3, 2), (4, 3)):
            assert f"{_iid(later)} (ordinal {later}" in message
            assert f"depends on {_iid(earlier)} (ordinal {earlier}" in message
        # The closing gate is legitimate and must not be reported: it depends
        # on everything precisely because it verifies everything.
        assert _iid(5) not in message

    def test_it_shows_both_scopes_so_the_operator_sees_what_plan_claimed(self):
        with pytest.raises(plan.UnjustifiedDependency) as excinfo:
            plan.validate_dependency_justification(_parse(R_8D33_CHAINED))
        message = str(excinfo.value)
        assert "plimsoll/detached.py" in message
        assert "plimsoll/progress.py" in message
        # And says which patterns it discarded, or the operator reads the two
        # scopes, sees `tests/` in both, and concludes the harness cannot read.
        assert "tests/" in message
        assert "discarded" in message

    def test_the_same_six_items_pass_once_the_chain_is_dropped_control(self):
        """The negative control for the fixture: same items, same scopes, same
        closing gate, with only the four fictional edges removed. If this
        refused too, the test above would be proving nothing about chains."""
        unchained = [dict(raw) for raw in R_8D33_CHAINED]
        for position in range(1, 5):
            unchained[position] = {**unchained[position], "deps": []}
        plan.validate_dependency_justification(_parse(unchained))

    def test_freeze_refuses_it_and_writes_neither_file_nor_rows(self, tmp_path):
        """Freeze is the place: the refusal has to precede every side effect,
        or PLAN cannot simply be run again.

        The refusal is the aggregate `ChecklistRefused`, and this fixture is
        the real checklist, which also carried no negative controls. So the one
        refusal names both, which is the point of aggregating: PLAN learns
        everything wrong with the checklist from a single call."""
        conn = open_db(tmp_path)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        interpretation = InterpretResult(
            mode="closed",
            mode_reason="five known defects",
            decision="create",
            goal="fix five defects",
            spec_path=None,
            assumptions_path=None,
            acceptance=(AcceptanceEntry(criterion="suite passes", command="pytest -q"),),
            assumptions=(),
            gaps=(),
            usage=Usage(prompt_tokens=1, completion_tokens=1, cost_usd=0.0, model="faux-1"),
        )
        try:
            with pytest.raises(plan.ChecklistRefused) as excinfo:
                plan.plan(
                    "fix five defects",
                    interpretation,
                    FauxBackend(
                        script=[
                            tool_call_response(
                                [("emit_checklist", {"items": R_8D33_CHAINED})]
                            )
                        ]
                    ),
                    conn,
                    run_id=RUN_ID,
                    root=tmp_path,
                    generated_at=GENERATED_AT,
                    created_at=NOW,
                )
            message = str(excinfo.value)
            # The denominator is read off `FREEZE_JUDGEMENTS` rather than
            # retyped: it is the count of checks that exist, and a fifth
            # (verify shell syntax) has already made a literal wrong once.
            assert (
                f"2 of {len(plan.FREEZE_JUDGEMENTS)} freeze checks failed"
                in message
            )
            assert f"depends on {_iid(0)}" in message
            assert "no negative control" in message
            assert not (tmp_path / "checklist.yaml").exists()
            assert conn.execute("SELECT COUNT(*) FROM item").fetchone() == (0,)
        finally:
            conn.close()


class TestWhatMustNotBeRefused:
    """A false refusal blocks correct work, so these matter more than usual."""

    def test_a_genuine_chain_sharing_a_real_scope_pattern_passes(self):
        checklist = _parse(
            [
                _raw("add the parser", scope=["plimsoll/toolchain.py", "tests/"]),
                _raw(
                    "make the parser handle quoted newlines",
                    scope=["plimsoll/toolchain.py", "tests/"],
                    deps=[0],
                ),
                _raw(
                    "call the parser from the loop",
                    scope=["plimsoll/toolchain.py", "plimsoll/loop.py", "tests/"],
                    deps=[1],
                ),
            ]
        )
        plan.validate_dependency_justification(checklist)

    def test_items_with_no_declared_scope_say_nothing(self):
        """Scope is optional (SCHEMA.md §2) and absence is not evidence. Every
        checklist authored before this rule existed declares none, and the
        e2e drivers still do."""
        checklist = _parse(
            [_raw("do one"), _raw("do two", deps=[0]), _raw("do three", deps=[1])]
        )
        plan.validate_dependency_justification(checklist)

    def test_one_side_unscoped_is_still_silent(self):
        checklist = _parse(
            [
                _raw("write the design note", scope=["notes/design.md"]),
                _raw("build against it", deps=[0]),
            ]
        )
        plan.validate_dependency_justification(checklist)

    def test_a_stated_reason_allows_a_disjoint_edge(self):
        """The escape hatch the rule needs to be honest: A writes a document B
        reads. Deliberately weak (a model will write a plausible sentence if
        asked), and that is the point, since the sentence is auditable."""
        checklist = _parse(
            [
                _raw("write SCHEMA.md's growth section", scope=["SCHEMA.md"]),
                _raw(
                    "implement growth as that section describes",
                    scope=["plimsoll/plan.py"],
                    deps=[
                        {
                            "depends_on": 0,
                            "reason": "implements the section that item writes;"
                            " there is nothing to implement until it exists",
                        }
                    ],
                ),
            ]
        )
        plan.validate_dependency_justification(checklist)
        assert checklist.items[1].reason_for(_iid(0)) is not None

    def test_a_directory_grant_covering_the_other_scope_passes(self):
        """`plimsoll/` covers `plimsoll/db.py`. String equality would refuse
        this, and refusing it would be plainly wrong."""
        checklist = _parse(
            [
                _raw("land the migration", scope=["plimsoll/db.py"]),
                _raw("use the new column", scope=["plimsoll/"], deps=[0]),
            ]
        )
        plan.validate_dependency_justification(checklist)

    def test_a_glob_matching_the_other_scope_passes(self):
        checklist = _parse(
            [
                _raw("land the migration", scope=["plimsoll/db.py"]),
                _raw("use the new column", scope=["plimsoll/*.py"], deps=[0]),
            ]
        )
        plan.validate_dependency_justification(checklist)


class TestTheClosingGate:
    """A final item that runs the whole suite legitimately depends on
    everything and legitimately declares little or no scope. The rule must not
    make that shape impossible to express, which is why an item left with
    nothing after the uninformative patterns are discarded counts as declaring
    nothing at all."""

    def test_a_gate_declaring_no_scope_passes(self):
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py"]),
                _raw("fix b", scope=["plimsoll/b.py"]),
                _raw("run the whole suite", deps=[0, 1]),
            ]
        )
        plan.validate_dependency_justification(checklist)

    def test_a_gate_declaring_only_what_everything_declares_passes(self):
        """r_8d33e3b4185c's own gate: scope `tests/`, which all six items
        declared. After the discard it has declared nothing, so its five edges
        are silent, while the four chain edges beside them are not."""
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", "tests/"]),
                _raw("fix b", scope=["plimsoll/b.py", "tests/"]),
                _raw("run the whole suite", scope=["tests/"], deps=[0, 1]),
            ]
        )
        plan.validate_dependency_justification(checklist)

    def test_a_gate_sharing_a_scope_with_one_item_still_passes(self):
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", "tests/"]),
                _raw("fix b", scope=["plimsoll/b.py", "tests/"]),
                _raw(
                    "run the whole suite and update the docs",
                    scope=["plimsoll/a.py", "tests/"],
                    deps=[
                        0,
                        {"depends_on": 1, "reason": "the suite must cover b's fix too"},
                    ],
                ),
            ]
        )
        plan.validate_dependency_justification(checklist)


class TestTheUninformativePatternDiscard:
    def test_a_pattern_every_item_declares_is_discarded(self):
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", "tests/"]),
                _raw("fix b", scope=["plimsoll/b.py", "tests/"], deps=[0]),
                _raw("fix c", scope=["plimsoll/c.py", "tests/"]),
            ]
        )
        assert plan.universal_scope_patterns(checklist) == ("tests/",)
        with pytest.raises(plan.UnjustifiedDependency):
            plan.validate_dependency_justification(checklist)

    def test_two_scoped_items_discard_nothing_control(self):
        """The discard needs enough items to be uninformative about. With two,
        "every item declared it" and "both ends of this edge declared it" are
        the same sentence, so discarding would delete the only evidence the
        rule could have used and refuse an edge over a genuinely shared file.
        `MIN_ITEMS_FOR_UNIVERSAL_DISCARD` is why this passes and the test above
        does not."""
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", "plimsoll/common.py"]),
                _raw(
                    "fix b",
                    scope=["plimsoll/b.py", "plimsoll/common.py"],
                    deps=[0],
                ),
            ]
        )
        assert plan.universal_scope_patterns(checklist) == ()
        plan.validate_dependency_justification(checklist)

    def test_the_threshold_is_three_scoped_items(self):
        """Pinned, because the boundary is the whole content of the rule: at
        two the shared pattern is evidence, at three it has failed to
        distinguish any pair from any other."""
        assert plan.MIN_ITEMS_FOR_UNIVERSAL_DISCARD == 3
        shared = ["plimsoll/common.py"]
        two = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", *shared]),
                _raw("fix b", scope=["plimsoll/b.py", *shared], deps=[0]),
            ]
        )
        three = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", *shared]),
                _raw("fix b", scope=["plimsoll/b.py", *shared], deps=[0]),
                _raw("fix c", scope=["plimsoll/c.py", *shared]),
            ]
        )
        assert plan.universal_scope_patterns(two) == ()
        assert plan.universal_scope_patterns(three) == ("plimsoll/common.py",)

    def test_unscoped_items_do_not_count_towards_the_threshold(self):
        """Three items, two of them scoped: the discard stays off, because an
        item that declared nothing cannot make a pattern uninformative."""
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", "plimsoll/common.py"]),
                _raw("fix b", scope=["plimsoll/b.py", "plimsoll/common.py"], deps=[0]),
                _raw("do something unscoped"),
            ]
        )
        assert plan.universal_scope_patterns(checklist) == ()
        plan.validate_dependency_justification(checklist)

    def test_a_pattern_only_some_items_declare_is_kept_control(self):
        """The control for the discard: the same two items, plus a third that
        does not declare `tests/`. `tests/` now discriminates, so the shared
        pattern is evidence again and the edge stands."""
        checklist = _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py", "tests/"]),
                _raw("fix b", scope=["plimsoll/b.py", "tests/"], deps=[0]),
                _raw("write the docs", scope=["README.md"]),
            ]
        )
        assert plan.universal_scope_patterns(checklist) == ()
        plan.validate_dependency_justification(checklist)


class TestTheReasonRoundTrip:
    @pytest.fixture
    def conn(self, tmp_path):
        connection = open_db(tmp_path)
        with connection:
            connection.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        yield connection
        connection.close()

    def _with_reason(self):
        return _parse(
            [
                _raw("write the note", scope=["notes/design.md"]),
                _raw(
                    "build against the note",
                    scope=["plimsoll/plan.py"],
                    deps=[{"depends_on": 0, "reason": "reads the note that item writes"}],
                ),
            ]
        )

    def test_the_reason_reaches_the_item_dep_row(self, conn):
        plan.load_checklist(conn, RUN_ID, self._with_reason(), created_at=NOW)
        rows = conn.execute(
            "SELECT item_id, depends_on, reason FROM item_dep"
        ).fetchall()
        assert rows == [(_iid(1), _iid(0), "reads the note that item writes")]

    def test_an_unstated_reason_is_null_not_empty_string(self, conn):
        plan.load_checklist(
            conn,
            RUN_ID,
            _parse([_raw("one"), _raw("two", deps=[0])]),
            created_at=NOW,
        )
        assert conn.execute("SELECT reason FROM item_dep").fetchone() == (None,)

    def test_the_reason_renders_in_checklist_yaml(self):
        text = plan.render_checklist_yaml(self._with_reason())
        assert "dep_reasons:" in text
        assert f'- depends_on: "{_iid(0)}"' in text
        assert 'reason: "reads the note that item writes"' in text

    def test_a_checklist_without_reasons_renders_no_block_control(self):
        """Rendered only when stated, like `parallel`: a `dep_reasons: []` on
        every item would bury the handful that carry one."""
        text = plan.render_checklist_yaml(_parse([_raw("one"), _raw("two", deps=[0])]))
        assert "dep_reasons" not in text

    def test_the_reason_survives_the_reload(self, conn, tmp_path):
        plan.load_checklist(conn, RUN_ID, self._with_reason(), created_at=NOW)
        rebuilt = plan._existing_checklist(conn, RUN_ID, "closed")
        assert rebuilt.items[1].reason_for(_iid(0)) == "reads the note that item writes"
        assert "dep_reasons:" in plan.render_checklist_yaml(rebuilt)

    def test_an_empty_reason_is_refused(self):
        with pytest.raises(plan.MalformedChecklistCall, match="non-empty string"):
            _parse([_raw("one"), _raw("two", deps=[{"depends_on": 0, "reason": "  "}])])

    def test_a_dep_object_without_depends_on_is_refused(self):
        with pytest.raises(plan.MalformedChecklistCall, match="depends_on"):
            _parse([_raw("one"), _raw("two", deps=[{"reason": "because"}])])


class TestTheFreezeStillCoversTheNewColumn:
    def test_a_frozen_reason_cannot_be_rewritten(self, tmp_path):
        """The v3 item_dep triggers fire on the table and name no columns, so
        v16's column is immutable with the rest of the checklist and no trigger
        needed rebuilding. Asserted rather than assumed."""
        conn = open_db(tmp_path)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                    " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                    " 'faux', 'faux-1', ?)",
                    (RUN_ID, NOW),
                )
            plan.load_checklist(
                conn,
                RUN_ID,
                _parse(
                    [
                        _raw("one"),
                        _raw(
                            "two",
                            deps=[{"depends_on": 0, "reason": "the stated reason"}],
                        ),
                    ]
                ),
                created_at=NOW,
            )
            with pytest.raises(sqlite3.IntegrityError, match="frozen"):
                conn.execute("UPDATE item_dep SET reason = 'a better story'")
        finally:
            conn.close()


class TestGrowthDoesNotRunTheRule:
    """`grow_frontier` runs the five §2 validations and not the sixth. The
    argument for refusing at freeze is that no work has happened yet; growth
    happens mid-run with committed items behind it, and its edges are usually
    the honest disjoint-file case (a new item follows from what an earlier
    inquiry established). Reasons are still parsed and stored there."""

    @pytest.fixture
    def env(self, tmp_path):
        conn = open_db(tmp_path)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'open', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        plan.load_checklist(
            conn,
            RUN_ID,
            _parse(
                [_raw("probe the first source", scope=["plimsoll/a.py"], kind="inquiry")],
                mode="open",
            ),
            created_at=NOW,
        )
        yield conn, tmp_path
        conn.close()

    def _grow(self, conn, root, items):
        return plan.grow_frontier(
            conn,
            root / "checklist.yaml",
            RUN_ID,
            items,
            root=root,
            generated_at=GENERATED_AT,
            created_at=NOW,
        )

    def test_a_disjoint_edge_grows_without_a_reason(self, env):
        conn, root = env
        result = self._grow(
            conn,
            root,
            [
                {
                    "statement": "follow the lead that probe opened",
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "the finding pointed here",
                    "scope": ["plimsoll/b.py"],
                    "deps": [_iid(0)],
                    "verify": [{"command": "true"}],
                }
            ],
        )
        assert result.added[0].deps == (_iid(0),)

    def test_a_reason_given_at_growth_is_stored(self, env):
        conn, root = env
        self._grow(
            conn,
            root,
            [
                {
                    "statement": "follow the lead that probe opened",
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "the finding pointed here",
                    "scope": ["plimsoll/b.py"],
                    "deps": [
                        {"depends_on": _iid(0), "reason": "reads what that probe found"}
                    ],
                    "verify": [{"command": "true"}],
                }
            ],
        )
        assert conn.execute(
            "SELECT reason FROM item_dep WHERE depends_on = ?", (_iid(0),)
        ).fetchone() == ("reads what that probe found",)


class TestPlanIsToldTheRule:
    """A rule enforced at freeze and never stated in the prompt is a trap: the
    model gets one shot at the checklist and pays a whole PLAN call to learn
    what it was never told."""

    def test_the_tool_states_what_a_dependency_means(self):
        text = plan.EMIT_CHECKLIST_TOOL["description"]
        assert "cannot be done or verified until that item's commit exists" in text
        assert "not dependencies" in text
        assert "reason" in text

    def test_the_dep_schema_admits_the_object_form(self):
        deps = plan.EMIT_CHECKLIST_TOOL["input_schema"]["properties"]["items"][
            "items"
        ]["properties"]["deps"]
        forms = deps["items"]["anyOf"]
        assert {"type": "integer"} in forms
        object_form = next(f for f in forms if f["type"] == "object")
        assert object_form["required"] == ["depends_on"]
        assert "reason" in object_form["properties"]

    def test_the_prompt_names_the_cost_of_a_chain(self):
        prompt = plan._render_prompt(
            "fix five defects",
            InterpretResult(
                mode="closed",
                mode_reason="r",
                decision="create",
                goal="g",
                spec_path=None,
                assumptions_path=None,
                acceptance=(),
                assumptions=(),
                gaps=(),
                usage=Usage(
                    prompt_tokens=0, completion_tokens=0, cost_usd=0.0, model="faux-1"
                ),
            ),
        )
        assert "Independent fixes in different files are not dependencies" in prompt
        assert "r_8d33e3b4185c" in prompt
        assert "depends_on" in prompt


def _interpretation(mode: str = "closed") -> InterpretResult:
    return InterpretResult(
        mode=mode,
        mode_reason="five known defects",
        decision="create",
        goal="fix five defects",
        spec_path=None,
        assumptions_path=None,
        acceptance=(AcceptanceEntry(criterion="suite passes", command="pytest -q"),),
        assumptions=(),
        gaps=(),
        usage=Usage(prompt_tokens=1, completion_tokens=1, cost_usd=0.0, model="faux-1"),
    )


def _verify(command, control="false"):
    return {"command": command, "negative_control": control}


def _item_with_verify(command, *, kind="build", control="false"):
    return {
        "statement": "do the work",
        "kind": kind,
        "owner": "agent",
        "bears_on": "it serves the goal",
        "verify": [_verify(command, control)],
    }


# --- the verify that asserted on its own commit ------------------------------
#
# r_8d33e3b4185c item i_c140e5bbe4ac grepped `git log <baseline>..HEAD` for its
# own commit message. The harness commits after the verify passes (loop.py:
# run_verify, then stage_all, then commit_item), so that range cannot contain
# the item being verified. The item did its work correctly, failed twice on an
# assertion nothing could satisfy, and blocked.


class TestAVerifyCannotAssertOnItsOwnCommit:
    def test_the_baseline_to_head_range_is_refused(self):
        checklist = _parse(
            [_item_with_verify("git log abc1234..HEAD --oneline | grep -q 'the work'")]
        )
        with pytest.raises(plan.VerifyAssertsOwnCommit) as excinfo:
            plan.validate_verify_targets(checklist)
        message = str(excinfo.value)
        # The whole citation, not the bare id: ids are mechanical, and
        # `item_id("r_8d33e3b4185c", 0)` really is i_c140e5bbe4ac, so this
        # fixture's own first item shares it. The real item was that run's #0,
        # which is both the item whose verify could not pass and the item whose
        # failure the chain propagated to five others.
        assert "run r_8d33e3b4185c item i_c140e5bbe4ac" in message
        assert "git log abc1234..HEAD" in message, "and quotes the command"

    def test_the_symmetric_range_is_refused_too(self):
        checklist = _parse([_item_with_verify("git log main...HEAD --oneline")])
        with pytest.raises(plan.VerifyAssertsOwnCommit):
            plan.validate_verify_targets(checklist)

    def test_rev_list_is_refused(self):
        checklist = _parse(
            [_item_with_verify("test $(git rev-list HEAD~5..HEAD --count) -gt 0")]
        )
        with pytest.raises(plan.VerifyAssertsOwnCommit):
            plan.validate_verify_targets(checklist)

    def test_freeze_refuses_it(self, tmp_path):
        """Through ``plan()``, not only the rule in isolation."""
        conn = open_db(tmp_path)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        items = {"items": [_item_with_verify("git log abc..HEAD | grep -q x")]}
        try:
            with pytest.raises(plan.ChecklistRefused, match="will not exist"):
                plan.plan(
                    "do the work",
                    _interpretation(),
                    FauxBackend(
                        script=[tool_call_response([("emit_checklist", items)])]
                    ),
                    conn,
                    run_id=RUN_ID,
                    root=tmp_path,
                    generated_at=GENERATED_AT,
                    created_at=NOW,
                )
        finally:
            conn.close()


class TestWhatTheVerifyRuleMustLetThrough:
    """History the item did not create is legitimate to read, and the working
    tree is where the item's own work actually is at verify time. Refusing
    either would block correct verifies."""

    def test_another_repository_passes_control(self):
        """The real precedent: a check that the *parent* repository has gained
        no harness-authored commits. Same ``..HEAD`` range, different repo, and
        it must keep working."""
        checklist = _parse(
            [
                _item_with_verify(
                    'test -z "$(git -C /parent log origin/main..HEAD'
                    ' --author=plimsoll)"'
                )
            ]
        )
        plan.validate_verify_targets(checklist)

    def test_git_dir_and_work_tree_pass(self):
        for command in (
            "git --git-dir=/parent/.git log base..HEAD --oneline",
            "git --work-tree /parent --git-dir /parent/.git log base..HEAD",
        ):
            plan.validate_verify_targets(_parse([_item_with_verify(command)]))

    def test_diff_against_head_passes(self):
        """At verify time the item's work is present and uncommitted, so
        comparing the tree against HEAD is the right way to see it, not the
        wrong one."""
        for command in (
            "git diff HEAD --stat | grep -q plan.py",
            'test -n "$(git status --porcelain)"',
        ):
            plan.validate_verify_targets(_parse([_item_with_verify(command)]))

    def test_a_range_ending_before_the_tip_passes(self):
        """``HEAD~1`` and ``HEAD^`` name history that already exists when the
        verify runs, so an assertion about them is satisfiable."""
        for command in (
            "git log base..HEAD~1 --oneline | wc -l",
            "git log base..HEAD^ --oneline",
        ):
            plan.validate_verify_targets(_parse([_item_with_verify(command)]))

    def test_a_verify_that_never_mentions_git_passes_control(self):
        plan.validate_verify_targets(
            _parse([_item_with_verify("python -m pytest tests/ -q")])
        )

    def test_git_log_with_no_range_passes(self):
        plan.validate_verify_targets(
            _parse([_item_with_verify("git log --oneline -5 | wc -l")])
        )


# --- D13: a negative control on every build item -----------------------------


class TestNegativeControlsOnBuildItems:
    """SPEC.md §3, amendment of 2026-08-01 resolving divergence D13: required
    on build items, optional on inquiry, enforced where the checklist is
    frozen. Nothing enforced it before: the column has been nullable since the
    schema was written and PLAN was merely asked."""

    def test_a_build_item_without_a_control_is_refused(self):
        checklist = _parse([_raw("write the module")])  # _raw carries no control
        with pytest.raises(plan.MissingNegativeControl) as excinfo:
            plan.validate_negative_controls(checklist)
        message = str(excinfo.value)
        assert _iid(0) in message, "the refusal names the item"
        assert "D13" in message and "SPEC.md §3" in message

    def test_an_inquiry_item_without_a_control_passes_control(self):
        """The other half of the amendment, and the reason it is an amendment:
        an inquiry item's evidence is a finding carrying a command, its output
        and its exit status, which is a different and sufficient proof."""
        checklist = _parse(
            [
                {
                    "statement": "probe the corpus",
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "answers the question",
                    "verify": [{"command": "test -f FINDINGS.md"}],
                }
            ]
        )
        plan.validate_negative_controls(checklist)

    def test_a_build_item_with_a_control_passes(self):
        plan.validate_negative_controls(
            _parse([_item_with_verify("test -f out.txt", control="test ! -f out.txt")])
        )

    def test_every_verify_needs_one_not_just_the_first(self):
        """An item with two verifies of which one carries a control has a check
        that has never been shown to go red."""
        checklist = _parse(
            [
                {
                    "statement": "build it",
                    "kind": "build",
                    "owner": "agent",
                    "bears_on": "the goal",
                    "verify": [
                        {"command": "a", "negative_control": "false"},
                        {"command": "b"},
                    ],
                }
            ]
        )
        with pytest.raises(plan.MissingNegativeControl, match="verify with no"):
            plan.validate_negative_controls(checklist)

    def test_a_human_item_with_no_verify_at_all_passes(self):
        """Nothing to control. Validation 3 already lets a HUMAN item carry no
        verify, and this rule must not contradict it."""
        checklist = _parse(
            [
                {
                    "statement": "sign the release",
                    "kind": "build",
                    "owner": "HUMAN",
                    "bears_on": "the goal",
                    "verify": [],
                }
            ]
        )
        plan.validate_negative_controls(checklist)


class TestOneRefusalNotThree:
    """A planner that has to re-plan three times to learn three things is a
    worse door than one told everything at once. ``plan()`` runs every
    judgement and refuses once."""

    def _all_three(self):
        return _parse(
            [
                _raw("fix a", scope=["plimsoll/a.py"]),
                {
                    "statement": "fix b and check the log",
                    "kind": "build",
                    "owner": "agent",
                    "bears_on": "the goal",
                    "scope": ["plimsoll/b.py"],
                    "deps": [0],
                    "verify": [{"command": "git log base..HEAD | grep -q 'fix b'"}],
                },
            ]
        )

    def test_one_exception_names_all_three_problems(self):
        with pytest.raises(plan.ChecklistRefused) as excinfo:
            plan.validate_freeze_judgements(self._all_three())
        message = str(excinfo.value)
        assert (
            f"3 of {len(plan.FREEZE_JUDGEMENTS)} freeze checks failed" in message
        )
        assert "dependency edge unjustified" in message
        assert "will not exist" in message
        assert "no negative control" in message

    def test_the_problems_are_available_separately(self):
        """Four problems from three failing rules: both build items lack a
        control. The count is per problem, not per rule, because that is what
        PLAN has to fix."""
        with pytest.raises(plan.ChecklistRefused) as excinfo:
            plan.validate_freeze_judgements(self._all_three())
        assert len(excinfo.value.problems) == 4

    def test_each_rule_still_stands_alone_control(self):
        """The aggregate is for ``plan()``; each rule keeps its own call and
        its own typed error, or a test of one rule would be a test of three."""
        checklist = self._all_three()
        with pytest.raises(plan.UnjustifiedDependency):
            plan.validate_dependency_justification(checklist)
        with pytest.raises(plan.VerifyAssertsOwnCommit):
            plan.validate_verify_targets(checklist)
        with pytest.raises(plan.MissingNegativeControl):
            plan.validate_negative_controls(checklist)

    def test_a_clean_checklist_raises_nothing_control(self):
        clean = _parse(
            [
                _item_with_verify("test -f a.txt", control="test ! -f a.txt"),
                {
                    "statement": "fix b",
                    "kind": "build",
                    "owner": "agent",
                    "bears_on": "the goal",
                    "verify": [
                        {
                            "command": "test -f b.txt",
                            "negative_control": "test ! -f b.txt",
                        }
                    ],
                    "deps": [0],
                },
            ]
        )
        plan.validate_freeze_judgements(clean)


class TestPlanIsToldTheNewRules:
    def test_the_verify_schema_warns_about_the_commit_order(self):
        props = plan.EMIT_CHECKLIST_TOOL["input_schema"]["properties"]["items"][
            "items"
        ]["properties"]["verify"]["items"]["properties"]
        assert "BEFORE the item is committed" in props["command"]["description"]
        assert "REQUIRED on build items" in props["negative_control"]["description"]

    def test_the_prompt_states_both_new_rules(self):
        prompt = plan._render_prompt("do it", _interpretation())
        assert "Do NOT assert on the item's own commit" in prompt
        assert "i_c140e5bbe4ac" in prompt
        assert "REQUIRED and the checklist is refused at freeze" in prompt
